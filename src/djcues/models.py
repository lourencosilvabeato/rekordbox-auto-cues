"""Data model for djcues — decoupled from pyrekordbox ORM types."""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass, field


@dataclass
class BeatGrid:
    """Beat timing derived from BPM and first beat position.

    With *beats_ms* (every beat of a grid that one BPM can't describe) beats are
    looked up instead of calculated.
    """

    first_beat_ms: float
    bpm: float
    beats_ms: list[float] | None = None

    @property
    def ms_per_beat(self) -> float:
        return 60_000 / self.bpm

    def beat_to_ms(self, beat: int) -> float:
        """Convert a 1-indexed beat number to milliseconds."""
        if self.beats_ms:
            i = beat - 1
            last = len(self.beats_ms) - 1
            if i > last:
                return self.beats_ms[last] + (i - last) * self.ms_per_beat
            if i >= 0:
                return self.beats_ms[i]
        return self.first_beat_ms + (beat - 1) * self.ms_per_beat

    def ms_to_beat(self, ms: float) -> int:
        """Convert milliseconds to the nearest 1-indexed beat number."""
        if self.beats_ms:
            i = bisect_left(self.beats_ms, ms)
            if i == len(self.beats_ms):
                return i + max(0, round((ms - self.beats_ms[-1]) / self.ms_per_beat))
            if i > 0 and ms - self.beats_ms[i - 1] <= self.beats_ms[i] - ms:
                i -= 1
            return i + 1
        raw = (ms - self.first_beat_ms) / self.ms_per_beat + 1
        return max(1, round(raw))

    def bars_to_ms(self, bars: int) -> float:
        """Convert a number of bars (4 beats each) to milliseconds."""
        return bars * 4 * self.ms_per_beat


@dataclass
class CuePoint:
    """A single cue point (hot cue or memory cue)."""

    kind: int  # 0=memory, 1-9=hot cue slot
    position_ms: float
    loop_end_ms: float | None  # None if not a loop
    color_table_index: int | None
    color: int
    comment: str
    # Memory cues only: purpose (mix_point, warning, drop, breakdown, structure),
    # the hot cue pad they follow when it is moved in review, and how many bars
    # before that pad they sit.
    role: str = ""
    anchor: str | None = None
    offset_bars: int = 0

    @property
    def is_loop(self) -> bool:
        return self.loop_end_ms is not None


@dataclass
class Phrase:
    """A phrase segment from PSSI analysis."""

    beat_start: int
    beat_end: int  # start beat of next phrase (exclusive)
    kind: int  # raw PSSI kind value
    label: str  # resolved label (Intro, Up, Down, Chorus, Outro)
    position_ms: float
    duration_ms: float

    @property
    def beat_length(self) -> int:
        return self.beat_end - self.beat_start


@dataclass
class Section:
    """Consecutive phrases with the same label, joined into one section.

    Rekordbox often splits a long drop into several "Chorus" phrases in a row;
    a section treats them as one.
    """

    label: str
    beat_start: int
    beat_end: int
    position_ms: float
    end_ms: float

    @property
    def bars(self) -> int:
        return (self.beat_end - self.beat_start) // 4


@dataclass
class WaveformPoint:
    """A single point in the color waveform."""

    height: float  # 0.0–1.0 normalized amplitude
    red: int  # 0–7 (bass)
    green: int  # 0–7 (mid)
    blue: int  # 0–7 (treble)

    @property
    def rgb_hex(self) -> str:
        """Scale 3-bit color to hex, clamping to 0-7."""
        r = min(self.red, 7) * 255 // 7
        g = min(self.green, 7) * 255 // 7
        b = min(self.blue, 7) * 255 // 7
        return f"#{r:02x}{g:02x}{b:02x}"


@dataclass
class Track:
    """A rekordbox track with analysis data."""

    id: int
    title: str
    artist: str
    bpm: float  # actual BPM (128.0, not 12800)
    duration_ms: float
    analysis_path: str
    cues: list[CuePoint]
    phrases: list[Phrase]
    beat_grid: BeatGrid
    waveform: list[WaveformPoint] | None = None  # color waveform data
    # Full waveform (heights, colors) as numpy arrays, 150 points a second (songs.py)
    waveform_detail: tuple | None = None
    vocal_track: list[int] | None = None  # per-frame vocal confidence (0-4), ~46ms per frame


@dataclass
class CueSlot:
    """One row from the cue system definition."""

    pad: str  # A-H
    kind: int  # DB Kind value (1,2,3,5,6,7,8,9)
    hot_cue_label: str
    memory_cue_label: str
    hot_cue_color_table_index: int
    hot_cue_color: int
    memory_cue_color_table_index: int | None
    memory_cue_color: int
    is_loop: bool
    memory_offset_bars: int  # 0 for same-position slots, 16 for others


@dataclass
class CueProposal:
    """The result of running the cue strategy on a track."""

    track: Track
    hot_cues: list[CuePoint]
    memory_cues: list[CuePoint]
    confidence: dict[str, float]  # pad letter -> 0.0-1.0
    notes: list[str]  # human-readable explanations
    warnings: list[str] = field(default_factory=list)  # reasons to check this track by ear
    phrases: list[Phrase] = field(default_factory=list)  # phrases the cues are based on
