"""ScriptGen pipeline orchestrator."""

from collections.abc import Callable
from dataclasses import dataclass, field

from app.core.llm.base import BaseChatModel
from app.core.scriptgen.artifacts import GenInput
from app.core.scriptgen.stages.assemble import assemble_dict, hard_gate_with_repair
from app.core.scriptgen.stages.cast import build_cast
from app.core.scriptgen.stages.clues import place_clues
from app.core.scriptgen.stages.concept import design_concept
from app.core.scriptgen.stages.facts import weave_facts
from app.models.script import Script


@dataclass
class GenResult:
    script: Script
    repair_rounds: int
    warnings: list[str] = field(default_factory=list)


class ScriptGenPipeline:
    def __init__(self, llm: BaseChatModel, on_progress: Callable[[str], None] | None = None):
        self._llm = llm
        self._log = on_progress or (lambda msg: None)

    async def run(self, gen: GenInput, script_id: str) -> GenResult:
        self._log(f"S1 概念策划（题材：{gen.theme}）…")
        concept = await design_concept(self._llm, gen)
        self._log(f"  → 《{concept.title}》：{concept.logline}")

        self._log("S2 事实网络…")
        facts = await weave_facts(self._llm, gen, concept)
        self._log(f"  → {len(facts.facts)} 条事实，死亡时刻 {facts.death_time} @ {facts.death_location}")

        self._log(f"S3 角色团（{gen.players + 1} 席）…")
        cast = await build_cast(self._llm, gen, concept, facts)
        self._log("  → " + "、".join(c.name for c in cast.characters))

        self._log("S4 线索布局…")
        clues = await place_clues(self._llm, gen, facts, cast)
        self._log(f"  → {len(clues.clues)} 条线索")

        self._log("S5 组装 + 硬门（schema + 时间线校验）…")
        script_dict = assemble_dict(script_id, gen, concept, facts, cast, clues)
        script, rounds = await hard_gate_with_repair(self._llm, script_dict)
        if rounds:
            self._log(f"  → 修复 {rounds} 轮后通过")
        else:
            self._log("  → 一次通过")
        return GenResult(script=script, repair_rounds=rounds)
