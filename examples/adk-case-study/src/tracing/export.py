from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from opentelemetry import _logs, trace
from opentelemetry.exporter.otlp.json.file import FileSpanExporter
from opentelemetry.exporter.otlp.json.file._log_exporter import FileLogExporter
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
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


@cache
def _install_providers() -> None:
    trace.set_tracer_provider(_RunTracerProvider())
    _logs.set_logger_provider(_RunLoggerProvider())


class TelemetryFiles:
    def __init__(self, run_dir: Path, resource_attributes: dict[str, str]) -> None:
        resource = Resource.create(resource_attributes)
        self._tracer_provider = TracerProvider(resource=resource)
        self._tracer_provider.add_span_processor(
            BatchSpanProcessor(FileSpanExporter(run_dir / SPANS_FILE))
        )
        self._logger_provider = LoggerProvider(resource=resource)
        self._logger_provider.add_log_record_processor(
            BatchLogRecordProcessor(FileLogExporter(run_dir / LOGS_FILE))
        )

    def install(self) -> None:
        _install_providers()
        self._tracer_token = _tracers.set(self._tracer_provider)
        self._logger_token = _loggers.set(self._logger_provider)

    def tracer(self) -> trace.Tracer:
        return self._tracer_provider.get_tracer("adk_case_study")

    def shutdown(self) -> None:
        _tracers.reset(self._tracer_token)
        _loggers.reset(self._logger_token)
        self._tracer_provider.shutdown()
        self._logger_provider.shutdown()
