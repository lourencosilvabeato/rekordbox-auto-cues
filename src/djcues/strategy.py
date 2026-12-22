"""Cue placement strategy engine — maps PSSI phrases to cue points."""

from __future__ import annotations

import math
from dataclasses import replace

from djcues.constants import build_cue_system
from djcues.house import (
    house_breakdown, house_drop, house_loop_and_vocal, house_phrases,
)
from djcues.models import BeatGrid, CuePoint, CueProposal, Phrase, Section, Track
from djcues.settings import MEMORY_ROLES, Settings, get_settings
from djcues.songs import (
    KIZOMBA_LOOP_BARS, LOOP_BARS, PAD_NAMES, SONG_STYLES, WARNING_BARS, propose_songs,
)
from djcues.tempo import straighten, to_real_time

# Phrase labels that mean "groove / build" (High mood: Up; Mid/Low mood: Verse).
GROOVE_LABELS = ("Up", "Verse1", "Verse2", "Verse3", "Verse4", "Verse5", "Verse6")
# Phrase labels that mean "low energy".
LOW_LABELS = ("Down", "Bridge")
# A drop section that starts before this share of the track is an opening groove,
# not the main drop, even if it runs on past 20%.
DROP_MIN_START = 0.10
# B (Groove Loop) sits at least this many bars after the first beat.
GROOVE_MIN_BARS = 2
# A section has "real energy" for B from this share of the track's loud level...
GROOVE_MIN_LEVEL = 0.4
# ...and is "full energy" for G/H from this one.
FULL_LEVEL = 0.7
# G/H (mix out) need at least this many bars of music after them.
MIX_OUT_MIN_BARS = 14
# Longer phrases can also hold the mix-out point at every Nth bar.
MIX_OUT_STEP_BARS = 16
# H's loop is clean when every bar has this loudness and bass.
CLEAN_LEVEL = 0.8
CLEAN_BASS = 0.3
CLEAN_LAST_BAR_LEVEL = 0.7  # the last bar may miss its final beat
# Checking rekordbox's phrase names against the sound (loudness, bass).
WEAK_LEVEL, WEAK_BASS = 0.65, 0.3  # below both: no groove, whatever the name
STRONG_LEVEL, STRONG_BASS = 0.75, 0.5  # above both: groove or drop
FULL_POWER_LEVEL, FULL_POWER_BASS = 0.95, 0.8  # above both: can't be a breakdown
BREAKDOWN_MIN_BARS = 8
# A warning removes aqua cues closer than this many bars.
WARNING_CLEARS_BARS = 8

# Memory cue priorities: when two cues fall within merge_within_bars of each
# other, the higher one is kept.
PRIO_HOT_EVENT = 100  # on a hot cue: start, drop, breakdown, drop 2, outro
PRIO_SECTION_EVENT = 90  # other drop / breakdown / outro sections
PRIO_WARNING = 80  # N bars before drop, breakdown, drop 2, outro
PRIO_STRUCTURE = 50  # other phrase changes
PRIO_FILL = 30  # fill-in markers inside long sections


def build_sections(phrases: list[Phrase], bg: BeatGrid) -> list[Section]:
    """Join consecutive phrases that share a label into sections."""
    sections: list[Section] = []
    for p in phrases:
        if sections and sections[-1].label == p.label:
            last = sections[-1]
            last.beat_end = p.beat_end
            last.end_ms = p.position_ms + p.duration_ms
        else:
            sections.append(Section(
                label=p.label, beat_start=p.beat_start, beat_end=p.beat_end,
                position_ms=p.position_ms, end_ms=p.position_ms + p.duration_ms,
            ))
    return sections


def _drop_before_breakdown(sections: list[Section], drop: Section) -> Section | None:
    """The last drop section before *drop* with a real breakdown between the two."""
    found = None
    low_bars = 0.0
    for sec in sections:
        if sec.position_ms >= drop.position_ms:
            break
        if sec.label == "Chorus":
            found, low_bars = sec, 0.0
        elif sec.label in LOW_LABELS:
            low_bars += sec.bars
    return found if low_bars >= BREAKDOWN_MIN_BARS else None


def _merge_breakdowns(sections: list[Section]) -> list[Section]:
    """Sections for the memory cues: a breakdown lasts until the next drop.

    Rekordbox splits breakdowns into several Down/Up phrases. The Ups and small
    Downs inside one are part of it. Verse1, Verse2... count as one groove.
    """
    out: list[Section] = []
    for sec in sections:
        if out:
            last = out[-1]
            in_breakdown = last.label in LOW_LABELS and sec.label in LOW_LABELS + GROOVE_LABELS
            same_groove = last.label in GROOVE_LABELS and sec.label in GROOVE_LABELS
            if in_breakdown or same_groove:
                last.beat_end, last.end_ms = sec.beat_end, sec.end_ms
                continue
        out.append(replace(sec))
    return out


