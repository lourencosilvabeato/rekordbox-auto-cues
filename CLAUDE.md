# CLAUDE.md — djcues-techno

Context for an agent picking this project up. Human docs are in `README.md` (setup, cue system tables, usage, changes from the original); read it too.

## What this is

A fork of [mcroydon/djcues](https://github.com/mcroydon/djcues) (BSD-3-Clause) that reads the rekordbox database (`master.db`, via pyrekordbox), uses rekordbox's phrase analysis (PSSI), vocal detection (PVDI, `.2EX` files) and beat grid to propose **8 hot cues + colored memory cues** per track, shows them in a browser review page, and writes accepted cues back to `master.db`.

It is step 3 of the owner's DJ pipeline: **download tracks from Soulseek (separate repo) → import + analyze in rekordbox → djcues → move to the DJ computer by USB**. The downloader is https://github.com/lourencosilvabeato/soulseek-playlist-downloader (local `C:\Users\loure\Music\DJ\Techno`). The two only share files on disk, no code.

- Repo: https://github.com/lourencosilvabeato/djcues-techno (private). Default branch **`techno`** = this version. `main` = mirror of upstream. Remotes: `origin` (fork), `upstream` (mcroydon/djcues).
- Local clone: `C:\Users\loure\Music\DJ\djcues`
- Owner: techno DJ, Pioneer DDJ-FLX4, rekordbox **free plan** (Export mode is enough: djcues writes the DB directly), no Cloud Library Sync. Two Windows PCs:
  - **prep PC** (this one): downloading, rekordbox test library, running djcues. Rekordbox was installed here on 2026-12-09.
  - **DJ PC**: the real rekordbox library, used to play. Tracks/cues move over by USB export (or XML, or djcues runs there).

## Commands

- `uv sync` to install, `uv run pytest` to test (64 tests passing, on synthetic tracks; 5 in `test_db.py` need a library with a "Processed" playlist and are skipped otherwise), `uv run djcues <cmd>`.
- CLI: `propose`, `viz`, `review`, `apply [--dry-run]`, `compare`. `propose/viz/review/compare` are read-only.
- Python ≥ 3.11 (stdlib `tomllib`). Windows PowerShell environment.

## Code map

- `cue-settings.toml` (repo root): loop/warning/fill/merge/cap values, memory cue colors by purpose, hot cue colors by pad. Read by `src/djcues/settings.py` (`load_settings`/`get_settings`, color → ColorTableIndex tables; `"orange": 38` is the unconfirmed one).
- `strategy.py`: `build_sections()` joins consecutive same-label phrases; `CueStrategy` holds the hot cue rules (A–H) and memory cue generation (merge within 4 bars by priority, optional cap).
- `db.py`: pyrekordbox reader (playlist lookup, beat grid, phrases, existing cues, waveform PWV5, vocal track from `.2EX` in the `share` folder next to `master.db`).
- `writer.py`: `backup_database()` then `write_cues_for_track()` / `apply_session()`. Writes the DB only, not ANLZ files.
- `review.py` + `server.py`: review HTML and local server, saving `<playlist>-session.json`. `viz.py`: timeline HTML.
- `tests/test_memory_cues.py`: tests for this fork's cue system. `docs/superpowers/`: upstream's original design/plan docs (historical).

## The agreed cue system (decided with the owner, don't change without asking)

- Memory cues by purpose, 5 colors: **green** mix point (start, outro), **orange** warning 16 bars before Drop/Breakdown/Drop 2/Outro, **red** drops, **blue** breakdowns/low-energy, **aqua** other phrase changes + a marker every 32 bars in long sections.
- Hot cues: A first beat; **B** 8-bar groove loop at the first Up (fallback: 16 bars after beat 1 if it collides with A/C or lands after the drop); **C** unchanged (first strong vocal, else last Up before drop); D drop; E breakdown; **F** first Chorus after the breakdown, energy method only as backup; G outro; **H** 8-bar loop in the last 16 bars.
- Loops are 8 bars. Hot cue colors match the memory cue colors.
- Why: the owner found upstream's memory cues too sparse for techno.

## Status and next steps (2026-12-11)

Reading works on the prep PC's real library (rekordbox 7.3.0, pyrekordbox 0.4.4): `CueStrategy().propose()` ran on 8 test tracks (imported from `Techno\.session\aifftest`, not in a playlist). "Die Tonight" had 0 phrases there. `review` and `apply` are still untested on a real library. The owner plans to run djcues for real on the DJ PC, after a small test here. Steps 1 and 3 below are mostly done:
1. On the prep PC: import a few techno tracks into rekordbox **with phrase analysis on** (Preferences → Analysis), put them in a test playlist, close rekordbox.
2. Read-only first: `propose` / `review`. Then `apply --dry-run`, then a real `apply`.
3. Confirm pyrekordbox 0.4.4 opens the current rekordbox `master.db` (upgrade to 0.5.0 if not).
4. Confirm the orange **hot cue** ColorTableIndex: set an orange hot cue by hand, read its `ColorTableIndex`, update `settings.py` if it isn't 38.
5. Check cue positions on real tracks in the review page and tune the rules with the owner.

Known gap: in the review page, moving a hot cue moves its memory cues in the saved session, but their markers only redraw after a reload.

## Rules

- **Never touch the DJ PC's real library** from here. Keep the prep PC's test library from being exported/synced into it until cues are verified.
- `apply` replaces **all** cues on a track (after confirmation) and needs rekordbox **closed**, which djcues does not check. `master.db` is backed up before each write. Never run a non-dry-run `apply` without the owner's go-ahead.
- Work on `techno`. Keep `main` a clean mirror of upstream (merge `upstream/main` → `main` → `techno`).
- Keep `README.md` and this file in sync with behavior changes. Keep the attribution to the original project.
- The owner wants questions asked **before** acting on anything ambiguous. Commit/push only when asked; messages end with the attribution line given by the harness.
