import asyncio
import logging
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from opentelemetry import _logs, trace
from opentelemetry.exporter.otlp.json.file import FileSpanExporter
from opentelemetry.exporter.otlp.json.file._log_exporter import FileLogExporter
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

SPANS_FILE = "spans.otlp.jsonl"
LOGS_FILE = "logs.otlp.jsonl"


# ADK caches its tracer and logger, so resolve the active batch on each use.
@dataclass(frozen=True)
class Providers:
    tracers: trace.TracerProvider
    loggers: _logs.LoggerProvider


type ActiveBatch = ContextVar[Providers]


@dataclass(frozen=True)
class _RunTracer(trace.Tracer):
    resolve: Callable[[], trace.Tracer]

    def start_span(self, *args: Any, **kwargs: Any) -> trace.Span:
        return self.resolve().start_span(*args, **kwargs)

    def start_as_current_span(self, *args: Any, **kwargs: Any) -> Any:
        return self.resolve().start_as_current_span(*args, **kwargs)


@dataclass(frozen=True)
class _RunTracerProvider(trace.TracerProvider):
    active: ActiveBatch

    def get_tracer(self, *args: Any, **kwargs: Any) -> trace.Tracer:
        return _RunTracer(lambda: self.active.get().tracers.get_tracer(*args, **kwargs))


@dataclass(frozen=True)
class _RunLogger(_logs.Logger):
    resolve: Callable[[], _logs.Logger]

    def emit(self, *args: Any, **kwargs: Any) -> None:
        self.resolve().emit(*args, **kwargs)

    def enabled(self, **kwargs: Any) -> bool:
        return self.resolve().enabled(**kwargs)


@dataclass(frozen=True)
class _RunLoggerProvider(_logs.LoggerProvider):
    active: ActiveBatch

    def get_logger(self, *args: Any, **kwargs: Any) -> _logs.Logger:
        return _RunLogger(lambda: self.active.get().loggers.get_logger(*args, **kwargs))


def install_providers() -> ActiveBatch:
    fallback = Providers(trace.NoOpTracerProvider(), _logs.NoOpLoggerProvider())
    active = ContextVar("active_batch", default=fallback)

    def hide_exception_text(record: logging.LogRecord) -> bool:
        if active.get() is not fallback and record.exc_info:
            record.msg = "ADK operation failed"
            record.args = ()
            record.exc_info = None
            record.exc_text = None
        return True

    for module in ("runners", "workflow._node_runner"):
        logging.getLogger(f"google_adk.google.adk.{module}").addFilter(hide_exception_text)
    trace.set_tracer_provider(_RunTracerProvider(active))
    _logs.set_logger_provider(_RunLoggerProvider(active))
    return active


class TelemetryFiles:
    def __init__(self, tracers: TracerProvider, loggers: LoggerProvider) -> None:
        self._tracer_provider = tracers
        self._logger_provider = loggers

    def install(self, active: ActiveBatch) -> None:
        self._token = active.set(Providers(self._tracer_provider, self._logger_provider))

    def tracer(self) -> trace.Tracer:
        return self._tracer_provider.get_tracer("adk_case_study")

    async def shutdown(self) -> None:
        self._token.var.reset(self._token)
        try:
            await asyncio.to_thread(self._tracer_provider.shutdown)
        finally:
            await asyncio.to_thread(self._logger_provider.shutdown)


class _PrivateSpanProcessor(BatchSpanProcessor):
    def on_end(self, span: ReadableSpan) -> None:
        attributes = span.attributes or {}
        exception = any(event.name == "exception" for event in span.events)
        code = span.status.status_code
        # The example tools return a result on success. ADK marks their errors explicitly.
        if (
            span.resource.attributes.get("case_study.input_origin") == "synthetic"
            and attributes.get("gen_ai.operation.name") == "execute_tool"
            and attributes.get("gen_ai.tool.call.result")
            and not attributes.get("error.type")
            and not exception
            and code == trace.StatusCode.UNSET
        ):
            code = trace.StatusCode.OK
        # ADK can attach exception messages and stack traces before the runner catches them.
        if code != span.status.status_code or span.status.description or exception:
            span = ReadableSpan(
                name=span.name,
                context=span.get_span_context(),
                parent=span.parent,
                resource=span.resource,
                attributes=span.attributes,
                events=[event for event in span.events if event.name != "exception"],
                links=span.links,
                kind=span.kind,
                status=trace.Status(code),
                start_time=span.start_time,
                end_time=span.end_time,
                instrumentation_scope=span.instrumentation_scope,
            )
        super().on_end(span)


def open_telemetry(run_dir: Path, attributes: dict[str, str]) -> TelemetryFiles:
    resource = Resource.create(attributes)
    tracers = TracerProvider(resource=resource)
    tracers.add_span_processor(_PrivateSpanProcessor(FileSpanExporter(run_dir / SPANS_FILE)))
    loggers = LoggerProvider(resource=resource)
    loggers.add_log_record_processor(BatchLogRecordProcessor(FileLogExporter(run_dir / LOGS_FILE)))
    return TelemetryFiles(tracers, loggers)