class _Energy:
    """Loudness of a track from its waveform, relative to its loud parts.

    Without a waveform every part counts as loud and the music ends with the
    last phrase.
    """

    def __init__(self, track: Track) -> None:
        self.track = track
        self.peak = 0.0
        self.bass_peak = 0.0
        phrases = track.phrases
        self.end_ms = (
            phrases[-1].position_ms + phrases[-1].duration_ms if phrases else track.duration_ms
        )
        if not track.waveform or track.duration_ms <= 0:
            return
        bg = track.beat_grid
        bar_ms = bg.bars_to_ms(1)
        starts, pos = [], bg.beat_to_ms(1)
        while pos + bar_ms <= track.duration_ms:
            starts.append(pos)
            pos += bar_ms
        levels = [self._mean(p, p + bar_ms) for p in starts]
        if not levels or max(levels) <= 0:
            return
        self.peak = sorted(levels)[int(len(levels) * 0.9)] or max(levels)
        bass = sorted(self._mean(p, p + bar_ms, bass=True) for p in starts)
        self.bass_peak = bass[int(len(bass) * 0.9)]
        # First bar line after the music stops (silence and fade tails left out)
        self.end_ms = max(
            p + bar_ms for p, lv in zip(starts, levels) if lv > 0.5 * self.peak
        )

    def _mean(self, start_ms: float, end_ms: float, bass: bool = False) -> float:
        wf = self.track.waveform or []
        n, total = len(wf), self.track.duration_ms
        i0 = max(0, int(n * start_ms / total))
        i1 = max(i0 + 1, int(n * end_ms / total))
        part = wf[i0:i1]
        if not part:
            return 0.0
        if bass:
            return sum(p.height * p.red for p in part) / len(part)
        return sum(p.height for p in part) / len(part)

    def level(self, start_ms: float, bars: int = 8) -> float:
        if self.peak <= 0:
            return 1.0
        end = start_ms + self.track.beat_grid.bars_to_ms(bars)
        return self._mean(start_ms, end) / self.peak

    def bass(self, start_ms: float, end_ms: float) -> float:
        """Bass relative to the bass-heavy parts (1.0 without bass data)."""
        if self.bass_peak <= 0:
            return 1.0
        return self._mean(start_ms, end_ms, bass=True) / self.bass_peak

    def span(self, start_ms: float, end_ms: float) -> tuple[float, float]:
        """(loudness, bass) between two positions."""
        lv = self._mean(start_ms, end_ms) / self.peak if self.peak > 0 else 1.0
        return lv, self.bass(start_ms, end_ms)

    def clean(self, start_ms: float, bars: int) -> bool:
        """True if a loop here has no fill, gap (over a beat) or fade in its bars."""
        bar_ms = self.track.beat_grid.bars_to_ms(1)
        if start_ms + bars * bar_ms > self.end_ms + bar_ms / 2:
            return False
        spans = [self.span(start_ms + i * bar_ms, start_ms + (i + 1) * bar_ms) for i in range(bars)]
        return (
            all(lv >= CLEAN_LEVEL for lv, _ in spans[:-1])
            and spans[-1][0] >= CLEAN_LAST_BAR_LEVEL
            and all(bs >= CLEAN_BASS for _, bs in spans)
        )


def check_phrases(phrases: list[Phrase], loudness: _Energy) -> tuple[list[Phrase], list[str]]:
    """Check rekordbox's phrase names against the sound.

    Returns the phrases to use and the warnings for the user. Names are only
    replaced when one is clearly wrong: a drop without loudness and bass, or a
    breakdown at full power before a later drop. The phrase boundaries are kept,
    they are usually right even then.
    """
    warnings: list[str] = []
    if loudness.peak <= 0 or loudness.bass_peak <= 0 or not phrases:
        return phrases, warnings
    spans = [loudness.span(p.position_ms, p.position_ms + p.duration_ms) for p in phrases]
    last_drop = max((i for i, p in enumerate(phrases) if p.label == "Chorus"), default=-1)
    wrong = []
    for i, (p, (lv, bs)) in enumerate(zip(phrases, spans)):
        bars = p.beat_length / 4
        if p.label == "Chorus" and bars >= 4 and lv < WEAK_LEVEL and bs < WEAK_BASS:
            wrong.append(f"the drop at beat {p.beat_start} has no power")
        elif (p.label in LOW_LABELS and bars >= BREAKDOWN_MIN_BARS and i < last_drop
              and lv >= FULL_POWER_LEVEL and bs >= FULL_POWER_BASS):
            wrong.append(f"the breakdown at beat {p.beat_start} is at full power")
    if not wrong:
        if any(p.label.startswith("Verse") or p.label == "Bridge" for p in phrases):
            warnings.append("rekordbox read this as a calmer song (Verse/Bridge): check the cues by ear")
        return phrases, warnings

    # Runs of strong and not strong phrases; a short dip is part of the groove
    strong = [lv >= STRONG_LEVEL and bs >= STRONG_BASS for lv, bs in spans]
    runs: list[list[int]] = []  # [first, last] phrase index of each run
    for i, on in enumerate(strong):
        if runs and strong[runs[-1][0]] == on:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    for n, (a, b) in enumerate(runs):
        bars = sum(p.beat_length for p in phrases[a:b + 1]) / 4
        if not strong[a] and 0 < n < len(runs) - 1 and bars < BREAKDOWN_MIN_BARS:
            strong[a:b + 1] = [True] * (b - a + 1)

    out: list[Phrase] = []
    seen_breakdown = seen_strong = False
    i = 0
    while i < len(phrases):
        j = i
        while j + 1 < len(phrases) and strong[j + 1] == strong[i]:
            j += 1
        group = phrases[i:j + 1]
        if strong[i]:
            # What plays from the start is the opening groove, not a drop
            opening = not seen_breakdown and (
                group[0].position_ms < loudness.track.duration_ms * DROP_MIN_START
            )
            label = "Up" if opening else "Chorus"
            floor_ms = loudness.track.duration_ms * DROP_MIN_START
            for p in group:
                named_drop = p.label == "Chorus" and p.position_ms >= floor_ms
                keep = p.label in ("Intro", "Outro") or named_drop
                out.append(p if keep else replace(p, label=label))
            seen_strong = True
        elif not seen_strong or j == len(phrases) - 1:
            out += group  # quiet opening or ending: keep the names
        else:
            seen_breakdown = True
            levels = [lv for lv, _ in spans[i:j + 1]]
            low = levels.index(min(levels))
            rise = next(
                (k for k in range(low + 1, len(group))
                 if levels[k] >= 0.2 and levels[k] >= 1.5 * levels[low]), len(group),
            )
            out += [replace(p, label="Down") for p in group[:rise]]
            if rise < len(group):  # the build-up, as one phrase
                first, last = group[rise], group[-1]
                out.append(replace(
                    first, label="Up", beat_end=last.beat_end,
                    duration_ms=last.position_ms + last.duration_ms - first.position_ms,
                ))
        i = j + 1

    reason = "rekordbox's reading looks wrong (" + ", ".join(wrong) + ")"
    if not any(p.label == "Chorus" for p in out):
        warnings.append(reason + ": check the cues by ear")
        return phrases, warnings
    warnings.append(reason + ". Sections named from the sound instead: check the cues by ear")
    return out, warnings


