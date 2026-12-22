"""OpenTelemetry tracing and structured logging setup for CODEFORGE X."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.trace import Tracer


def get_tracer(name: str = "codeforge") -> Tracer:
    """Return an OpenTelemetry tracer for CODEFORGE X subsystems."""
    return trace.get_tracer(name)


@contextmanager
def traced_span(name: str, **attributes: str | int | float | bool) -> Iterator[None]:
    """Start an OpenTelemetry span with structured attributes."""
    tracer = get_tracer()
    with tracer.start_as_current_span(name) as span:
        for key, value in attributes.items():
            span.set_attribute(key, value)
        yield
