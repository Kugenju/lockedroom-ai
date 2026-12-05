"""S6b — engine playtest: a solver agent auto-plays the script on the real engine.

The solver sees only what a real player would see (brief, unlocked clues, its
own Q&A history) and drives the actual GameSession: searching locations,
interrogating characters through the full InfoGuard pipeline, then accusing.
This is the differentiator over paper-review playtests: the case is validated
by actually being played.
"""

import json

from pydantic import BaseModel, Field

from app.api.store import GameRecord, build_record, search_clues
from app.core.engine.state_machine import Phase
from app.core.llm.base import BaseChatModel, ChatMessage
from app.core.scriptgen.jsonutil import extract_json
from app.models.script import Script

SOLVER_SYSTEM = """你是一名推理玩家，正在试玩一个剧本杀案件。你只能使用公开信息：
案情简介、已搜获的线索、你与角色的对话记录。每轮选择一个动作，只输出 JSON：
{"action":"search","location":"地点"} — 在某个地点搜证
{"action":"ask","character_id":"角色id","question":"问题"} — 询问一名角色
{"action":"accuse","suspect_id":"角色id","motive_fact_id":"动机事实id或null"} — 指认凶手（证据充分再用，一局一次）"""

MAX_TRACE_IN_STATE = 6


class PlaytestResult(BaseModel):
    solved: bool
    clues_found: int
    required_clues_found: int
    questions_asked: int
    turns_used: int
    difficulty: str  # easy | medium | hard
    trace: list[str] = Field(default_factory=list)


class Playtester:
    def __init__(self, llm: BaseChatModel, max_turns: int = 12):
        self._llm = llm
        self._max_turns = max_turns

    async def run(self, script: Script) -> PlaytestResult:
        record = build_record(script, self._llm, enable_judge=False)
        session = record.session
        for phase in (Phase.SELF_INTRO, Phase.EVIDENCE, Phase.INVESTIGATION):
            session.advance_phase(phase)

        trace: list[str] = []
        questions = 0
        for turn in range(1, self._max_turns + 1):
            action = await self._decide(script, session, record, trace)
            kind = action.get("action")
            if kind == "search":
                location = str(action.get("location", ""))
                found = search_clues(record, location)
                titles = "、".join(c.title for c in found) or "无新发现"
                trace.append(f"搜证[{location}]：{titles}")
            elif kind == "ask":
                cid = str(action.get("character_id", ""))
                agent = record.agents.get(cid)
                if agent is None:
                    trace.append(f"询问失败：{cid} 不是可问角色")
                    continue
                question = str(action.get("question", ""))
                reply = await agent.respond(question)
                questions += 1
                name = script.get_character(cid).name
                trace.append(f"问{name}：{question} → {reply.text[:80]}")
            elif kind == "accuse":
                suspect = str(action.get("suspect_id", ""))
                correct = suspect == script.evaluation.killer_id
                trace.append(f"指认：{suspect}（{'正确' if correct else '错误'}）")
                return self._result(correct, script, session, questions, turn, trace)
            else:
                trace.append(f"（无法解析的动作：{json.dumps(action, ensure_ascii=False)[:60]}）")
        trace.append("达到最大轮次，未能指认")
        return self._result(False, script, session, questions, self._max_turns, trace)

    def _result(
        self, solved: bool, script: Script, session, questions: int, turns: int, trace: list[str]
    ) -> PlaytestResult:
        required = set(script.evaluation.required_fact_ids)
        required_clues = sum(
            1
            for c in script.clues
            if c.id in session.unlocked_clue_ids and required & set(c.reveals_fact_ids)
        )
        if solved and turns <= 6 and questions <= 4:
            difficulty = "easy"
        elif solved:
            difficulty = "medium"
        else:
            difficulty = "hard"
        return PlaytestResult(
            solved=solved,
            clues_found=len(session.unlocked_clue_ids),
            required_clues_found=required_clues,
            questions_asked=questions,
            turns_used=turns,
            difficulty=difficulty,
            trace=trace,
        )

    def _render_state(self, script: Script, session, record: GameRecord, trace: list[str]) -> str:
        roster = "、".join(
            f"{c.name}（id={c.id}，{c.role}）" for c in script.talkable_characters
        )
        locations = sorted({c.location for c in script.clues})
        clues = [
            c for c in script.clues if c.id in session.unlocked_clue_ids
        ]
        clue_text = (
            "\n".join(f"- {c.title}：{c.description}" for c in clues) or "（尚未搜获线索）"
        )
        tail = "\n".join(trace[-MAX_TRACE_IN_STATE:]) or "（暂无）"
        return (
            f"案情简介：{script.brief}\n"
            f"可问角色：{roster}\n"
            f"可搜地点：{'、'.join(locations)}\n"
            f"已搜获线索：\n{clue_text}\n"
            f"最近行动：\n{tail}\n"
            "请决定下一个动作。"
        )

    async def _decide(self, script: Script, session, record: GameRecord, trace: list[str]) -> dict:
        state = self._render_state(script, session, record, trace)
        messages = [
            ChatMessage(role="system", content=SOLVER_SYSTEM),
            ChatMessage(role="user", content=state),
        ]
        for attempt in range(2):
            resp = await self._llm.chat(messages, temperature=0.4)
            data = extract_json(resp.content)
            if data is not None and "action" in data:
                return data
            messages.append(ChatMessage(
                role="user",
                content="上次输出不是合法动作 JSON，请只输出一个动作。",
            ))
        # fallback: search an unsearched location, else accuse the first suspect
        searched = {t.split("]")[0].split("[")[-1] for t in trace if t.startswith("搜证[")}
        for clue in script.clues:
            if clue.location not in searched:
                return {"action": "search", "location": clue.location}
        suspect = next(c for c in script.talkable_characters)
        return {"action": "accuse", "suspect_id": suspect.id, "motive_fact_id": None}
