import asyncio
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path

from google.adk.agents import RunConfig
from google.adk.runners import Runner
from google.adk.sessions import BaseSessionService, Session
from google.genai import types
from opentelemetry import trace

from batch.manifest import QuestionOutcome
from batch.questions import Question, session_filename

logger = logging.getLogger(__name__)

USER_ID = "case-study"
QUESTION_SPAN = "case_study.question"


class ModelResponseError(Exception):
    """ADK returned an error event without raising an exception."""


class QuestionRunner:
    def __init__(
        self,
        runner: Runner,
        session_service: BaseSessionService,
        run_config: RunConfig,
        tracer: trace.Tracer,
        run_id: str,
        sessions_dir: Path,
        serialize: Callable[[Session], str],
    ) -> None:
        self._runner = runner
        self._session_service = session_service
        self._run_config = run_config
        self._tracer = tracer
        self._run_id = run_id
        self._serialize = serialize
        self._sessions_dir = sessions_dir

    async def run_all(self, questions: list[Question], concurrency: int) -> list[QuestionOutcome]:
        await asyncio.to_thread(self._sessions_dir.mkdir, mode=0o700, parents=True, exist_ok=True)
        semaphore = asyncio.Semaphore(concurrency)

        async def run_bounded(question: Question) -> QuestionOutcome:
            async with semaphore:
                return await self._run_one(question)

        return await asyncio.gather(*(run_bounded(question) for question in questions))

    async def _run_one(self, question: Question) -> QuestionOutcome:
        session_id = f"{self._run_id}-{question.id}"
        with self._tracer.start_as_current_span(
            QUESTION_SPAN, attributes=_question_attributes(question)
        ) as span:
            failures = await self._run_session(question, session_id)
            return _record_outcome(span, question.id, session_id, failures)

    async def _run_session(self, question: Question, session_id: str) -> list[str]:
        create = self._session_service.create_session(
            app_name=self._runner.app_name, user_id=USER_ID, session_id=session_id
        )
        error = await _run_for_error_type(create)
        save_error = None
        if error is None:
            try:
                error = await _run_for_error_type(self._stream_response(question, session_id))
            finally:
                save = self._save_session(session_id, question.id)
                save_error = await _run_for_error_type(save)
        return [name for name in (error, save_error) if name is not None]

    async def _stream_response(self, question: Question, session_id: str) -> None:
        message = types.Content(role="user", parts=[types.Part(text=question.question)])
        has_error = False
        async for event in self._runner.run_async(
            user_id=USER_ID,
            session_id=session_id,
            new_message=message,
            run_config=self._run_config,
        ):
            if event.error_code:
                has_error = True
        if has_error:
            raise ModelResponseError

    async def _save_session(self, session_id: str, question_id: str) -> None:
        session = await self._session_service.get_session(
            app_name=self._runner.app_name, user_id=USER_ID, session_id=session_id
        )
        if session is None:
            raise RuntimeError("Session unavailable")
        path = self._sessions_dir / session_filename(question_id)
        await asyncio.to_thread(self._write_session, path, session)

    def _write_session(self, path: Path, session: Session) -> None:
        path.write_text(self._serialize(session), encoding="utf-8")


def serialize_session(session: Session) -> str:
    return session.model_dump_json(
        exclude_none=True, exclude={"events": {"__all__": {"error_message"}}}, indent=2
    )


async def _run_for_error_type(step: Awaitable[object]) -> str | None:
    try:
        await step
    except Exception as error:
        # Report only the type so the batch can continue without exposing private details.
        return type(error).__name__
    return None


def _record_outcome(
    span: trace.Span, question_id: str, session_id: str, failures: list[str]
) -> QuestionOutcome:
    error = ", ".join(failures) or None
    if error:
        logger.error("Question failed with %s", error)
        span.set_attribute("error.type", error)
        span.set_status(trace.StatusCode.ERROR)
    return QuestionOutcome(
        question_id=question_id,
        session_id=session_id,
        trace_id=format(span.get_span_context().trace_id, "032x"),
        status="failed" if error else "completed",
        error=error,
    )


def _question_attributes(question: Question) -> dict[str, str]:
    dimensions = question.dimensions.model_dump()
    return {
        "case_study.question_id": question.id,
        **{f"case_study.dimension.{name}": value for name, value in dimensions.items()},
    }
