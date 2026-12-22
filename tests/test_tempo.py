"""Tests for songs whose tempo changes (tempo.py)."""

from __future__ import annotations

import json
import urllib.request
from dataclasses import replace

import numpy as np
import pytest

from djcues.models import BeatGrid, WaveformPoint
from djcues.review import create_session, render_review_html
from djcues.server import start_server
from djcues.settings import Settings
from djcues.strategy import CueStrategy
from tests.test_songs import LOUD, MISSED, MISSED_PATTERN, MISSED_SOUND, song

HOUSE = [(1, "Intro"), (17, "Up"), (33, "Chorus"), (57, "Down"), (73, "Chorus"), (105, "Outro")]


def bend(t):
    """The same song played by a drummer who speeds up, then slows down."""
    n = t.phrases[-1].beat_end + 8
    step = t.beat_grid.ms_per_beat
    lengths = step * (1 + 0.08 * np.sin(np.arange(n) / 40))
    beats = np.concatenate([[t.beat_grid.beat_to_ms(1)], t.beat_grid.beat_to_ms(1) + np.cumsum(lengths)])
    even = t.beat_grid.beat_to_ms(1) + np.arange(n + 1) * step
    total = float(np.interp(t.duration_ms, even, beats))
    grid = BeatGrid(float(beats[0]), t.bpm, [float(b) for b in beats])
    count = int(total * 0.15)
    src = np.interp(np.arange(count) / 0.15, beats, even) * 0.15
    idx = np.clip(src.astype(int), 0, len(t.waveform_detail[0]) - 1)
    h, colors = t.waveform_detail[0][idx], t.waveform_detail[1][idx]
    every = max(1, count // 4000)
    phrases = [replace(p, position_ms=grid.beat_to_ms(p.beat_start),
                       duration_ms=grid.beat_to_ms(p.beat_end) - grid.beat_to_ms(p.beat_start))
               for p in t.phrases]
    return replace(t, beat_grid=grid, duration_ms=total, phrases=phrases, waveform_detail=(h, colors),
                   waveform=[WaveformPoint(float(h[i]), int(colors[i, 0]), 3, 3)
                             for i in range(0, count, every)])


def on_beats(p):
    g = p.track.beat_grid
    return (
        {c.kind: (g.ms_to_beat(c.position_ms), c.loop_end_ms and g.ms_to_beat(c.loop_end_ms))
         for c in p.hot_cues},
        [(g.ms_to_beat(c.position_ms), c.comment) for c in p.memory_cues],
    )


def test_lookup():
    g = BeatGrid(100.0, 120.0, [100.0, 600.0, 1000.0, 1600.0])
    assert [g.beat_to_ms(b) for b in (1, 3, 4, 6)] == [100.0, 1000.0, 1600.0, 2600.0]
    assert [g.ms_to_beat(ms) for ms in (0, 100, 790, 810, 1600, 2590)] == [1, 1, 2, 3, 4, 6]


@pytest.mark.parametrize("style", ["techno", "house", "hiphop", "funk", "kizomba"])
def test_same_cues_as_at_a_fixed_tempo(style):
    if style not in ("techno", "house"):
        straight = song(MISSED, 107, MISSED_SOUND, MISSED_PATTERN)
    else:
        straight = song(HOUSE, 121, [(1, (0.5, 1)), (17, LOUD), (57, (0.3, 0)), (73, LOUD)])
    bent = bend(straight)
    assert max(abs(bent.beat_grid.beat_to_ms(b) - straight.beat_grid.beat_to_ms(b))
               for b in range(1, 400)) > 1000
    strategy = CueStrategy(settings=Settings(), style=style)
    p = strategy.propose(bent)
    assert p.track is bent
    assert on_beats(p) == on_beats(strategy.propose(straight))
    for c in p.hot_cues + p.memory_cues:  # exactly on rekordbox's beats
        g = bent.beat_grid
        assert c.position_ms == pytest.approx(g.beat_to_ms(g.ms_to_beat(c.position_ms)), abs=0.01)


def test_moving_a_cue_in_review(tmp_path):
    t = bend(song(MISSED, 107, MISSED_SOUND, MISSED_PATTERN))
    p = CueStrategy(settings=Settings(), style="hiphop").propose(t)
    session = create_session("x", 1, [(t, p)])
    path = tmp_path / "s.json"
    path.write_text(json.dumps(session), encoding="utf-8")
    page = tmp_path / "r.html"
    page.write_text(render_review_html("x", [(t, p)], str(path), ""), encoding="utf-8")
    assert "data-beats-ms='[" in page.read_text(encoding="utf-8")
    server, port = start_server(page, path)
    g, cues = t.beat_grid, session["tracks"]["7"]["cues"]
    try:
        for pad in "DH":
            to = g.beat_to_ms(g.ms_to_beat(cues[pad]["position_ms"]) + 4)
            urllib.request.urlopen(urllib.request.Request(
                f"http://127.0.0.1:{port}/session/track/7/cue/{pad}", method="POST",
                data=json.dumps({"status": "adjusted", "position_ms": to}).encode())).read()
    finally:
        server._shutdown_flag = True
    new = json.loads(path.read_text(encoding="utf-8"))["tracks"]["7"]
    d, h = (new["cues"][pad] for pad in "DH")
    warn = next(m for m in new["memory_cues"].values() if m["anchor"] == "D" and m["offset_bars"])
    assert g.ms_to_beat(d["position_ms"]) - g.ms_to_beat(warn["position_ms"]) == 16
    assert warn["position_ms"] == pytest.approx(g.beat_to_ms(g.ms_to_beat(warn["position_ms"])))
    assert g.ms_to_beat(h["loop_end_ms"]) - g.ms_to_beat(h["position_ms"]) == 16


def test_fixed_tempo_stores_no_beats():
    t = song(MISSED, 107, MISSED_SOUND, MISSED_PATTERN)
    p = CueStrategy(settings=Settings(), style="hiphop").propose(t)
    assert "beats_ms" not in create_session("x", 1, [(t, p)])["tracks"]["7"]
    assert "data-beats-ms='" not in render_review_html("x", [(t, p)], "s", "")
