"""Tests for S5b deterministic alibi/timeline validation."""


from app.core.scriptgen.alibi import parse_hhmm, parse_range, validate_alibis
from app.models.script import (
    Fact,
    Script,
    ScriptCharacter,
    ScriptClue,
    ScriptEvaluation,
    TimelineEntry,
)


def make_char(cid, is_killer=False, is_victim=False, timeline=None, known=None):
    return ScriptCharacter(
        id=cid, name=cid, role="r", is_killer=is_killer, is_victim=is_victim,
        public_profile="p", personality="x", speaking_style="y",
        known_fact_ids=known if known is not None else (["p1"] if is_killer else []),
        timeline=timeline or [],
    )


def make_script(chars, clues=None, death_time="22:00", death_location="书房"):
    return Script(
        id="s", title="t", brief="b",
        death_time=death_time, death_location=death_location,
        facts=[Fact(id="p1", visibility="public", content="c")],
        characters=chars,
        clues=clues if clues is not None else [
            ScriptClue(id="c1", title="凶器来源", tags=["weapon_source"])
        ],
        evaluation=ScriptEvaluation(
            killer_id=next(c.id for c in chars if c.is_killer), motive_fact_id="p1"
        ),
    )


def entry(time_range, location, claim="truth", witness=None, exposed_by=None):
    return TimelineEntry(
        time_range=time_range, location=location, claim_type=claim,
        witness=witness, exposed_by=exposed_by,
    )


def test_parse_helpers():
    assert parse_hhmm("22:00") == 1320
    assert parse_hhmm("bad") is None
    assert parse_range("21:00-23:00") == (1260, 1380)
    assert parse_range("21:00–23:00") == (1260, 1380)
    assert parse_range("21:30") == (1290, 1290)
    assert parse_range("晚上") is None


def test_clean_case_passes():
    chars = [
        make_char("v", is_victim=True),
        make_char("k", is_killer=True, timeline=[
            entry("21:00-23:30", "书房"),  # killer present but NO witness claim
        ]),
        make_char("a", timeline=[
            entry("21:30-22:30", "客厅"),
            entry("22:00-22:10", "客厅", witness="k2"),
        ]),
        make_char("k2", timeline=[entry("21:00-23:00", "客厅")]),
    ]
    assert validate_alibis(make_script(chars)) == []


def test_rule1_death_time_not_covered():
    chars = [
        make_char("v", is_victim=True),
        make_char("k", is_killer=True, timeline=[entry("21:00-21:30", "书房")]),
        make_char("a", timeline=[entry("21:00-21:30", "客厅")]),
    ]
    issues = validate_alibis(make_script(chars))
    assert any(i.rule == 1 and i.character_id == "a" for i in issues)
    assert any(i.rule == 1 and i.character_id == "k" for i in issues)


def test_rule2_witness_not_at_location():
    chars = [
        make_char("v", is_victim=True),
        make_char("k", is_killer=True, timeline=[entry("21:00-23:00", "书房")]),
        make_char("a", timeline=[
            entry("21:30-22:30", "客厅"),
            entry("22:00-22:10", "客厅", witness="k2"),
        ]),
        make_char("k2", timeline=[entry("21:00-23:00", "卧室")]),  # wrong location
    ]
    issues = validate_alibis(make_script(chars))
    assert any(i.rule == 2 and i.character_id == "a" for i in issues)


def test_rule3_killer_witnessed_alibi_at_death():
    chars = [
        make_char("v", is_victim=True),
        make_char("k", is_killer=True, timeline=[
            entry("21:30-22:30", "客厅", witness="a"),  # killer alibi with witness!
        ]),
        make_char("a", timeline=[entry("21:00-23:00", "客厅")]),
    ]
    issues = validate_alibis(make_script(chars))
    assert any(i.rule == 3 and i.character_id == "k" for i in issues)


def test_rule4_lie_without_exposing_clue():
    chars = [
        make_char("v", is_victim=True),
        make_char("k", is_killer=True, timeline=[entry("21:00-23:00", "书房")]),
        make_char("a", timeline=[
            entry("21:30-22:30", "客厅"),
            entry("22:00-22:10", "卧室", claim="lie"),  # lie, no exposed_by
        ]),
    ]
    issues = validate_alibis(make_script(chars))
    assert any(i.rule == 4 and i.character_id == "a" for i in issues)


def test_rule4_lie_with_valid_exposing_clue_passes():
    chars = [
        make_char("v", is_victim=True),
        make_char("k", is_killer=True, timeline=[entry("21:00-23:00", "书房")]),
        make_char("a", timeline=[
            entry("21:30-22:30", "客厅"),
            entry("22:00-22:10", "卧室", claim="lie", exposed_by="c1"),
        ]),
    ]
    assert validate_alibis(make_script(chars)) == []


def test_rule5_weapon_source_count():
    chars = [
        make_char("v", is_victim=True),
        make_char("k", is_killer=True, timeline=[entry("21:00-23:00", "书房")]),
        make_char("a", timeline=[entry("21:00-23:00", "客厅")]),
    ]
    # zero weapon_source clues
    issues = validate_alibis(make_script(chars, clues=[
        ScriptClue(id="c1", title="普通线索"),
    ]))
    assert any(i.rule == 5 for i in issues)
    # two weapon_source clues
    issues = validate_alibis(make_script(chars, clues=[
        ScriptClue(id="c1", title="x", tags=["weapon_source"]),
        ScriptClue(id="c2", title="y", tags=["weapon_source"]),
    ]))
    assert any(i.rule == 5 for i in issues)


def test_no_death_time_skips_rules():
    chars = [
        make_char("v", is_victim=True),
        make_char("k", is_killer=True, timeline=[entry("21:00-21:30", "书房")]),
    ]
    assert validate_alibis(make_script(chars, death_time=None)) == []


def test_plain_text_timeline_skipped():
    chars = [
        make_char("v", is_victim=True),
        make_char("k", is_killer=True, timeline=["21:00 在书房", "22:00 回房"]),
    ]
    assert validate_alibis(make_script(chars)) == []


def test_invalid_death_time_format():
    chars = [
        make_char("v", is_victim=True),
        make_char("k", is_killer=True, timeline=[entry("21:00-23:00", "书房")]),
    ]
    issues = validate_alibis(make_script(chars, death_time="十点"))
    assert issues and issues[0].rule == 0
