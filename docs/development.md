# Changing the code

For setup and use, see the [README](../README.md). For what the rules do, see [Cue rules](cue-rules.md).

## Change the rules

To change where the cues go, you edit the code:

- **Techno rules:** `CueStrategy.propose()` in `src/djcues/strategy.py`, one commented block per pad.
- **House rules:** `src/djcues/house.py`. The limits, such as how little bass counts as a breakdown, are at the top.
- **Hip hop, pop and kizomba rules:** `src/djcues/songs.py`, also with its limits at the top. **Baile funk:** `src/djcues/funk.py`.
- **A new style:** add its name to `STYLES` in `strategy.py`, put its rules in their own file like `house.py`, and call them where `propose()` checks `if house`. `--style` then accepts the new name.

Add a test for each rule you change. `tests/test_house.py` shows how to describe a made-up song in a few lines, so you don't need rekordbox to test.

## Use it from Python

Reading and proposing never change your library:

```python
from djcues.constants import KIND_TO_PAD
from djcues.db import find_playlist, load_playlist_tracks
from djcues.strategy import CueStrategy

playlist = find_playlist("djcues test")
for track in load_playlist_tracks(playlist.ID):
    proposal = CueStrategy(style="house").propose(track)
    print(track.title, proposal.warnings)
    for cue in proposal.hot_cues:
        print(" ", KIND_TO_PAD[cue.kind], cue.comment, round(cue.position_ms / 1000, 1), "s")
```

## How it works

1. **Phrase analysis (PSSI)**: rekordbox analyzes tracks into phrases (Intro, Up, Down, Chorus, Outro). djcues maps these to cue slots using heuristics — e.g., Drop aligns with the first Chorus after 20% of the track.

2. **Vocal detection (PVDI)**: rekordbox's vocal detection data (stored in `.2EX` ANLZ files) provides per-frame vocal confidence. djcues uses the first strong vocal onset to place the Vocal/Buildup cue.

3. **Waveform (PWV5)**: The color waveform detail data is drawn in the HTML pages, and its height tells djcues how loud each section is and where the music really ends (for B, G, H and the F backup).

4. **Beat grid**: All cue positions are snapped to the beat grid. When the tempo changes in a song (Dynamic analysis), djcues follows every beat of rekordbox's grid instead of one BPM.

## Project structure

```
cue-settings.toml   # Your settings: colors, loop length, warning distance, cap
src/djcues/
    settings.py     # Reads cue-settings.toml, color tables
    models.py       # Data model (Track, CuePoint, Phrase, Section, BeatGrid)
    constants.py    # PSSI mood tables, hot cue pad definitions
    db.py           # Rekordbox database reader
    strategy.py     # Hot cue rules + memory cue generation
    house.py        # House rules (--style house)
    songs.py        # Hip hop, pop and kizomba rules, shared parts of funk
    funk.py         # Baile funk: beat drops and cuts
    tempo.py        # Songs whose tempo changes
    viz.py          # HTML timeline visualizer
    review.py       # Interactive review HTML + session management
    server.py       # Local HTTP server for review sessions
    writer.py       # DB backup and cue writes
    cli.py          # Click CLI (propose, compare, viz, review, apply)
tests/
    test_memory_cues.py  # Tests for the techno cue system
    test_house.py        # Tests for the house rules
    test_songs.py        # Tests for the songs rules
    test_tempo.py        # Tests for changing tempo
```

## Tests

`uv run pytest` runs them. The ones in `test_db.py` need a rekordbox library with a playlist of cued tracks called `Processed`, and are skipped otherwise.

## Updates from the original

There is one branch, `main`. To bring in changes from the original project:

```powershell
git remote add upstream https://github.com/mcroydon/djcues.git   # once
git fetch upstream
git merge upstream/main
```

The notice in `CREDITS.md` replaces the original `LICENSE` file, so leave that file out when a merge brings it back.

## Changes from the original

- **House rules** (`--style house`) and **rules for music with vocals** (`--style hiphop`, `pop`, `funk`, `kizomba`), next to the techno ones.
- **Sound check:** rekordbox's section names are compared with the loudness and bass, and doubtful tracks get a CHECK label.
- **Memory cues** are generated from the track structure instead of one per
  pad: any number per track, each with its own color, label and purpose.
  Consecutive phrases with the same label are joined into one section;
  cues closer than `merge_within_bars` are merged by priority; optional cap.
- **Hot cues:** B = groove loop at the first section with energy; C always
  after B; D = start of the whole drop; F = first drop after the breakdown,
  with the energy method only as backup (and its first recovery, not the
  second); G on the last full-energy section with room to mix out, H on the
  last clean loop after it; loops 8 bars; colors from `cue-settings.toml`.
- **Bug fix:** memory cues used to take their color, label and loop setting
  from their *number*. On a track with a missing hot cue (e.g. no detected
  drop) every later memory cue got the wrong name and color. Each memory cue
  now carries its own.
- **Bug fix:** moving a loop's start in the review page no longer changes its
  length.
- **Changing tempo:** grids with more than one BPM work; before, cues drifted off the beat.
- **Windows:** vocal analysis files (`.2EX`) are found in the `share` folder
  next to `master.db` instead of a hard-coded macOS path. Before this,
  vocal detection silently never worked on Windows.
- `cue-settings.toml` added; `--offset` / `--loop-bars` now default to it.
- Requires Python 3.11+ (uses the built-in TOML reader).
