"""S3 — cast building (one LLM call per seat)."""

from app.core.llm.base import BaseChatModel
from app.core.scriptgen.artifacts import CaseConcept, CastDraft, FactsDraft, GenInput
from app.core.scriptgen.prompts import CAST_SYSTEM
from app.core.scriptgen.stages.common import run_stage
from app.models.script import ScriptCharacter


def _slot_brief(slot: str, concept: CaseConcept, facts: FactsDraft) -> str:
    private_facts = [f for f in facts.facts if f.visibility == "private"]
    fact_menu = "\n".join(
        f"- {f.id}（{'核心' if f.core else '普通'}）：{f.content}" for f in private_facts
    )
    if slot == "victim":
        return (
            f"设计死者：{concept.victim_name}（{concept.victim_role}）。\n"
            f"案件概念：{concept.model_dump_json()}\n"
            "死者 is_victim=true，known_fact_ids 必须为空，timeline/goals 留空。"
        )
    is_killer = slot == "killer"
    return (
        f"设计一名{'凶手' if is_killer else '嫌疑人'}（身份定位：{concept.killer_slot if is_killer else '由你发挥，与其他嫌疑人区分开'}）。\n"
        f"案件概念：{concept.model_dump_json()}\n"
        f"死亡时刻：{facts.death_time}，地点：{facts.death_location}\n"
        f"可选事实（known_fact_ids 只能从这里选）：\n{fact_menu}\n"
        + (
            f"该角色是凶手：known_fact_ids 必须包含 {facts.killer_fact_ids}；"
            "timeline 要包含作案窗口（但不写给其他角色看的内容）。"
            if is_killer
            else "该角色是无辜嫌疑人：known_fact_ids 选 1-2 条属于自己的秘密，别选核心手法类事实。"
        )
    )


def _validate_character(char: ScriptCharacter, facts: FactsDraft, is_killer: bool) -> list[str]:
    problems = []
    fact_ids = {f.id for f in facts.facts}
    missing = [fid for fid in char.known_fact_ids if fid not in fact_ids]
    if missing:
        problems.append(f"known_fact_ids 引用了不存在的事实：{missing}")
    if char.is_victim and char.known_fact_ids:
        problems.append("死者不能知道任何事实")
    if is_killer:
        need = set(facts.killer_fact_ids)
        if not need <= set(char.known_fact_ids):
            problems.append(f"凶手缺少必须知道的事实：{sorted(need - set(char.known_fact_ids))}")
    structured = [t for t in char.structured_timeline if t.is_structured]
    if not char.is_victim and not structured:
        problems.append("timeline 需要至少一条结构化行踪（time_range+location）")
    return problems


async def build_cast(
    llm: BaseChatModel, gen: GenInput, concept: CaseConcept, facts: FactsDraft
) -> CastDraft:
    characters: list[ScriptCharacter] = []
    # victim first
    victim = await run_stage(
        llm, CAST_SYSTEM, _slot_brief("victim", concept, facts), ScriptCharacter,
        validate=lambda c: _validate_character(c, facts, is_killer=False),
    )
    if not victim.is_victim:
        victim = victim.model_copy(update={"is_victim": True, "is_killer": False,
                                           "known_fact_ids": [], "timeline": [], "goals": []})
    characters.append(victim)

    killer_index = 0  # first suspect seat is the killer
    for i in range(gen.players):
        is_killer = i == killer_index
        slot = "killer" if is_killer else f"suspect_{i}"
        char = await run_stage(
            llm, CAST_SYSTEM, _slot_brief(slot, concept, facts), ScriptCharacter,
            validate=lambda c, k=is_killer: _validate_character(c, facts, is_killer=k),
        )
        if char.is_killer != is_killer:
            char = char.model_copy(update={"is_killer": is_killer, "is_victim": False})
        characters.append(char)

    # uniqueness of ids
    ids = [c.id for c in characters]
    if len(set(ids)) != len(ids):
        # dedupe by suffixing
        seen: dict[str, int] = {}
        fixed = []
        for c in characters:
            n = seen.get(c.id, 0)
            seen[c.id] = n + 1
            fixed.append(c if n == 0 else c.model_copy(update={"id": f"{c.id}_{n}"}))
        characters = fixed
    return CastDraft(characters=characters)
