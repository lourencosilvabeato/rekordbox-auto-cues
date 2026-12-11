# djcues (techno cue system)

> Based on [mcroydon/djcues](https://github.com/mcroydon/djcues) by Matt Croydon (BSD-3-Clause, see `LICENSE`). This version adds a techno-oriented cue system: memory cues colored by purpose, a settings file, and Windows support.

Automated hot cue and memory cue placement for rekordbox, based on phrase analysis (PSSI), vocal detection (PVDI), and a standardized cue strategy.

djcues reads your rekordbox database, analyzes each track's phrase structure and vocal content, proposes cue placements following your cue system, and lets you review, adjust, and apply them back to the database.

![Screenshot of djcues visualization](djcues.png)

## Why this version exists

The original djcues places at most 8 memory cues, each tied to a hot cue
(mostly "16 bars before" markers, two of them doubled on bar 1). For techno
that was too sparse: no marker on the drop or breakdown itself, nothing for
sections in between. This version keeps the review-then-apply workflow and
changes the cue system (see [Cue System](#cue-system)):

- memory cues on the track's real structure, in 5 colors by purpose
- B and H moved off duplicate positions; F always means "second drop"
- 8-bar loops, hot cue colors matched to memory cue colors
- a settings file instead of editing code
- Windows support and a few bug fixes (see [Changes from the original](#changes-from-the-original))

## Setup this was built for

- **Two Windows computers.** A prep computer (downloading and preparing
  tracks, testing djcues) and a DJ computer (the real rekordbox library,
  used to play).
- **Pioneer DDJ-FLX4** on the DJ computer. It unlocks rekordbox's
  Performance mode while connected.
- **rekordbox free plan.** djcues only needs the library side of rekordbox
  (import, analysis, cues, playlists), which the free plan includes in
  **Export mode**, with or without the controller. djcues reads and writes
  rekordbox's database (`master.db`) directly, so the plan doesn't matter to it.
- **No Cloud Library Sync** (paid plans only), so tracks and cues move
  between the computers by USB drive (see [Moving tracks and cues to the DJ computer](#moving-tracks-and-cues-to-the-dj-computer)).

### Before running djcues

1. In rekordbox, **Preferences → Analysis**: turn on **phrase analysis**
   (and vocal detection if offered) *before* importing and analyzing tracks.
   Without phrases, most cues have nothing to work from.
2. Put the tracks in a playlist.
3. **Close rekordbox** before `djcues apply`. djcues does not check this itself.
4. djcues **replaces all existing cues** on a track it writes (after asking),
   including memory cues set by hand. Point it at playlists you haven't cued
   by hand. `master.db` is backed up before every write.

### Workflow

1. Download / prepare tracks on the prep computer, import them into
   rekordbox and let it analyze them (phrase analysis on).
2. Close rekordbox. Run `uv run djcues review "Playlist" --all`, check
   each track in the browser page, accept / nudge / skip.
3. `uv run djcues apply <playlist>-session.json --dry-run`, then without
   `--dry-run`.
4. Open rekordbox and check the cues.
5. Move the tracks (with their cues) to the DJ computer by USB drive, or
   run djcues directly on the DJ computer.

### Moving tracks and cues to the DJ computer

Without Cloud Library Sync:

- **USB drive (recommended):** in rekordbox on the prep computer, export the
  playlists to a USB drive. On the DJ computer, plug it in and drag the
  tracks/playlists from the drive into the Collection. Cues and beat grids
  come with them.
- **rekordbox XML:** *File → Export Collection in xml format*, copy the XML
  and the music files (same folder path if possible), then on the DJ
  computer enable *Preferences → View → Layout → rekordbox xml*, point
  *Preferences → Advanced → rekordbox xml* at the file and import from the
  sidebar.
- **Or run djcues on the DJ computer** itself (install steps below).

Keep the prep computer's library separate from the real one until the cues
have been checked: anything synced or exported from a test run ends up in
the real library.

### Running djcues on the DJ computer

1. Copy the playlist folders (the music) to the DJ computer and put them where
   they will stay: rekordbox loses track of files that move.
2. Back up its library: *File → Library → Backup Library*.
3. Turn on phrase analysis (*Preferences → Analysis*), import the folders and
   wait for the analysis to finish.
4. Put only the new tracks in a playlist. djcues replaces every cue on the
   tracks it writes, so leave out tracks cued by hand.
5. Install djcues (below), close rekordbox, then follow steps 2-4 of the
   [workflow](#workflow).

The downloader isn't needed there, only the music files. Tags and genres are
inside the files, so they come along.

### Status (December 2026)

- Built and covered by automated tests (made-up tracks): 64 passing. Five more
  tests need a real library with a playlist called "Processed"; otherwise they
  are skipped.
- **Reads a real rekordbox 7.3.0 library** (2026-12-11, pyrekordbox 0.4.4):
  proposals came out for 8 analyzed techno files. One of them had no phrases
  stored, so it only got 3 of the 8 hot cues: re-analyze such tracks.
- **Writing cues to a real library is not tested yet.** Next: the review page,
  then a dry run, then a real write, on a small test playlist.
- To confirm on a real library:
  - the orange **hot cue** color value for pad C (`38` is a best guess):
    set an orange hot cue by hand on one track and read its `ColorTableIndex`
  - the cue positions on real techno tracks, via the review page
- Known gap: in the review page, moving a hot cue moves its memory cues in
  the saved session, but their markers only move on screen after a reload.

## Installation

Requires Python 3.11+, [uv](https://docs.astral.sh/uv/) and Git.

On Windows (PowerShell), if they are missing:

```powershell
winget install --id Python.Python.3.12 -e
winget install --id astral-sh.uv -e
winget install --id Git.Git -e
```

Close and reopen the terminal, then:

```powershell
git clone https://github.com/lourencosilvabeato/djcues-techno.git
cd djcues-techno
uv sync
```

The repo is private, so the clone asks you to sign in to GitHub once.
Run commands with `uv run djcues <command>`. To update later: `git pull`
then `uv sync`.

Branches: `techno` (default) is this version; `main` mirrors the original
project. To bring in updates from the original:

```powershell
git remote add upstream https://github.com/mcroydon/djcues.git   # once
git fetch upstream
git checkout main; git merge upstream/main; git checkout techno; git merge main
```

## Cue System

This fork uses a cue system tuned for techno: 8 hot cues, plus memory cues
placed on the track's structure and colored by purpose. Colors, loop length,
warning distance and the other rules live in `cue-settings.toml`.

### Hot cues

| Pad | Hot Cue         | Color  | Where it goes |
|-----|-----------------|--------|---------------|
| A   | First Beat      | Green  | Beat 1 |
| B   | Groove Loop     | Green  | 8-bar loop at the first Up (or Verse) section before the Drop. If that lands on A or C, or after the Drop: 16 bars after the first beat |
| C   | Vocal / Buildup | Orange | First strong vocal before the Drop; without vocals, the last Up before the Drop |
| D   | Drop            | Red    | First Chorus after 20% of the track |
| E   | Breakdown       | Blue   | First Down/Bridge after the Drop |
| F   | Drop 2          | Red    | First Chorus after the Breakdown (or after the Drop, past the end of the first drop). If none is labeled: first energy recovery after the Drop |
| G   | Outro           | Green  | First Outro phrase |
| H   | Outro Loop      | Green  | 8-bar loop starting 16 bars before the end (Outro start if the outro is shorter) |

### Memory cues

| Color  | Purpose    | Where |
|--------|------------|-------|
| Green  | Mix point  | Track start, outro start |
| Orange | Warning    | 16 bars before the Drop, Breakdown, Drop 2 and Outro |
| Red    | Drop       | Drop, Drop 2 and other drop sections |
| Blue   | Breakdown  | Breakdown and other low-energy sections |
| Aqua   | Structure  | Other phrase changes, plus a marker every 32 bars inside long sections |

Consecutive phrases with the same label are treated as one section, so a
drop that rekordbox splits in two gets no marker in the middle. Memory cues
closer than 4 bars are merged, keeping the more important one
(drop/breakdown/mix point > warning > phrase change > fill-in marker).
`max_memory_cues` caps the count (older CDJs reading USB load only 10).

In the review page, moving or skipping a hot cue also moves or skips the
memory cues that belong to it (e.g. moving D moves the red Drop cue and its
orange warning).

Note: the orange **hot cue** color value (pad C) is a best guess and still
needs confirming against a hot cue colored orange by hand in rekordbox. The
memory cue colors are confirmed.

## Usage

### Preview cues for a track

```bash
djcues propose "Playlist Name" "Track Name"
```

### Visualize with waveform, phrases, and vocal detection

```bash
# Single track
djcues viz "Playlist Name" "Track Name"

# Entire playlist
djcues viz "Playlist Name" --all

# Compare proposals against existing cues
djcues viz "Playlist Name" "Track Name" --compare
```

### Review and apply cues

```bash
# Launch interactive review in browser
djcues review "Playlist Name" --all

# Apply accepted cues to rekordbox (requires rekordbox to be closed)
djcues apply <session-file.json>

# Preview what would be written
djcues apply <session-file.json> --dry-run
```

In the review UI:
- **Accept** / **Skip** per track or use **Accept All**
- Click a cue marker to select it, then use arrow keys to nudge by 1 bar
- Press Delete to skip an individual cue
- Moving or skipping a hot cue also moves or skips the memory cues that belong to it (its event cue and its orange warning)

### Compare accuracy against curated tracks

```bash
djcues compare "Processed" --all
```

## Changes from the original

- **Memory cues** are generated from the track structure instead of one per
  pad: any number per track, each with its own color, label and purpose.
  Consecutive phrases with the same label are joined into one section;
  cues closer than `merge_within_bars` are merged by priority; optional cap.
- **Hot cues:** B = groove loop at the first Up/Verse (fallback 16 bars after
  the first beat); F = first drop after the breakdown, with the energy method
  only as backup (and its first recovery, not the second); H = loop 16 bars
  before the end; loops 8 bars; colors from `cue-settings.toml`.
- **Bug fix:** memory cues used to take their color, label and loop setting
  from their *number*. On a track with a missing hot cue (e.g. no detected
  drop) every later memory cue got the wrong name and color. Each memory cue
  now carries its own.
- **Bug fix:** moving a loop's start in the review page no longer changes its
  length.
- **Windows:** vocal analysis files (`.2EX`) are found in the `share` folder
  next to `master.db` instead of a hard-coded macOS path. Before this,
  vocal detection silently never worked on Windows.
- `cue-settings.toml` added; `--offset` / `--loop-bars` now default to it.
- Requires Python 3.11+ (uses the built-in TOML reader).

## How It Works

1. **Phrase analysis (PSSI)**: rekordbox analyzes tracks into phrases (Intro, Up, Down, Chorus, Outro). djcues maps these to cue slots using heuristics — e.g., Drop aligns with the first Chorus after 20% of the track.

2. **Vocal detection (PVDI)**: rekordbox's vocal detection data (stored in `.2EX` ANLZ files) provides per-frame vocal confidence. djcues uses the first strong vocal onset to place the Vocal/Buildup cue.

3. **Waveform (PWV5)**: The color waveform detail data is extracted and rendered in the HTML visualizer for visual reference.

4. **Beat grid**: All cue positions are snapped to the beat grid for precise alignment.

## Safety

- **Auto-backup**: `djcues apply` automatically backs up `master.db` before writing
- **Overwrite protection**: Tracks with existing cues require explicit confirmation
- **Close rekordbox before `apply`**: write only while rekordbox is closed (the tool does not check this itself)
- **Read-only by default**: `propose`, `compare`, `viz`, and `review` never modify the database
- **DB-only writes**: Cues are written to `master.db` only (not ANLZ files). rekordbox handles ANLZ sync on USB export.

## Configuration

Edit `cue-settings.toml` (notes inside explain each value). Command-line
options override it for one run:

| Option | Default | Description |
|--------|---------|-------------|
| `--offset` | 16 (from settings) | Bars before Drop/Breakdown/Drop 2/Outro for the orange warning |
| `--loop-bars` | 8 (from settings) | Loop length in bars for B and H |

## Project Structure

```
cue-settings.toml   # Your settings: colors, loop length, warning distance, cap
src/djcues/
    settings.py     # Reads cue-settings.toml, color tables
    models.py       # Data model (Track, CuePoint, Phrase, Section, BeatGrid)
    constants.py    # PSSI mood tables, hot cue pad definitions
    db.py           # Rekordbox database reader
    strategy.py     # Hot cue rules + memory cue generation
    viz.py          # HTML timeline visualizer
    review.py       # Interactive review HTML + session management
    server.py       # Local HTTP server for review sessions
    writer.py       # DB backup and cue writes
    cli.py          # Click CLI (propose, compare, viz, review, apply)
tests/
    test_memory_cues.py  # Tests for this version's cue system
```

## License

BSD 3-Clause. See [LICENSE](LICENSE).

## Colophon

Under the hood, djcues leverages [pyrekordbox](https://pyrekordbox.readthedocs.io) to interact with the [Rekordbox](https://rekordbox.com) database. It also makes extensive use of [analysis files](https://pyrekordbox.readthedocs.io/en/latest/formats/anlz.html#) from Rekordbox. Other dependencies include [click](https://click.palletsprojects.com/en/stable/) and [pytest](https://docs.pytest.org/en/stable/).

This project was created in fleeting free moments with the help of [Claude Opus 4.6](https://www.anthropic.com/news/claude-opus-4-6) and [Superpowers](https://github.com/obra/superpowers).