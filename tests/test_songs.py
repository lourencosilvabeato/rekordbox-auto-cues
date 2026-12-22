"""Tests for the hiphop, pop, funk and kizomba styles (songs.py, funk.py)."""

from __future__ import annotations

import numpy as np
import pytest

from djcues.models import BeatGrid, Phrase, Track, WaveformPoint
from djcues.review import create_session
from djcues.settings import Settings
from djcues.strategy import CueStrategy
from djcues.writer import build_cue_rows

LOUD, QUIET, SILENT = (1.0, 6), (0.3, 0), (0.02, 0)


def song(raw, end_bar, sounds, patterns=None, bpm=120.0, first_beat=1, tail_bars=0):
    """raw = [(start_bar, label)]; sounds = [(start_bar, (height, bass))];
    patterns = [(start_bar, seed)]: bars with the same seed and distance look the same."""
    bg = BeatGrid(first_beat_ms=0.0, bpm=bpm)
    beat = lambda b: first_beat + 4 * (b - 1)
    phrases = []
    for i, (start, label) in enumerate(raw):
        nxt = raw[i + 1][0] if i + 1 < len(raw) else end_bar
        a, b = beat(start), beat(nxt)
        phrases.append(Phrase(beat_start=a, beat_end=b, kind=0, label=label,
                              position_ms=bg.beat_to_ms(a),
                              duration_ms=bg.beat_to_ms(b) - bg.beat_to_ms(a)))
    total = bg.beat_to_ms(beat(end_bar + tail_bars)) + 100
    n = int(total * 0.15)
    at = (np.arange(n) / 0.15 - bg.beat_to_ms(first_beat)) / bg.bars_to_ms(1) + 1
    h, red = np.zeros(n), np.zeros(n)
    for start, (height, bass) in sounds:
        h[at >= start], red[at >= start] = height, bass
    h[at >= end_bar] = 0.0
    for i, (start, seed) in enumerate(patterns or []):
        stop = patterns[i + 1][0] if i + 1 < len(patterns) else end_bar
        shape = np.random.default_rng(seed).uniform(0.6, 1.0, 32 * 64)
        mask = (at >= start) & (at < stop)
        h[mask] *= shape[np.minimum(((at[mask] - start) * 32).astype(int), len(shape) - 1)]
    colors = np.c_[red, np.full(n, 3), np.full(n, 3)]
    step = max(1, n // 4000)
    wf = [WaveformPoint(float(h[i]), int(red[i]), 3, 3) for i in range(0, n, step)]
    return Track(id=7, title="T", artist="A", bpm=bpm, duration_ms=total, analysis_path="",
                 cues=[], phrases=phrases, beat_grid=bg, waveform=wf,
                 waveform_detail=(h, colors))


def bars(t, style="hiphop", **kw):
    p = CueStrategy(settings=Settings(), style=style, **kw).propose(t)
    kinds = dict(zip((1, 2, 3, 5, 6, 7, 8, 9), "ABCDEFGH"))
    first = (t.phrases[1].beat_start - 1) % 4
    return {kinds[c.kind]: (t.beat_grid.ms_to_beat(c.position_ms) - 1 - first) / 4 + 1
            for c in p.hot_cues}, p


def cue(p, pad):
    kinds = {"A": 1, "B": 2, "C": 3, "D": 5, "E": 6, "F": 7, "G": 8, "H": 9}
    return next((c for c in p.hot_cues if c.kind == kinds[pad]), None)


# Rekordbox only names the last hook (bar 61); it is the same as bars 17 and 41
MISSED = [(1, "Intro"), (9, "Up"), (17, "Up"), (25, "Down"), (41, "Up"), (49, "Up"),
          (61, "Chorus"), (69, "Up"), (75, "Chorus"), (99, "Outro")]
MISSED_SOUND = [(1, QUIET), (9, LOUD), (69, QUIET), (75, LOUD)]
MISSED_PATTERN = [(1, 1), (9, 2), (17, 9), (25, 3), (41, 9), (49, 4), (61, 9), (69, 5), (75, 6)]


def test_hooks_rekordbox_missed_are_found_by_their_repeat():
    b, p = bars(song(MISSED, 107, MISSED_SOUND, MISSED_PATTERN))
    assert (b["C"], b["D"], b["F"], b["E"]) == (9, 17, 41, 25)  # E: rekordbox's Down, even if it is loud
    assert b["G"] == b["H"] == 99
    assert not p.warnings


def test_memory_cues():
    t = song(MISSED, 107, MISSED_SOUND, MISSED_PATTERN)
    _, p = bars(t)
    at = {t.beat_grid.ms_to_beat(c.position_ms) // 4 + 1: c for c in p.memory_cues}
    assert [at[b].comment for b in (17, 41, 61)] == ["Peak 1", "Peak 2", "Peak 3"]
    assert [at[b].comment for b in (13, 37, 57, 95)] == ["Peak in 4"] * 3 + ["Outro in 4"]
    assert at[69].role == "breakdown" and 65 not in at  # no warning before a break
    assert not any("+" in c.comment for c in p.memory_cues)  # no 32-bar markers
    assert (at[13].anchor, at[13].offset_bars) == ("D", 4)


def test_same_beat_is_not_the_same_hook():
    """A verse over the hook's beat, called Chorus by rekordbox, is not a copy."""
    raw = [(1, "Intro"), (9, "Chorus"), (17, "Up"), (25, "Chorus"), (41, "Up"), (49, "Chorus"),
           (57, "Outro")]
    t = song(raw, 65, [(1, QUIET), (9, LOUD), (17, QUIET), (25, LOUD), (41, QUIET), (49, LOUD)],
             [(1, 1), (9, 9), (17, 2), (25, 3), (41, 4), (49, 9), (57, 5)])
    b, p = bars(t)
    assert any(n.endswith("at bars 9, 49") for n in p.notes)
    # C the opening hook, D the beat coming back, E it cuts out, F the hook again
    assert [b[x] for x in "CDEF"] == [9, 25, 41, 49]


def test_opening_hook_leaves_d_for_the_hook_after_the_verse():
    raw = [(1, "Intro"), (9, "Chorus"), (17, "Up"), (33, "Chorus"), (41, "Down"), (49, "Chorus"),
           (57, "Outro")]
    t = song(raw, 69, [(1, QUIET), (9, LOUD), (41, QUIET), (49, LOUD)],
             [(1, 1), (9, 9), (17, 2), (33, 9), (41, 3), (49, 9), (57, 4)])
    b, p = bars(t)
    assert [b[x] for x in "ABCDEFG"] == [1, 1, 9, 33, 41, 49, 57]
    at = {t.beat_grid.ms_to_beat(c.position_ms) // 4 + 1: c for c in p.memory_cues}
    assert [at[x].comment for x in (9, 33, 49)] == ["Opening peak", "Peak 1", "Peak 2"]
    assert (at[9].role, at[9].anchor, at[33].anchor) == ("drop", "C", "D")
    assert bars(t, "pop")[0] == b


def test_quiet_singing_before_the_first_hook_is_the_verse():
    """Baile funk: the MC alone, then the beat. D stays on the first hook."""
    raw = [(1, "Intro"), (9, "Up"), (17, "Chorus"), (25, "Up"), (41, "Chorus"), (49, "Outro")]
    t = song(raw, 61, [(1, QUIET), (17, LOUD)],
             [(1, 1), (9, 2), (17, 9), (25, 3), (41, 9), (49, 4)])
    b, _ = bars(t)
    assert (b["C"], b["D"], b["F"]) == (9, 17, 41)


def test_hooks_without_a_verse_after_them_keep_d():
    raw = [(1, "Intro"), (9, "Chorus"), (17, "Up"), (25, "Outro")]
    t = song(raw, 37, [(1, QUIET), (9, LOUD)], [(b, b) for b, _ in raw])
    b, _ = bars(t)
    assert b["D"] == 9 and "C" not in b


@pytest.mark.parametrize("outro,end,expected", [
    (LOUD, 65, 57),   # loud and long enough
    (QUIET, 65, 49),  # quiet: the last part with energy
    (LOUD, 61, 49),   # loud, but only 4 bars left
])
def test_outro_cues_keep_energy_to_mix_over(outro, end, expected):
    raw = [(1, "Intro"), (9, "Up"), (17, "Chorus"), (25, "Up"), (41, "Chorus"), (49, "Up"),
           (57, "Outro")]
    t = song(raw, end, [(1, LOUD), (57, outro)], [(b, b) for b, _ in raw])
    b, _ = bars(t)
    assert b["G"] == b["H"] == expected


def test_pasted_song_uses_rekordbox_names():
    raw = [(1, "Intro"), (9, "Up"), (17, "Chorus"), (25, "Up"), (37, "Up"), (45, "Up"),
           (53, "Chorus"), (61, "Up"), (73, "Outro")]
    t = song(raw, 81, [(1, LOUD)], [(1, 9), (37, 9), (73, 9)])
    b, p = bars(t)
    assert (b["D"], b["F"]) == (17, 53)
    assert any("one block repeats" in w for w in p.warnings)


def test_no_repeat_is_marked_check():
    raw = [(1, "Intro"), (9, "Up"), (17, "Chorus"), (25, "Up"), (41, "Chorus"), (49, "Outro")]
    t = song(raw, 57, [(1, LOUD)], [(b, b) for b, _ in raw])
    b, p = bars(t)
    assert (b["D"], b["F"]) == (17, 41)
    assert any("no part repeats" in w for w in p.warnings)


def test_quiet_repeat_is_not_a_hook():
    """An intro that comes back as the ending is no hook."""
    raw = [(1, "Intro"), (5, "Up"), (17, "Chorus"), (33, "Up"), (49, "Up"), (61, "Outro")]
    t = song(raw, 69, [(1, QUIET), (17, LOUD), (49, QUIET)],
             [(1, 9), (17, 2), (33, 3), (49, 9), (61, 4)])
    assert bars(t)[0]["D"] == 17


def test_quieter_loop_is_not_a_hook():
    """A verse loop that repeats exactly, well below the choruses."""
    raw = [(1, "Intro"), (5, "Up"), (17, "Chorus"), (33, "Up"), (49, "Chorus"), (65, "Outro")]
    t = song(raw, 73, [(1, (0.7, 4)), (17, LOUD), (33, (0.7, 4)), (49, LOUD)],
             [(1, 1), (5, 9), (17, 2), (33, 9), (49, 3), (65, 4)])
    b, _ = bars(t)
    assert (b["D"], b["F"]) == (17, 49)


def test_silent_outro_and_opening():
    raw = [(1, "Intro"), (5, "Up"), (17, "Chorus"), (33, "Up"), (41, "Chorus"), (49, "Up"),
           (57, "Outro")]
    t = song(raw, 77, [(1, SILENT), (5, LOUD), (57, SILENT)], [(b, b) for b, _ in raw])
    b, p = bars(t)
    assert b["B"] == 5
    assert b["G"] == b["H"] == 49
    assert cue(p, "H").loop_end_ms <= t.beat_grid.bars_to_ms(56) + 1


def test_double_speed_songs_get_double_lengths():
    raw = [(1, "Intro"), (17, "Up"), (33, "Chorus"), (65, "Up"), (97, "Chorus"), (129, "Outro")]
    t = song(raw, 145, [(1, LOUD)], [(1, 1), (17, 2), (33, 9), (65, 3), (97, 9), (129, 4)],
             bpm=180.0)
    b, p = bars(t)
    assert (b["D"], b["F"]) == (33, 97)
    loop = cue(p, "H")
    assert loop.loop_end_ms - loop.position_ms == pytest.approx(t.beat_grid.bars_to_ms(8))
    warn = next(c for c in p.memory_cues if c.anchor == "D" and c.role == "warning")
    assert warn.offset_bars == 8


def test_loops_start_on_a_downbeat():
    """The grid opens on beat 3: A stays on beat 1, B waits for the bar."""
    raw = [(1, "Intro"), (9, "Up"), (17, "Chorus"), (33, "Outro")]
    t = song(raw, 41, [(1, LOUD)], first_beat=3)
    _, p = bars(t)
    assert t.beat_grid.ms_to_beat(cue(p, "A").position_ms) == 1
    assert t.beat_grid.ms_to_beat(cue(p, "B").position_ms) == 3


def test_options_and_missing_data():
    t = song(MISSED, 107, MISSED_SOUND, MISSED_PATTERN)
    _, p = bars(t, loop_length_bars=2, memory_offset_bars=8)
    loop = cue(p, "B")
    assert loop.loop_end_ms - loop.position_ms == pytest.approx(t.beat_grid.bars_to_ms(2))
    assert any(c.comment == "Peak in 8" for c in p.memory_cues)
    t.waveform = t.waveform_detail = None
    assert bars(t)[0]["D"] == 61
    t.phrases = []
    p = CueStrategy(settings=Settings(), style="hiphop").propose(t)
    assert [c.kind for c in p.hot_cues] == [1]


def test_pad_names_reach_rekordbox():
    t = song(MISSED, 107, MISSED_SOUND, MISSED_PATTERN)
    for style, name in (("hiphop", "Peak 1"), ("funk", "Beat Drop"), ("techno", "Drop")):
        p = CueStrategy(settings=Settings(), style=style).propose(t)
        cues = create_session("x", 1, [(t, p)])["tracks"]["7"]["cues"]
        assert ("comment" in cues["D"]) == (style != "techno")
        for c in cues.values():
            c["status"] = "accepted"
        rows = build_cue_rows(cues, {})[0]
        assert next(r for r in rows if r["Kind"] == 5)["Comment"] == name


# Baile funk: the beat drops in at 17, cuts at 25, is back at 33, cuts at 57, back at 65
FUNK = [(1, "Intro"), (9, "Up"), (17, "Up"), (25, "Chorus"), (33, "Up"), (57, "Down"),
        (65, "Up"), (81, "Outro")]
FUNK_SOUND = [(1, QUIET), (17, LOUD), (25, QUIET), (33, LOUD), (57, QUIET), (65, LOUD)]


def test_funk_follows_the_beat_not_the_names():
    b, p = bars(song(FUNK, 97, FUNK_SOUND), "funk")
    assert [b[x] for x in "ABCDEFGH"] == [1, 1, 9, 17, 25, 33, 81, 81]
    assert not p.warnings
    assert cue(p, "F").comment == "Beat Back"


def test_funk_loud_part_without_bass_is_a_cut():
    sound = [(1, QUIET), (17, LOUD), (25, (0.9, 0)), (33, LOUD)]
    b, _ = bars(song(FUNK, 97, sound), "funk")
    assert (b["D"], b["E"], b["F"]) == (17, 25, 33)


def test_funk_beat_at_the_start_waits_for_the_mc():
    """The song opens with the beat: D is the drop after the MC alone."""
    sound = [(1, LOUD), (9, QUIET), (17, LOUD), (25, QUIET), (33, LOUD)]
    b, _ = bars(song(FUNK, 97, sound), "funk")
    assert (b["C"], b["D"], b["E"], b["F"]) == (9, 17, 25, 33)


def test_funk_short_gaps_are_fills_and_flat_songs_are_marked():
    sound = [(1, LOUD), (24, QUIET), (25, LOUD), (32, QUIET), (33, LOUD)]
    b, p = bars(song(FUNK, 97, sound), "funk")
    assert "D" in b  # from the hook rules
    assert any("never clearly cuts out" in w for w in p.warnings)


def test_kizomba_loops_are_longer():
    t = song(MISSED, 107, MISSED_SOUND, MISSED_PATTERN)
    for style, length in (("hiphop", 4), ("kizomba", 8)):
        loop = cue(bars(t, style)[1], "H")
        assert loop.loop_end_ms - loop.position_ms == pytest.approx(t.beat_grid.bars_to_ms(length))


def test_loud_come_down_after_the_hook_is_the_breakdown():
    """Like Firework: rekordbox marks a Down that is almost as loud as the hook."""
    raw = [(1, "Intro"), (5, "Up"), (21, "Up"), (37, "Chorus"), (45, "Down"), (61, "Up"),
           (69, "Chorus"), (77, "Up"), (101, "Outro")]
    t = song(raw, 117, [(1, QUIET), (5, (0.8, 4)), (21, (0.8, 0)), (37, LOUD), (45, (0.9, 5)),
                        (61, (0.9, 0)), (69, LOUD)],
             [(1, 1), (5, 2), (21, 3), (37, 9), (45, 4), (61, 5), (69, 9), (77, 6), (101, 7)])
    b, _ = bars(t)
    assert [b[x] for x in "CDEF"] == [5, 37, 45, 69]


def test_quiet_ending_after_the_outro_cue_is_no_breakdown():
    raw = [(1, "Intro"), (5, "Chorus"), (13, "Chorus"), (21, "Up"), (25, "Outro")]
    t = song(raw, 32, [(1, SILENT), (5, LOUD), (21, QUIET)], [(b, b) for b, _ in raw])
    b, _ = bars(t)
    assert "E" not in b


def test_kizomba_loops_are_not_doubled_at_double_speed():
    raw = [(1, "Intro"), (17, "Up"), (33, "Chorus"), (65, "Up"), (97, "Chorus"), (129, "Outro")]
    t = song(raw, 161, [(1, LOUD)], [(1, 1), (17, 2), (33, 9), (65, 3), (97, 9), (129, 4)],
             bpm=180.0)
    loop = cue(bars(t, "kizomba")[1], "H")
    assert loop.loop_end_ms - loop.position_ms == pytest.approx(t.beat_grid.bars_to_ms(8))


@pytest.mark.parametrize("style", ["hiphop", "pop", "funk", "kizomba"])
def test_max_memory_cues_keeps_the_most_important(style):
    t = song(MISSED, 107, MISSED_SOUND, MISSED_PATTERN)

    def memory(limit):
        p = CueStrategy(settings=Settings(max_memory_cues=limit), style=style).propose(t)
        return [(c.position_ms, c.comment, c.role) for c in p.memory_cues]

    every = memory(0)
    assert len(every) > 5
    assert memory(len(every)) == every
    capped = memory(5)
    assert len(capped) == 5
    assert capped == [c for c in every if c in capped]  # still in song order
    assert {"Start", "Outro"} <= {c[1] for c in capped}
    assert not any(c[2] in ("warning", "structure") for c in capped)  # these go first
