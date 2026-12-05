"""Stage tests: concept / facts / cast / clues with a routing FakeLLM."""

import json

import pytest
from app.core.llm.fake import FakeLLM
from app.core.scriptgen.artifacts import CaseConcept, FactsDraft, GenInput
from app.core.scriptgen.stages.cast import build_cast
from app.core.scriptgen.stages.clues import place_clues
from app.core.scriptgen.stages.common import StageError
from app.core.scriptgen.stages.concept import design_concept
from app.core.scriptgen.stages.facts import weave_facts

CONCEPT = {
    "title": "梨园惊变",
    "logline": "戏班名旦死于自己反锁的化妆间， poison 藏在卸妆油里",
    "setting": "民国十二年，上海戏班",
    "victim_name": "梅兰芳",
    "victim_role": "戏班台柱",
    "killer_slot": "琴师",
    "motive_core": "名旦掌握琴师伪造戏票中饱私囊的证据",
    "red_herrings": ["班主欠下赌债", "名旦与报馆记者的绯闻"],
}

FACTS = {
    "death_time": "22:00",
    "death_location": "化妆间",
    "facts": [
        {"id": "p_setup", "visibility": "public", "core": False,
         "content": "名旦死于反锁的化妆间，门从内侧上栓", "keywords": ["化妆间", "反锁"]},
        {"id": "t_method", "visibility": "private", "core": True,
         "content": "卸妆油中被掺入乌头碱，经皮肤吸收致死", "keywords": ["乌头碱", "卸妆油"]},
        {"id": "t_time", "visibility": "private", "core": True,
         "content": "实际死亡时间为21:40至22:00之间", "keywords": ["九点四十", "死亡时间"]},
        {"id": "t_motive", "visibility": "private", "core": True,
         "content": "琴师伪造戏票中饱私囊，名旦已掌握账簿", "keywords": ["戏票", "账簿"]},
        {"id": "t_window", "visibility": "private", "core": True,
         "content": "化妆间天窗的插销有新划痕，凶手经天窗离开", "keywords": ["天窗", "划痕"]},
        {"id": "t_debt", "visibility": "private", "core": False,
         "content": "班主欠下三百大洋赌债", "keywords": ["赌债", "三百大洋"]},
    ],
    "killer_fact_ids": ["t_method", "t_time", "t_motive", "t_window"],
    "motive_fact_id": "t_motive",
}

VICTIM = {
    "id": "mei_lanfang", "name": "梅兰芳", "role": "戏班台柱",
    "is_victim": True, "is_killer": False,
    "public_profile": "名动上海的旦角", "personality": "", "speaking_style": "",
    "backstory": "", "timeline": [], "goals": [], "known_fact_ids": [],
}

KILLER = {
    "id": "qin_shi", "name": "秦师", "role": "琴师",
    "is_victim": False, "is_killer": True,
    "public_profile": "戏班首席琴师", "personality": "沉稳内敛", "speaking_style": "少言寡语",
    "backstory": "你跟了戏班十五年，名旦待你亦师亦友。",
    "timeline": [
        {"time_range": "21:00-22:30", "location": "乐池", "claim_type": "truth",
         "note": "伴奏", "witness": None, "exposed_by": None},
        {"time_range": "21:40-21:50", "location": "化妆间", "claim_type": "lie",
         "note": "声称在调琴", "witness": None, "exposed_by": "c_oil"},
    ],
    "goals": ["掩盖毒杀事实", "把嫌疑引向班主的赌债"],
    "known_fact_ids": ["t_method", "t_time", "t_motive", "t_window"],
}

SUSPECT = {
    "id": "ban_zhu", "name": "班主", "role": "戏班班主",
    "is_victim": False, "is_killer": False,
    "public_profile": "戏班老板", "personality": "精明", "speaking_style": "圆滑",
    "backstory": "你经营戏班二十年。",
    "timeline": [
        {"time_range": "21:00-23:00", "location": "账房", "claim_type": "truth",
         "note": "对账", "witness": None, "exposed_by": None},
    ],
    "goals": ["赌债的事不能露"],
    "known_fact_ids": ["t_debt"],
}

