"""Offline demo fixture for the script-generation pipeline.

Lets anyone run `gen_script.py --demo` and watch the full pipeline produce a
valid, playable script with zero API calls — the scripted responses below play
the role of each stage's LLM output.
"""

import json

from app.core.llm.fake import FakeLLM

CONCEPT = {
    "title": "梨园惊变",
    "logline": "戏班名旦死于反锁的化妆间，毒藏在每日必用的卸妆油里",
    "setting": "民国十二年，上海滩「春和班」戏班",
    "victim_name": "梅映雪",
    "victim_role": "戏班台柱",
    "killer_slot": "琴师",
    "motive_core": "名旦掌握琴师伪造戏票中饱私囊的账簿",
    "red_herrings": ["班主欠下赌债", "名旦与报馆记者的绯闻"],
}

FACTS = {
    "death_time": "22:00",
    "death_location": "化妆间",
    "facts": [
        {"id": "p_setup", "visibility": "public", "core": False,
         "content": "名旦梅映雪死于从内侧上栓的化妆间，被发现时已无气息", "keywords": ["化妆间", "反锁"]},
        {"id": "p_troupe", "visibility": "public", "core": False,
         "content": "春和班当晚演出《贵妃醉酒》，散戏后众人陆续离开", "keywords": ["春和班", "演出"]},
        {"id": "t_method", "visibility": "private", "core": True,
         "content": "卸妆油中被掺入乌头碱，经皮肤吸收致死，死状近似急症", "keywords": ["乌头碱", "卸妆油"]},
        {"id": "t_time", "visibility": "private", "core": True,
         "content": "实际死亡时间为21:40至22:00之间，早于众人以为的散戏后", "keywords": ["九点四十", "死亡时间"]},
        {"id": "t_motive", "visibility": "private", "core": True,
         "content": "琴师秦松年伪造戏票中饱私囊，名旦已掌握账簿并约他散戏后谈", "keywords": ["戏票", "账簿"]},
        {"id": "t_window", "visibility": "private", "core": True,
         "content": "化妆间天窗插销有新划痕，凶手经天窗离开并恢复原状", "keywords": ["天窗", "划痕"]},
        {"id": "t_debt", "visibility": "private", "core": False,
         "content": "班主欠下三百大洋赌债，正四处筹钱", "keywords": ["赌债", "三百大洋"]},
        {"id": "t_affair", "visibility": "private", "core": False,
         "content": "记者陆文与名旦通信频繁，信中谈及私奔", "keywords": ["记者", "私奔"]},
    ],
    "killer_fact_ids": ["t_method", "t_time", "t_motive", "t_window"],
    "motive_fact_id": "t_motive",
}

VICTIM = {
    "id": "mei_yingxue", "name": "梅映雪", "role": "戏班台柱",
    "is_victim": True, "is_killer": False,
    "public_profile": "名动上海滩的旦角，春和班的摇钱树。",
    "personality": "", "speaking_style": "",
    "backstory": "", "timeline": [], "goals": [], "known_fact_ids": [],
}

KILLER = {
    "id": "qin_songnian", "name": "秦松年", "role": "琴师",
    "is_victim": False, "is_killer": True,
    "public_profile": "戏班首席琴师，梅映雪的搭档，寡言少语。",
    "personality": "沉稳内敛，心思缜密", "speaking_style": "少言寡语，句句留三分",
    "backstory": (
        "你十六岁进春和班，拉了三十年琴，梅映雪从学徒到台柱都是你托着。"
        "去年你开始从戏票里抽成补贴家用，本想神不知鬼不觉——"
        "直到三天前她把账簿拍在你面前，约你散戏后「谈一谈」。"
    ),
    "timeline": [
        {"time_range": "20:00-21:30", "location": "乐池", "claim_type": "truth",
         "note": "为《贵妃醉酒》伴奏", "witness": None, "exposed_by": None},
        {"time_range": "21:40-21:50", "location": "乐池", "claim_type": "lie",
         "note": "声称一直在乐池调琴", "witness": None, "exposed_by": "c_skylight"},
        {"time_range": "21:50-22:30", "location": "琴房", "claim_type": "truth",
         "note": "独自擦拭琴身", "witness": None, "exposed_by": None},
    ],
    "goals": [
        "首要：让死因停留在「急症」上，谁提毒物就用药理常识岔开",
        "次要的：把嫌疑引向班主的赌债",
        "退路：若账簿被搜出，就说是名旦诬陷你",
    ],
    "known_fact_ids": ["t_method", "t_time", "t_motive", "t_window"],
}

