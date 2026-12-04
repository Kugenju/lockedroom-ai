"""S4 — clue placement."""

from app.core.llm.base import BaseChatModel
from app.core.scriptgen.artifacts import CastDraft, CluesDraft, FactsDraft, GenInput
from app.core.scriptgen.prompts import CLUES_SYSTEM
from app.core.scriptgen.stages.common import run_stage


def _validate(d: CluesDraft, facts: FactsDraft, cast: CastDraft) -> list[str]:
    problems = []
    fact_ids = {f.id for f in facts.facts}
    for clue in d.clues:
        missing = [fid for fid in clue.reveals_fact_ids if fid not in fact_ids]
        if missing:
            problems.append(f"线索 {clue.id} 揭示了不存在的事实：{missing}")
        if not clue.location:
            problems.append(f"线索 {clue.id} 缺少 location")
    weapon = [c for c in d.clues if "weapon_source" in c.tags]
    if len(weapon) != 1:
        problems.append(f"weapon_source 线索应恰好一条，实际 {len(weapon)} 条")
    # coverage: every core fact must be known by someone or revealed by a clue
    known = {fid for c in cast.characters for fid in c.known_fact_ids}
    revealed = {fid for c in d.clues for fid in c.reveals_fact_ids}
    for f in facts.facts:
        if f.core and f.id not in known and f.id not in revealed:
            problems.append(f"核心事实 {f.id} 无人知晓且无线索揭示（案件不可解）")
    return problems


async def place_clues(
    llm: BaseChatModel, gen: GenInput, facts: FactsDraft, cast: CastDraft
) -> CluesDraft:
    fact_menu = "\n".join(
        f"- {f.id}（{'核心' if f.core else '普通'}，{f.visibility}）：{f.content}"
        for f in facts.facts
    )
    roster = "、".join(f"{c.name}（{c.role}）" for c in cast.characters)
    user = (
        f"事实清单：\n{fact_menu}\n"
        f"角色：{roster}\n"
        f"死亡地点：{facts.death_location}\n"
        "设计 5-7 条线索，地点要分散在 3-5 个可搜区域。"
    )
    return await run_stage(
        llm, CLUES_SYSTEM, user, CluesDraft,
        validate=lambda d: _validate(d, facts, cast),
    )
