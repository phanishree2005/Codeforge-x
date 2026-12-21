"""Unit tests for Tree-sitter LanguageParsingService and RKGService."""

import subprocess
from pathlib import Path

import pytest

from codeforge.config import Settings
from codeforge.ingestion import IngestionService
from codeforge.intelligence import LanguageParsingService, RKGService
from codeforge.models.db import Symbol, SymbolEdge
from codeforge.models.session import build_engine, init_db, make_session_factory


@pytest.mark.unit
def test_tree_sitter_parses_python_and_typescript() -> None:
    parser = LanguageParsingService()

    py_src = (
        b"class AuthService(BaseService):\n"
        b"    def verify_token(self, tok: str) -> bool:\n"
        b"        return check_sig(tok)\n"
    )
    py_res = parser.parse_file("src/auth.py", "python", py_src)
    fqns = {s.fqn: s.kind for s in py_res.symbols}
    assert fqns["src.auth"] == "module"
    assert fqns["src.auth.AuthService"] == "class"
    assert fqns["src.auth.AuthService.verify_token"] == "method"
    assert any(
        r.edge_type == "INHERITS" and r.target_name == "BaseService" for r in py_res.references
    )
    assert any(r.edge_type == "CALLS" and r.target_name == "check_sig" for r in py_res.references)

    ts_src = (
        b"export class Router {\n"
        b"  dispatch(req: string) {\n"
        b"    return handleRoute(req);\n"
        b"  }\n"
        b"}\n"
    )
    ts_res = parser.parse_file("web/router.ts", "typescript", ts_src)
    ts_fqns = {s.fqn: s.kind for s in ts_res.symbols}
    assert ts_fqns["web.router.Router"] == "class"
    assert ts_fqns["web.router.Router.dispatch"] == "method"
    assert any(r.edge_type == "CALLS" and r.target_name == "handleRoute" for r in ts_res.references)


@pytest.mark.unit
def test_rkg_indexes_edges_and_returns_impacted_tests(tmp_path: Path) -> None:
    repo_dir = tmp_path / "rkg-repo"
    (repo_dir / "src").mkdir(parents=True)
    (repo_dir / "tests").mkdir(parents=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@codeforge.local"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )

    (repo_dir / "src" / "math_ops.py").write_text(
        "def compute_tax(amount: float) -> float:\n    return amount * 0.1\n\n"
        "def invoice_total(amount: float) -> float:\n    return amount + compute_tax(amount)\n\n"
        "def billing_run(amount: float) -> float:\n    return invoice_total(amount)\n",
        encoding="utf-8",
    )
    (repo_dir / "tests" / "test_math_ops.py").write_text(
        "from src.math_ops import compute_tax\n\n"
        "def test_compute_tax_basic() -> None:\n    assert compute_tax(100.0) == 10.0\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo_dir, check=True, capture_output=True)

    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'rkg.db'}",
        workspaces_dir=tmp_path / "workspaces",
        allow_local_git_repos=True,
    )
    engine = build_engine(settings.database_url)
    init_db(engine)
    session_factory = make_session_factory(engine)

    with session_factory() as db:
        snap = IngestionService(settings).ingest_repository(
            db, name="rkg-repo", remote_url=str(repo_dir), branch="main"
        )
        rkg = RKGService()
        summary = rkg.index_snapshot(db, snap.id)
        assert summary.symbols_indexed >= 5
        assert summary.edges_indexed >= 2

        # Idempotent re-index returns same counts without duplicating
        second = rkg.index_snapshot(db, snap.id)
        assert second.symbols_indexed == summary.symbols_indexed
        sym_total = db.query(Symbol).filter(Symbol.snapshot_id == snap.id).count()
        edge_total = db.query(SymbolEdge).filter(SymbolEdge.snapshot_id == snap.id).count()
        assert sym_total == summary.symbols_indexed
        assert edge_total == summary.edges_indexed

        result = rkg.query_context(db, snapshot_id=snap.id, query="compute_tax")
        assert len(result.chunks) >= 1
        assert result.chunks[0].symbol_fqn == "src.math_ops.compute_tax"
        assert any(t.name == "test_compute_tax_basic" for t in result.impacted_tests)
        assert any(r.name == "billing_run" for r in result.related_symbols)
