import asyncio
import logging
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
        with self._tracer.start_as_current_span(
            QUESTION_SPAN, attributes=_question_attributes(question)
        ) as span:
            trace_id = format(span.get_span_context().trace_id, "032x")
            error = await self._run_session(question, session_id)
            if error:
                logger.error("Question failed with %s", error)
                span.set_attribute("error.type", error)
                span.set_status(trace.StatusCode.ERROR)
        return QuestionOutcome(
            question_id=question.id,
            session_id=session_id,
            trace_id=trace_id,
            status="failed" if error else "completed",
            error=error,
        )

    async def _run_session(self, question: Question, session_id: str) -> str | None:
        app_name = self._runner.app_name
        error = None
        created = False
        try:
            await self._session_service.create_session(
                app_name=app_name, user_id=USER_ID, session_id=session_id
            )
            created = True
            message = types.Content(role="user", parts=[types.Part(text=question.question)])
            async for event in self._runner.run_async(
                user_id=USER_ID,
                session_id=session_id,
                new_message=message,
                run_config=self._run_config,
            ):
                if event.error_code:
                    error = "ModelResponseError"
        except Exception as exception:
            # Continue the batch with the specific exception type if ADK also sent an error event.
            error = type(exception).__name__
        finally:
            if created:
                try:
                    await self._save_session(app_name, session_id, question.id)
                except Exception as exception:
                    # Keep both failure types and continue the batch without logging details.
                    save_error = type(exception).__name__
                    error = f"{error}, {save_error}" if error else save_error
        return error

    async def _save_session(self, app_name: str, session_id: str, question_id: str) -> None:
        session = await self._session_service.get_session(
            app_name=app_name, user_id=USER_ID, session_id=session_id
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


def _question_attributes(question: Question) -> dict[str, str]:
    dimensions = question.dimensions.model_dump()
    return {
        "case_study.question_id": question.id,
        **{f"case_study.dimension.{name}": value for name, value in dimensions.items()},
    }
