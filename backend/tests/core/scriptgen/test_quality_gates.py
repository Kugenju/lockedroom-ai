"""S6 tests: critic scoring + engine playtest + pipeline quality wiring."""

import json

import pytest
from app.core.llm.fake import FakeLLM
from app.core.scriptgen.artifacts import GenInput
from app.core.scriptgen.pipeline import ScriptGenPipeline
from app.core.scriptgen.stages.cast import build_cast
from app.core.scriptgen.stages.clues import place_clues
from app.core.scriptgen.stages.common import StageError
from app.core.scriptgen.stages.concept import design_concept
from app.core.scriptgen.stages.critic import critique
from app.core.scriptgen.stages.facts import weave_facts
from app.core.scriptgen.stages.playtest import Playtester
from app.models.script import Script

from .test_stages import CLUES, CONCEPT, FACTS, GEN, KILLER, SUSPECT, VICTIM, make_router

CRITIC_PASS = {
    "solvability": 8, "motive_strength": 7, "red_herring_balance": 7,
    "goal_coherence": 8, "overall": 7.6, "issues": [], "verdict": "pass",
}

CRITIC_REVISE = {
    "solvability": 5, "motive_strength": 6, "red_herring_balance": 6,
    "goal_coherence": 6, "overall": 5.8,
    "issues": ["凶手动机暴露过早，建议把账簿线索移到 stage 1"],
    "verdict": "revise",
}


async def _script() -> Script:
    from app.core.scriptgen.stages.assemble import assemble_dict
    from app.core.scriptgen.stages.cast import build_cast
    from app.core.scriptgen.stages.clues import place_clues
    from app.core.scriptgen.stages.concept import design_concept
    from app.core.scriptgen.stages.facts import weave_facts

    llm = make_router()
    concept = await design_concept(llm, GEN)
    facts = await weave_facts(llm, GEN, concept)
    cast = await build_cast(llm, GEN, concept, facts)
    clues = await place_clues(llm, GEN, facts, cast)
    return Script(**assemble_dict("critic-case", GEN, concept, facts, cast, clues))


async def test_critic_pass_parsed():
    report = await critique(FakeLLM(json.dumps(CRITIC_PASS)), await _script())
    assert report.verdict == "pass"
    assert report.overall == 7.6
    assert report.solvability == 8


async def test_critic_revise_requires_issues():
    bad = dict(CRITIC_REVISE)
    bad["issues"] = []
    with pytest.raises(StageError):
        await critique(FakeLLM(json.dumps(bad)), await _script())


async def test_critic_bad_verdict_rejected():
    bad = dict(CRITIC_PASS)
    bad["verdict"] = "maybe"
    with pytest.raises(StageError):
        await critique(FakeLLM(json.dumps(bad)), await _script())


# --- playtester ---


def _playtest_router(actions):
    """Router that serves stage responses AND a queue of solver actions."""
    queue = list(actions)

    def router(messages):
        sys = messages[0].content
        user = messages[-1].content
        if "推理玩家" in sys:
            return json.dumps(queue.pop(0) if queue else {"action": "accuse", "suspect_id": "qin_shi", "motive_fact_id": None}, ensure_ascii=False)
        if "修复师" in sys:
            return "{}"
        if "策划" in sys:
            return json.dumps(CONCEPT, ensure_ascii=False)
        if "事实架构师" in sys:
            return json.dumps(FACTS, ensure_ascii=False)
        if "角色设计师" in sys:
            if "设计死者" in user:
                return json.dumps(VICTIM, ensure_ascii=False)
            if "该角色是凶手" in user:
                return json.dumps(KILLER, ensure_ascii=False)
            return json.dumps(SUSPECT, ensure_ascii=False)
        if "线索设计师" in sys:
            return json.dumps(CLUES, ensure_ascii=False)
        return "（角色回复）"

    return FakeLLM(router)


async def test_playtester_solves_case():
    script = await _script()
    actions = [
        {"action": "search", "location": "化妆间"},
        {"action": "search", "location": "账房"},
        {"action": "ask", "character_id": "qin_shi", "question": "案发时你在哪？"},
        {"action": "accuse", "suspect_id": "qin_shi", "motive_fact_id": "t_motive"},
    ]
    result = await Playtester(_playtest_router(actions)).run(script)
    assert result.solved is True
    assert result.clues_found >= 3  # 化妆间 2 条 + 账房 1 条
    assert result.required_clues_found >= 2
    assert result.questions_asked == 1
    assert result.difficulty in ("easy", "medium")
    assert any("指认" in t for t in result.trace)


