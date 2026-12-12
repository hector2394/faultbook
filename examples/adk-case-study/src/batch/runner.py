import asyncio
import logging
from collections.abc import Awaitable
from pathlib import Path

from google.adk.agents import RunConfig
from google.adk.runners import Runner
from google.adk.sessions import BaseSessionService
from google.genai import types
from opentelemetry import trace

from batch.manifest import QuestionOutcome
from batch.questions import Question, session_filename

logger = logging.getLogger(__name__)

USER_ID = "case-study"
QUESTION_SPAN = "case_study.question"


class QuestionRunner:
    def __init__(
        self,
        runner: Runner,
        session_service: BaseSessionService,
        run_config: RunConfig,
        tracer: trace.Tracer,
        run_id: str,
        sessions_dir: Path,
    ) -> None:
        self._runner = runner
        self._session_service = session_service
        self._run_config = run_config
        self._tracer = tracer
        self._run_id = run_id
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
        failures: list[str] = []
        with self._tracer.start_as_current_span(
            QUESTION_SPAN, attributes=_question_attributes(question)
        ) as span:
            create = self._session_service.create_session(
                app_name=self._runner.app_name, user_id=USER_ID, session_id=session_id
            )
            if await _attempt(create, failures) is not None:
                try:
                    stream = self._stream_has_error(question, session_id)
                    if await _attempt(stream, failures):
                        failures.append("ModelResponseError")
                finally:
                    await _attempt(self._save_session(session_id, question.id), failures)
            return _record_outcome(span, question.id, session_id, failures)

    async def _stream_has_error(self, question: Question, session_id: str) -> bool:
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
        return has_error

    async def _save_session(self, session_id: str, question_id: str) -> None:
        session = await self._session_service.get_session(
            app_name=self._runner.app_name, user_id=USER_ID, session_id=session_id
        )
        if session is None:
            raise RuntimeError("Session unavailable")
        path = self._sessions_dir / session_filename(question_id)
        await asyncio.to_thread(
            path.write_text,
            session.model_dump_json(
                exclude_none=True, exclude={"events": {"__all__": {"error_message"}}}, indent=2
            ),
            encoding="utf-8",
        )


async def _attempt[T](step: Awaitable[T], failures: list[str]) -> T | None:
    try:
        return await step
    except Exception as error:
        # Report only the type so the batch can continue without exposing private details.
        failures.append(type(error).__name__)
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
