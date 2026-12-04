"""S5 — assemble the script dict and run the hard gates with a repair loop."""

import json

from pydantic import ValidationError

from app.core.llm.base import BaseChatModel, ChatMessage
from app.core.scriptgen.alibi import validate_alibis
from app.core.scriptgen.artifacts import (
    CaseConcept,
    CastDraft,
    CluesDraft,
    FactsDraft,
    GenInput,
)
from app.core.scriptgen.jsonutil import extract_json
from app.core.scriptgen.prompts import REPAIR_SYSTEM
from app.core.scriptgen.stages.common import StageError
from app.models.script import Script

MAX_REPAIR_ROUNDS = 3


def assemble_dict(
    script_id: str,
    gen: GenInput,
    concept: CaseConcept,
    facts: FactsDraft,
    cast: CastDraft,
    clues: CluesDraft,
) -> dict:
    killer = next((c for c in cast.characters if c.is_killer), None)
    if killer is None:
        raise StageError("cast has no killer")
    core_ids = [f.id for f in facts.facts if f.core]
    return {
        "id": script_id,
        "title": concept.title,
        "brief": f"{concept.setting}\n{concept.logline}",
        "mode": gen.mode,
        "player_selectable": (
            [c.id for c in cast.characters if not c.is_victim]
            if gen.mode == "roleplay"
            else []
        ),
        "death_time": facts.death_time,
        "death_location": facts.death_location,
        "facts": [f.model_dump() for f in facts.facts],
        "characters": [c.model_dump() for c in cast.characters],
        "clues": [c.model_dump() for c in clues.clues],
        "evaluation": {
            "killer_id": killer.id,
            "motive_fact_id": facts.motive_fact_id,
            "required_fact_ids": core_ids,
        },
    }


async def _repair_once(llm: BaseChatModel, error_text: str, payload: dict) -> dict:
    user = (
        f"校验错误：\n{error_text}\n\n"
        f"待修复素材（保持结构，只修问题）：\n{json.dumps(payload, ensure_ascii=False)}"
    )
    resp = await llm.chat(
        [ChatMessage(role="system", content=REPAIR_SYSTEM), ChatMessage(role="user", content=user)],
        temperature=0.3,
    )
    data = extract_json(resp.content)
    if data is None:
        raise StageError("修复输出无法解析为 JSON")
    return data


async def hard_gate_with_repair(
    llm: BaseChatModel, script_dict: dict
) -> tuple[Script, int]:
    """Pydantic schema gate + S5b alibi gate, with an LLM repair loop.

    Returns (validated Script, repair_rounds_used). Raises StageError when the
    repair budget is exhausted (fail hard, never write an invalid script).
    """
    rounds = 0
    while True:
        try:
            script = Script(**script_dict)
        except ValidationError as e:
            if rounds >= MAX_REPAIR_ROUNDS:
                raise StageError(f"schema 校验修复 {MAX_REPAIR_ROUNDS} 轮后仍失败：{e}") from e
            rounds += 1
            script_dict = await _repair_once(llm, f"schema 校验错误：{e}", script_dict)
            continue
        issues = validate_alibis(script)
        if not issues:
            return script, rounds
        if rounds >= MAX_REPAIR_ROUNDS:
            raise StageError(
                "时间线校验修复轮次耗尽：" + "；".join(i.message for i in issues)
            )
        rounds += 1
        error_text = "时间线/不在场证明校验错误：\n" + "\n".join(
            f"- [规则{i.rule}] {i.message}" for i in issues
        )
        script_dict = await _repair_once(llm, error_text, script_dict)
