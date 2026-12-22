"""Tests for the house style (house.py)."""

from __future__ import annotations

import pytest
from click.testing import CliRunner

from djcues.cli import cli
from djcues.models import WaveformPoint
from djcues.settings import Settings
from djcues.strategy import CueStrategy
from tests.test_memory_cues import BG, bar, hot, make_track

FULL, QUIET, THIN = (1.0, 7), (0.3, 0), (0.95, 0)


def track(raw, end_bar, sound):
    """sound = [(start_bar, (height, bass)), ...]"""
    t = make_track(raw, end_bar)
    wf = []
    n = 4000
    for i in range(n):
        at = i / n * t.duration_ms / BG.bars_to_ms(1) + 1
        h, red = next((s for b, s in reversed(sound) if b <= at), (0.0, 0))
        if at >= end_bar:
            h, red = 0.0, 0
        wf.append(WaveformPoint(height=h, red=red, green=3, blue=3))
    t.waveform = wf
    return t


def bars(t, style="house"):
    p = CueStrategy(settings=Settings(), style=style).propose(t)
    out = {}
    for pad in "ABCDEFGH":
        c = hot(p, pad)
        out[pad] = None if c is None else (BG.ms_to_beat(c.position_ms) - 1) / 4 + 1
    return out, p


# Like "Lauren": groove from bar 9, bassless "Up" as the breakdown
EARLY = [(1, "Intro"), (9, "Chorus"), (57, "Up"), (65, "Chorus"), (97, "Outro")]
EARLY_SOUND = [(1, QUIET), (9, FULL), (57, QUIET), (65, FULL)]


def test_early_drop_and_unnamed_breakdown():
    b, p = bars(track(EARLY, 113, EARLY_SOUND))
    assert (b["D"], b["E"], b["F"]) == (9, 57, 65)
    assert (b["B"], b["C"]) == (1, 5)
    assert any("short intro" in w for w in p.warnings)


@pytest.mark.parametrize("drop", [5, 6, 7, 9, 11, 14, 17, 25])
def test_b_and_c_always_come_before_the_drop(drop):
    raw = [(1, "Intro"), (drop, "Chorus"), (57, "Up"), (65, "Chorus"), (97, "Outro")]
    b, p = bars(track(raw, 113, [(1, QUIET), (drop, FULL), (57, QUIET), (65, FULL)]))
    assert b["D"] == drop
    assert b["B"] < b["C"] < b["D"]
    loop = hot(p, "B")
    assert loop.loop_end_ms <= hot(p, "C").position_ms + 1


def test_techno_is_the_default_and_keeps_its_rules():
    t = track(EARLY, 113, EARLY_SOUND)
    assert bars(t, "techno")[0]["D"] == 65
    default = CueStrategy(settings=Settings()).propose(t)
    assert default.hot_cues == bars(t, "techno")[1].hot_cues


def test_b_moves_earlier_to_make_room_for_c():
    raw = [(1, "Intro"), (17, "Up"), (25, "Chorus"), (57, "Down"), (73, "Chorus"), (105, "Outro")]
    t = track(raw, 121, [(1, (0.6, 1)), (25, FULL), (57, QUIET), (73, FULL)])
    assert bars(t, "techno")[0]["C"] is None
    b, _ = bars(t)
    assert (b["B"], b["C"], b["D"]) == (9, 17, 25)


def test_loud_part_without_bass_is_a_breakdown_only_when_long():
    raw = [(1, "Intro"), (33, "Chorus"), (49, "Up"), (53, "Chorus"), (65, "Up"), (81, "Chorus"),
           (113, "Outro")]
    t = track(raw, 129, [(1, QUIET), (33, FULL), (49, THIN), (53, FULL), (65, THIN), (81, FULL)])
    b, _ = bars(t)
    assert (b["D"], b["E"], b["F"]) == (33, 65, 81)


def test_ending_is_not_a_breakdown():
    raw = [(1, "Intro"), (33, "Chorus"), (57, "Up"), (81, "Chorus"), (105, "Down"), (113, "Outro")]
    t = track(raw, 129, [(1, QUIET), (33, FULL), (57, QUIET), (81, FULL)])
    b, _ = bars(t)
    assert (b["E"], b["F"]) == (57, 81)


def test_steady_groove_uses_the_lowest_dip():
    raw = [(1, "Intro"), (33, "Chorus"), (57, "Up"), (65, "Chorus"), (89, "Up"), (97, "Chorus"),
           (121, "Outro")]
    t = track(raw, 137, [(1, QUIET), (33, FULL), (57, (0.9, 4)), (65, FULL), (89, (0.9, 6)),
                         (97, FULL)])
    b, p = bars(t)
    assert (b["E"], b["F"]) == (57, 65)
    assert any("biggest dip" in w for w in p.warnings)


def test_no_dip_leaves_e_empty():
    raw = [(1, "Intro"), (33, "Chorus"), (57, "Up"), (65, "Chorus"), (97, "Outro")]
    assert bars(track(raw, 113, [(1, QUIET), (33, FULL)]))[0]["E"] is None


def test_drops_without_bass_are_renamed():
    raw = [(1, "Intro"), (17, "Chorus"), (25, "Verse1"), (57, "Verse2"), (65, "Verse3"),
           (97, "Outro")]
    t = track(raw, 113, [(1, FULL), (17, THIN), (25, FULL), (57, QUIET), (65, FULL)])
    b, p = bars(t)
    assert (b["D"], b["E"], b["F"]) == (25, 57, 65)
    assert any("no bass" in w for w in p.warnings)


def test_works_without_waveform():
    b, _ = bars(make_track([(1, "Intro"), (33, "Chorus"), (65, "Down"), (81, "Chorus"),
                            (113, "Outro")], 129))
    assert (b["D"], b["E"], b["F"]) == (33, 65, 81)


def test_unknown_style():
    with pytest.raises(ValueError):
        CueStrategy(settings=Settings(), style="polka")
    assert CliRunner().invoke(cli, ["review", "x", "--style", "polka"]).exit_code == 2
