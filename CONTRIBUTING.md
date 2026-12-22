# Contributing to CODEFORGE X

Thank you for contributing to **CODEFORGE X**!

## Development Setup

```bash
uv sync --dev
```

## Quality Gates (Required Before Any PR)

All pull requests must pass linting, static type checking, and the unit + contract test suite:

```bash
uv run ruff check src tests
uv run pyright
uv run pytest -v -m "unit or contract"
```

## Architectural & Security Rules

1. **Preserve License Boundaries:** CODEFORGE X core is MIT-licensed. Never import `semgrep` internals (`LGPL-2.1`) directly; interact strictly via containerized SARIF CLI boundaries.
2. **Zero-Trust Ingestion & Sandboxing:** Treat every imported repository and issue as untrusted input. Never execute untrusted code on the host machine.
3. **Backward-Compatible Events:** Never remove deprecated fields from `EngineeringEvent` without keeping `_DEPRECATED_FIELDS` handlers.
4. **No Fabricated Metrics:** Only report benchmark or test results observed from actual runs.
