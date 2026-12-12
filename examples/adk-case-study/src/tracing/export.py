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
_tracers = ContextVar[trace.TracerProvider]("batch_tracers")
_loggers = ContextVar[_logs.LoggerProvider]("batch_loggers")


@dataclass(frozen=True)
class _RunTracer(trace.Tracer):
    resolve: Callable[[], trace.Tracer]

    def start_span(self, *args: Any, **kwargs: Any) -> trace.Span:
        return self.resolve().start_span(*args, **kwargs)

    def start_as_current_span(self, *args: Any, **kwargs: Any) -> Any:
        return self.resolve().start_as_current_span(*args, **kwargs)


class _RunTracerProvider(trace.TracerProvider):
    def get_tracer(self, *args: Any, **kwargs: Any) -> trace.Tracer:
        fallback = trace.NoOpTracerProvider()
        return _RunTracer(lambda: _tracers.get(fallback).get_tracer(*args, **kwargs))


@dataclass(frozen=True)
class _RunLogger(_logs.Logger):
    resolve: Callable[[], _logs.Logger]

    def emit(self, *args: Any, **kwargs: Any) -> None:
        self.resolve().emit(*args, **kwargs)

    def enabled(self, **kwargs: Any) -> bool:
        return self.resolve().enabled(**kwargs)


class _RunLoggerProvider(_logs.LoggerProvider):
    def get_logger(self, *args: Any, **kwargs: Any) -> _logs.Logger:
        fallback = _logs.NoOpLoggerProvider()
        return _RunLogger(lambda: _loggers.get(fallback).get_logger(*args, **kwargs))


def _hide_exception_text(record: logging.LogRecord) -> bool:
    if _tracers.get(None) is not None and record.exc_info:
        record.msg = "ADK operation failed"
        record.args = ()
        record.exc_info = None
        record.exc_text = None
    return True


def install_providers() -> None:
    for module in ("runners", "workflow._node_runner"):
        logging.getLogger(f"google_adk.google.adk.{module}").addFilter(_hide_exception_text)
    trace.set_tracer_provider(_RunTracerProvider())
    _logs.set_logger_provider(_RunLoggerProvider())


class TelemetryFiles:
    def __init__(self, tracers: TracerProvider, loggers: LoggerProvider) -> None:
        self._tracer_provider = tracers
        self._logger_provider = loggers

    def install(self) -> None:
        self._tracer_token = _tracers.set(self._tracer_provider)
        self._logger_token = _loggers.set(self._logger_provider)

    def tracer(self) -> trace.Tracer:
        return self._tracer_provider.get_tracer("adk_case_study")

    async def shutdown(self) -> None:
        _tracers.reset(self._tracer_token)
        _loggers.reset(self._logger_token)
        try:
            await asyncio.to_thread(self._tracer_provider.shutdown)
        finally:
            await asyncio.to_thread(self._logger_provider.shutdown)


class _PrivateSpanProcessor(BatchSpanProcessor):
    def on_end(self, span: ReadableSpan) -> None:
        # ADK can attach exception messages and stack traces before the runner catches them.
        if span.status.description or any(event.name == "exception" for event in span.events):
            span = ReadableSpan(
                name=span.name,
                context=span.get_span_context(),
                parent=span.parent,
                resource=span.resource,
                attributes=span.attributes,
                events=[event for event in span.events if event.name != "exception"],
                links=span.links,
                kind=span.kind,
                status=trace.Status(span.status.status_code),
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
