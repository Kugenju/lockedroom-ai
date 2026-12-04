"""Intermediate artifacts for the script-generation pipeline (all Pydantic)."""

from pydantic import BaseModel, Field

from app.models.script import Fact, ScriptCharacter, ScriptClue


class GenInput(BaseModel):
    theme: str
    players: int = 5  # suspect count (victim not included)
    mode: str = "roleplay"  # roleplay | investigation
    difficulty: str = "medium"  # easy | medium | hard
    duration_hint: str = ""
    title_hint: str = ""


class CaseConcept(BaseModel):
    title: str
    logline: str  # 一句话核心诡计
    setting: str  # 时代与场所
    victim_name: str
    victim_role: str
    killer_slot: str  # 凶手的身份定位（如"家庭医生"）
    motive_core: str  # 核心动机（一句话）
    red_herrings: list[str] = Field(default_factory=list)  # 红鲱鱼钩子


class FactsDraft(BaseModel):
    death_time: str  # "HH:MM"
    death_location: str
    facts: list[Fact]
    killer_fact_ids: list[str]  # 凶手知道的事实（手法/时间/动机等）
    motive_fact_id: str


class CastDraft(BaseModel):
    characters: list[ScriptCharacter]  # victim + suspects


class CluesDraft(BaseModel):
    clues: list[ScriptClue]