CLUES = {
    "clues": [
        {"id": "c_report", "title": "初步检验", "stage": 0, "location": "化妆间",
         "description": "死状符合中毒特征", "reveals_fact_ids": ["t_method", "t_time"], "tags": []},
        {"id": "c_oil", "title": "卸妆油瓶", "stage": 0, "location": "化妆间",
         "description": "瓶底有沉淀", "reveals_fact_ids": ["t_method"], "tags": ["weapon_source"]},
        {"id": "c_ledger", "title": "账簿", "stage": 0, "location": "账房",
         "description": "戏票存根与收入不符", "reveals_fact_ids": ["t_motive"], "tags": []},
        {"id": "c_skylight", "title": "天窗划痕", "stage": 1, "location": "化妆间天窗",
         "description": "插销有新划痕", "reveals_fact_ids": ["t_window"], "tags": []},
        {"id": "c_debt", "title": "当票", "stage": 0, "location": "班主房间",
         "description": "三张当票", "reveals_fact_ids": ["t_debt"], "tags": []},
    ]
}


def make_router():
    def router(messages):
        sys = messages[0].content
        user = messages[-1].content
        if "修复师" in sys:
            return json.dumps({"repaired": True}, ensure_ascii=False)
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
        if "质检编辑" in sys:
            return json.dumps({
                "solvability": 8, "motive_strength": 7, "red_herring_balance": 7,
                "goal_coherence": 8, "overall": 7.6, "issues": [], "verdict": "pass",
            }, ensure_ascii=False)
        if "推理玩家" in sys:
            return json.dumps({"action": "accuse", "suspect_id": "qin_songnian", "motive_fact_id": "t_motive"}, ensure_ascii=False)
        return "（角色回复）"

    return FakeLLM(router)


GEN = GenInput(theme="民国戏班", players=2, mode="roleplay")


async def test_concept_stage():
    concept = await design_concept(make_router(), GEN)
    assert concept.title == "梨园惊变"
    assert concept.killer_slot == "琴师"
    assert len(concept.red_herrings) == 2


async def test_facts_stage_validates_and_passes():
    concept = await design_concept(make_router(), GEN)
    facts = await weave_facts(make_router(), GEN, concept)
    assert facts.death_time == "22:00"
    assert facts.motive_fact_id in facts.killer_fact_ids
    assert sum(1 for f in facts.facts if f.core) >= 3


async def test_facts_stage_retries_on_invalid_output():
    calls = {"n": 0}

    def flaky(messages):
        calls["n"] += 1
        if calls["n"] == 1:
            bad = dict(FACTS)
            bad["motive_fact_id"] = "t_ghost"  # dangling reference
            return json.dumps(bad, ensure_ascii=False)
        return json.dumps(FACTS, ensure_ascii=False)

    concept = CaseConcept(**CONCEPT)
    facts = await weave_facts(FakeLLM(flaky), GEN, concept)
    assert calls["n"] == 2  # one retry happened
    assert facts.motive_fact_id == "t_motive"


async def test_cast_stage_builds_full_roster():
    concept = CaseConcept(**CONCEPT)
    facts = FactsDraft(**FACTS)
    cast = await build_cast(make_router(), GEN, concept, facts)
    assert len(cast.characters) == 3  # victim + 2 suspects
    victim = next(c for c in cast.characters if c.is_victim)
    killer = next(c for c in cast.characters if c.is_killer)
    assert victim.known_fact_ids == []
    assert set(facts.killer_fact_ids) <= set(killer.known_fact_ids)
    assert any(t.is_structured for t in killer.structured_timeline)


async def test_clues_stage_coverage_and_weapon_source():
    concept = CaseConcept(**CONCEPT)
    facts = FactsDraft(**FACTS)
    cast = await build_cast(make_router(), GEN, concept, facts)
    clues = await place_clues(make_router(), GEN, facts, cast)
    assert len(clues.clues) == 5
    assert sum(1 for c in clues.clues if "weapon_source" in c.tags) == 1


async def test_stage_error_after_retry_budget():
    concept = CaseConcept(**CONCEPT)
    with pytest.raises(StageError):
        await weave_facts(FakeLLM("根本不是JSON"), GEN, concept)
