# djcues (techno cue system)

> Based on [mcroydon/djcues](https://github.com/mcroydon/djcues) by Matt Croydon (BSD-3-Clause, see `LICENSE`). This version adds a techno-oriented cue system: memory cues colored by purpose, a settings file, and Windows support.

Automated hot cue and memory cue placement for rekordbox, based on phrase analysis (PSSI), vocal detection (PVDI), and a standardized cue strategy.

djcues reads your rekordbox database, analyzes each track's phrase structure and vocal content, proposes cue placements following your cue system, and lets you review, adjust, and apply them back to the database.

![Screenshot of djcues visualization](djcues.png)

## Installation

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone <repo-url> && cd dj
uv sync
```

Run commands with `uv run djcues <command>`, or activate the venv first:

```bash
source .venv/bin/activate
djcues <command>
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
- Memory cues auto-recalculate when you adjust their hot cue

### Compare accuracy against curated tracks

```bash
djcues compare "Processed" --all
```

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
src/djcues/
    models.py       # Data model (Track, CuePoint, Phrase, BeatGrid)
    constants.py    # PSSI mood tables, cue system definition, color maps
    db.py           # Rekordbox database reader
    strategy.py     # Cue placement heuristics
    viz.py          # HTML timeline visualizer
    review.py       # Interactive review HTML + session management
    server.py       # Local HTTP server for review sessions
    writer.py       # DB backup and cue writes
    cli.py          # Click CLI (propose, compare, viz, review, apply)
```

## License

BSD 3-Clause. See [LICENSE](LICENSE).

## Colophon

Under the hood, djcues leverages [pyrekordbox](https://pyrekordbox.readthedocs.io) to interact with the [Rekordbox](https://rekordbox.com) database. It also makes extensive use of [analysis files](https://pyrekordbox.readthedocs.io/en/latest/formats/anlz.html#) from Rekordbox. Other dependencies include [click](https://click.palletsprojects.com/en/stable/) and [pytest](https://docs.pytest.org/en/stable/).

This project was created in fleeting free moments with the help of [Claude Opus 4.6](https://www.anthropic.com/news/claude-opus-4-6) and [Superpowers](https://github.com/obra/superpowers).