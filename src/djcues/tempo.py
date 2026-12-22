"""Songs whose tempo changes: straighten them for the rules, then map the cues back.

The rules in strategy.py, house.py and songs.py count bars of one fixed length.
For a grid that changes tempo, *straighten* makes a copy of the track where every
beat is equally long (phrases, waveform and vocals are stretched along), and
*to_real_time* moves the finished cues back to rekordbox's own beats.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import replace

from djcues.models import BeatGrid, CueProposal, Track


def _interpolate(x: float, xs: list[float], ys: list[float]) -> float:
    """y at *x* on the line through the points; real speed outside them."""
    if x <= xs[0]:
        return ys[0] + (x - xs[0])
    if x >= xs[-1]:
        return ys[-1] + (x - xs[-1])
    i = bisect_right(xs, x) - 1
    return ys[i] + (x - xs[i]) * (ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i])


def _even_beats(grid: BeatGrid) -> tuple[BeatGrid, list[float]]:
    even = BeatGrid(first_beat_ms=grid.first_beat_ms, bpm=grid.bpm)
    return even, [even.beat_to_ms(i + 1) for i in range(len(grid.beats_ms))]


def straighten(track: Track) -> Track:
    """A copy of the track with every beat equally long."""
    real = track.beat_grid.beats_ms
    grid, even = _even_beats(track.beat_grid)
    duration = _interpolate(track.duration_ms, real, even)

    def picks(count: int, total_out: float, total_in: float, size: int) -> list[int]:
        """For *count* evenly spaced points of the copy: which original point to use."""
        return [
            min(size - 1, max(0, int(
                _interpolate((i + 0.5) * total_out / count, even, real) * size / total_in)))
            for i in range(count)
        ]

    waveform, detail, vocal = track.waveform, track.waveform_detail, track.vocal_track
    stretch = duration / track.duration_ms if track.duration_ms > 0 else 1.0
    if waveform and track.duration_ms > 0:
        size = len(waveform)
        waveform = [waveform[i] for i in picks(size, duration, track.duration_ms, size)]
    if detail is not None and len(detail[0]):
        size = len(detail[0])
        span = size / 0.15  # 150 points a second
        count = max(1, round(size * stretch))
        idx = picks(count, count / 0.15, span, size)
        detail = (detail[0][idx], detail[1][idx])
    if vocal:
        frame = 1024 / 22050 * 1000
        size = len(vocal)
        count = max(1, round(size * stretch))
        vocal = [vocal[i] for i in picks(count, count * frame, size * frame, size)]
    phrases = [
        replace(p, position_ms=grid.beat_to_ms(p.beat_start),
                duration_ms=grid.beat_to_ms(p.beat_end) - grid.beat_to_ms(p.beat_start))
        for p in track.phrases
    ]
    return replace(track, beat_grid=grid, duration_ms=duration, phrases=phrases,
                   waveform=waveform, waveform_detail=detail, vocal_track=vocal)


def to_real_time(proposal: CueProposal, track: Track) -> CueProposal:
    """The proposal for a straightened copy, moved to *track*'s own beats."""
    real = track.beat_grid.beats_ms
    _, even = _even_beats(track.beat_grid)

    def at(ms: float | None) -> float | None:
        return None if ms is None else _interpolate(ms, even, real)

    def move(cues):
        return [replace(c, position_ms=at(c.position_ms), loop_end_ms=at(c.loop_end_ms))
                for c in cues]

    phrases = [
        replace(p, position_ms=at(p.position_ms),
                duration_ms=at(p.position_ms + p.duration_ms) - at(p.position_ms))
        for p in proposal.phrases
    ]
    return replace(proposal, track=track, hot_cues=move(proposal.hot_cues),
                   memory_cues=move(proposal.memory_cues), phrases=phrases,
                   notes=proposal.notes + ["The tempo changes in this song: cues follow "
                                           "rekordbox's beat grid"])
