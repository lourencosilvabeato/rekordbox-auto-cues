# djcues: automatic cue points for techno and house in rekordbox

djcues reads the phrase analysis rekordbox already made for your tracks (intro, build-up, drop, breakdown, outro), works out where the cue points should go, shows them to you in your browser, and saves the ones you accept into rekordbox.

- **8 hot cues per track**, always on the same pads: drop on D, breakdown on E, outro on G...
- **Color-coded memory cues**, with a warning 16 bars before each big change
- **You approve everything** before it is saved, and your library is backed up first

![Proposed cues for one track: hot cues A to H above the waveform, memory cues below](djcues.png)

It has one set of rules for techno and hard dance (the default), one for [house](#house), and three for [music with vocals](#hip-hop-pop-baile-funk-and-kizomba): hip hop and pop, baile funk, and kizomba. Other music with clear drops and breakdowns can work too. It builds on [mcroydon/djcues](https://github.com/mcroydon/djcues) by Matt Croydon; see [what is different](#changes-from-the-original).

> **Status: beta.** Reading tracks and proposing cues works on a real rekordbox 7.3.0 library on Windows. The house rules are new and were tuned on 24 songs, the hip hop/pop rules on 18, baile funk on 8 and kizomba on only 4. Saving cues is only covered by automated tests so far, so **try it on a small playlist first**. It should also run on macOS, but that is untested.

## What you need

- **rekordbox 6 or 7** (the free plan is enough) with your tracks imported
- **Python 3.11+**, **[uv](https://docs.astral.sh/uv/)** and **Git**

On Windows, install what is missing from PowerShell, then close and reopen it:

```powershell
winget install --id Python.Python.3.12 -e
winget install --id astral-sh.uv -e
winget install --id Git.Git -e
```

## Install

```powershell
git clone https://github.com/lourencosilvabeato/djcues-techno.git
cd djcues-techno
uv sync
```

Run every command below from this folder. To update later: `git pull`, then `uv sync`.

## Quick start

**In rekordbox:**

1. Back up your library: *File → Library → Backup Library*.
2. Open *Preferences → Analysis* and turn on **Phrase** and **Vocal**.
3. Import your tracks and wait for the analysis to finish. Tracks analyzed before step 2 have to be analyzed again: select them, right-click, *Analyze Track*.
4. Put 5 to 10 tracks in a new playlist, for example `djcues test`.

> **Warning:** djcues **replaces all cues** on the tracks you accept. Leave out tracks whose cues you set by hand.

**In PowerShell:**

5. Open the review page in your browser:

   ```powershell
   uv run djcues review "djcues test" --all                 # techno
   uv run djcues review "djcues test" --all --style house   # house
   uv run djcues review "djcues test" --all --style hiphop  # hip hop
   uv run djcues review "djcues test" --all --style pop     # pop (same rules as hiphop)
   uv run djcues review "djcues test" --all --style funk    # baile funk
   uv run djcues review "djcues test" --all --style kizomba # kizomba
   ```

   Use one style per playlist. Listen first to tracks with a **CHECK** label: djcues had to guess something there. Don't run `review` again halfway through, it starts the session over.

   **Accept** or **Skip** each track. To move a cue, click it and press the left or right arrow (one bar at a time); **Delete** drops it. When you are done, press `Ctrl+C` in PowerShell.

6. **Close rekordbox**, then save the cues:

   ```powershell
   uv run djcues apply djcues-test-session.json --dry-run   # only shows how much would be written
   uv run djcues apply djcues-test-session.json             # writes the cues
   ```

7. Open rekordbox and check the tracks. Happy? Repeat with a bigger playlist.

The session file is named after your playlist; step 5 prints the exact command to use.

## Cue System

The words used below: a **bar** is 4 beats. A **drop** is a full-power part, a **breakdown** is a part where the kick and bass fall away, and a **groove** is a steady part with a beat. rekordbox calls them *Chorus*, *Down* (or *Bridge*) and *Up* (or *Verse*).

Up to 8 hot cues, plus memory cues
placed on the track's structure and colored by purpose. Colors, loop length,
warning distance and the other rules live in `cue-settings.toml`.

### Hot cues

These are the techno rules. [House](#house) changes some of them.

| Pad | Hot Cue         | Color  | Where it goes |
|-----|-----------------|--------|---------------|
| A   | First Beat      | Green  | Beat 1 |
| B   | Groove Loop     | Green  | 8-bar loop at the first section after the intro with real energy (Up, Verse or Chorus), always before C and D. Shorter loop if 8 bars would run into them |
| C   | Vocal / Buildup | Orange | First clear vocal between the end of B's loop and the Drop. Without one: the last Up before the Drop, else the breakdown before it, else 8 bars before it |
| D   | Drop            | Red    | First Chorus after 20% of the track, moved back to where that drop begins if rekordbox split it. A groove that starts in the first 10% is skipped. If no drop follows, but an earlier drop has a breakdown (8+ bars) before this one, D goes to the earlier drop |
| E   | Breakdown       | Blue   | First Down/Bridge after the Drop. If none: a quiet section after the Drop that rekordbox named differently, else the breakdown just before the Drop, else a loud section after the Drop where the bass drops out |
| F   | Drop 2          | Red    | First Chorus after the Breakdown (or after the Drop, past the end of the first drop). If none is labeled: an Outro at full power right after a real breakdown, else the first energy recovery after the Drop |
| G   | Outro           | Green  | Mix-out point: the last full-energy section with at least 14 bars of music left (silence at the end does not count). Short endings: the last 8-bar step after the last drop where H's loop (or half of it) fits |
| H   | Outro Loop      | Green  | The last clean 8 bars from G on (no fill, fade or gap of more than a beat), to hold the groove during a transition. Same place as G when nothing later is clean; 4 bars when no 8 are. Never runs past the end of the music |

### Empty pads

A pad stays empty when the song has nothing that fits it (no breakdown, no
second drop). The review page gives the reason under *Placement Notes*.

### When rekordbox misreads a song

djcues checks rekordbox's section names against the loudness and bass. If a
"drop" has no power, or a "breakdown" before a later drop is at full power, it
keeps the section boundaries but names the sections from the sound. The review
page then shows a **CHECK** label on that track. Tracks that rekordbox read as a
calmer song (Verse/Bridge) but that sound consistent only get the label.

### House

Add `--style house` to `propose`, `viz`, `review` or `compare` for house playlists. Techno is the default and is not affected. The differences:

| Pad | House rule |
|---|---|
| **D** | The first full groove, even in the first 20% of the song, when a breakdown follows it or the same groove runs on into the drop |
| **E** | The first breakdown that has a drop after it. A part without bass for 8 bars (4 if it is also quiet) is a breakdown, whatever rekordbox calls it. If there is none: the biggest dip in the groove, with a CHECK label |
| **F** | The drop after that breakdown |
| **B, C** | When B leaves no room for C, B moves earlier. They always come before D: when the song starts with its drop, B gets a shorter loop (down to 1 bar) in the intro and C sits 1 to 4 bars before D, with a CHECK label |

A pad still stays empty when nothing in the song fits it.

### Hip hop, pop, baile funk and kizomba

Every pad keeps the same job in all styles: **B** gets you in, **C** is the vocal, **D** the big moment, **E** the quiet part, **F** the next big moment, **G/H** get you out. What counts as each one depends on the style:

| Pad | `hiphop`, `pop`, `kizomba` | `funk` (baile funk) |
|---|---|---|
| **A** | Beat 1 | Beat 1 |
| **B** | 4-bar loop at the opening, not on silence. `kizomba`: 8-bar loop at the first part you can hear, shorter if it would run into C or D | 4-bar loop at the opening |
| **C** | The first vocal: a verse, or the hook if the song opens with it | The MC alone, up to 8 bars before the beat drops |
| **D** | The first **peak** after C: a hook, or the beat coming back after a cut | The first time the beat drops in after C |
| **E** | Where the song comes down between D and F: a part rekordbox calls *Down* or *Bridge* (even a loud one), a cut in the beat, a weaker part, or else where the hook ends | The beat cuts out |
| **F** | The next peak after D | The beat comes back |
| **G** | Start of the outro if it still has energy for 6 bars or more, else the last part with energy and at least 8 bars left | Same |
| **H** | Loop at G, as long as B's | 4-bar loop at G |

`hiphop` and `pop` are two names for the same rules. If the first verse only comes after the second hook, C goes to the build-up before the first one. E stays empty when the song only comes down after G.

**Finding the hook** (`hiphop`, `pop`, `kizomba`). rekordbox's names are often wrong here: it may call a hook a verse, or the whole song *Chorus*. So djcues first looks in the waveform for a part of 8 bars or more that comes back almost the same later on. Without one it uses rekordbox's *Chorus* names and adds a **CHECK** label.

**Finding the beat.** A cut is 3 bars or more without the beat: quiet, or loud but without bass. Shorter gaps are fills. A `funk` song whose beat never clearly cuts out uses the hook rules and gets a **CHECK** label.

**Memory cues.** Red on every peak or drop (numbered from D), orange 4 bars before each of them and the outro, blue on breaks and cuts, aqua where a verse or the MC starts. No warning before breaks and no 32-bar markers. Cues closer than 2 bars are merged.

**Double speed.** rekordbox counts some slow songs twice as fast (a 90 BPM kizomba reads 180). From 165 BPM up, all lengths are doubled, so loops and warnings still last the same real bars. `kizomba` loops are not doubled.

These lengths don't come from `cue-settings.toml`; `--loop-bars` and `--offset` change them for one run. Colors do come from that file.

### Memory cues

These are the techno and house rules; [music with vocals](#hip-hop-pop-baile-funk-and-kizomba) has its own.

| Color  | Purpose    | Where |
|--------|------------|-------|
| Green  | Mix point  | Track start, mix-out point (G) |
| Orange | Warning    | 16 bars before the Drop, Breakdown, Drop 2 and Outro |
| Red    | Drop       | Drop, Drop 2 and other drop sections |
| Blue   | Breakdown  | Breakdown and other low-energy sections. One breakdown lasts until the next drop: changes inside it get no cue |
| Aqua   | Structure  | Other phrase changes, plus a marker every 32 bars inside long sections |

Consecutive phrases with the same label are treated as one section, so a
drop that rekordbox splits in two gets no marker in the middle. Memory cues
closer than 4 bars are merged, keeping the more important one
(drop/breakdown/mix point > warning > phrase change > fill-in marker). An
orange warning also removes aqua cues less than 8 bars before it, and any
between it and the change it announces. Nothing is placed
after the mix-out point.
`max_memory_cues` caps the count (older CDJs reading USB load only 10).

In the review page, moving or skipping a hot cue also moves or skips the
memory cues that belong to it (e.g. moving D moves the red Drop cue and its
orange warning).

Note: the orange **hot cue** color value (pad C) is a best guess and still
needs confirming against a hot cue colored orange by hand in rekordbox. The
memory cue colors are confirmed.

## Make it yours

Open `cue-settings.toml` in any text editor. You can change the colors, the loop length, how early the warnings come, how many memory cues you get, and more; each line has a note. Save it and run djcues again.

`--offset 8` (warning distance) and `--loop-bars 4` (loop length) change those for a single run.

To change where the cues go, you edit the code:

- **Techno rules:** `CueStrategy.propose()` in `src/djcues/strategy.py`, one commented block per pad.
- **House rules:** `src/djcues/house.py`. The limits, such as how little bass counts as a breakdown, are at the top.
- **Songs rules:** `src/djcues/songs.py`, also with its limits at the top.
- **A new style:** add its name to `STYLES` in `strategy.py`, put its rules in their own file like `house.py`, and call them where `propose()` checks `if house`. `--style` then accepts the new name.

Add a test for each rule you change. `tests/test_house.py` shows how to describe a made-up song in a few lines, so you don't need rekordbox to test.

### Use it from Python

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

## All commands

Add a track name instead of `--all` to work on one track. Only `apply` changes anything.

| Command | What it does |
|---|---|
| `uv run djcues propose "Playlist" --all` | Prints the cues it would set, and why |
| `uv run djcues viz "Playlist" --all` | Makes a page with the waveform, phrases and cues |
| `uv run djcues viz "Playlist" --all --compare` | Same, next to the cues you already have |
| `uv run djcues compare "Playlist" --all` | Scores its cues against yours, on tracks you cued by hand |
| `uv run djcues review "Playlist" --all` | Review page: accept, move or skip cues |
| `uv run djcues review "Playlist" --all --style house` | The same with the [house rules](#house) |
| `uv run djcues review "Playlist" --all --style hiphop` | The same for [music with vocals](#hip-hop-pop-baile-funk-and-kizomba): `hiphop`, `pop`, `funk` or `kizomba` |
| `uv run djcues apply file-session.json` | Saves the accepted cues in rekordbox |

## If something goes wrong

| Problem | Fix |
|---|---|
| `Playlist not found` | Type the name exactly as in rekordbox, capitals included |
| `Skipping ... (no phrase data)` | Turn on Phrase in *Preferences → Analysis*, then analyze that track again |
| A track gets only a few hot cues | rekordbox found no drop or breakdown in it. `propose` says which cue was left out and why |
| The drop or breakdown is in the wrong place on house | Run `review` with `--style house` |
| Cues are off the beat | Cues follow rekordbox's beat grid, so check that first. Wrong BPM: correct it. For most music use the Normal analysis mode. For a live drummer or a song that changes tempo, analyze that track in Dynamic. Then run the review again |
| `PermissionError ... masterPlaylists6.xml` | rekordbox is busy saving (for example during analysis). Wait a moment or close it, then try again |
| `rekordbox is running` | Close rekordbox fully before `apply` |
| You want the old cues back | Restore the backup from step 1 (*File → Library → Restore Library*). djcues also leaves a `master-backup-<date>.db` next to rekordbox's `master.db` |
| A moved cue's memory cues stay in place in the review page | Only on screen: reload the page |

## Taking the cues to another computer

Either run djcues there, or carry the tracks over with a USB drive: export the playlist to it from rekordbox, plug it into the other computer and drag the playlist into the Collection. Put music files where they will stay *before* importing them, because rekordbox loses track of files that move.

## How it works

1. **Phrase analysis (PSSI)**: rekordbox analyzes tracks into phrases (Intro, Up, Down, Chorus, Outro). djcues maps these to cue slots using heuristics — e.g., Drop aligns with the first Chorus after 20% of the track.

2. **Vocal detection (PVDI)**: rekordbox's vocal detection data (stored in `.2EX` ANLZ files) provides per-frame vocal confidence. djcues uses the first strong vocal onset to place the Vocal/Buildup cue.

3. **Waveform (PWV5)**: The color waveform detail data is drawn in the HTML pages, and its height tells djcues how loud each section is and where the music really ends (for B, G, H and the F backup).

4. **Beat grid**: All cue positions are snapped to the beat grid. When the tempo changes in a song (Dynamic analysis), djcues follows every beat of rekordbox's grid instead of one BPM.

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

## Development

`uv run pytest` runs the tests. The ones in `test_db.py` need a rekordbox library with a playlist of cued tracks called `Processed` and are skipped otherwise. The `main` branch mirrors the original project; `techno` is this version.

## License

BSD 3-Clause. See [LICENSE](LICENSE).

## Colophon

Under the hood, djcues leverages [pyrekordbox](https://pyrekordbox.readthedocs.io) to interact with the [Rekordbox](https://rekordbox.com) database. It also makes extensive use of [analysis files](https://pyrekordbox.readthedocs.io/en/latest/formats/anlz.html#) from Rekordbox. Other dependencies include [click](https://click.palletsprojects.com/en/stable/) and [pytest](https://docs.pytest.org/en/stable/).

This project was created in fleeting free moments with the help of [Claude Opus 4.6](https://www.anthropic.com/news/claude-opus-4-6) and [Superpowers](https://github.com/obra/superpowers).