async def test_playtester_wrong_accusation_not_solved():
    script = await _script()
    actions = [
        {"action": "search", "location": "化妆间"},
        {"action": "accuse", "suspect_id": "ban_zhu", "motive_fact_id": None},
    ]
    result = await Playtester(_playtest_router(actions)).run(script)
    assert result.solved is False
    assert result.difficulty == "hard"


async def test_playtester_handles_garbage_actions():
    script = await _script()
    # solver outputs garbage twice → fallback search kicks in, then accuse
    call_count = {"n": 0}

    def router(messages):
        sys = messages[0].content
        if "推理玩家" in sys:
            call_count["n"] += 1
            if call_count["n"] <= 2:
                return "我不知道怎么玩"
            return json.dumps({"action": "accuse", "suspect_id": "qin_shi", "motive_fact_id": None})
        return _playtest_router([])([messages][0] if False else messages)

    result = await Playtester(FakeLLM(router), max_turns=6).run(script)
    # fallback searched something, then accused
    assert result.turns_used >= 2


async def test_pipeline_full_quality_gates():
    queue = [
        {"action": "search", "location": "化妆间"},
        {"action": "search", "location": "账房"},
        {"action": "accuse", "suspect_id": "qin_shi", "motive_fact_id": "t_motive"},
    ]

    def router(messages):
        sys = messages[0].content
        user = messages[-1].content
        if "推理玩家" in sys:
            return json.dumps(queue.pop(0) if queue else {"action": "accuse", "suspect_id": "qin_shi"}, ensure_ascii=False)
        if "质检编辑" in sys:
            return json.dumps(CRITIC_PASS, ensure_ascii=False)
        if "修复师" in sys:
            return "{}"
        if "策划" in sys:
            return json.dumps(CONCEPT, ensure_ascii=False)
        if "事实架构师" in sys:
            return json.dumps(FACTS, ensure_ascii=False)
        if "角色设计师" in sys:
            if "设计死者" in user:
                return json.dumps(VICTIM, ensure_ascii=False)
            if "该角色是凶手" in user:
                return json.dumps(KILLER, ensure_ascii=False)
            return json.dumps(SUSPECT, ensure_ascii=False)
        if "线索设计师" in sys:
            return json.dumps(CLUES, ensure_ascii=False)
        return "（角色回复）"

    pipeline = ScriptGenPipeline(FakeLLM(router))
    result = await pipeline.run(GenInput(theme="民国戏班", players=2), "quality-case")
    assert result.critic is not None and result.critic.verdict == "pass"
    assert result.playtest is not None and result.playtest.solved is True
    assert result.warnings == []


async def test_pipeline_revise_path():
    # precompute the "repaired" payload outside the async router (no nested event loops)
    from app.core.scriptgen.stages.assemble import assemble_dict

    llm0 = make_router()
    concept0 = await design_concept(llm0, GEN)
    facts0 = await weave_facts(llm0, GEN, concept0)
    cast0 = await build_cast(llm0, GEN, concept0, facts0)
    clues0 = await place_clues(llm0, GEN, facts0, cast0)
    revised_payload = assemble_dict("revise-case", GEN, concept0, facts0, cast0, clues0)

    def router(messages):
        sys = messages[0].content
        user = messages[-1].content
        if "推理玩家" in sys:
            return json.dumps({"action": "accuse", "suspect_id": "qin_shi", "motive_fact_id": None})
        if "质检编辑" in sys:
            return json.dumps(CRITIC_REVISE, ensure_ascii=False)
        if "修复师" in sys:
            return json.dumps(revised_payload, ensure_ascii=False)
        if "策划" in sys:
            return json.dumps(CONCEPT, ensure_ascii=False)
        if "事实架构师" in sys:
            return json.dumps(FACTS, ensure_ascii=False)
        if "角色设计师" in sys:
            if "设计死者" in user:
                return json.dumps(VICTIM, ensure_ascii=False)
            if "该角色是凶手" in user:
                return json.dumps(KILLER, ensure_ascii=False)
            return json.dumps(SUSPECT, ensure_ascii=False)
        if "线索设计师" in sys:
            return json.dumps(CLUES, ensure_ascii=False)
        return "（角色回复）"

    pipeline = ScriptGenPipeline(FakeLLM(router))
    result = await pipeline.run(GenInput(theme="民国戏班", players=2), "revise-case")
    assert result.critic.verdict == "revise"
    # revision went through hard gates successfully
    assert result.script.title == "梨园惊变"
    assert result.playtest is not None
