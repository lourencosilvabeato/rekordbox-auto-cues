# Rekordbox Auto Cues

This tool sets hot cues and memory cues on your tracks for you. It reads the analysis rekordbox already made (intro, build-up, drop, breakdown, outro), works out where the cues should go and shows them in your browser. The ones you accept are saved in rekordbox. You run it with the command `djcues`, the name of the project it is based on.

- **Up to 8 hot cues per track**, always on the same pads: drop on D, breakdown on E, outro on G...
- **Colored memory cues**, with a warning before each big change
- **Rules per style**: techno, house, hip hop, pop, baile funk and kizomba
- **You approve everything** before it is saved, and your library is backed up first

![Proposed cues for one track: hot cues A to H above the waveform, memory cues below](djcues.png)

> **Status: beta.** Proposing and saving cues is tested on a real rekordbox 7 library on Windows: 1,131 songs in all styles, and every cue was saved as proposed. Where the cues land is still a best guess: about 1 song in 4 got a **CHECK** label, most often in hip hop and pop. So **start with a small playlist** and listen. Techno is the most tested style; kizomba the least (11 songs). macOS should work but is untested.

## What you need

- **rekordbox 6 or 7** (the free plan is enough), with your tracks imported
- **Python 3.11 or newer**, **[uv](https://docs.astral.sh/uv/)** and **Git**

On Windows, install the programs from PowerShell, then close and reopen it:

```powershell
winget install --id Python.Python.3.12 -e
winget install --id astral-sh.uv -e
winget install --id Git.Git -e
```

## Install

```powershell
git clone https://github.com/lourencosilvabeato/rekordbox-auto-cues.git
cd rekordbox-auto-cues
uv sync
```

If Git says `Repository not found`, the repo is private at the moment: ask the owner to invite your GitHub account, then sign in with it when Git asks.

Run every command below from this folder. To update later: `git pull`, then `uv sync`.

## Quick start

> **Warning:** djcues **replaces all cues** on the tracks you accept. Leave out tracks whose cues you set by hand.

### 1. Prepare the tracks in rekordbox

1. Back up your library: *File → Library → Backup Library*.
2. Open *Preferences → Analysis* and turn on **Phrase** and **Vocal**.
3. Import your tracks and wait for the analysis to finish. Tracks analyzed before step 2 need it again: select them, right-click, *Analyze Track*.
4. Put 5 to 10 tracks in a new playlist, for example `djcues test`.

### 2. Review the cues

```powershell
uv run djcues review "djcues test" --all --style techno
```

Use one style per playlist:

| Music | `--style` |
|---|---|
| Techno, hard dance | `techno` (used when you leave `--style` out) |
| House | `house` |
| Hip hop | `hiphop` |
| Pop | `pop` (same rules as `hiphop`) |
| Baile funk | `funk` |
| Kizomba | `kizomba` |

A page opens in your browser. For each track:

- **Accept** or **Skip** it. Listen first to tracks with a **CHECK** label: djcues had to guess something there.
- To move a cue, click it and press the left or right arrow (one bar at a time). **Delete** drops it.

When you are done, press `Ctrl+C` in PowerShell. Don't run `review` again halfway through: it starts over.

### 3. Save them in rekordbox

**Close rekordbox**, then:

```powershell
uv run djcues apply djcues-test-session.json --dry-run   # only shows how much would be written
uv run djcues apply djcues-test-session.json             # writes the cues
```

The file is named after your playlist; `review` prints the exact command.

Open rekordbox and check the tracks. Happy? Repeat with a bigger playlist.

## Where the cues go

### Hot cues

| Pad | Techno and house | Hip hop, pop, baile funk, kizomba |
|---|---|---|
| **A** | First beat | First beat |
| **B** | Loop to mix in | Loop to mix in |
| **C** | Vocal or build-up | First vocal |
| **D** | Drop | First big moment (hook or beat drop) |
| **E** | Breakdown | Where it comes down |
| **F** | Second drop | Next big moment |
| **G** | Outro: start mixing out | Outro: start mixing out |
| **H** | Loop to mix out | Loop to mix out |

A pad stays empty when the song has nothing that fits it. The review page says why.

### Memory cues

Hot cues are for jumping. Memory cues are markers that show you what is coming, and the color tells you what kind of change it is:

| Color | Meaning | Techno and house | Hip hop, pop, baile funk, kizomba |
|---|---|---|---|
| **Green** | Mix in or out | Start of the track and start of the outro (pad G) | Same |
| **Orange** | Change coming | 16 bars before the drop, breakdown, second drop and outro | 4 bars before each big moment and the outro |
| **Red** | Drop | Every drop | Every big moment (hook or beat drop) |
| **Blue** | Breakdown | Every breakdown or quiet part | Every break or cut in the beat |
| **Aqua** | Other changes | Every other new section, plus a marker every 32 bars in long ones | Where a verse or the MC starts |

- **No clutter:** when two cues would sit very close together, only the more important one stays. Nothing is placed after the outro starts.
- **They follow the hot cues:** if you move the drop (D) in the review page, its red cue and its orange warning move with it.
- **Older CDJs** load only 10 memory cues from USB. Set `max_memory_cues = 10` in `cue-settings.toml` if you play on those.

The exact rules for both kinds are in [Cue rules](docs/cue-rules.md).

## Make it yours

Open `cue-settings.toml` in any text editor to change the colors, loop length, how early the warnings come and how many memory cues you get. Each line has a note. Save it and run `review` again. The lengths in that file are for techno and house; the colors and the memory cue limit are for every style.

For a single run, `--offset 8` changes the warning distance and `--loop-bars 4` the loop length, both in bars.

To change the rules themselves, see [Changing the code](docs/development.md).

## All commands

Use a track name instead of `--all` to work on one track, and add `--style` for anything but techno. Only `apply` changes your library.

| Command | What it does |
|---|---|
| `uv run djcues review "Playlist" --all` | Review page: accept, move or skip cues |
| `uv run djcues apply file-session.json` | Saves the accepted cues in rekordbox |
| `uv run djcues propose "Playlist" --all` | Prints the cues it would set, and why |
| `uv run djcues viz "Playlist" --all` | Makes a page with the waveform, phrases and cues. Add `--compare` to see your current cues next to them |
| `uv run djcues compare "Playlist" --all` | Scores its cues against yours, on tracks you cued by hand |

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
| Changes in the review page are not saved | The page stops saving after 30 minutes without use, or when you press `Ctrl+C`, and doesn't warn you. What you did before that is in the session file and can still be applied. Running `review` again starts over |
| A moved cue's memory cues stay in place in the review page | Only on screen: reload the page |

## Taking the cues to another computer

Either run djcues there, or carry the tracks over with a USB drive: export the playlist to it from rekordbox, plug it into the other computer and drag the playlist into the Collection. Put music files where they will stay *before* importing them, because rekordbox loses track of files that move.

## More

- [Cue rules](docs/cue-rules.md): where each cue goes, per style
- [Changing the code](docs/development.md): how it works, project structure, tests, changes from the original
- [soulseek-playlist-downloader](https://github.com/lourencosilvabeato/soulseek-playlist-downloader): downloads the songs of a Spotify playlist, the step before this one
- [Credits](CREDITS.md): based on [djcues](https://github.com/mcroydon/djcues) by Matt Croydon
