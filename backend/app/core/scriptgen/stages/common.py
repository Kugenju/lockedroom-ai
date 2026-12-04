"""Stage runner: call LLM, parse JSON, validate, retry once with feedback."""

from collections.abc import Callable

from pydantic import BaseModel, ValidationError

from app.core.llm.base import BaseChatModel, ChatMessage
from app.core.scriptgen.jsonutil import extract_json


class StageError(Exception):
    """A stage failed after its retry budget (parse or validation)."""


async def run_stage[T: BaseModel](
    llm: BaseChatModel,
    system: str,
    user: str,
    model: type[T],
    validate: Callable[[T], list[str]] | None = None,
) -> T:
    """Run one generation stage. On parse/validation failure, retry once with
    the error fed back; raise StageError if the retry also fails."""
    messages = [ChatMessage(role="system", content=system), ChatMessage(role="user", content=user)]
    last_error = ""
    for attempt in range(2):
        if attempt > 0:
            messages.append(ChatMessage(
                role="user",
                content=(
                    f"上次输出有问题：{last_error}\n"
                    "请修正后重新输出，只输出 JSON，不要任何额外文字。"
                ),
            ))
        resp = await llm.chat(messages, temperature=0.8 if attempt == 0 else 0.3)
        data = extract_json(resp.content)
        if data is None:
            last_error = "输出不是可解析的 JSON"
            continue
        try:
            artifact = model(**data)
        except ValidationError as e:
            last_error = f"字段校验失败：{e.errors()[0].get('msg', e)}"
            continue
        if validate:
            problems = validate(artifact)
            if problems:
                last_error = "；".join(problems)
                continue
        return artifact
    raise StageError(f"stage failed after retry: {last_error}")
