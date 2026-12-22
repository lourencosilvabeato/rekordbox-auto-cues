# Cue rules

Where djcues puts each cue, per style. For setup and use, see the [README](../README.md).

**On this page:** [Techno](#techno) · [Empty pads](#empty-pads) · [Misread songs](#when-rekordbox-misreads-a-song) · [House](#house) · [Hip hop, pop, baile funk and kizomba](#hip-hop-pop-baile-funk-and-kizomba) · [Memory cues](#memory-cues)

The words used below: a **bar** is 4 beats. A **drop** is a full-power part, a **breakdown** is a part where the kick and bass fall away, and a **groove** is a steady part with a beat. rekordbox calls them *Chorus*, *Down* (or *Bridge*) and *Up* (or *Verse*).

Every track gets up to 8 hot cues, plus memory cues placed on its structure and colored by purpose. Colors, loop length, warning distance and more are set in [`cue-settings.toml`](../cue-settings.toml).

## Techno

The default style. [House](#house) changes some of these rules.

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

## Empty pads

A pad stays empty when the song has nothing that fits it (no breakdown, no
second drop). The review page gives the reason under *Placement Notes*.

## When rekordbox misreads a song

djcues checks rekordbox's section names against the loudness and bass. If a
"drop" has no power, or a "breakdown" before a later drop is at full power, it
keeps the section boundaries but names the sections from the sound. The review
page then shows a **CHECK** label on that track. Tracks that rekordbox read as a
calmer song (Verse/Bridge) but that sound consistent only get the label.

## House

Add `--style house` to `propose`, `viz`, `review` or `compare` for house playlists. Techno is the default and is not affected. The differences:

| Pad | House rule |
|---|---|
| **D** | The first full groove, even in the first 20% of the song, when a breakdown follows it or the same groove runs on into the drop |
| **E** | The first breakdown that has a drop after it. A part without bass for 8 bars (4 if it is also quiet) is a breakdown, whatever rekordbox calls it. If there is none: the biggest dip in the groove, with a CHECK label |
| **F** | The drop after that breakdown |
| **B, C** | When B leaves no room for C, B moves earlier. They always come before D: when the song starts with its drop, B gets a shorter loop (down to 1 bar) in the intro and C sits 1 to 4 bars before D, with a CHECK label |

A pad still stays empty when nothing in the song fits it.

## Hip hop, pop, baile funk and kizomba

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

## Memory cues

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
`max_memory_cues` caps the count (older CDJs reading USB load only 10). It works for techno and house only.

In the review page, moving or skipping a hot cue also moves or skips the
memory cues that belong to it (e.g. moving D moves the red Drop cue and its
orange warning).

Note: the orange **hot cue** color value (pad C) is a best guess and still
needs confirming against a hot cue colored orange by hand in rekordbox. The
memory cue colors are confirmed.
