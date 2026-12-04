"""S2 — fact network weaving."""

from app.core.llm.base import BaseChatModel
from app.core.scriptgen.artifacts import CaseConcept, FactsDraft, GenInput
from app.core.scriptgen.prompts import FACTS_SYSTEM
from app.core.scriptgen.stages.common import run_stage


def _validate(d: FactsDraft) -> list[str]:
    problems = []
    ids = [f.id for f in d.facts]
    if len(set(ids)) != len(ids):
        problems.append("事实 id 重复")
    fact_ids = set(ids)
    if d.motive_fact_id not in fact_ids:
        problems.append(f"motive_fact_id {d.motive_fact_id} 不在事实清单中")
    missing = [fid for fid in d.killer_fact_ids if fid not in fact_ids]
    if missing:
        problems.append(f"killer_fact_ids 引用了不存在的事实：{missing}")
    if d.motive_fact_id not in d.killer_fact_ids:
        problems.append("凶手必须知道动机事实（motive_fact_id 应在 killer_fact_ids 中）")
    core_count = sum(1 for f in d.facts if f.core)
    if core_count < 3:
        problems.append(f"core 事实不足（{core_count} < 3）：手法/时间/动机/关键物证")
    for f in d.facts:
        if f.visibility == "private" and not f.keywords:
            problems.append(f"私有事实 {f.id} 缺少 keywords（泄露检测种子词）")
    if not d.death_location:
        problems.append("death_location 为空")
    return problems


async def weave_facts(
    llm: BaseChatModel, gen: GenInput, concept: CaseConcept
) -> FactsDraft:
    user = (
        f"案件概念：{concept.model_dump_json()}\n"
        f"要求：为 {gen.players} 名嫌疑人各设计 1-2 条 private 秘密事实，"
        f"红鲱鱼事实 1-2 条（core=false），core 事实 4-5 条。"
    )
    return await run_stage(llm, FACTS_SYSTEM, user, FactsDraft, validate=_validate)
