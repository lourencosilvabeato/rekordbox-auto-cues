"""Tests for the techno cue system: memory cue roles/colors, B/F/H rules,
merging, cap, settings, and the session/writer/server memory cue handling."""

from __future__ import annotations

import json

import pytest

from djcues.models import BeatGrid, Phrase, Track, WaveformPoint
from djcues.review import create_session
from djcues.settings import (
    MEMORY_COLOR_CODES,
    Settings,
    SettingsError,
    parse_settings,
)
from djcues.strategy import CueStrategy, build_sections
from djcues.writer import build_cue_rows

BG = BeatGrid(first_beat_ms=0.0, bpm=128.0)


def bar(n: int) -> int:
    """Beat number at the start of bar n (bar 1 = beat 1)."""
    return 4 * n - 3


def make_track(raw: list[tuple[int, str]], end_bar: int, waveform=None) -> Track:
    """raw = [(start_bar, label), ...]"""
    phrases = []
    for i, (start, label) in enumerate(raw):
        nxt = raw[i + 1][0] if i + 1 < len(raw) else end_bar
        b0, b1 = bar(start), bar(nxt)
        phrases.append(Phrase(
            beat_start=b0, beat_end=b1, kind=0, label=label,
            position_ms=BG.beat_to_ms(b0),
            duration_ms=BG.beat_to_ms(b1) - BG.beat_to_ms(b0),
        ))
    return Track(
        id=7, title="T", artist="A", bpm=128.0,
        duration_ms=BG.beat_to_ms(bar(end_bar)) + 1000, analysis_path="",
        cues=[], phrases=phrases, beat_grid=BG, waveform=waveform,
    )


# The example track from the design discussion
EXAMPLE = [(1, "Intro"), (33, "Up"), (65, "Chorus"), (97, "Down"),
           (129, "Up"), (145, "Chorus"), (193, "Outro")]


def hot(proposal, pad):
    kinds = {"A": 1, "B": 2, "C": 3, "D": 5, "E": 6, "F": 7, "G": 8, "H": 9}
    return next((c for c in proposal.hot_cues if c.kind == kinds[pad]), None)


def mem_at(proposal, bar_n):
    return next((c for c in proposal.memory_cues
                 if c.position_ms == BG.beat_to_ms(bar(bar_n))), None)


def propose(track, settings=None):
    return CueStrategy(settings=settings or Settings()).propose(track)


# --- sections -------------------------------------------------------------

def test_sections_join_repeated_labels():
    t = make_track([(1, "Intro"), (17, "Chorus"), (33, "Chorus"), (49, "Down")], 65)
    secs = build_sections(t.phrases, BG)
    assert [s.label for s in secs] == ["Intro", "Chorus", "Down"]
    assert secs[1].bars == 32


# --- memory cues on the example track ---------------------------------------

