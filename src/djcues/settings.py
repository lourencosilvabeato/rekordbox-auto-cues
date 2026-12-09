"""User settings: colors, loop length and memory cue rules.

Values come from ``cue-settings.toml``. The first one found wins:

1. the path in the ``DJCUES_SETTINGS`` environment variable
   (the special value ``defaults`` ignores every file — used by the tests)
2. ``cue-settings.toml`` in the current folder
3. ``cue-settings.toml`` at the root of this project

Anything missing from the file falls back to the defaults below.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

# Rekordbox memory cues store their color as a small number in DjmdCue.Color.
# These values were verified against a real rekordbox library by the original
# djcues author (see cue-system.csv). Pink is not listed: its value is unverified.
MEMORY_COLOR_CODES: dict[str, int] = {
    "red": 1,
    "orange": 2,
    "yellow": 3,
    "green": 4,
    "aqua": 5,
    "blue": 6,
    "purple": 7,
}

# Hot cues store their color as DjmdCue.ColorTableIndex.
# All verified by the original author except "orange", which is a best guess
# and must be confirmed against a hot cue colored orange by hand in rekordbox.
HOT_CUE_COLOR_INDEX: dict[str, int] = {
    "blue": 1,
    "aqua": 9,
    "green": 18,
    "yellow": 32,
    "orange": 38,
    "red": 42,
    "purple": 56,
}
UNVERIFIED_HOT_CUE_COLORS: set[str] = {"orange"}

# Screen colors for the review / visualization pages.
COLOR_HEX: dict[str, str] = {
    "red": "#e74c3c",
    "orange": "#e67e22",
    "yellow": "#f1c40f",
    "green": "#2ecc71",
    "aqua": "#00bcd4",
    "blue": "#3498db",
    "purple": "#9b59b6",
}

# Memory cue purposes (roles) and what each one means.
MEMORY_ROLES: tuple[str, ...] = ("mix_point", "warning", "drop", "breakdown", "structure")

DEFAULT_MEMORY_COLORS: dict[str, str] = {
    "mix_point": "green",   # track start, outro start
    "warning": "orange",    # N bars before a drop, breakdown, second drop or outro
    "drop": "red",          # drops
    "breakdown": "blue",    # breakdowns / low-energy sections
    "structure": "aqua",    # other phrase changes + fill-in markers
}

DEFAULT_HOT_CUE_COLORS: dict[str, str] = {
    "A": "green",   # First Beat
    "B": "green",   # Groove Loop (mix in)
    "C": "orange",  # Vocal / Buildup
    "D": "red",     # Drop
    "E": "blue",    # Breakdown
    "F": "red",     # Drop 2
    "G": "green",   # Outro (mix out)
    "H": "green",   # Outro Loop
}


@dataclass
class Settings:
    loop_bars: int = 8
    warning_bars: int = 16
    fill_every_bars: int = 32
    merge_within_bars: int = 4
    max_memory_cues: int = 0  # 0 = no limit
    memory_colors: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_MEMORY_COLORS))
    hot_cue_colors: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_HOT_CUE_COLORS))
    source: str = "defaults"

    def memory_color_code(self, role: str) -> int:
        return MEMORY_COLOR_CODES[self.memory_colors[role]]

    def memory_color_hex(self, role: str) -> str:
        return COLOR_HEX[self.memory_colors[role]]

    def hot_cue_color_index(self, pad: str) -> int:
        return HOT_CUE_COLOR_INDEX[self.hot_cue_colors[pad]]

    def hot_cue_color_hex(self, pad: str) -> str:
        return COLOR_HEX[self.hot_cue_colors[pad]]


class SettingsError(ValueError):
    pass


def _find_settings_file() -> Path | None:
    env = os.environ.get("DJCUES_SETTINGS")
    if env:
        if env == "defaults":
            return None
        path = Path(env)
        if not path.is_file():
            raise SettingsError(f"DJCUES_SETTINGS points to a missing file: {path}")
        return path
    for candidate in (
        Path.cwd() / "cue-settings.toml",
        Path(__file__).resolve().parents[2] / "cue-settings.toml",
    ):
        if candidate.is_file():
            return candidate
    return None


def _positive_int(name: str, value, allow_zero: bool = False) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0 or (value == 0 and not allow_zero):
        rule = "a whole number of 0 or more" if allow_zero else "a whole number above 0"
        raise SettingsError(f"'{name}' must be {rule}, got {value!r}")
    return value


def parse_settings(data: dict, source: str = "inline") -> Settings:
    """Build Settings from a parsed TOML dict, validating every value."""
    s = Settings(source=source)
    general = data.get("general", {})
    s.loop_bars = _positive_int("loop_bars", general.get("loop_bars", s.loop_bars))
    s.warning_bars = _positive_int("warning_bars", general.get("warning_bars", s.warning_bars))
    s.fill_every_bars = _positive_int(
        "fill_every_bars", general.get("fill_every_bars", s.fill_every_bars), allow_zero=True)
    s.merge_within_bars = _positive_int(
        "merge_within_bars", general.get("merge_within_bars", s.merge_within_bars), allow_zero=True)
    s.max_memory_cues = _positive_int(
        "max_memory_cues", general.get("max_memory_cues", s.max_memory_cues), allow_zero=True)

    for role, color in data.get("memory_colors", {}).items():
        if role not in MEMORY_ROLES:
            raise SettingsError(
                f"Unknown memory cue purpose '{role}'. Use one of: {', '.join(MEMORY_ROLES)}")
        color = str(color).lower()
        if color not in MEMORY_COLOR_CODES:
            raise SettingsError(
                f"Memory cue color '{color}' for '{role}' is not supported. "
                f"Use one of: {', '.join(MEMORY_COLOR_CODES)}")
        s.memory_colors[role] = color

    for pad, color in data.get("hot_cue_colors", {}).items():
        pad = str(pad).upper()
        if pad not in DEFAULT_HOT_CUE_COLORS:
            raise SettingsError(f"Unknown hot cue pad '{pad}'. Use A to H.")
        color = str(color).lower()
        if color not in HOT_CUE_COLOR_INDEX:
            raise SettingsError(
                f"Hot cue color '{color}' for pad {pad} is not supported. "
                f"Use one of: {', '.join(HOT_CUE_COLOR_INDEX)}")
        s.hot_cue_colors[pad] = color

    return s


def load_settings() -> Settings:
    path = _find_settings_file()
    if path is None:
        return Settings()
    with open(path, "rb") as f:
        try:
            data = tomllib.load(f)
        except tomllib.TOMLDecodeError as e:
            raise SettingsError(f"Could not read {path}: {e}") from e
    return parse_settings(data, source=str(path))


_cached: Settings | None = None


def get_settings() -> Settings:
    """Settings for this run (read once)."""
    global _cached
    if _cached is None:
        _cached = load_settings()
    return _cached
