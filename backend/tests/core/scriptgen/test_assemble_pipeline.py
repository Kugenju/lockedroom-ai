"""S5 hard-gate repair loop and end-to-end pipeline tests."""

import json

import pytest
from app.core.llm.fake import FakeLLM
from app.core.scriptgen.artifacts import GenInput
from app.core.scriptgen.pipeline import ScriptGenPipeline
from app.core.scriptgen.stages.assemble import assemble_dict, hard_gate_with_repair
from app.core.scriptgen.stages.cast import build_cast
from app.core.scriptgen.stages.clues import place_clues
from app.core.scriptgen.stages.common import StageError
from app.core.scriptgen.stages.concept import design_concept
from app.core.scriptgen.stages.facts import weave_facts

from .test_stages import CLUES, CONCEPT, FACTS, GEN, make_router


async def _materials():
    llm = make_router()
    concept = await design_concept(llm, GEN)
    facts = await weave_facts(llm, GEN, concept)
    cast = await build_cast(llm, GEN, concept, facts)
    clues = await place_clues(llm, GEN, facts, cast)
    return concept, facts, cast, clues


async def test_assemble_produces_valid_script():
    concept, facts, cast, clues = await _materials()
    script_dict = assemble_dict("test-case", GEN, concept, facts, cast, clues)
    script, rounds = await hard_gate_with_repair(FakeLLM("{}"), script_dict)
    assert rounds == 0
    assert script.id == "test-case"
    assert script.death_time == "22:00"
    assert len(script.characters) == 3
    assert script.player_selectable  # roleplay mode
    assert script.evaluation.killer_id == "qin_shi"


async def test_hard_gate_repairs_schema_error():
    concept, facts, cast, clues = await _materials()
    script_dict = assemble_dict("test-case", GEN, concept, facts, cast, clues)
    # break it: dangling fact reference in a character
    script_dict["characters"][2]["known_fact_ids"] = ["t_ghost"]

    fixed = json.loads(json.dumps(script_dict))
    fixed["characters"][2]["known_fact_ids"] = ["t_debt"]

    def repair_router(messages):
        if "修复师" in messages[0].content:
            return json.dumps(fixed, ensure_ascii=False)
        return "{}"

    script, rounds = await hard_gate_with_repair(FakeLLM(repair_router), script_dict)
    assert rounds == 1
    assert script.characters[2].known_fact_ids == ["t_debt"]


async def test_hard_gate_fails_hard_after_budget():
    concept, facts, cast, clues = await _materials()
    script_dict = assemble_dict("test-case", GEN, concept, facts, cast, clues)
    script_dict["characters"][2]["known_fact_ids"] = ["t_ghost"]
    # repair returns the same broken payload every time
    with pytest.raises(StageError):
        await hard_gate_with_repair(
            FakeLLM(json.dumps(script_dict, ensure_ascii=False)), script_dict
        )


async def test_pipeline_end_to_end_produces_playable_script():
    progress: list[str] = []
    pipeline = ScriptGenPipeline(make_router(), on_progress=progress.append)
    result = await pipeline.run(GenInput(theme="民国戏班", players=2, mode="roleplay"), "opera-case")
    script = result.script
    assert result.repair_rounds == 0
    assert script.title == "梨园惊变"
    # the generated script passes the same gates as hand-written ones
    assert sum(c.is_killer for c in script.characters) == 1
    assert sum(c.is_victim for c in script.characters) == 1
    assert script.evaluation.killer_id in script.player_selectable
    assert any("S5" in line for line in progress)


async def test_pipeline_repair_loop_recovers():
    """S5b alibi issue (lie without exposing clue) → hard-gate repair loop fixes it."""
    from .test_stages import KILLER, SUSPECT, VICTIM

    concept, facts, cast, clues = await _materials()
    # expected post-repair script: the killer's lie now names an exposing clue
    fixed = assemble_dict("broken-case", GEN, concept, facts, cast, clues)
    fixed["characters"][1]["timeline"][1]["exposed_by"] = "c_oil"
    # the cast stage produces a killer whose lie has NO exposing clue (S5b rule 4)
    killer_broken = json.loads(json.dumps(KILLER))
    killer_broken["timeline"][1]["exposed_by"] = None

    def router(messages):
        sys = messages[0].content
        user = messages[-1].content
        if "修复师" in sys:
            return json.dumps(fixed, ensure_ascii=False)
        if "策划" in sys:
            return json.dumps(CONCEPT, ensure_ascii=False)
        if "事实架构师" in sys:
            return json.dumps(FACTS, ensure_ascii=False)
        if "角色设计师" in sys:
            if "设计死者" in user:
                return json.dumps(VICTIM, ensure_ascii=False)
            if "该角色是凶手" in user:
                return json.dumps(killer_broken, ensure_ascii=False)
            return json.dumps(SUSPECT, ensure_ascii=False)
        if "线索设计师" in sys:
            return json.dumps(CLUES, ensure_ascii=False)
        if "质检编辑" in sys:
            return json.dumps({
                "solvability": 8, "motive_strength": 7, "red_herring_balance": 7,
                "goal_coherence": 8, "overall": 7.6, "issues": [], "verdict": "pass",
            }, ensure_ascii=False)
        if "推理玩家" in sys:
            return json.dumps({"action": "accuse", "suspect_id": "qin_shi", "motive_fact_id": "t_motive"}, ensure_ascii=False)
        return "（角色回复）"

    pipeline = ScriptGenPipeline(FakeLLM(router))
    result = await pipeline.run(GenInput(theme="民国戏班", players=2), "broken-case")
    assert result.repair_rounds == 1
    killer = next(c for c in result.script.characters if c.is_killer)
    assert killer.structured_timeline[1].exposed_by == "c_oil"
