"""House rules: how the cues differ from the techno defaults.

Used by CueStrategy(style="house"). House differs in three ways: rekordbox often
names bassless breakdowns "Up", the first drop can come very early, and some
tracks are one steady groove.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from djcues.models import Phrase, Section

if TYPE_CHECKING:
    from djcues.strategy import _Energy

GROOVE_LABELS = ("Up", "Verse1", "Verse2", "Verse3", "Verse4", "Verse5", "Verse6")
LOW_LABELS = ("Down", "Bridge")
QUIET_LEVEL = 0.65
NO_BASS = 0.3
STRONG_LEVEL, STRONG_BASS = 0.75, 0.5
RUN_BARS = 8  # a breakdown without bass, or a drop, lasts this long...
QUIET_RUN_BARS = 4  # ...a breakdown that is also quiet can be shorter
RISE = 0.15  # a drop is at least this much louder or bassier than what comes before
DIP = 0.1  # smallest dip (loudness + bass) that counts as a last-resort breakdown
SLACK_BEATS = 1  # phrases can be a beat short


def _long(phrases: list[Phrase], bars: int) -> bool:
    return sum(p.beat_length for p in phrases) >= bars * 4 - SLACK_BEATS


def _span(p: Phrase | Section, loudness: _Energy) -> tuple[float, float]:
    end = p.end_ms if isinstance(p, Section) else p.position_ms + p.duration_ms
    return loudness.span(p.position_ms, end)


def _strong(span: tuple[float, float]) -> bool:
    return span[0] >= STRONG_LEVEL and span[1] >= STRONG_BASS


def house_phrases(phrases: list[Phrase], loudness: _Energy) -> tuple[list[Phrase], list[str]]:
    """Name breakdowns and drops from the bass. Returns (phrases, warnings)."""
    if loudness.peak <= 0 or loudness.bass_peak <= 0 or not phrases:
        return phrases, []
    spans = [_span(p, loudness) for p in phrases]
    strong = [_strong(s) for s in spans]
    no_bass = [s[1] < NO_BASS for s in spans]
    out = list(phrases)

    # Bassless runs between two strong parts are breakdowns
    i = 0
    while i < len(out):
        if not no_bass[i] or out[i].label in ("Intro", "Outro"):
            i += 1
            continue
        j = i
        while j + 1 < len(out) and no_bass[j + 1] and out[j + 1].label != "Outro":
            j += 1
        run = out[i:j + 1]
        quiet = all(lv < QUIET_LEVEL for lv, _ in spans[i:j + 1])
        if any(strong[:i]) and any(strong[j + 1:]) and _long(
            run, QUIET_RUN_BARS if quiet else RUN_BARS
        ):
            out[i:j + 1] = [replace(p, label="Down") for p in run]
        i = j + 1

    # No drop has bass: rekordbox's drops are wrong, look for them in the sound
    warnings: list[str] = []
    chorus = [i for i, p in enumerate(phrases) if p.label == "Chorus"]
    renamed = bool(chorus) and all(no_bass[i] for i in chorus) and any(strong)
    if renamed:
        for i in chorus:
            if out[i].label == "Chorus":
                out[i] = replace(out[i], label="Up")
        warnings.append("rekordbox's drops have no bass, sections named from the sound: check the cues by ear")

    # A full-power groove that follows a breakdown is a drop
    names = GROOVE_LABELS + (LOW_LABELS if renamed else ())
    i = 1
    while i < len(out):
        after_low = out[i - 1].label in LOW_LABELS or (renamed and no_bass[i - 1])
        if not (after_low and strong[i] and out[i].label in names):
            i += 1
            continue
        j = i
        while j + 1 < len(out) and strong[j + 1] and out[j + 1].label in names:
            j += 1
        if _long(out[i:j + 1], RUN_BARS):
            out[i:j + 1] = [replace(p, label="Chorus") for p in out[i:j + 1]]
        i = j + 1
    return out, warnings


def _breakdown(sections: list[Section], after_ms: float) -> Section | None:
    """First breakdown after a position that a drop follows."""
    return next((
        sec for i, sec in enumerate(sections)
        if sec.position_ms > after_ms and sec.label in LOW_LABELS
        and sec.beat_end - sec.beat_start >= QUIET_RUN_BARS * 4 - SLACK_BEATS
        and any(later.label == "Chorus" for later in sections[i + 1:])
    ), None)


def house_drop(
    phrases: list[Phrase], sections: list[Section], drop_ms: float, loudness: _Energy
) -> float:
    """Start of the first full groove, given the drop the 20% rule found."""
    bar_ms = loudness.track.beat_grid.bars_to_ms(1)
    floor_ms = loudness.track.beat_grid.beat_to_ms(1) + 4 * bar_ms * 0.99
    drops = [s for s in sections if s.label == "Chorus"
             and floor_ms <= s.position_ms < drop_ms - bar_ms / 2]

    # An earlier drop that has its own breakdown before this one
    for sec in drops:
        low = _breakdown(sections, sec.position_ms)
        back = low and next(s for s in sections
                            if s.label == "Chorus" and s.position_ms > low.position_ms)
        if back and back.position_ms <= drop_ms + bar_ms / 2 and (
            back.position_ms - low.position_ms >= RUN_BARS * bar_ms * 0.95
        ):
            drop_ms = sec.position_ms
            break
    else:
        # No breakdown left after the drop: a dip in the groove before it also counts
        if _breakdown(sections, drop_ms) is None:
            for sec in drops:
                if any(
                    sec.position_ms < s.position_ms < drop_ms and s.label != "Chorus"
                    and s.bars >= RUN_BARS and _span(s, loudness)[0] < QUIET_LEVEL
                    for s in sections
                ):
                    drop_ms = sec.position_ms
                    break

    # Back to where this unbroken groove begins, if the music rises there
    if loudness.peak <= 0 or loudness.bass_peak <= 0:
        return drop_ms
    i = next((k for k, p in enumerate(phrases) if abs(p.position_ms - drop_ms) < bar_ms / 2), None)
    if i is None:
        return drop_ms
    first = i
    while i > 0 and _strong(_span(phrases[i - 1], loudness)):
        i -= 1
        if phrases[i].label == "Chorus" and phrases[i].position_ms >= floor_ms:
            first = i
    start = phrases[first].position_ms
    before = loudness.span(max(loudness.track.beat_grid.beat_to_ms(1), start - 8 * bar_ms), start)
    here = loudness.span(start, start + 8 * bar_ms)
    rises = here[0] - before[0] >= RISE or here[1] - before[1] >= RISE
    return start if rises else drop_ms


def house_breakdown(
    phrases: list[Phrase], sections: list[Section], drop_ms: float, loudness: _Energy
) -> tuple[float | None, bool]:
    """(position, is a guess). Last resort: the biggest dip before a later drop."""
    low = _breakdown(sections, drop_ms)
    if low:
        return low.position_ms, False
    if loudness.peak <= 0 or loudness.bass_peak <= 0:
        return None, False
    power = [sum(min(1.0, v) for v in _span(p, loudness)) for p in phrases]
    best, lowest = None, 0.0
    for i, p in enumerate(phrases[:-1]):
        if (p.position_ms <= drop_ms or p.label in ("Chorus", "Intro", "Outro")
                or not _long([p], QUIET_RUN_BARS)
                or not any(q.label == "Chorus" for q in phrases[i + 1:])):
            continue
        if power[i + 1] - power[i] >= DIP and (best is None or power[i] < lowest):
            best, lowest = p.position_ms, power[i]
    return best, best is not None


@dataclass
class LoopAndVocal:
    """New places for B and C (None: no room, leave the pads as they are)."""

    b_ms: float | None = None
    b_bars: int = 8
    c_ms: float | None = None
    short: bool = False  # squeezed into a very short intro


def house_loop_and_vocal(
    first_ms: float, drop_ms: float, bar_ms: float, loop_bars: int
) -> LoopAndVocal:
    """Make room for both B and C, always in the order B, C, D.

    C goes 8 (or 4) bars before the drop and B's loop right before C. In a song
    that starts with its drop both get shorter, and B may share its place with A.
    """
    half = max(1, loop_bars // 2)
    for lead in (8, 4):
        for bars in (loop_bars, half):
            c = drop_ms - lead * bar_ms
            b = c - bars * bar_ms
            if b >= first_ms + 1.45 * bar_ms:
                return LoopAndVocal(b, bars, c)
    for lead, bars in ((4, 4), (4, 2), (2, 2), (2, 1), (1, 1)):
        c = drop_ms - lead * bar_ms
        b = c - bars * bar_ms
        if b >= first_ms - 0.05 * bar_ms:
            return LoopAndVocal(max(b, first_ms), bars, c, short=True)
    return LoopAndVocal()
