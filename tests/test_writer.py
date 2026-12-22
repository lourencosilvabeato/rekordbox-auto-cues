"""Tests for djcues.writer — backup, cue row building, DB write."""

from __future__ import annotations

import json

import click
import pytest

from djcues.writer import apply_session

from djcues.constants import CUE_SYSTEM, CUE_SYSTEM_BY_PAD


# ---------------------------------------------------------------------------
# Test 1: backup_database creates a timestamped copy
# ---------------------------------------------------------------------------


def test_backup_creates_timestamped_copy(tmp_path):
    fake_db = tmp_path / "master.db"
    fake_db.write_bytes(b"sqlite-fake-content")

    from djcues.writer import backup_database

    backup_path = backup_database(fake_db)

    assert backup_path.exists()
    assert backup_path.parent == tmp_path
    assert backup_path.name.startswith("master-backup-")
    assert backup_path.name.endswith(".db")
    assert backup_path.read_bytes() == b"sqlite-fake-content"


# ---------------------------------------------------------------------------
# Helpers for build_cue_rows tests
# ---------------------------------------------------------------------------


def _make_hot_cues(statuses: dict[str, str] | None = None) -> dict:
    """Build a hot cues dict keyed by pad letter with position data.

    *statuses* overrides the default 'accepted' status per pad.
    """
    if statuses is None:
        statuses = {}
    cues: dict[str, dict] = {}
    for pad in "ABCDEFGH":
        slot = CUE_SYSTEM_BY_PAD[pad]
        entry: dict = {
            "status": statuses.get(pad, "accepted"),
            "position_ms": 1000.0 * (ord(pad) - ord("A") + 1),
        }
        if slot.is_loop:
            entry["loop_end_ms"] = entry["position_ms"] + 7500.0
        else:
            entry["loop_end_ms"] = None
        cues[pad] = entry
    return cues


def _make_memory_cues(statuses: dict[str, str] | None = None) -> dict:
    """Build a memory cues dict keyed by number '1'-'8', each with its own color/label."""
    if statuses is None:
        statuses = {}
    cues: dict[str, dict] = {}
    for i in range(8):
        slot_num = str(i + 1)
        cues[slot_num] = {
            "status": statuses.get(slot_num, "accepted"),
            "position_ms": 500.0 * (i + 1),
            "loop_end_ms": None,
            "color": 4 if i == 0 else 5,
            "color_table_index": None,
            "comment": "Start" if i == 0 else f"Up {i}",
            "role": "mix_point" if i == 0 else "structure",
            "anchor": "A" if i == 0 else None,
            "offset_bars": 0,
        }
    return cues


# ---------------------------------------------------------------------------
# Test 2: build_cue_rows creates hot and memory rows
# ---------------------------------------------------------------------------


def test_build_cue_rows_creates_hot_and_memory():
    from djcues.writer import build_cue_rows

    hot_cues = _make_hot_cues()
    memory_cues = _make_memory_cues()

    hot_rows, mem_rows = build_cue_rows(hot_cues, memory_cues)

    assert len(hot_rows) == 8
    assert len(mem_rows) == 8

    # Verify hot cue fields
    for row in hot_rows:
        assert "Kind" in row
        assert "InMsec" in row
        assert "OutMsec" in row
        assert "ColorTableIndex" in row
        assert "Comment" in row
        assert row["InFrame"] == 0
        assert row["InMpegFrame"] == 0
        assert row["InMpegAbs"] == 0
        assert row["BeatLoopSize"] == 0
        assert row["CueMicrosec"] == 0

    # Check specific hot cue: pad A (kind=1, not a loop)
    hot_a = next(r for r in hot_rows if r["Kind"] == 1)
    assert hot_a["InMsec"] == 1000
    assert hot_a["OutMsec"] == -1
    assert hot_a["ColorTableIndex"] == 18
    assert hot_a["Color"] == -1
    assert hot_a["Comment"] == "First Beat"
    assert hot_a["ActiveLoop"] == -1
    assert hot_a["OutFrame"] == -1
    assert hot_a["OutMpegFrame"] == -1
    assert hot_a["OutMpegAbs"] == -1

    # Check loop cue: pad B (kind=2, is_loop)
    hot_b = next(r for r in hot_rows if r["Kind"] == 2)
    assert hot_b["InMsec"] == 2000
    assert hot_b["OutMsec"] == int(2000.0 + 7500.0)  # 9500
    assert hot_b["ActiveLoop"] == 0
    assert hot_b["OutFrame"] == 0
    assert hot_b["OutMpegFrame"] == 0
    assert hot_b["OutMpegAbs"] == 0

    # All memory cues should have Kind=0
    for row in mem_rows:
        assert row["Kind"] == 0

    # Check memory cue for slot 1 (pad A)
    mem_1 = mem_rows[0]  # first in iteration order
    assert mem_1["Comment"] == "Start"
    assert mem_1["Color"] == 4
    assert mem_1["InMsec"] == 500


