"""In-process Tree-sitter CST parser for Python, JavaScript, and TypeScript."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import tree_sitter_javascript as ts_js
import tree_sitter_python as ts_py
import tree_sitter_typescript as ts_ts
from tree_sitter import Language, Node, Parser


@dataclass(frozen=True, slots=True)
class ParsedSymbol:
    """Extracted symbol definition."""

    fqn: str
    name: str
    kind: str
    start_line: int
    end_line: int
    signature_hash: str


@dataclass(frozen=True, slots=True)
class ParsedReference:
    """Extracted intra-repository symbol reference."""

    source_fqn: str
    target_name: str
    edge_type: str  # IMPORTS | CALLS | INHERITS | TESTS


@dataclass(slots=True)
class ParseResult:
    """All symbols and outgoing references extracted from a single file."""

    symbols: list[ParsedSymbol] = field(default_factory=list)
    references: list[ParsedReference] = field(default_factory=list)


def _module_fqn(rel_path: str) -> str:
    stem = Path(rel_path).with_suffix("").as_posix()
    return stem.replace("/", ".")


def _is_test_context(rel_path: str, symbol_name: str) -> bool:
    lower_path = rel_path.lower()
    return (
        "test_" in Path(lower_path).name
        or "_test." in Path(lower_path).name
        or "/tests/" in f"/{lower_path}"
        or symbol_name.startswith("test_")
    )


def _node_text(node: Node | None, source_bytes: bytes) -> str:
    if node is None:
        return ""
    return source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _sig_hash(source_bytes: bytes, node: Node) -> str:
    snippet = source_bytes[node.start_byte : min(node.end_byte, node.start_byte + 200)]
    first_line = snippet.splitlines()[0] if snippet else b""
    return hashlib.sha256(first_line.strip()).hexdigest()


class LanguageParsingService:
    """Parses source files into symbols and references using Tree-sitter."""

    def __init__(self) -> None:
        self._languages: dict[str, Language] = {
            "python": Language(ts_py.language()),
            "javascript": Language(ts_js.language()),
            "jsx": Language(ts_js.language()),
            "typescript": Language(ts_ts.language_typescript()),
            "tsx": Language(ts_ts.language_tsx()),
        }

    def supports(self, language: str) -> bool:
        """Return True if a Tree-sitter grammar is registered for this language."""
        return language in self._languages

    def parse_file(self, rel_path: str, language: str, content: bytes) -> ParseResult:
        """Parse a single file into symbols and references."""
        lang = self._languages.get(language)
        if lang is None:
            return ParseResult()

        parser = Parser(lang)
        tree = parser.parse(content)
        mod_fqn = _module_fqn(rel_path)
        total_lines = max(1, len(content.splitlines()))
        result = ParseResult(
            symbols=[
                ParsedSymbol(
                    fqn=mod_fqn,
                    name=mod_fqn.split(".")[-1],
                    kind="module",
                    start_line=1,
                    end_line=total_lines,
                    signature_hash=hashlib.sha256(mod_fqn.encode("utf-8")).hexdigest(),
                )
            ]
        )

        if language == "python":
            self._walk_python(tree.root_node, content, rel_path, mod_fqn, result)
        else:
            self._walk_js_ts(tree.root_node, content, rel_path, mod_fqn, result)

        return result

    def _walk_python(
        self,
        node: Node,
        src: bytes,
        rel_path: str,
        scope_fqn: str,
        result: ParseResult,
        in_class: bool = False,
    ) -> None:
        if node.type == "class_definition":
            name = _node_text(node.child_by_field_name("name"), src)
            if name:
                cls_fqn = f"{scope_fqn}.{name}"
                result.symbols.append(
                    ParsedSymbol(
                        fqn=cls_fqn,
                        name=name,
                        kind="class",
                        start_line=node.start_point.row + 1,
                        end_line=node.end_point.row + 1,
                        signature_hash=_sig_hash(src, node),
                    )
                )
                supers = node.child_by_field_name("superclasses")
                if supers is not None:
                    for child in supers.children:
                        if child.type in ("identifier", "attribute"):
                            base = _node_text(child, src).split(".")[-1]
                            if base:
                                result.references.append(
                                    ParsedReference(cls_fqn, base, "INHERITS")
                                )
                for child in node.children:
                    self._walk_python(child, src, rel_path, cls_fqn, result, in_class=True)
                return

        if node.type in ("function_definition", "async_function_definition"):
            name = _node_text(node.child_by_field_name("name"), src)
            if name:
                fn_fqn = f"{scope_fqn}.{name}"
                result.symbols.append(
                    ParsedSymbol(
                        fqn=fn_fqn,
                        name=name,
                        kind="method" if in_class else "function",
                        start_line=node.start_point.row + 1,
                        end_line=node.end_point.row + 1,
                        signature_hash=_sig_hash(src, node),
                    )
                )
                for child in node.children:
                    self._walk_python(child, src, rel_path, fn_fqn, result, in_class=False)
                return

        if node.type == "import_from_statement":
            for child in node.children:
                if child.type == "dotted_name" and child != node.child_by_field_name("module_name"):
                    target = _node_text(child, src).split(".")[-1]
                    if target:
                        result.references.append(ParsedReference(scope_fqn, target, "IMPORTS"))
                elif child.type == "aliased_import":
                    orig = _node_text(child.child_by_field_name("name"), src).split(".")[-1]
                    if orig:
                        result.references.append(ParsedReference(scope_fqn, orig, "IMPORTS"))

        if node.type == "call":
            fn_node = node.child_by_field_name("function")
            raw_call = _node_text(fn_node, src)
            callee = raw_call.split(".")[-1].strip()
            if callee:
                edge_type = (
                    "TESTS"
                    if _is_test_context(rel_path, scope_fqn.split(".")[-1])
                    else "CALLS"
                )
                result.references.append(ParsedReference(scope_fqn, callee, edge_type))

        for child in node.children:
            self._walk_python(child, src, rel_path, scope_fqn, result, in_class=in_class)

    def _walk_js_ts(
        self,
        node: Node,
        src: bytes,
        rel_path: str,
        scope_fqn: str,
        result: ParseResult,
        in_class: bool = False,
    ) -> None:
        if node.type == "class_declaration":
            name = _node_text(node.child_by_field_name("name"), src)
            if name:
                cls_fqn = f"{scope_fqn}.{name}"
                result.symbols.append(
                    ParsedSymbol(
                        fqn=cls_fqn,
                        name=name,
                        kind="class",
                        start_line=node.start_point.row + 1,
                        end_line=node.end_point.row + 1,
                        signature_hash=_sig_hash(src, node),
                    )
                )
                for child in node.children:
                    self._walk_js_ts(child, src, rel_path, cls_fqn, result, in_class=True)
                return

        if node.type in ("function_declaration", "method_definition"):
            name = _node_text(node.child_by_field_name("name"), src)
            if name:
                fn_fqn = f"{scope_fqn}.{name}"
                is_method = node.type == "method_definition" or in_class
                result.symbols.append(
                    ParsedSymbol(
                        fqn=fn_fqn,
                        name=name,
                        kind="method" if is_method else "function",
                        start_line=node.start_point.row + 1,
                        end_line=node.end_point.row + 1,
                        signature_hash=_sig_hash(src, node),
                    )
                )
                for child in node.children:
                    self._walk_js_ts(child, src, rel_path, fn_fqn, result, in_class=False)
                return

        if node.type == "call_expression":
            fn_node = node.child_by_field_name("function")
            callee = _node_text(fn_node, src).split(".")[-1].strip()
            if callee:
                edge_type = (
                    "TESTS"
                    if _is_test_context(rel_path, scope_fqn.split(".")[-1])
                    else "CALLS"
                )
                result.references.append(ParsedReference(scope_fqn, callee, edge_type))

        for child in node.children:
            self._walk_js_ts(child, src, rel_path, scope_fqn, result, in_class=in_class)
