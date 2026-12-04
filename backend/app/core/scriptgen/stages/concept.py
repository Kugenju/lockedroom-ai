"""S1 — case concept design."""

from app.core.llm.base import BaseChatModel
from app.core.scriptgen.artifacts import CaseConcept, GenInput
from app.core.scriptgen.prompts import CONCEPT_SYSTEM
from app.core.scriptgen.stages.common import run_stage


async def design_concept(llm: BaseChatModel, gen: GenInput) -> CaseConcept:
    user = (
        f"题材：{gen.theme}\n"
        f"规模：{gen.players} 名嫌疑人 + 1 名死者\n"
        f"玩法：{'玩家扮演其中一名角色（含凶手位）' if gen.mode == 'roleplay' else '玩家作为侦探调查'}\n"
        f"难度：{gen.difficulty}\n"
        + (f"片长提示：{gen.duration_hint}\n" if gen.duration_hint else "")
        + (f"标题意向：{gen.title_hint}" if gen.title_hint else "")
    )
    return await run_stage(llm, CONCEPT_SYSTEM, user, CaseConcept)