SUSPECT = {
    "id": "lu_wen", "name": "陆文", "role": "报馆记者",
    "is_victim": False, "is_killer": False,
    "public_profile": "《申江报》记者，梅映雪的朋友，当晚在后台采访。",
    "personality": "机敏健谈，好奇心重", "speaking_style": "记者腔，爱追问细节",
    "backstory": (
        "你跑戏曲口三年，和梅映雪从采访对象变成挚友，通信里甚至谈过离开上海。"
        "她答应今晚散戏后给你看一样东西——她说那样东西能掀翻半个戏班。"
    ),
    "timeline": [
        {"time_range": "20:00-21:30", "location": "观众席", "claim_type": "truth",
         "note": "看戏并做笔记", "witness": None, "exposed_by": None},
        {"time_range": "21:30-22:30", "location": "后台走廊", "claim_type": "truth",
         "note": "等梅映雪散戏", "witness": None, "exposed_by": None},
    ],
    "goals": [
        "那封信的事可以承认，但私奔的计划要淡化",
        "查出谁杀了梅映雪——她答应给你的东西还在化妆间里",
    ],
    "known_fact_ids": ["t_affair"],
}

CLUES = {
    "clues": [
        {"id": "c_report", "title": "初步检验", "stage": 0, "location": "化妆间",
         "description": "体表无外伤，死状符合急性毒发特征",
         "reveals_fact_ids": ["t_method", "t_time"], "tags": []},
        {"id": "c_oil", "title": "卸妆油瓶", "stage": 0, "location": "化妆间",
         "description": "瓶底有白色沉淀，气味微苦",
         "reveals_fact_ids": ["t_method"], "tags": ["weapon_source"]},
        {"id": "c_ledger", "title": "戏票账簿", "stage": 0, "location": "账房",
         "description": "存根与实收不符，涂改痕迹集中在秦松年经手的场次",
         "reveals_fact_ids": ["t_motive"], "tags": []},
        {"id": "c_skylight", "title": "天窗划痕", "stage": 1, "location": "化妆间天窗",
         "description": "插销有新鲜划痕，窗台外侧有半个鞋印",
         "reveals_fact_ids": ["t_window"], "tags": []},
        {"id": "c_debt", "title": "当票", "stage": 0, "location": "班主房间",
         "description": "三张当票，落款日期都在本月",
         "reveals_fact_ids": ["t_debt"], "tags": []},
        {"id": "c_letter", "title": "未寄出的信", "stage": 1, "location": "陆文房间",
         "description": "写给梅映雪的信，谈到离开上海",
         "reveals_fact_ids": ["t_affair"], "tags": []},
    ]
}


def make_demo_llm() -> FakeLLM:
    def router(messages):
        sys = messages[0].content
        user = messages[-1].content
        if "修复师" in sys:
            return "{}"  # demo fixture passes gates on first try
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
            if not hasattr(make_demo_llm, "_q"):
                make_demo_llm._q = [
                    {"action": "search", "location": "化妆间"},
                    {"action": "search", "location": "账房"},
                    {"action": "accuse", "suspect_id": "qin_songnian", "motive_fact_id": "t_motive"},
                ]
            q = make_demo_llm._q
            action = q.pop(0) if q else {"action": "accuse", "suspect_id": "qin_songnian", "motive_fact_id": None}
            return json.dumps(action, ensure_ascii=False)
        return "（角色回复）"

    return FakeLLM(router)
