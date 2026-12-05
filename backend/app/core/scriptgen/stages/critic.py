"""S6a — LLM quality review of the generated script."""

import json

from pydantic import BaseModel, Field, ValidationError

from app.core.llm.base import BaseChatModel
from app.core.scriptgen.jsonutil import extract_json
from app.core.scriptgen.stages.common import StageError
from app.models.script import Script

CRITIC_SYSTEM = """你是剧本杀质检编辑。审阅生成的剧本并打分（1-10 整数）：
- solvability：仅凭线索与对话能否逻辑推出凶手（fair-play，权重最高）
- motive_strength：动机是否具体可信，而非工具化
- red_herring_balance：误导是否适度——既不淹没真相也不形同虚设
- goal_coherence：角色目标与其秘密/时间线是否自洽
overall 为综合分（0-10，可一位小数）。verdict：overall>=7 输出 "pass"，否则 "revise"
并给出可操作的问题清单（每条指向具体修改）。
只输出 JSON：
{"solvability":8,"motive_strength":7,"red_herring_balance":7,"goal_coherence":8,
 "overall":7.5,"issues":["..."],"verdict":"pass"}"""


class CriticReport(BaseModel):
    solvability: int
    motive_strength: int
    red_herring_balance: int
    goal_coherence: int
    overall: float
    issues: list[str] = Field(default_factory=list)
    verdict: str  # "pass" | "revise"


def _validate(report: CriticReport) -> list[str]:
    problems = []
    for name in ("solvability", "motive_strength", "red_herring_balance", "goal_coherence"):
        value = getattr(report, name)
        if not 1 <= value <= 10:
            problems.append(f"{name}={value} 超出 1-10")
    if report.verdict not in ("pass", "revise"):
        problems.append(f"verdict 必须是 pass/revise，得到 {report.verdict!r}")
    if report.verdict == "revise" and not report.issues:
        problems.append("verdict=revise 时 issues 不能为空")
    return problems


async def critique(llm: BaseChatModel, script: Script) -> CriticReport:
    payload = script.model_dump()
    user = (
        "请审阅以下剧本（JSON）：\n"
        + json.dumps(payload, ensure_ascii=False)
        + "\n评分时特别关注：core 事实是否都能被玩家触及、凶手的时间线是否留有破绽但可解释。"
    )
    messages = [
        {"role": "system", "content": CRITIC_SYSTEM},
        {"role": "user", "content": user},
    ]
    last_error = ""
    from app.core.llm.base import ChatMessage

    for attempt in range(2):
        msgs = [ChatMessage(role=m["role"], content=m["content"]) for m in messages]
        if attempt > 0:
            msgs.append(ChatMessage(
                role="user",
                content=f"上次输出有问题：{last_error}\n请只输出符合要求的 JSON。",
            ))
        resp = await llm.chat(msgs, temperature=0.2)
        data = extract_json(resp.content)
        if data is None:
            last_error = "输出不是可解析的 JSON"
            continue
        try:
            report = CriticReport(**data)
        except (ValidationError, TypeError, ValueError) as e:
            last_error = f"字段解析失败：{e}"
            continue
        problems = _validate(report)
        if problems:
            last_error = "；".join(problems)
            continue
        return report
    raise StageError(f"critic failed after retry: {last_error}")
