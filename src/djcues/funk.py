"""Baile funk: finds where the beat drops in, cuts out and comes back.

Many of these songs repeat one block from start to end, so looking for hooks
(songs.py) says little. The beat itself is clear: loud with bass, or gone while
the MC goes on alone. Bars are indexes from the first downbeat, as in songs.py.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

BEAT_POWER = 0.52  # average of loudness and bass; a loud bar without bass is no beat
MIN_CUT_BARS = 3  # shorter gaps are fills
MIN_BEAT_BARS = 4
LEAD_BARS = 8  # C starts at most this long before the beat
LATEST_RETURN = 0.85  # a beat coming back after this share of the song is its ending


@dataclass
class Beats:
    drops: list[tuple[int, int]]  # (start, end) of every part with the beat, after a cut
    cuts: list[tuple[int, int]]  # parts without it that have a beat after them
    first: int  # which drop is D; the next one is F
    lead: int | None  # C: the MC alone before D


def beat_power(bars) -> np.ndarray:
    """Average of loudness and bass, per bar."""
    return (np.minimum(bars.level, 1) + np.minimum(bars.bass, 1))[:bars.end] / 2


def beat_parts(bars, borders: set[int], u: int) -> tuple[list, list]:
    """(drops, cuts): every part with the beat, and the part without it just before."""
    power = beat_power(bars)
    runs: list[list[int]] = []  # [has beat, start, end]
    for i, on in enumerate(power > BEAT_POWER):
        if runs and runs[-1][0] == on:
            runs[-1][2] = i + 1
        else:
            runs.append([bool(on), i, i + 1])

    def absorb(kind: bool, shortest: int) -> None:
        for r in runs:
            if r[0] == kind and r[2] - r[1] < shortest:
                r[0] = not kind
        merged: list[list[int]] = []
        for r in runs:
            if merged and merged[-1][0] == r[0]:
                merged[-1][2] = r[2]
            else:
                merged.append(r)
        runs[:] = merged

    absorb(False, MIN_CUT_BARS * u)
    absorb(True, MIN_BEAT_BARS * u)

    drops, cuts = [], []
    for before, beat in zip(runs, runs[1:]):
        if before[0]:
            continue
        # A pickup can make the bar before the beat loud too
        start = beat[1] + 1 if beat[1] not in borders and beat[1] + 1 in borders else beat[1]
        cut = next((b for b in (before[1], before[1] - 1, before[1] + 1) if b in borders), before[1])
        cuts.append((max(0, cut), start))
        drops.append((start, beat[2]))
    return drops, cuts


def find_beats(bars, borders: set[int]) -> Beats | None:
    """The beat's structure, or None when it hardly ever cuts out."""
    u, end = bars.unit, bars.end
    drops, cuts = beat_parts(bars, borders, u)

    def lead(i: int) -> int | None:
        cut, start = cuts[i]
        earliest = max(cut, start - LEAD_BARS * u - 1)
        found = [b for b in sorted(borders) if max(1, earliest) <= b <= start - 2]
        at = found[0] if found else max(cut, start - LEAD_BARS * u)
        if at == 0:  # that is pad A
            at = start - 4 * u
        return at if at > 0 and bars.vocal(at, start) >= 0.5 else None

    usable = [i for i in range(len(drops) - 1) if drops[i + 1][0] < LATEST_RETURN * end]
    if not usable:
        return None
    first = next((i for i in usable if lead(i) is not None), usable[0])
    return Beats(drops, cuts, first, lead(first))
