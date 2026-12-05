"""In-memory game registry + record assembly shared with the playtester."""

import uuid

from app.core.agents.agent import CharacterAgent
from app.core.engine.session import GameSession
from app.core.infoguard.detector import LeakDetector
from app.core.infoguard.judge import LeakJudge
from app.core.infoguard.scope import compile_scopes
from app.core.llm.base import BaseChatModel
from app.core.scripts.loader import load_script
from app.models.script import Script, ScriptClue


class UnknownGameError(KeyError):
    pass


class GameRecord:
    def __init__(self, session: GameSession, agents: dict[str, CharacterAgent]):
        self.session = session
        self.agents = agents


def build_record(
    script: Script,
    llm: BaseChatModel,
    *,
    player_seat: str | None = None,
    event_store=None,
    enable_judge: bool = True,
) -> GameRecord:
    """Assemble a playable record (session + scoped agents) for a script.

    Shared by GameStore (API games) and the ScriptGen playtester.
    """
    from app.core.config import Settings
    from app.core.llm.factory import create_chat_model
    from app.core.llm.fake import FakeLLM

    session = GameSession(
        session_id=uuid.uuid4().hex, script=script, llm=llm,
        event_store=event_store, player_seat=player_seat,
    )
    if event_store is not None:
        event_store.create_game(session.session_id, script.id, session.phase.value)
    scopes = compile_scopes(script)

    # The judge needs a real LLM; injected/FakeLLM backends (tests, offline dev)
    # run rule-only detection.
    settings = Settings()
    judge = None
    if enable_judge and settings.judge_enabled and not isinstance(llm, FakeLLM):
        judge_llm = (
            create_chat_model(settings, model=settings.judge_model)
            if settings.judge_model
            else llm
        )
        judge = LeakJudge(judge_llm, script)

    agents = {
        c.id: CharacterAgent(
            character=c,
            script=script,
            scope=scopes[c.id],
            llm=llm,
            session=session,
            detector=LeakDetector(script, scopes[c.id]),
            judge=judge,
        )
        for c in script.talkable_characters
        if c.id != player_seat
    }
    return GameRecord(session=session, agents=agents)


def search_clues(record: GameRecord, location: str) -> list[ScriptClue]:
    """Unlock clues at a location (prefix match) and broadcast them as public
    knowledge to every agent. Returns newly unlocked clues."""
    session = record.session
    matches = [c for c in session.script.clues if c.location.startswith(location)]
    unlocked = []
    for clue in matches:
        if session.unlock_clue(clue.id, clue.title) is not None:
            unlocked.append(clue)
    for clue in unlocked:
        for agent in record.agents.values():
            agent.note_public_clue(clue.title, clue.description, clue.reveals_fact_ids)
    return unlocked


class GameStore:
    def __init__(
        self,
        llm: BaseChatModel,
        enable_judge: bool = True,
        event_store=None,
    ):
        self._llm = llm
        self._enable_judge = enable_judge
        self._event_store = event_store
        self._games: dict[str, GameRecord] = {}

    def create(self, script_id: str, player_seat: str | None = None) -> GameRecord:
        script = load_script(script_id)  # FileNotFoundError → 404 at the route layer
        if player_seat is not None and player_seat not in script.player_selectable:
            raise ValueError(
                f"seat {player_seat!r} is not selectable for script {script_id} "
                f"(options: {script.player_selectable})"
            )
        record = build_record(
            script, self._llm,
            player_seat=player_seat,
            event_store=self._event_store,
            enable_judge=self._enable_judge,
        )
        self._games[record.session.session_id] = record
        return record

    def get(self, game_id: str) -> GameRecord:
        try:
            return self._games[game_id]
        except KeyError:
            raise UnknownGameError(game_id) from None