def _section_role(label: str) -> tuple[str, int, str]:
    """Memory cue (role, priority, comment) for the start of a section."""
    if label == "Chorus":
        return "drop", PRIO_SECTION_EVENT, "Drop"
    if label in LOW_LABELS:
        return "breakdown", PRIO_SECTION_EVENT, "Breakdown"
    if label in ("Intro", "Outro"):
        return "mix_point", PRIO_SECTION_EVENT, label
    return "structure", PRIO_STRUCTURE, label


def _spectral_similarity(wf_points: list, i0: int, i_mid: int, i1: int) -> float:
    """Compare the RGB (bass/mid/treble) profile of two halves of a waveform section.

    Returns a similarity score from 0.0 (completely different) to 1.0 (identical).
    Uses mean-squared-error of the per-point RGB values, normalized.
    """
    half_len = min(i_mid - i0, i1 - i_mid)
    if half_len < 2:
        return 0.0

    first_half = wf_points[i0 : i0 + half_len]
    second_half = wf_points[i_mid : i_mid + half_len]

    total_mse = 0.0
    for a, b in zip(first_half, second_half):
        # RGB values are 0-7, normalize to 0-1
        dr = (a.red - b.red) / 7
        dg = (a.green - b.green) / 7
        db = (a.blue - b.blue) / 7
        dh = a.height - b.height  # already 0-1
        total_mse += dr * dr + dg * dg + db * db + dh * dh

    # Max possible MSE per point = 4 (all channels off by 1.0)
    mse = total_mse / half_len / 4
    return max(0.0, 1.0 - mse)


