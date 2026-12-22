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

def test_b_on_first_section_and_c_after_its_loop():
    """One long Up before the drop: B starts it, C goes 8 bars before the drop."""
    p = propose(make_track(EXAMPLE, 225))
    assert hot(p, "B").position_ms == BG.beat_to_ms(bar(33))
    assert hot(p, "C").position_ms == BG.beat_to_ms(bar(57))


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


def test_g_on_outro_start_and_h_on_its_last_8_bars():
    p = propose(make_track(EXAMPLE, 225))
    assert hot(p, "G").position_ms == BG.beat_to_ms(bar(193))
    assert hot(p, "H").position_ms == BG.beat_to_ms(bar(217))


# --- techno corrections of 2026-12-22 (bars from the owner's own tracks) -----

def loud(track, levels):
    """Waveform from [(start_bar, height), ...], one level until the next."""
    wf = []
    for i in range(4000):
        b = BG.ms_to_beat(track.duration_ms * i / 4000)
        h = [v for start, v in levels if bar(start) <= b]
        wf.append(WaveformPoint(height=h[-1] if h else 0.0, red=0, green=0, blue=0))
    track.waveform = wf
    return track


def vocals(track, spans):
    """Vocal track from [(start_bar, end_bar), ...]."""
    frame = 1024 / 22050 * 1000
    n = int(track.duration_ms / frame)
    in_span = lambda ms: any(BG.beat_to_ms(bar(a)) <= ms < BG.beat_to_ms(bar(b)) for a, b in spans)
    track.vocal_track = [4 if in_span(i * frame) else 0 for i in range(n)]
    return track


COLD_KISSES = [(1, "Intro"), (3, "Up"), (11, "Up"), (19, "Chorus"), (27, "Chorus"), (35, "Chorus"),
               (43, "Down"), (59, "Down"), (72, "Up"), (75, "Chorus"), (91, "Outro")]
BUTTERCUP = [(1, "Intro"), (17, "Chorus"), (33, "Down"), (41, "Up"), (49, "Chorus"), (81, "Down"),
             (89, "Up"), (97, "Down"), (101, "Up"), (113, "Chorus"), (145, "Chorus"),
             (161, "Chorus"), (169, "Chorus"), (177, "Outro")]
AGE_OF_LOVE = [(1, "Intro"), (17, "Chorus"), (65, "Down"), (73, "Up"), (81, "Chorus"), (129, "Down"),
               (137, "Up"), (167, "Chorus"), (195, "Up"), (199, "Chorus"), (231, "Chorus"),
               (239, "Chorus"), (247, "Chorus"), (256, "Outro")]


