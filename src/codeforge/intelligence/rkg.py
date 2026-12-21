"""Repository Knowledge Graph (RKG) indexing and Adaptive Context Retrieval."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from codeforge.intelligence.parser import LanguageParsingService, ParsedReference
from codeforge.models.db import RepoFile, Snapshot, Symbol, SymbolEdge
from codeforge.models.schemas import CodeChunkOut, RKGQueryResponse, SymbolOut

_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{1,}")


@dataclass(frozen=True, slots=True)
class IndexSummary:
    """Summary of an RKG indexing pass."""

    snapshot_id: str
    symbols_indexed: int
    edges_indexed: int


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class RKGService:
    """Builds and queries the Repository Knowledge Graph for a snapshot."""

    def __init__(self, parser: LanguageParsingService | None = None) -> None:
        self._parser = parser or LanguageParsingService()

    def index_snapshot(self, db: Session, snapshot_id: str) -> IndexSummary:
        """Parse supported files in a snapshot and populate symbols + edges."""
        snapshot = db.query(Snapshot).filter(Snapshot.id == snapshot_id).one()
        if not snapshot.workspace_path:
            return IndexSummary(snapshot_id=snapshot_id, symbols_indexed=0, edges_indexed=0)

        existing_count = db.query(Symbol).filter(Symbol.snapshot_id == snapshot_id).count()
        if existing_count > 0:
            edge_count = (
                db.query(SymbolEdge).filter(SymbolEdge.snapshot_id == snapshot_id).count()
            )
            return IndexSummary(
                snapshot_id=snapshot_id,
                symbols_indexed=existing_count,
                edges_indexed=edge_count,
            )

        workspace = Path(snapshot.workspace_path)
        repo_files = db.query(RepoFile).filter(RepoFile.snapshot_id == snapshot_id).all()

        fqn_to_symbol: dict[str, Symbol] = {}
        name_to_symbols: dict[str, list[Symbol]] = {}
        pending_refs: list[ParsedReference] = []

        for rf in repo_files:
            if not self._parser.supports(rf.language):
                continue
            file_path = workspace / rf.path
            if not file_path.is_file():
                continue

            parsed = self._parser.parse_file(rf.path, rf.language, file_path.read_bytes())
            for ps in parsed.symbols:
                sym = Symbol(
                    snapshot_id=snapshot_id,
                    file_id=rf.id,
                    fqn=ps.fqn,
                    name=ps.name,
                    kind=ps.kind,
                    start_line=ps.start_line,
                    end_line=ps.end_line,
                    signature_hash=ps.signature_hash,
                )
                db.add(sym)
                fqn_to_symbol[ps.fqn] = sym
                name_to_symbols.setdefault(ps.name, []).append(sym)
            pending_refs.extend(parsed.references)

        db.flush()

        seen_edges: set[tuple[str, str, str]] = set()
        edges_added = 0
        for ref in pending_refs:
            src_sym = fqn_to_symbol.get(ref.source_fqn)
            if src_sym is None:
                continue
            for dst_sym in name_to_symbols.get(ref.target_name, ()):
                if dst_sym.id == src_sym.id:
                    continue
                key = (src_sym.id, dst_sym.id, ref.edge_type)
                if key in seen_edges:
                    continue
                seen_edges.add(key)
                db.add(
                    SymbolEdge(
                        snapshot_id=snapshot_id,
                        source_symbol_id=src_sym.id,
                        target_symbol_id=dst_sym.id,
                        edge_type=ref.edge_type,
                        weight=1.0,
                    )
                )
                edges_added += 1

        db.commit()
        return IndexSummary(
            snapshot_id=snapshot_id,
            symbols_indexed=len(fqn_to_symbol),
            edges_indexed=edges_added,
        )

    def query_context(
        self,
        db: Session,
        *,
        snapshot_id: str,
        query: str,
        token_budget: int = 16000,
        include_impact_graph: bool = True,
    ) -> RKGQueryResponse:
        """Retrieve ranked code chunks and 1-hop impacted symbols/tests within token budget."""
        snapshot = db.query(Snapshot).filter(Snapshot.id == snapshot_id).one()
        workspace = Path(snapshot.workspace_path) if snapshot.workspace_path else None

        files_by_id = {
            rf.id: rf for rf in db.query(RepoFile).filter(RepoFile.snapshot_id == snapshot_id).all()
        }
        symbols = db.query(Symbol).filter(Symbol.snapshot_id == snapshot_id).all()
        sym_by_id = {s.id: s for s in symbols}

        terms = {t.lower() for t in _TOKEN_RE.findall(query)}
        scored: list[tuple[float, Symbol, str]] = []

        for sym in symbols:
            if sym.kind == "module":
                continue
            rf = files_by_id.get(sym.file_id)
            if rf is None:
                continue
            snippet = self._read_lines(workspace, rf.path, sym.start_line, sym.end_line)
            score = self._score_symbol(sym, rf.path, snippet, terms)
            if score > 0:
                scored.append((score, sym, snippet))

        scored.sort(key=lambda item: item[0], reverse=True)

        chunks: list[CodeChunkOut] = []
        used_tokens = 0
        matched_ids: set[str] = set()

        for score, sym, snippet in scored:
            rf = files_by_id[sym.file_id]
            cost = _estimate_tokens(snippet)
            if used_tokens + cost > token_budget and chunks:
                break
            chunks.append(
                CodeChunkOut(
                    file_path=rf.path,
                    symbol_fqn=sym.fqn,
                    kind=sym.kind,
                    start_line=sym.start_line,
                    end_line=sym.end_line,
                    score=round(score, 4),
                    content=snippet,
                )
            )
            used_tokens += cost
            matched_ids.add(sym.id)

        related_symbols: list[SymbolOut] = []
        impacted_tests: list[SymbolOut] = []

        if include_impact_graph and matched_ids:
            edges = db.query(SymbolEdge).filter(SymbolEdge.snapshot_id == snapshot_id).all()
            seen_related: set[str] = set()
            seen_tests: set[str] = set()

            for edge in edges:
                neighbor_id: str | None = None
                if edge.source_symbol_id in matched_ids:
                    neighbor_id = edge.target_symbol_id
                elif edge.target_symbol_id in matched_ids:
                    neighbor_id = edge.source_symbol_id

                if neighbor_id is None:
                    continue

                if edge.edge_type == "TESTS":
                    test_sym = sym_by_id.get(edge.source_symbol_id)
                    if test_sym is not None and test_sym.id not in seen_tests:
                        rf = files_by_id.get(test_sym.file_id)
                        if rf is not None:
                            seen_tests.add(test_sym.id)
                            impacted_tests.append(
                                SymbolOut(
                                    fqn=test_sym.fqn,
                                    name=test_sym.name,
                                    kind=test_sym.kind,
                                    file_path=rf.path,
                                    start_line=test_sym.start_line,
                                    end_line=test_sym.end_line,
                                )
                            )
                    continue

                if neighbor_id in matched_ids:
                    continue
                neighbor = sym_by_id.get(neighbor_id)
                if neighbor is None:
                    continue
                rf = files_by_id.get(neighbor.file_id)
                if rf is None:
                    continue
                if neighbor.id not in seen_related:
                    seen_related.add(neighbor.id)
                    related_symbols.append(
                        SymbolOut(
                            fqn=neighbor.fqn,
                            name=neighbor.name,
                            kind=neighbor.kind,
                            file_path=rf.path,
                            start_line=neighbor.start_line,
                            end_line=neighbor.end_line,
                        )
                    )

        return RKGQueryResponse(
            snapshot_id=snapshot_id,
            chunks=chunks,
            related_symbols=related_symbols,
            impacted_tests=impacted_tests,
            total_tokens=used_tokens,
        )

    @staticmethod
    def _read_lines(workspace: Path | None, rel_path: str, start: int, end: int) -> str:
        if workspace is None:
            return ""
        target = workspace / rel_path
        if not target.is_file():
            return ""
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[max(0, start - 1) : end])

    @staticmethod
    def _score_symbol(sym: Symbol, rel_path: str, snippet: str, terms: set[str]) -> float:
        if not terms:
            return 0.0
        name_l = sym.name.lower()
        fqn_l = sym.fqn.lower()
        path_l = rel_path.lower()
        snip_l = snippet.lower()
        score = 0.0
        for term in terms:
            if term == name_l:
                score += 5.0
            elif term in name_l:
                score += 3.0
            elif term in fqn_l or term in path_l:
                score += 2.0
            elif term in snip_l:
                score += 1.0
        return score