def _find_stable_loop(
    track: Track,
    search_start_ms: float,
    search_end_ms: float,
    bar_sizes: tuple[int, ...] = (8, 4, 2, 1),
    min_energy: float = 0.05,
    min_similarity: float = 0.7,
) -> tuple[float, int, float] | None:
    """Find a stable, loopable region using waveform energy and spectral similarity.

    Scans bar-aligned windows from search_start_ms forward. Tries 8 bars first,
    then falls back to 4, 2, 1. A good loop has non-trivial energy AND the
    second half spectrally matches the first half (so the loop repeats cleanly).

    Returns (position_ms, loop_bars, similarity_score) or None if nothing found.
    """
    if not track.waveform:
        return None

    bg = track.beat_grid
    n = len(track.waveform)
    total_ms = track.duration_ms
    if total_ms <= 0 or n == 0:
        return None

    for loop_bars in bar_sizes:
        loop_ms = bg.bars_to_ms(loop_bars)
        best_pos = None
        best_score = 0.0

        # Snap search start to bar boundary
        start_beat = bg.ms_to_beat(search_start_ms)
        bar_start = ((start_beat - 1) // 4) * 4 + 1
        pos_ms = bg.beat_to_ms(bar_start)

        while pos_ms + loop_ms <= search_end_ms and pos_ms + loop_ms <= total_ms:
            # Map to waveform indices
            i0 = int(n * pos_ms / total_ms)
            i1 = int(n * (pos_ms + loop_ms) / total_ms)
            i_mid = (i0 + i1) // 2
            if i1 - i0 < 4:
                pos_ms += bg.bars_to_ms(1)
                continue

            # Check energy
            heights = [p.height for p in track.waveform[i0:i1]]
            mean_e = sum(heights) / len(heights)
            if mean_e < min_energy:
                pos_ms += bg.bars_to_ms(1)
                continue

            # Check spectral similarity between halves
            similarity = _spectral_similarity(track.waveform, i0, i_mid, i1)
            if similarity > best_score:
                best_score = similarity
                best_pos = pos_ms

            pos_ms += bg.bars_to_ms(1)

        if best_pos is not None and best_score >= min_similarity:
            return (best_pos, loop_bars, best_score)

            pos_ms += bg.bars_to_ms(1)  # slide by 1 bar

    return None


STYLES = ("techno", "house", *SONG_STYLES)


class CueStrategy:
    """Proposes cue placements based on phrase analysis and the cue system."""

    def __init__(
        self,
        memory_offset_bars: int | None = None,
        loop_length_bars: int | None = None,
        settings: Settings | None = None,
        style: str = "techno",
    ) -> None:
        if style not in STYLES:
            raise ValueError(f"unknown style {style!r}, use one of {', '.join(STYLES)}")
        self.style = style
        self.settings = settings or get_settings()
        if style in SONG_STYLES:  # shorter than the settings file's club values
            memory_offset_bars = WARNING_BARS if memory_offset_bars is None else memory_offset_bars
            if loop_length_bars is None:
                loop_length_bars = KIZOMBA_LOOP_BARS if style == "kizomba" else LOOP_BARS
        self.memory_offset_bars = (
            memory_offset_bars if memory_offset_bars is not None else self.settings.warning_bars
        )
        self.loop_length_bars = (
            loop_length_bars if loop_length_bars is not None else self.settings.loop_bars
        )
        self.cue_system = build_cue_system(self.settings)

    def propose(self, track: Track) -> CueProposal:
        """Generate a cue proposal for a track based on its phrase structure."""
        if track.beat_grid.beats_ms:
            return to_real_time(self.propose(straighten(track)), track)
        if self.style in SONG_STYLES:
            return self._propose_songs(track)
        bg = track.beat_grid
        phrases = track.phrases
        hot_cues: list[CuePoint] = []
        memory_cues: list[CuePoint] = []
        confidence: dict[str, float] = {}
        notes: list[str] = []

        loudness = _Energy(track)
        phrases, warnings = check_phrases(phrases, loudness)
        house = self.style == "house"
        if house:
            phrases, house_warnings = house_phrases(phrases, loudness)
            warnings = warnings + house_warnings
        sections = build_sections(phrases, bg)
        bar_ms = bg.bars_to_ms(1)
        tol = bar_ms * 0.05  # rounding slack when comparing positions
        # Loop length per loop pad (B gets a shorter one when there is no room)
        loop_bars = {"B": self.loop_length_bars, "H": self.loop_length_bars}

        # Build positions dict keyed by pad letter
        positions: dict[str, float] = {}

        # --- A: First Beat ---
        positions["A"] = bg.beat_to_ms(1)
        confidence["A"] = 1.0
        notes.append("A (First Beat): beat 1")

        # --- D: Drop (first Chorus or Up after ~25% of track) ---
        # The Drop is the first major energy peak after the intro section.
        # Data shows it's typically around 30% into the track (median).
        # Look for the first Chorus (or Up preceded by a Chorus) that's
        # at least 25% into the track. Fallback to first Chorus after
        # the first Up→Chorus cycle.
        choruses = [p for p in phrases if p.label == "Chorus"]
        min_drop_ms = track.duration_ms * 0.20  # at least 20% into track
        if choruses:
            # Primary: first Chorus at or after 20% mark
            late_choruses = [c for c in choruses if c.position_ms >= min_drop_ms]
            if late_choruses:
                # Skip an opening groove that rekordbox labels as one long Chorus
                floor_ms = track.duration_ms * DROP_MIN_START
                opening = next(
                    (sec for sec in sections if sec.label == "Chorus" and sec.position_ms < floor_ms
                     and sec.end_ms > late_choruses[0].position_ms), None,
                )
                drop_phrase = next(
                    (c for c in late_choruses
                     if opening is None or c.position_ms >= opening.end_ms - tol),
                    late_choruses[0],
                )
                notes.append(f"D (Drop): first Chorus after 20% at beat {drop_phrase.beat_start}")
            else:
                # All choruses are early — check for an Up after the last early Chorus
                last_early_chorus = choruses[-1]
                ups_after = [p for p in phrases
                             if p.label == "Up"
                             and p.position_ms > last_early_chorus.position_ms]
                if ups_after:
                    drop_phrase = ups_after[0]
                    notes.append(
                        f"D (Drop): Up after early Chorus, beat {drop_phrase.beat_start}"
                    )
                else:
                    # Last resort: last Chorus
                    drop_phrase = choruses[-1]
                    notes.append(f"D (Drop): last Chorus at beat {drop_phrase.beat_start}")
            # Rekordbox splits long drops: go back to where this one begins.
            drop_section = next(
                sec for sec in sections if sec.beat_start <= drop_phrase.beat_start < sec.beat_end
            )
            if drop_section.position_ms < track.duration_ms * DROP_MIN_START and late_choruses:
                # Only that one long section exists: keep the phrase inside it
                drop_section = next(
                    sec for sec in build_sections([drop_phrase], bg)
                )
            # Nothing left for F: when an earlier drop has its own breakdown before
            # this one, that is the first drop and this one is the second.
            if not any(sec.label == "Chorus" and sec.position_ms > drop_section.position_ms
                       for sec in sections):
                earlier = _drop_before_breakdown(sections, drop_section)
                if earlier and earlier.position_ms >= positions["A"] + 4 * bar_ms - tol:
                    drop_section = drop_phrase = earlier
                    notes.append(
                        f"D (Drop): no drop after it, using the one before the breakdown, "
                        f"beat {earlier.beat_start}"
                    )
            if drop_section.beat_start != drop_phrase.beat_start:
                notes.append(f"D (Drop): moved back to the start of the drop, beat {drop_section.beat_start}")
            positions["D"] = drop_section.position_ms
            confidence["D"] = 0.85
        else:
            notes.append("D (Drop): no Chorus found — skipped")
            confidence["D"] = 0.0

        if house and "D" in positions:
            drop_ms = house_drop(phrases, sections, positions["D"], loudness)
            if abs(drop_ms - positions["D"]) > tol:
                positions["D"] = drop_ms
                notes.append(f"D (Drop): house, first full groove, beat {bg.ms_to_beat(drop_ms)}")

        # --- B: Groove Loop (first section after the intro with real energy) ---
        # Rekordbox may label it Up, Verse or Chorus. Always before the Drop, and
        # the loop never runs into it.
        limit_ms = positions.get("D", loudness.end_ms)
        min_loop_ms = bg.bars_to_ms(min(4, self.loop_length_bars))
        groove = [
            p for p in phrases
            if (p.label in GROOVE_LABELS or p.label == "Chorus")
            and p.position_ms >= positions["A"] + GROOVE_MIN_BARS * bar_ms - tol
            and p.position_ms + min_loop_ms <= limit_ms + tol
        ]
        if groove:
            b_phrase = next(
                (p for p in groove if loudness.level(p.position_ms) >= GROOVE_MIN_LEVEL),
                None,
            )
            confidence["B"] = 0.7 if b_phrase else 0.4
            if b_phrase is None:
                b_phrase = max(groove, key=lambda p: loudness.level(p.position_ms))
            positions["B"] = b_phrase.position_ms
            notes.append(f"B (Groove Loop): first section with energy, {b_phrase.label} at beat {b_phrase.beat_start}")
        else:
            for bars in (16, 8, 4):
                cand = bg.beat_to_ms(1 + bars * 4)
                if cand + min_loop_ms <= limit_ms + tol:
                    positions["B"] = cand
                    confidence["B"] = 0.4
                    notes.append(f"B (Groove Loop): no section before the Drop; using beat {1 + bars * 4}")
                    break
            else:
                confidence["B"] = 0.0
                notes.append("B (Groove Loop): no room before the Drop — skipped")

        def fit_b_loop(until_ms: float) -> None:
            """Halve B's loop until it ends by *until_ms*."""
            while loop_bars["B"] > 1 and positions["B"] + loop_bars["B"] * bar_ms > until_ms + tol:
                loop_bars["B"] //= 2

        if "B" in positions:
            fit_b_loop(limit_ms)

        # --- C: Vocal / Buildup (between B's loop and the Drop) ---
        # 1) The first clear vocal there, on the nearest phrase start within 4 bars.
        # 2) The last build-up (Up/Verse) phrase before the Drop.
        # 3) The breakdown before the Drop, or 8 bars before the Drop.
        if "B" in positions:
            c_from_ms = positions["B"] + loop_bars["B"] * bar_ms
        else:
            c_from_ms = positions["A"] + 4 * bar_ms
        between = [p for p in phrases if c_from_ms - tol <= p.position_ms < limit_ms - tol]

        for vocal_ms in self._vocal_starts(track):
            if not c_from_ms - bar_ms / 2 <= vocal_ms < limit_ms - 2 * bar_ms:
                continue
            near = min(between, key=lambda p: abs(p.position_ms - vocal_ms), default=None)
            if near and abs(near.position_ms - vocal_ms) < 4 * bar_ms:
                positions["C"] = near.position_ms
                where = f"{near.label} beat {near.beat_start}"
            else:
                # Start of the vocal's bar, counted back from the limit (the Drop)
                limit_beat = bg.ms_to_beat(limit_ms)
                beat = limit_beat - 4 * math.ceil((limit_beat - bg.ms_to_beat(vocal_ms)) / 4)
                positions["C"] = bg.beat_to_ms(beat)
                where = f"beat {beat}"
            confidence["C"] = 0.85
            notes.append(f"C (Vocal/Buildup): vocal at {vocal_ms / 1000:.1f}s, snapped to {where}")
            break

        if "C" not in positions:
            ups = [p for p in between if p.label in GROOVE_LABELS]
            lows = [sec for sec in sections
                    if sec.label in LOW_LABELS and c_from_ms - tol <= sec.position_ms < limit_ms - tol]
            if ups:
                # Without a Drop there is no build-up to aim for: take the first one.
                pick = ups[-1] if "D" in positions else ups[0]
                positions["C"] = pick.position_ms
                confidence["C"] = 0.5 if "D" in positions else 0.3
                notes.append(f"C (Vocal/Buildup): no vocal there, {pick.label} at beat {pick.beat_start}")
            elif lows and "D" in positions:
                positions["C"] = lows[-1].position_ms
                confidence["C"] = 0.4
                notes.append(f"C (Vocal/Buildup): breakdown before the Drop, beat {lows[-1].beat_start}")
            elif "D" in positions and limit_ms - 8 * bar_ms >= (
                positions.get("B", positions["A"]) + 4 * bar_ms - tol
            ):
                positions["C"] = limit_ms - 8 * bar_ms
                confidence["C"] = 0.3
                notes.append("C (Vocal/Buildup): no section there, 8 bars before the Drop")
                if "B" in positions:
                    fit_b_loop(positions["C"])
            else:
                confidence["C"] = 0.0
                notes.append("C (Vocal/Buildup): no room before the Drop — skipped")

        # --- E: Breakdown (first Down/Bridge after Drop) ---
        if "D" in positions:
            drop_ms = positions["D"]
            downs_after = [p for p in phrases if p.label in ("Down", "Bridge") and p.position_ms > drop_ms]
            if downs_after:
                breakdown_phrase = downs_after[0]
                positions["E"] = breakdown_phrase.position_ms
                confidence["E"] = 0.85
                notes.append(f"E (Breakdown): {breakdown_phrase.label} at beat {breakdown_phrase.beat_start}")
            else:
                # 1) A section after the Drop that sounds like a breakdown but is named
                #    differently. 2) The breakdown just before the Drop.
                quiet = None
                for i, p in enumerate(phrases):
                    if (p.position_ms > drop_ms and p.label in GROOVE_LABELS
                            and p.beat_length >= BREAKDOWN_MIN_BARS * 4 - 1
                            and any(q.label == "Chorus" for q in phrases[i + 1:])):
                        lv, bs = loudness.span(p.position_ms, p.position_ms + p.duration_ms)
                        if lv < WEAK_LEVEL and bs < WEAK_BASS:
                            quiet = p
                            break
                before = [sec for sec in sections
                          if sec.label in LOW_LABELS and sec.position_ms < drop_ms]
                if quiet:
                    positions["E"] = quiet.position_ms
                    confidence["E"] = 0.7
                    notes.append(f"E (Breakdown): quiet section after the Drop, beat {quiet.beat_start}")
                elif before:
                    positions["E"] = before[-1].position_ms
                    confidence["E"] = 0.6
                    notes.append(f"E (Breakdown): none after the Drop, using the one before it, beat {before[-1].beat_start}")
                else:
                    # Loud, but the bass drops out
                    no_bass = next((
                        p for i, p in enumerate(phrases)
                        if p.position_ms > drop_ms and p.label in GROOVE_LABELS
                        and p.beat_length >= BREAKDOWN_MIN_BARS * 4 - 1
                        and any(q.label == "Chorus" for q in phrases[i + 1:])
                        and loudness.bass(p.position_ms, p.position_ms + p.duration_ms) < WEAK_BASS
                    ), None)
                    if no_bass:
                        positions["E"] = no_bass.position_ms
                        confidence["E"] = 0.6
                        notes.append(f"E (Breakdown): the bass drops out at beat {no_bass.beat_start}")
                    else:
                        confidence["E"] = 0.0
                        notes.append("E (Breakdown): none found")
        else:
            downs = [p for p in phrases if p.label in ("Down", "Bridge")]
            if downs:
                positions["E"] = downs[0].position_ms
                confidence["E"] = 0.3
                notes.append(f"E (Breakdown): no Drop, using first Down at beat {downs[0].beat_start}")
            else:
                confidence["E"] = 0.0
                notes.append("E (Breakdown): no Down/Bridge found")

        if house and "D" in positions:
            low_ms, guess = house_breakdown(phrases, sections, positions["D"], loudness)
            positions.pop("E", None)
            if low_ms is None:
                confidence["E"] = 0.0
                notes.append("E (Breakdown): house, no breakdown or dip before a later drop")
            else:
                positions["E"] = low_ms
                confidence["E"] = 0.4 if guess else 0.85
                kind = "biggest dip" if guess else "first breakdown with a drop after it"
                notes.append(f"E (Breakdown): house, {kind}, beat {bg.ms_to_beat(low_ms)}")
                if guess:
                    warnings = warnings + [
                        "no real breakdown, E and F are at the biggest dip: check them by ear"]

        # --- F: Drop 2 (combined: phrase labels first, energy as backup) ---
        # 1) The first drop section (Chorus) after the Breakdown, or after the
        #    Drop if there is no Breakdown. Sections join repeated Chorus
        #    phrases, so this never lands in the second half of the first drop.
        # 2) If no drop is labeled there, the first energy recovery after the
        #    Drop (per-phrase average waveform height dips below 75% of the
        #    peak, then comes back above 85%).
        f_placed = False
        f_anchor_pad = max(
            (pad for pad in "DE" if pad in positions), key=lambda pad: positions[pad], default=None
        )
        if f_anchor_pad is not None:
            f_anchor_ms = positions[f_anchor_pad]
            later_drop = next(
                (sec for sec in sections if sec.label == "Chorus" and sec.position_ms > f_anchor_ms),
                None,
            )
            if later_drop is not None:
                positions["F"] = later_drop.position_ms
                confidence["F"] = 0.85 if f_anchor_pad == "E" else 0.7
                anchor_name = "Breakdown" if f_anchor_pad == "E" else "Drop"
                notes.append(
                    f"F (Drop 2): first Chorus after the {anchor_name}, beat {later_drop.beat_start}"
                )
                f_placed = True

        # An "Outro" at full power right after the breakdown is the second drop.
        if not f_placed and f_anchor_pad == "E" and loudness.bass_peak > 0:
            outro = next((sec for sec in sections if sec.label == "Outro"
                          and sec.position_ms > positions["E"]), None)
            if outro and outro.bars >= BREAKDOWN_MIN_BARS:
                lv, bs = loudness.span(outro.position_ms, min(outro.end_ms, loudness.end_ms))
                low_lv, low_bs = loudness.span(positions["E"], outro.position_ms)
                real_breakdown = low_lv < WEAK_LEVEL or low_bs < WEAK_BASS
                if real_breakdown and lv >= STRONG_LEVEL and bs >= STRONG_BASS:
                    positions["F"] = outro.position_ms
                    confidence["F"] = 0.6
                    notes.append(
                        f"F (Drop 2): the Outro after the breakdown is at full power, beat {outro.beat_start}"
                    )
                    f_placed = True

        if not f_placed and "D" in positions and track.waveform and phrases and track.duration_ms > 0:
            drop_ms = positions["D"]
            n_wf = len(track.waveform)
            phrase_energy: list[tuple[Phrase, float]] = []
            for p in phrases:
                i0 = int(n_wf * p.position_ms / track.duration_ms)
                i1 = int(n_wf * (p.position_ms + p.duration_ms) / track.duration_ms)
                if i1 > i0:
                    heights = [pt.height for pt in track.waveform[i0:i1]]
                    phrase_energy.append((p, sum(heights) / len(heights)))
                else:
                    phrase_energy.append((p, 0.0))

            peak_energy = max((e for _, e in phrase_energy), default=0)
            if peak_energy > 0:
                dip_threshold = peak_energy * 0.75
                recovery_threshold = peak_energy * 0.85
                dip_found = False
                for p, energy in phrase_energy:
                    if p.position_ms <= drop_ms:
                        continue
                    if p.label == "Outro":
                        break
                    if energy < dip_threshold:
                        dip_found = True
                    elif dip_found and energy >= recovery_threshold:
                        positions["F"] = p.position_ms
                        confidence["F"] = 0.5
                        notes.append(
                            f"F (Drop 2): no Chorus labeled after the "
                            f"{'Breakdown' if 'E' in positions else 'Drop'}; "
                            f"energy recovery at {p.label} beat {p.beat_start}"
                        )
                        f_placed = True
                        break

        if not f_placed:
            confidence["F"] = 0.0
            notes.append("F (Drop 2): no second drop found — skipped")

        if house and "D" in positions and not {"B", "C"} <= positions.keys():
            found = house_loop_and_vocal(
                positions["A"], positions["D"], bar_ms, self.loop_length_bars
            )
            if found.b_ms is not None and found.c_ms is not None:
                positions["B"], loop_bars["B"] = found.b_ms, found.b_bars
                positions["C"] = found.c_ms
                confidence["B"] = confidence["C"] = 0.4
                notes.append(
                    f"B/C: house, made room for both before the Drop, "
                    f"beats {bg.ms_to_beat(found.b_ms)} and {bg.ms_to_beat(found.c_ms)}"
                )
            if found.short:
                warnings = warnings + [
                    "very short intro before the drop, B and C are squeezed in: check them by ear"]

        # --- G: Outro (mix out), H: the last clean loop after it ---
        # The last full-energy spot with enough music left for a transition.
        # Rekordbox's Outro can be only the silence after the music, so it is
        # just one of the candidates.
        after_ms = max(positions[pad] for pad in "ADEF" if pad in positions)
        loop_ms = bg.bars_to_ms(self.loop_length_bars)
        spots: list[float] = []
        for p in phrases:
            spots.append(p.position_ms)
            if p.label != "Outro":
                k = MIX_OUT_STEP_BARS
                while k * 4 < p.beat_length:
                    spots.append(p.position_ms + k * bar_ms)
                    k += MIX_OUT_STEP_BARS
        spots = [
            ms for ms in spots
            if ms > after_ms + tol
            and loudness.end_ms - ms >= MIX_OUT_MIN_BARS * bar_ms - tol
            and loudness.level(ms) >= FULL_LEVEL
        ]
        outros = [p for p in phrases if p.label == "Outro"]
        if spots:
            positions["G"] = max(spots)
            confidence["G"] = 0.9
            notes.append(
                f"G (Outro): last full-energy section, beat {bg.ms_to_beat(positions['G'])}"
            )
        else:
            # Short ending: last 8-bar step after the last drop where the loop fits
            # (half the loop when the whole one never fits)
            for fit_ms in (loop_ms, loop_ms / 2):
                step = after_ms + 8 * bar_ms
                while step + fit_ms <= loudness.end_ms + bar_ms / 2:
                    positions["G"] = step
                    step += 8 * bar_ms
                if "G" in positions:
                    break
            if "G" in positions:
                confidence["G"] = 0.6
                notes.append(
                    f"G (Outro): short ending, last 8-bar step with room for the loop, "
                    f"beat {bg.ms_to_beat(positions['G'])}"
                )
            elif phrases:
                last = outros[0] if outros else phrases[-1]
                positions["G"] = last.position_ms
                confidence["G"] = 0.4
                notes.append(f"G (Outro): {last.label} at beat {last.beat_start}")
            else:
                confidence["G"] = 0.0
                notes.append("G (Outro): no phrases at all")
        if "G" in positions:
            # The last clean loop from G on: 8 bars, or half that when no 8 are clean
            positions["H"] = positions["G"]
            confidence["H"] = 0.4
            for bars in dict.fromkeys((self.loop_length_bars, max(1, self.loop_length_bars // 2))):
                clean = []
                ms = positions["G"]
                while ms + bars * bar_ms <= loudness.end_ms + bar_ms / 2:
                    if loudness.clean(ms, bars):
                        clean.append(ms)
                    ms += bars * bar_ms
                if clean:
                    positions["H"] = clean[-1]
                    loop_bars["H"] = bars
                    confidence["H"] = 0.8
                    break
            # Never loop past the end of the music
            while loop_bars["H"] > 1 and (
                positions["H"] + loop_bars["H"] * bar_ms > loudness.end_ms + bar_ms / 2
            ):
                loop_bars["H"] //= 2
            where = "same place as G" if positions["H"] == positions["G"] else (
                f"last clean {loop_bars['H']} bars, beat {bg.ms_to_beat(positions['H'])}"
            )
            notes.append(f"H (Outro Loop): {where}")
        else:
            confidence["H"] = 0.0
            notes.append("H (Outro Loop): no Outro to anchor from")

        # --- Hot cues ---
        for slot in self.cue_system:
            pad = slot.pad
            if pad not in positions:
                continue
            pos_ms = positions[pad]
            loop_end = None
            if slot.is_loop:
                loop_end = pos_ms + bg.bars_to_ms(loop_bars.get(pad, self.loop_length_bars))
            hot_cues.append(CuePoint(
                kind=slot.kind,
                position_ms=pos_ms,
                loop_end_ms=loop_end,
                color_table_index=slot.hot_cue_color_table_index,
                color=slot.hot_cue_color,
                comment=slot.hot_cue_label,
            ))

        memory_cues = self._memory_cues(track, positions, sections)

        return CueProposal(
            track=track,
            hot_cues=hot_cues,
            memory_cues=memory_cues,
            confidence=confidence,
            notes=notes,
            warnings=warnings,
            phrases=phrases,
        )

    def _propose_songs(self, track: Track) -> CueProposal:
        found = propose_songs(
            track, self.loop_length_bars, self.memory_offset_bars,
            {role: self.settings.memory_color_code(role) for role in MEMORY_ROLES},
            self.style, self.settings.max_memory_cues,
        )
        hot_cues = [
            CuePoint(
                kind=slot.kind,
                position_ms=found.positions[slot.pad],
                loop_end_ms=(
                    found.positions[slot.pad]
                    + track.beat_grid.bars_to_ms(found.loop_bars[slot.pad])
                    if slot.is_loop else None
                ),
                color_table_index=slot.hot_cue_color_table_index,
                color=slot.hot_cue_color,
                comment=PAD_NAMES[self.style][slot.pad],
            )
            for slot in self.cue_system if slot.pad in found.positions
        ]
        return CueProposal(
            track=track, hot_cues=hot_cues, memory_cues=found.memory_cues,
            confidence=found.confidence, notes=found.notes, warnings=found.warnings,
            phrases=found.phrases,
        )

    @staticmethod
    def _vocal_starts(track: Track) -> list[float]:
        """Start (ms) of every clear vocal of at least 2 seconds."""
        vt = track.vocal_track or []
        frame_ms = 1024 / 22050 * 1000  # ~46.4ms per PVDI frame
        min_frames = int(2000 / frame_ms)
        starts, i = [], 0
        while i < len(vt):
            if vt[i] < 3:  # wait for strong vocal confidence
                i += 1
                continue
            start = i
            while i < len(vt) and vt[i] > 0:
                i += 1
            if i - start >= min_frames:
                starts.append(start * frame_ms)
        return starts

    def _memory_cues(
        self, track: Track, positions: dict[str, float], sections: list[Section]
    ) -> list[CuePoint]:
        """Generate memory cues: mix points, events, warnings, phrase changes, fills.

        Every candidate gets a role (which decides its color) and a priority.
        Candidates within merge_within_bars of a higher-priority cue are dropped
        (aqua cues also within WARNING_CLEARS_BARS of a warning),
        then the list is capped to max_memory_cues (lowest priority dropped first).
        """
        bg = track.beat_grid
        st = self.settings
        first_beat_ms = bg.beat_to_ms(1)
        # (position_ms, priority, role, comment, anchor_pad, offset_bars)
        cands: list[tuple[float, int, str, str, str | None, int]] = []

        # Mix points and events on hot cues (they follow the hot cue in review)
        hot_events = (
            ("A", "mix_point", "Start"),
            ("D", "drop", "Drop"),
            ("E", "breakdown", "Breakdown"),
            ("F", "drop", "Drop 2"),
            ("G", "mix_point", "Outro"),
        )
        for pad, role, comment in hot_events:
            if pad in positions:
                cands.append((positions[pad], PRIO_HOT_EVENT, role, comment, pad, 0))

        # Warnings N bars before drop, breakdown, drop 2 and outro.
        # A warning that would fall before the first beat is left out.
        warn = self.memory_offset_bars
        for pad, comment in (("D", "Drop"), ("E", "Breakdown"), ("F", "Drop 2"), ("G", "Outro")):
            if pad not in positions:
                continue
            target_beat = bg.ms_to_beat(positions[pad])
            # Counted from the target, not rounded to bars from beat 1: a track can
            # open with a partial bar.
            warn_beat = target_beat - warn * 4
            if warn_beat < 1:
                continue
            warn_ms = bg.beat_to_ms(warn_beat)
            if warn_ms < first_beat_ms:
                continue
            cands.append((warn_ms, PRIO_WARNING, "warning", f"{comment} in {warn}", pad, warn))

        # Section starts (repeated labels joined, a breakdown lasts until the next
        # drop). Nothing after the mix-out point.
        mix_out_ms = positions.get("G", track.duration_ms)
        for sec in _merge_breakdowns(sections):
            if sec.position_ms >= mix_out_ms:
                continue
            role, prio, comment = _section_role(sec.label)
            cands.append((sec.position_ms, prio, role, comment, None, 0))

            # Fill-in markers inside long sections
            fill = st.fill_every_bars
            if fill > 0:
                k = fill
                while k < sec.bars - 4:  # no marker right before the next section
                    beat = sec.beat_start + k * 4
                    if bg.beat_to_ms(beat) >= mix_out_ms:
                        break
                    cands.append((bg.beat_to_ms(beat), PRIO_FILL, "structure",
                                  f"{sec.label} +{k}", None, 0))
                    k += fill

        # Merge: keep the highest priority (anchored first on ties)
        merge_ms = bg.bars_to_ms(st.merge_within_bars) if st.merge_within_bars > 0 else 1.0
        clear_ms = bg.bars_to_ms(WARNING_CLEARS_BARS)
        cands.sort(key=lambda c: (-c[1], c[4] is None, c[0]))
        kept: list[tuple[float, int, str, str, str | None, int]] = []
        for c in cands:
            if c[0] < first_beat_ms - 1 or c[0] >= track.duration_ms > 0:
                continue
            if any(abs(c[0] - k[0]) < merge_ms - 1 for k in kept):
                continue
            # Warnings win over aqua cues from further away, and nothing aqua sits
            # between a warning and its target
            if c[2] == "structure" and any(
                k[2] == "warning"
                and -clear_ms + 1 < c[0] - k[0] < max(clear_ms, bg.bars_to_ms(k[5])) - 1
                for k in kept
            ):
                continue
            kept.append(c)

        # Cap (kept is already in priority order)
        if st.max_memory_cues > 0:
            kept = kept[: st.max_memory_cues]

        kept.sort(key=lambda c: c[0])
        return [
            CuePoint(
                kind=0,
                position_ms=pos,
                loop_end_ms=None,
                color_table_index=None,
                color=st.memory_color_code(role),
                comment=comment,
                role=role,
                anchor=anchor,
                offset_bars=offset,
            )
            for pos, _prio, role, comment, anchor, offset in kept
        ]