def bars_of(p):
    kinds = dict(zip((1, 2, 3, 5, 6, 7, 8, 9), "ABCDEFGH"))
    return {kinds[c.kind]: (BG.ms_to_beat(c.position_ms) - 1) // 4 + 1 for c in p.hot_cues}


def test_cold_kisses_layout():
    """D goes back to the start of its split drop, B comes before C, H joins G."""
    t = loud(make_track(COLD_KISSES, 109), [(1, .1), (3, .5), (11, .75), (19, 1), (43, .85), (75, 1), (105, .6), (107, .3)])
    p = propose(t)
    assert bars_of(p) == {"A": 1, "B": 3, "C": 11, "D": 19, "E": 43, "F": 75, "G": 91, "H": 91}


def test_buttercup_outro_is_not_the_silence_at_the_end():
    t = loud(make_track(BUTTERCUP, 180), [(1, 1), (33, .2), (41, .9), (49, 1), (81, .2), (89, .8), (97, .3), (105, .9), (113, 1), (176, .6), (177, 0)])
    p = propose(t)
    assert bars_of(p) == {"A": 1, "B": 17, "C": 41, "D": 49, "E": 81, "F": 113, "G": 161, "H": 161}
    # A breakdown is one section: only the warning is left between E and F
    inside = [c for c in p.memory_cues if BG.beat_to_ms(bar(82)) < c.position_ms < BG.beat_to_ms(bar(113))]
    assert [c.role for c in inside] == ["warning"]
    # Where a warning and a breakdown share a bar, blue stays
    assert mem_at(p, 33).role == "breakdown"


def test_age_of_love_early_vocal_does_not_pull_c_before_b():
    t = vocals(make_track(AGE_OF_LOVE, 262), [(9, 11)])
    b = bars_of(propose(loud(t, [(1, .2), (17, 1), (65, .9), (74, .2), (81, 1), (129, .2), (136, .5), (167, 1), (262, 0)])))
    assert b == {"A": 1, "B": 17, "C": 73, "D": 81, "E": 129, "F": 167, "G": 247, "H": 247}


def test_c_uses_vocal_between_b_and_drop():
    t = vocals(make_track([(1, "Intro"), (9, "Up"), (33, "Up"), (49, "Up"), (65, "Chorus"),
                           (97, "Down"), (113, "Chorus"), (145, "Outro")], 177), [(34, 40)])
    assert bars_of(propose(t))["C"] == 33


def test_b_skips_a_silent_first_section():
    t = make_track([(1, "Intro"), (5, "Up"), (33, "Up"), (57, "Up"), (73, "Chorus"), (105, "Down"),
                    (121, "Chorus"), (153, "Outro")], 185)
    assert bars_of(propose(loud(t, [(1, .02), (33, .6), (73, 1)])))["B"] == 33


def test_b_loop_is_shortened_instead_of_running_into_the_drop():
    t = make_track([(1, "Intro"), (13, "Up"), (17, "Chorus"), (49, "Down"), (65, "Chorus"), (97, "Outro")], 129)
    p = propose(t, parse_settings({"general": {"loop_bars": 8}}))
    b, d = hot(p, "B"), hot(p, "D")
    assert b.loop_end_ms <= d.position_ms + 1


def test_warning_wins_over_aqua_within_8_bars():
    """Drop 2 at 145, warning at 129: an Up at 123 gives way, one at 117 stays."""
    base = [(1, "Intro"), (33, "Up"), (65, "Chorus")]
    end = [(145, "Chorus"), (177, "Outro")]
    near = propose(make_track(base + [(123, "Up")] + end, 209))
    far = propose(make_track(base + [(117, "Up")] + end, 209))
    assert mem_at(near, 129).role == "warning" and mem_at(near, 123) is None
    assert mem_at(far, 117).role == "structure"


def test_warning_is_exactly_16_bars_before_with_a_partial_first_bar():
    """Phrases that start on beats 2, 34... (partial first bar) keep whole-bar distances."""
    t = make_track(EXAMPLE, 225)
    for p in t.phrases[1:]:
        p.beat_start += 1
        p.position_ms = BG.beat_to_ms(p.beat_start)
    p = propose(t)
    warn = next(c for c in p.memory_cues if c.comment == "Drop in 16")
    assert hot(p, "D").position_ms - warn.position_ms == pytest.approx(BG.bars_to_ms(16))


def test_no_fill_marker_right_before_a_drop():
    t = make_track([(1, "Intro"), (17, "Up"), (33, "Chorus"), (65, "Down"), (133, "Chorus"), (165, "Outro")], 197)
    p = propose(t)
    assert mem_at(p, 97) is not None and mem_at(p, 129) is None


def test_short_ending_uses_last_step_where_the_loop_fits():
    t = make_track([(1, "Intro"), (17, "Up"), (33, "Chorus"), (49, "Down"), (65, "Chorus"), (81, "Outro")], 82)
    b = bars_of(propose(loud(t, [(1, 1), (81, 0)])))
    assert b["F"] == 65 and b["G"] == b["H"] == 73


def test_g_never_before_the_breakdown_when_there_is_no_second_drop():
    t = make_track([(1, "Intro"), (17, "Up"), (33, "Chorus"), (97, "Down"), (113, "Outro")], 121)
    p = propose(loud(t, [(1, 1), (97, .6), (113, .6)]))
    assert hot(p, "F") is None
    assert hot(p, "G").position_ms > hot(p, "E").position_ms


def test_opening_groove_labelled_drop_is_not_the_main_drop():
    """Rekordbox could split the opening groove past 20%: D still goes to bar 81."""
    raw = [(1, "Intro"), (17, "Chorus"), (57, "Chorus")] + AGE_OF_LOVE[2:]
    b = bars_of(propose(loud(make_track(raw, 262), [(1, .2), (17, 1)])))
    assert b["B"] == 17 and b["D"] == 81


def test_no_aqua_between_warning_and_drop():
    p = propose(make_track(AGE_OF_LOVE, 262))
    assert mem_at(p, 151).role == "warning" and mem_at(p, 161) is None


def with_bass(track, levels):
    """Waveform from [(start_bar, height, bass 0-7), ...]."""
    loud(track, [(b, h) for b, h, _ in levels])
    for i, w in enumerate(track.waveform):
        b = BG.ms_to_beat(track.duration_ms * i / 4000)
        w.red = [r for start, _, r in levels if bar(start) <= b][-1]
    return track


WELTSCHMERZ = [(1, "Intro"), (4, "Verse1"), (25, "Verse2"), (33, "Bridge"), (48, "Verse3"),
               (85, "Verse5"), (113, "Verse6"), (121, "Verse1"), (129, "Verse2"), (137, "Chorus"),
               (145, "Chorus"), (177, "Chorus"), (192, "Outro")]


def test_misread_song_is_named_from_the_sound():
    t = with_bass(make_track(WELTSCHMERZ, 225), [
        (1, 1, 7), (113, .05, 0), (121, .16, 0), (129, .3, 0), (137, .6, 1), (145, 1, 7), (224, 0, 0)])
    p = propose(t)
    b = bars_of(p)
    assert (b["C"], b["D"], b["E"], b["G"], b["H"]) == (129, 145, 113, 192, 216)
    assert "F" not in b
    assert any("looks wrong" in w for w in p.warnings)
    # No blue cue on the "Bridge" at full power, one on the real breakdown
    assert [(BG.ms_to_beat(c.position_ms) - 1) // 4 + 1 for c in p.memory_cues
            if c.role == "breakdown"] == [113]


def test_well_read_song_keeps_its_names_without_warning():
    t = with_bass(make_track(BUTTERCUP, 180), [(1, 1, 7), (33, .2, 0), (49, 1, 7), (81, .2, 0), (113, 1, 7), (177, 0, 0)])
    p = propose(t)
    assert p.warnings == [] and p.phrases == t.phrases


def test_calmer_song_gets_a_warning_only():
    t = with_bass(make_track([(1, "Intro"), (17, "Verse1"), (49, "Chorus"), (81, "Bridge"), (97, "Chorus"), (129, "Outro")], 161),
                  [(1, 1, 7), (81, .3, 0), (97, 1, 7)])
    p = propose(t)
    assert len(p.warnings) == 1 and p.phrases == t.phrases


def test_h_on_last_clean_loop_after_g():
    raw = [(1, "Intro"), (17, "Up"), (33, "Chorus"), (49, "Down"), (65, "Chorus"), (97, "Outro")]
    b = bars_of(propose(with_bass(make_track(raw, 129), [(1, 1, 7), (49, .3, 0), (65, 1, 7), (120, .6, 7), (121, 1, 0)])))
    assert (b["G"], b["H"]) == (97, 105)  # 113 has a fill in its last bar, 121 no kick


def test_e_on_quiet_section_that_rekordbox_calls_up():
    raw = [(1, "Intro"), (17, "Up"), (41, "Chorus"), (73, "Up"), (81, "Chorus"), (113, "Outro")]
    b = bars_of(propose(with_bass(make_track(raw, 145), [(1, 1, 7), (73, .3, 0), (81, 1, 7)])))
    assert (b["D"], b["E"], b["F"]) == (41, 73, 81)


def test_long_last_section_is_cut_in_16_bar_steps():
    t = make_track([(1, "Intro"), (17, "Up"), (33, "Chorus"), (49, "Down"), (65, "Chorus"),
                    (97, "Up"), (105, "Chorus"), (177, "Outro")], 178)
    b = bars_of(propose(loud(t, [(1, 1), (177, 0)])))
    assert b["G"] == 153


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


def test_first_drop_before_the_breakdown_when_no_drop_follows():
    # The first drop starts just under 20%: without the rule D takes the second one
    t = make_track([(1, "Intro"), (17, "Up"), (33, "Chorus"), (57, "Down"), (65, "Up"),
                    (81, "Chorus"), (153, "Outro")], 169)
    b = bars_of(propose(t))
    assert (b["D"], b["E"], b["F"]) == (33, 57, 81)


def test_earlier_drop_without_a_breakdown_between_is_ignored():
    t = make_track([(1, "Intro"), (9, "Chorus"), (17, "Up"), (65, "Chorus"),
                    (97, "Down"), (113, "Outro")], 129)
    assert bars_of(propose(t))["D"] == 65


def _outro_track(breakdown):
    raw = [(1, "Intro"), (5, "Up"), (17, "Chorus"), (45, "Down"), (61, "Outro")]
    t = make_track(raw, 77)
    with_bass(t, [(1, 0.5, 2), (17, 1.0, 7), (45, *breakdown), (61, 1.0, 7)])
    return t


def test_full_power_outro_after_a_breakdown_is_drop_2():
    b = bars_of(propose(_outro_track((0.3, 1))))
    assert b["F"] == 61 and b["G"] > 61


def test_outro_after_a_full_power_breakdown_is_not_drop_2():
    assert bars_of(propose(_outro_track((1.0, 7)))).get("F") != 61


def test_e_where_only_the_bass_drops_out():
    t = make_track([(1, "Intro"), (17, "Up"), (49, "Chorus"), (81, "Up"), (97, "Chorus"),
                    (129, "Outro")], 145)
    with_bass(t, [(1, 1.0, 7), (81, 0.9, 1), (97, 1.0, 7)])
    assert bars_of(propose(t))["E"] == 81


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
