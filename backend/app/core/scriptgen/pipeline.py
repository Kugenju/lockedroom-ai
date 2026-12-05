"""ScriptGen pipeline orchestrator."""

from collections.abc import Callable
from dataclasses import dataclass, field

from app.core.llm.base import BaseChatModel
from app.core.scriptgen.artifacts import GenInput
from app.core.scriptgen.stages.assemble import (
    _repair_once,
    assemble_dict,
    hard_gate_with_repair,
)
from app.core.scriptgen.stages.cast import build_cast
from app.core.scriptgen.stages.clues import place_clues
from app.core.scriptgen.stages.common import StageError
from app.core.scriptgen.stages.concept import design_concept
from app.core.scriptgen.stages.critic import CriticReport, critique
from app.core.scriptgen.stages.facts import weave_facts
from app.core.scriptgen.stages.playtest import Playtester, PlaytestResult
from app.models.script import Script


@dataclass
class GenResult:
    script: Script
    repair_rounds: int
    warnings: list[str] = field(default_factory=list)
    critic: CriticReport | None = None
    playtest: PlaytestResult | None = None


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
        self._log(f"  → {'一次通过' if rounds == 0 else f'修复 {rounds} 轮后通过'}")

        warnings: list[str] = []

        self._log("S6a 质检评分…")
        critic = await critique(self._llm, script)
        self._log(
            f"  → 综合 {critic.overall} 分（可解性 {critic.solvability} / 动机 {critic.motive_strength}"
            f" / 红鲱鱼 {critic.red_herring_balance} / 目标自洽 {critic.goal_coherence}）{critic.verdict}"
        )
        if critic.verdict == "revise":
            self._log("  → 定向修订…")
            error_text = "质检问题清单：\n" + "\n".join(f"- {i}" for i in critic.issues)
            try:
                repaired_dict = await _repair_once(self._llm, error_text, script.model_dump())
                script, extra = await hard_gate_with_repair(self._llm, repaired_dict)
                rounds += extra
                self._log("  → 修订稿通过硬门")
            except StageError:
                warnings.append("质检修订未通过硬门，保留原稿")
                self._log("  → 修订失败，保留原稿")

        self._log("S6b 引擎试玩…")
        playtest = await Playtester(self._llm).run(script)
        verdict = "收敛" if playtest.solved else "未收敛"
        self._log(
            f"  → 试玩{verdict}（{playtest.turns_used} 轮 / 搜证 {playtest.clues_found} / "
            f"提问 {playtest.questions_asked}）难度：{playtest.difficulty}"
        )
        if not playtest.solved:
            warnings.append("引擎试玩未收敛：线索可能不足或误导过强，建议人工复核")

        return GenResult(
            script=script,
            repair_rounds=rounds,
            warnings=warnings,
            critic=critic,
            playtest=playtest,
        )
