import json
from typing import Annotated

from pydantic import BaseModel, Field, ValidationError

from faultbook.judges.checks import AskModel, Payload, Snapshot
from faultbook.judges.paid.config import Format
from faultbook.judges.paid.openai import parse_reply as parse_responses
from faultbook.judges.paid.provider import ProviderError, Reply, read_answer
from faultbook.judges.paid.request import (
    ANSWER_SCHEMA,
    MAX_OUTPUT_TOKENS,
    evidence,
    instructions,
    render_request,
)


def render(protocol: Format, snapshot: Snapshot, payload: Payload) -> str:
    if protocol == "responses":
        return render_request(snapshot, payload)
    rule = snapshot.settings.rule
    if not isinstance(rule, AskModel):
        raise TypeError("Expected a model judge")
    task = instructions(snapshot)
    if protocol == "judge":
        return json.dumps(
            {
                "model": rule.model,
                "instructions": task,
                "evidence": payload.model_dump(mode="json")["evidence"],
                "max_output_tokens": MAX_OUTPUT_TOKENS,
            },
            ensure_ascii=False,
        )
    user = {"role": "user", "content": evidence(payload)}
    messages = [{"role": "system", "content": task}, user]
    request: dict[str, object] = {"model": rule.model, "messages": messages, "stream": False}
    if protocol == "chat":
        request["max_completion_tokens"] = MAX_OUTPUT_TOKENS
        request["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "verdict", "strict": True, "schema": ANSWER_SCHEMA},
        }
    elif protocol == "messages":
        request.update(
            system=task,
            messages=[user],
            max_tokens=MAX_OUTPUT_TOKENS,
            output_config={"format": {"type": "json_schema", "schema": ANSWER_SCHEMA}},
        )
    else:
        request.update(format=ANSWER_SCHEMA, options={"num_predict": MAX_OUTPUT_TOKENS})
    return json.dumps(request, ensure_ascii=False)


type Count = Annotated[int, Field(strict=True, ge=0, le=1_000_000_000)]


class _Usage(BaseModel):
    input_tokens: Count
    output_tokens: Count


class _ChatUsage(BaseModel):
    prompt_tokens: Count
    completion_tokens: Count


class _Message(BaseModel):
    content: str | None
    refusal: str | None = None
    tool_calls: list[object] | None = None
    function_call: dict[str, object] | None = None

    @property
    def calls_tool(self) -> bool:
        return bool(self.tool_calls or self.function_call)


class _Choice(BaseModel):
    finish_reason: str
    message: _Message


class _Chat(BaseModel):
    model: str
    choices: list[_Choice] = Field(min_length=1, max_length=1)
    usage: _ChatUsage | None = None


class _Ollama(BaseModel):
    model: str
    message: _Message
    done: bool
    done_reason: str
    prompt_eval_count: Count | None = None
    eval_count: Count | None = None


class _Block(BaseModel):
    type: str
    text: str = ""


class _Messages(BaseModel):
    model: str
    content: list[_Block]
    stop_reason: str
    usage: _Usage | None = None


class _Judge(BaseModel):
    model: str
    status: str = "completed"
    verdict: str = ""
    reason: str = ""
    usage: _Usage | None = None


def parse_reply(protocol: Format, raw: bytes, *, metered: bool) -> Reply:
    try:
        return _parse(protocol, raw, metered)
    except ValidationError:
        raise ProviderError("The judge service sent an unreadable reply.") from None


def _parse(protocol: Format, raw: bytes, metered: bool) -> Reply:
    if protocol == "responses":
        return parse_responses(raw, metered=metered)
    inputs = outputs = None
    if protocol == "chat":
        chat = _Chat.model_validate_json(raw, strict=True)
        model = chat.model
        if chat.usage:
            inputs, outputs = chat.usage.prompt_tokens, chat.usage.completion_tokens
        choice = chat.choices[0]
        result = read_answer(
            choice.message.content or "",
            finished=choice.finish_reason == "stop" and not choice.message.calls_tool,
            declined=bool(choice.message.refusal) or choice.finish_reason == "content_filter",
        )
    elif protocol == "ollama":
        ollama = _Ollama.model_validate_json(raw, strict=True)
        model = ollama.model
        inputs, outputs = ollama.prompt_eval_count, ollama.eval_count
        result = read_answer(
            ollama.message.content or "",
            finished=ollama.done and ollama.done_reason == "stop" and not ollama.message.calls_tool,
            declined=bool(ollama.message.refusal),
        )
    elif protocol == "messages":
        messages = _Messages.model_validate_json(raw, strict=True)
        model = messages.model
        if messages.usage:
            inputs, outputs = messages.usage.input_tokens, messages.usage.output_tokens
        text = "".join(block.text for block in messages.content if block.type == "text")
        result = read_answer(
            text,
            finished=messages.stop_reason == "end_turn"
            and all(
                block.type in ("text", "thinking", "redacted_thinking")
                for block in messages.content
            ),
            declined=messages.stop_reason == "refusal",
        )
    else:
        judge = _Judge.model_validate_json(raw, strict=True)
        model = judge.model
        if judge.usage:
            inputs, outputs = judge.usage.input_tokens, judge.usage.output_tokens
        result = read_answer(
            judge.model_dump_json(include={"reason", "verdict"}),
            finished=judge.status == "completed",
        )
    if metered and (inputs is None or outputs is None):
        raise ProviderError("The judge service omitted its token usage. Check the charge.")
    return Reply(model, inputs or 0, outputs or 0, result)