def test_example_track_memory_layout():
    p = propose(make_track(EXAMPLE, 225))
    got = [((BG.ms_to_beat(c.position_ms) - 1) // 4 + 1, c.role) for c in p.memory_cues]
    assert got == [
        (1, "mix_point"), (33, "structure"), (49, "warning"), (65, "drop"),
        (81, "warning"), (97, "breakdown"), (129, "warning"), (145, "drop"),
        (177, "warning"), (193, "mix_point"),
    ]


def test_memory_colors_follow_roles():
    s = Settings()
    p = propose(make_track(EXAMPLE, 225), s)
    for c in p.memory_cues:
        assert c.color == MEMORY_COLOR_CODES[s.memory_colors[c.role]]
    assert {c.role for c in p.memory_cues} == {
        "mix_point", "warning", "drop", "breakdown", "structure"}


def test_custom_memory_colors():
    s = parse_settings({"memory_colors": {"warning": "yellow"}})
    p = propose(make_track(EXAMPLE, 225), s)
    warns = [c for c in p.memory_cues if c.role == "warning"]
    assert warns and all(c.color == MEMORY_COLOR_CODES["yellow"] for c in warns)


def test_phrase_change_inside_split_drop_is_not_marked():
    """A drop split into two Chorus phrases gets no aqua cue in the middle."""
    t = make_track([(1, "Intro"), (33, "Up"), (65, "Chorus"), (81, "Chorus"),
                    (97, "Down"), (129, "Chorus"), (161, "Outro")], 177)
    p = propose(t)
    c = mem_at(p, 81)
    # Bar 81 is 16 bars before the breakdown, so only the warning may sit there
    assert c is not None and c.role == "warning"
    p_no_warn = propose(t, parse_settings({"general": {"warning_bars": 8}}))
    assert mem_at(p_no_warn, 81) is None


def test_fill_markers_every_32_bars_in_long_section():
    t = make_track([(1, "Intro"), (33, "Up"), (49, "Chorus"), (177, "Outro")], 209)
    p = propose(t)
    fills = [c for c in p.memory_cues if "+" in c.comment]
    assert [(BG.ms_to_beat(c.position_ms) - 1) // 4 + 1 for c in fills] == [81, 113, 145]
    assert all(c.role == "structure" for c in fills)


def test_fill_markers_can_be_turned_off():
    t = make_track([(1, "Intro"), (33, "Up"), (49, "Chorus"), (177, "Outro")], 209)
    p = propose(t, parse_settings({"general": {"fill_every_bars": 0}}))
    assert not any("+" in c.comment for c in p.memory_cues)


def test_merge_keeps_higher_priority():
    """'Drop 2 in 16' lands exactly on an Up phrase start: the warning wins."""
    p = propose(make_track(EXAMPLE, 225))
    c = mem_at(p, 129)
    assert c.role == "warning" and c.comment == "Drop 2 in 16"


def test_no_two_memory_cues_within_merge_window():
    p = propose(make_track(EXAMPLE, 225))
    pos = [c.position_ms for c in p.memory_cues]
    gap = BG.bars_to_ms(4)
    assert all(b - a >= gap for a, b in zip(pos, pos[1:]))


def test_max_memory_cues_drops_lowest_priority_first():
    t = make_track([(1, "Intro"), (33, "Up"), (49, "Chorus"), (177, "Outro")], 209)
    p = propose(t, parse_settings({"general": {"max_memory_cues": 5}}))
    assert len(p.memory_cues) == 5
    assert not any(c.comment.startswith("Chorus +") for c in p.memory_cues)
    assert [c.comment for c in p.memory_cues][0] == "Start"


def test_memory_cues_are_not_loops():
    p = propose(make_track(EXAMPLE, 225))
    assert all(c.loop_end_ms is None for c in p.memory_cues)


# --- hot cue rules ----------------------------------------------------------

def test_b_moves_when_first_up_collides_with_c():
    p = propose(make_track(EXAMPLE, 225))
    assert hot(p, "C").position_ms == BG.beat_to_ms(bar(33))
    assert hot(p, "B").position_ms == BG.beat_to_ms(bar(17))


def test_b_moves_when_up_starts_on_beat_1():
    t = make_track([(1, "Up"), (33, "Chorus"), (65, "Down"), (81, "Chorus"), (113, "Outro")], 129)
    p = propose(t)
    assert hot(p, "B").position_ms != hot(p, "A").position_ms


def test_b_uses_verse_for_mid_mood():
    t = make_track([(1, "Intro"), (17, "Verse1"), (33, "Verse2"), (65, "Chorus"),
                    (97, "Bridge"), (113, "Chorus"), (145, "Outro")], 161)
    p = propose(t)
    assert hot(p, "B").position_ms == BG.beat_to_ms(bar(17))


def test_hot_loops_are_8_bars():
    p = propose(make_track(EXAMPLE, 225))
    for pad in ("B", "H"):
        c = hot(p, pad)
        assert c.loop_end_ms - c.position_ms == BG.bars_to_ms(8)


def test_h_in_last_16_bars():
    p = propose(make_track(EXAMPLE, 225))
    assert hot(p, "H").position_ms == BG.beat_to_ms(bar(225 - 16))


def test_h_falls_back_to_outro_start_when_outro_short():
    t = make_track([(1, "Intro"), (33, "Up"), (65, "Chorus"), (97, "Down"),
                    (113, "Chorus"), (145, "Outro")], 153)
    p = propose(t)
    assert hot(p, "H").position_ms == hot(p, "G").position_ms


def test_f_is_drop_after_breakdown():
    p = propose(make_track(EXAMPLE, 225))
    assert hot(p, "F").position_ms == BG.beat_to_ms(bar(145))
    assert hot(p, "F").comment == "Drop 2"


def test_f_not_in_second_half_of_split_first_drop():
    """No breakdown, first drop split in two Chorus phrases: F must not be bar 81."""
    t = make_track([(1, "Intro"), (33, "Up"), (65, "Chorus"), (81, "Chorus"),
                    (97, "Up"), (113, "Chorus"), (145, "Outro")], 161)
    p = propose(t)
    assert hot(p, "F").position_ms == BG.beat_to_ms(bar(113))


def test_f_picks_first_drop_after_breakdown_not_third():
    t = make_track([(1, "Intro"), (33, "Up"), (65, "Chorus"), (97, "Down"),
                    (113, "Chorus"), (145, "Down"), (153, "Chorus"), (185, "Outro")], 201)
    p = propose(t)
    assert hot(p, "F").position_ms == BG.beat_to_ms(bar(113))


def test_f_energy_backup_when_second_drop_mislabeled():
    """Second drop labeled 'Up': the energy backup finds it (first recovery)."""
    raw = [(1, "Intro"), (33, "Up"), (65, "Chorus"), (97, "Down"),
           (113, "Up"), (145, "Outro")]
    t = make_track(raw, 161)
    # Waveform: loud in the drop (bars 65-97) and in the mislabeled drop (113-145)
    n = 1000
    wf = []
    for i in range(n):
        ms = t.duration_ms * i / n
        b = BG.ms_to_beat(ms)
        loud = bar(65) <= b < bar(97) or bar(113) <= b < bar(145)
        wf.append(WaveformPoint(height=0.9 if loud else 0.3, red=0, green=0, blue=0))
    t.waveform = wf
    p = propose(t)
    assert hot(p, "F").position_ms == BG.beat_to_ms(bar(113))
    assert any("energy recovery" in n for n in p.notes)


def test_f_skipped_without_second_drop():
    t = make_track([(1, "Intro"), (33, "Up"), (49, "Chorus"), (177, "Outro")], 209)
    p = propose(t)
    assert hot(p, "F") is None


def test_hot_cue_colors_from_settings():
    s = Settings()
    p = propose(make_track(EXAMPLE, 225), s)
    assert hot(p, "A").color_table_index == 18  # green
    assert hot(p, "D").color_table_index == 42  # red
    assert hot(p, "E").color_table_index == 1   # blue
    assert hot(p, "F").color_table_index == 42  # red
    assert hot(p, "H").color_table_index == 18  # green


# --- settings ---------------------------------------------------------------

def test_settings_reject_unknown_color():
    with pytest.raises(SettingsError):
        parse_settings({"memory_colors": {"drop": "pink"}})


def test_settings_reject_unknown_role():
    with pytest.raises(SettingsError):
        parse_settings({"memory_colors": {"vocals": "red"}})


def test_settings_reject_bad_number():
    with pytest.raises(SettingsError):
        parse_settings({"general": {"loop_bars": 0}})


def test_shipped_settings_file_parses():
    import pathlib
    import tomllib
    path = pathlib.Path(__file__).resolve().parents[1] / "cue-settings.toml"
    with open(path, "rb") as f:
        s = parse_settings(tomllib.load(f))
    assert s.loop_bars == 8
    assert s.memory_colors == Settings().memory_colors


# --- session / writer: the old numbering bug ----------------------------------

def test_missing_drop_does_not_shift_colors_or_labels():
    """Old bug: with no Drop, memory cue colors/labels shifted onto other cues."""
    t = make_track([(1, "Intro"), (33, "Up"), (65, "Down"), (97, "Up"), (129, "Outro")], 145)
    p = propose(t)
    assert hot(p, "D") is None
    session = create_session("pl", 1, [(t, p)])
    mem = session["tracks"]["7"]["memory_cues"]
    _, rows = build_cue_rows({}, mem)
    for row, cue in zip(rows, p.memory_cues):
        assert row["Comment"] == cue.comment
        assert row["Color"] == cue.color
        assert row["InMsec"] == int(cue.position_ms)


def test_writer_handles_more_than_8_memory_cues():
    t = make_track([(1, "Intro"), (33, "Up"), (49, "Chorus"), (177, "Outro")], 209)
    p = propose(t, parse_settings({"general": {"fill_every_bars": 8}}))
    assert len(p.memory_cues) > 8
    session = create_session("pl", 1, [(t, p)])
    _, rows = build_cue_rows({}, session["tracks"]["7"]["memory_cues"])
    assert len(rows) == len(p.memory_cues)


def test_writer_rejects_old_session_format():
    with pytest.raises(ValueError):
        build_cue_rows({}, {"1": {"position_ms": 0, "status": "accepted"}})


# --- review server: moving / skipping a hot cue -------------------------------

class _FakeHandler:
    """Runs ReviewHandler._handle_cue_update without a real HTTP request."""

    def __init__(self, session_path, body):
        from djcues.server import ReviewHandler
        self._h = ReviewHandler.__new__(ReviewHandler)
        self._h.session_path = session_path
        self._h._read_body = lambda: body
        self.response = None
        self._h._send_json = lambda data, status=200: setattr(self, "response", (status, data))

    def run(self, track_id, pad):
        self._h._handle_cue_update(track_id, pad)
        return self.response


def _session_file(tmp_path):
    t = make_track(EXAMPLE, 225)
    p = propose(t)
    session = create_session("pl", 1, [(t, p)])
    path = tmp_path / "s.json"
    path.write_text(json.dumps(session), encoding="utf-8")
    return path


def test_server_moves_linked_memory_cues(tmp_path):
    path = _session_file(tmp_path)
    new_d = BG.beat_to_ms(bar(69))
    status, _ = _FakeHandler(path, {"status": "adjusted", "position_ms": new_d}).run("7", "D")
    assert status == 200
    mem = json.loads(path.read_text())["tracks"]["7"]["memory_cues"].values()
    by_comment = {m["comment"]: m for m in mem}
    assert by_comment["Drop"]["position_ms"] == new_d
    assert by_comment["Drop in 16"]["position_ms"] == pytest.approx(BG.beat_to_ms(bar(53)))
    # Unlinked cues stay put
    assert by_comment["Breakdown"]["position_ms"] == BG.beat_to_ms(bar(97))


def test_server_keeps_loop_length_when_moving_loop(tmp_path):
    path = _session_file(tmp_path)
    new_b = BG.beat_to_ms(bar(18))
    _FakeHandler(path, {"status": "adjusted", "position_ms": new_b}).run("7", "B")
    b = json.loads(path.read_text())["tracks"]["7"]["cues"]["B"]
    assert b["loop_end_ms"] - b["position_ms"] == pytest.approx(BG.bars_to_ms(8))


def test_server_skip_skips_linked_memory_cues(tmp_path):
    path = _session_file(tmp_path)
    _FakeHandler(path, {"status": "skipped"}).run("7", "E")
    mem = json.loads(path.read_text())["tracks"]["7"]["memory_cues"].values()
    skipped = {m["comment"] for m in mem if m["status"] == "skipped"}
    assert skipped == {"Breakdown", "Breakdown in 16"}