# ---------------------------------------------------------------------------
# Test 3: build_cue_rows skips skipped cues
# ---------------------------------------------------------------------------


def test_build_cue_rows_skips_skipped_cues():
    from djcues.writer import build_cue_rows

    hot_cues = _make_hot_cues(statuses={"B": "skipped", "H": "skipped"})
    memory_cues = _make_memory_cues(statuses={"2": "skipped", "8": "skipped"})

    hot_rows, mem_rows = build_cue_rows(hot_cues, memory_cues)

    assert len(hot_rows) == 6
    assert len(mem_rows) == 6

    # Kind 2 (B) and Kind 9 (H) should not be present
    hot_kinds = {r["Kind"] for r in hot_rows}
    assert 2 not in hot_kinds
    assert 9 not in hot_kinds


# ---------------------------------------------------------------------------
# Test 4: build_cue_rows handles auto status
# ---------------------------------------------------------------------------


def test_build_cue_rows_handles_auto_status():
    from djcues.writer import build_cue_rows

    hot_cues = _make_hot_cues()
    memory_cues = _make_memory_cues(statuses={"3": "auto"})

    hot_rows, mem_rows = build_cue_rows(hot_cues, memory_cues)

    # "auto" should be treated as accepted — all 8 memory rows present
    assert len(mem_rows) == 8


def _session(tmp_path, status):
    path = tmp_path / "s.json"
    track = {"title": "ATLÁNTIS 🔁", "status": status, "cues": {}, "memory_cues": {}}
    path.write_text(json.dumps({"tracks": {"1": track}}, ensure_ascii=False), encoding="utf-8")
    return path


def test_session_with_special_characters_can_be_read(tmp_path):
    """Session files are UTF-8; on Windows the default encoding would fail on these titles."""
    result = apply_session(_session(tmp_path, "accepted"), dry_run=True)
    assert result["accepted"] == 1


def test_apply_refuses_while_rekordbox_is_running(tmp_path, monkeypatch):
    monkeypatch.setattr("pyrekordbox.utils.get_rekordbox_pid", lambda: 123)
    with pytest.raises(click.ClickException, match="rekordbox is running"):
        apply_session(_session(tmp_path, "accepted"))


def test_apply_with_nothing_accepted_does_not_touch_the_database(tmp_path, monkeypatch):
    monkeypatch.setattr("djcues.db.get_db", lambda: pytest.fail("opened the database"))
    assert apply_session(_session(tmp_path, "skipped"))["written"] == 0


def test_write_cues_for_track_adds_rows_with_installed_pyrekordbox():
    from types import SimpleNamespace

    from djcues.writer import build_cue_rows, write_cues_for_track

    added = []
    fake_db = SimpleNamespace(generate_unused_id=lambda table: len(added) + 1, add=added.append)
    content = SimpleNamespace(ID="42", UUID="track-uuid")
    hot, mem = build_cue_rows(
        {"A": {"position_ms": 100.0, "loop_end_ms": None, "status": "accepted"}}, {}
    )

    assert write_cues_for_track(fake_db, content, hot, mem) == 1
    assert (added[0].ContentID, added[0].InMsec) == ("42", 100)
