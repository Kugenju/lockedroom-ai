"""S5b — deterministic timeline/alibi validation for generated (and hand-written) scripts.

Five rules, zero LLM calls (adapted from mistery_murder_ia's case-consistency
ideas, implemented from scratch):
1. death-time coverage — every character's structured timeline must cover death_time
2. witness consistency — a witness claim requires the observed character to be at
   the same location during an overlapping interval
3. killer has no death-time alibi — the killer may not claim a witnessed truth
   entry covering the death moment
4. lies are exposable — every lie/partial claim must name a clue that can expose it
5. weapon-source uniqueness — exactly one clue tagged "weapon_source"

Rules activate only when the script carries case metadata (death_time) and the
character uses structured timeline entries; plain-text timelines are skipped.
"""

import re
from dataclasses import dataclass

from app.models.script import Script, TimelineEntry


@dataclass(frozen=True)
class AlibiIssue:
    rule: int
    message: str
    character_id: str | None = None


_HHMM = re.compile(r"^(\d{1,2}):(\d{2})$")


def parse_hhmm(text: str) -> int | None:
    m = _HHMM.match(text.strip())
    if not m:
        return None
    return int(m.group(1)) * 60 + int(m.group(2))


def parse_range(text: str) -> tuple[int, int] | None:
    """"21:00-23:00" / "21:00–23:00" → (1260, 1380); "21:30" → (1290, 1290)."""
    for sep in ("-", "–", "—", "~"):
        if sep in text:
            left, right = text.split(sep, 1)
            start, end = parse_hhmm(left), parse_hhmm(right)
            if start is not None and end is not None:
                return (start, end)
            return None
    point = parse_hhmm(text)
    return (point, point) if point is not None else None


def _covers(entry: TimelineEntry, minute: int) -> bool:
    r = parse_range(entry.time_range)
    return r is not None and r[0] <= minute <= r[1]


def _overlaps(a: TimelineEntry, b: TimelineEntry) -> bool:
    ra, rb = parse_range(a.time_range), parse_range(b.time_range)
    return ra is not None and rb is not None and ra[0] <= rb[1] and rb[0] <= ra[1]


def validate_alibis(script: Script) -> list[AlibiIssue]:
    if not script.death_time:
        return []
    death_minute = parse_hhmm(script.death_time)
    if death_minute is None:
        return [AlibiIssue(0, f"death_time {script.death_time!r} is not HH:MM")]

    issues: list[AlibiIssue] = []
    clue_ids = {c.id for c in script.clues}
    by_id = {c.id: c for c in script.characters}

    for char in script.talkable_characters:
        entries = [e for e in char.structured_timeline if e.is_structured]
        if not entries:
            continue  # plain-text timeline → rules don't apply

        # Rule 1: death-time coverage
        if not any(_covers(e, death_minute) for e in entries):
            issues.append(AlibiIssue(
                1, f"{char.name} 的行踪没有覆盖死亡时刻 {script.death_time}", char.id
            ))

        for e in entries:
            # Rule 4: lies must be exposable
            if e.claim_type in ("lie", "partial"):
                if not e.exposed_by:
                    issues.append(AlibiIssue(
                        4, f"{char.name} 有一条 {e.claim_type} 行踪未标注戳穿线索", char.id
                    ))
                elif e.exposed_by not in clue_ids:
                    issues.append(AlibiIssue(
                        4, f"{char.name} 的戳穿线索 {e.exposed_by!r} 不存在", char.id
                    ))

            # Rule 3: killer has no witnessed truth alibi at death time
            if char.is_killer and e.claim_type == "truth" and e.witness and _covers(e, death_minute):
                issues.append(AlibiIssue(
                    3, f"凶手 {char.name} 在死亡时刻有带证人的行踪（{e.time_range}）", char.id
                ))

            # Rule 2: witness consistency
            if e.witness:
                target = by_id.get(e.witness)
                if target is None:
                    issues.append(AlibiIssue(
                        2, f"{char.name} 声称目击了不存在的角色 {e.witness!r}", char.id
                    ))
                else:
                    target_entries = [
                        t for t in target.structured_timeline if t.is_structured
                    ]
                    if target_entries and not any(
                        t.location == e.location and _overlaps(e, t) for t in target_entries
                    ):
                        issues.append(AlibiIssue(
                            2,
                            f"{char.name} 声称在 {e.location} 目击 {target.name}，"
                            f"但对方当时不在该地点",
                            char.id,
                        ))

    # Rule 5: exactly one weapon-source clue
    weapon_clues = [c for c in script.clues if "weapon_source" in c.tags]
    if len(weapon_clues) != 1:
        issues.append(AlibiIssue(
            5, f"weapon_source 线索应恰好一条，实际 {len(weapon_clues)} 条"
        ))
    return issues
