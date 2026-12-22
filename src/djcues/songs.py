"""Rules for music with vocals: hip hop and pop, kizomba, baile funk.

Used by CueStrategy for the styles in SONG_STYLES. Baile funk goes by its beat
(funk.py) and only uses the hooks here when the beat never cuts out. These songs have hooks, verses and breaks
instead of drops. Rekordbox's phrase names miss many hooks (it often calls one a
verse, or calls everything "Chorus"), so hooks are first looked for in the
waveform: a part that comes back almost identical later on is the hook. Without
a clear repeat, rekordbox's "Chorus" phrases are used.

Bars here are rekordbox's bars. Above DOUBLE_TEMPO_BPM rekordbox counts at double
speed (a 90 BPM kizomba reads 180), so every length is doubled there.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from djcues.funk import beat_parts, beat_power, find_beats
from djcues.models import CuePoint, Phrase, Track

LOOP_BARS = 4
WARNING_BARS = 4
MERGE_BARS = 2  # memory cues closer than this are merged
DOUBLE_TEMPO_BPM = 165
SONG_STYLES = ("hiphop", "pop", "funk", "kizomba")  # hiphop and pop are the same rules
KIZOMBA_LOOP_BARS = 8  # slower blends; rekordbox's bars, not doubled
# hiphop, pop, kizomba: a beat coming back after a cut is a peak, like a hook
RETURN_LEAP, RETURN_POWER = 0.25, 0.65  # how much stronger than the cut, and at least this strong
SAME_PEAK_BARS = 4  # a return this close to a hook is that hook
RETURN_SEARCH_BARS = 12  # the beat may creep back: the peak is the next part at full strength
CUT_SNAP_BARS = 4  # a cut starts with the part it is in
COME_DOWN = 0.15  # weaker than the peak by this much
_NAMES = {"A": "First Beat", "B": "Intro Loop", "E": "Break", "G": "Outro", "H": "Outro Loop"}
_VOCAL_NAMES = {**_NAMES, "C": "Vocal", "D": "Peak 1", "E": "Breakdown", "F": "Peak 2"}
PAD_NAMES = {
    "hiphop": _VOCAL_NAMES, "pop": _VOCAL_NAMES,
    "kizomba": _VOCAL_NAMES,
    "funk": {**_NAMES, "C": "MC", "D": "Beat Drop", "E": "Beat Cut", "F": "Beat Back"},
}

# Loudness and bass are shares of the song's own loud / bass-heavy bars.
AUDIBLE = 0.15  # below this a loop would hold (almost) silence
BREAK_LEVEL = 0.5  # quieter than this is a break...
BREAK_BASS, BREAK_BASS_LEVEL = 0.12, 0.85  # ...and so is this little bass, if not at full level
SOFT_BREAK_LEVEL = 0.7  # a Down/Bridge up to this loud is a break when nothing is quieter
DIP = 0.2  # last resort: the quietest part, if this much below the usual level

# Repeats
POINTS_PER_BAR = 32
HOOK_BARS = 8  # length compared, and the shortest hook found this way
MAX_HOOK_BARS = 16
MIN_LAG_BARS = 12  # closer repeats are the beat's own loop
MIN_REPEAT = 0.80  # similarity (0-1) of a hook and its copy
LOOSE_REPEAT = 0.65  # accepted, with a CHECK, when rekordbox calls everything a Chorus
SAME_AS_BEST = 0.04  # other copies may be this much less similar (more if the best isn't exact)
NEAR_TIE = 0.02
GROW_SLACK = 0.12
QUIETER_THAN_CHORUS = 0.1
ROUGHLY_ALIKE = 0.15
CHORUS_BONUS = 0.1  # rekordbox calls it a Chorus too
PASTED_REPEAT = 0.95
PASTED_SHARE = 0.6  # this share of the song repeated at one distance: all pasted
ALL_CHORUS = 0.75
MIX_LEVEL = 0.6  # G and H need at least this loudness...
MIX_BARS = 8  # ...and this many bars before the energy goes
OUTRO_MIX_BARS = 6  # enough when rekordbox marks an outro there
LATEST_FIRST_HOOK = 0.85  # a first Chorus after this share of the song is just its ending

PRIO_PAD, PRIO_SECTION, PRIO_WARNING, PRIO_VERSE = 100, 90, 80, 60


@dataclass
class Span:
    start: int  # bar index, 0 = first downbeat
    end: int


@dataclass
class SongCues:
    positions: dict[str, float]
    loop_bars: dict[str, int]
    confidence: dict[str, float]
    memory_cues: list[CuePoint]
    phrases: list[Phrase]
    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class _Bars:
    """The song cut into bars, counted from the first downbeat.

    A grid can open in the middle of a bar; rekordbox's phrases after the intro
    always start on a downbeat.
    """

    def __init__(self, track: Track) -> None:
        self.track, self.bg = track, track.beat_grid
        ph = track.phrases
        ref = ph[1].beat_start if len(ph) > 1 else ph[0].beat_start if ph else 1
        self.first_beat = (ref - 1) % 4 + 1
        self.unit = 2 if track.bpm >= DOUBLE_TEMPO_BPM else 1
        self.bar_ms = self.bg.bars_to_ms(1)
        self.count = max(0, int((track.duration_ms - self.ms(0)) / self.bar_ms))
        last = self.index(ph[-1].beat_end) if ph else self.count
        self.level = self.bass = None
        wf = track.waveform
        if wf and self.count and track.duration_ms > 0:
            h = np.array([p.height for p in wf], float)
            b = h * np.array([p.red for p in wf], float)
            edges = [int(len(wf) * self.ms(i) / track.duration_ms) for i in range(self.count + 1)]
            lv = np.array([h[a:max(a + 1, z)].mean() for a, z in zip(edges, edges[1:])])
            bs = np.array([b[a:max(a + 1, z)].mean() for a, z in zip(edges, edges[1:])])
            top, top_bass = np.quantile(lv, 0.9), np.quantile(bs, 0.9)
            if top > 0:
                self.level = lv / top
                self.bass = bs / top_bass if top_bass > 0 else np.ones(len(bs))
        if self.level is None:
            self.level, self.bass = np.ones(self.count), np.ones(self.count)
            self.end = min(last, self.count)
        else:
            heard = np.nonzero(self.level >= AUDIBLE)[0]
            self.end = int(heard[-1]) + 1 if len(heard) else self.count

    def ms(self, i: int) -> float:
        return self.bg.beat_to_ms(self.first_beat + 4 * i)

    def index(self, beat: int) -> int:
        return max(0, round((beat - self.first_beat) / 4))

    def sound(self, start: int, end: int) -> tuple[float, float]:
        """(loudness, bass) of a part."""
        end = max(start + 1, min(end, self.count))
        if start >= self.count:
            return 0.0, 0.0
        return float(self.level[start:end].mean()), float(self.bass[start:end].mean())

    def vocal(self, start: int, end: int) -> float:
        """Share of a part with vocals (1.0 without vocal data)."""
        vt = self.track.vocal_track
        if not vt:
            return 1.0
        frame = 1024 / 22050 * 1000
        part = vt[int(self.ms(start) / frame):max(int(self.ms(start) / frame) + 1,
                                                  int(self.ms(end) / frame))]
        return sum(v >= 2 for v in part) / len(part) if part else 0.0


def _similarity(track: Track, bars: _Bars) -> np.ndarray | None:
    """How alike every two bars look in the full waveform (1.0 = identical)."""
    if track.waveform_detail is None or bars.count < 2 * MIN_LAG_BARS:
        return None
    heights, colors = track.waveform_detail
    n = len(heights)
    top = float(np.max(heights)) if n else 0.0
    if top <= 0:
        return None
    h = np.asarray(heights, float) / top
    x = np.c_[h, np.asarray(colors, float) / 7 * h[:, None]]
    sums = np.vstack([np.zeros((1, x.shape[1])), np.cumsum(x, axis=0)])
    # rekordbox stores this waveform at 150 points a second
    at = np.array([bars.ms(0) + bars.bar_ms * k / POINTS_PER_BAR
                   for k in range(bars.count * POINTS_PER_BAR + 1)]) * 0.15
    edge = np.clip(at.astype(int), 0, n)
    width = np.maximum(1, np.diff(edge))[:, None]
    cells = (sums[edge[1:]] - sums[edge[:-1]]) / width
    f = cells.reshape(bars.count, -1)
    # Compared with the loud bars' average: next to silence, any two loud bars look alike
    loud = bars.level >= BREAK_LEVEL
    f = f - (f[loud] if loud.any() else f).mean(axis=0)
    norm = np.linalg.norm(f, axis=1, keepdims=True)
    f = np.divide(f, norm, out=np.zeros_like(f), where=norm > 0)
    return f @ f.T


def _parts(track: Track, bars: _Bars) -> list[tuple[Span, Phrase]]:
    out = []
    for p in track.phrases:
        a, b = bars.index(p.beat_start), min(bars.index(p.beat_end), bars.count)
        if b > a:
            out.append((Span(a, b), p))
    return out


def repeated_hooks(
    track: Track, bars: _Bars, least: float = MIN_REPEAT,
) -> tuple[list[Span], float, bool]:
    """The hook and its copies, found in the waveform: (hooks, similarity, pasted).

    No hooks without a clear repeat. *pasted*: the whole song is one block
    repeated, so repeats say nothing about the hook.
    """
    sim = _similarity(track, bars)
    if sim is None:
        return [], 0.0, False
    size, lag = HOOK_BARS, MIN_LAG_BARS * bars.unit
    n = bars.count

    def alike(a: int, b: int) -> float:
        return float(np.mean([sim[a + k, b + k] for k in range(size)]))

    every = _parts(track, bars)
    parts = [(s, p) for s, p in every if s.start + size <= n]
    matches = {s.start: [(alike(s.start, e), e) for e in range(n - size + 1)
                         if abs(e - s.start) >= lag] for s, _ in parts}

    # A song pasted together from one long block repeats everywhere, not just its hook
    lags: dict[int, int] = {}
    for start, m in matches.items():
        for d in {abs(e - start) for v, e in m if v >= PASTED_REPEAT}:
            lags[d] = lags.get(d, 0) + 1
    if parts and max(lags.values(), default=0) >= PASTED_SHARE * len(parts):
        return [], 0.0, True

    found: list[tuple[float, float, int, int, bool]] = []  # score, similarity, first copy, start, is Chorus
    loud = {e for e in range(n - size + 1) if bars.sound(e, e + size)[0] >= BREAK_LEVEL}
    named = [bars.sound(s.start, s.end)[0] for s, p in every if p.label == "Chorus"]
    chorus_level = float(np.median(named)) if named else 0.0
    for s, p in parts:
        matches[s.start] = [m for m in matches[s.start] if m[1] in loud]
        if not matches[s.start] or p.label in ("Intro", "Outro") or s.start not in loud:
            continue
        chorus = p.label == "Chorus"
        if not chorus and (
            bars.vocal(s.start, s.start + size) < 0.5
            or bars.sound(s.start, s.start + size)[0] < chorus_level - QUIETER_THAN_CHORUS
        ):
            continue  # an instrumental or quiet loop, not a sung hook
        top, copy = max(matches[s.start])
        if top >= least:
            found.append((top + CHORUS_BONUS * chorus, top, min(s.start, copy), s.start, chorus))
    if not found:
        return [], 0.0, False
    limit_score = max(f[0] for f in found) - NEAR_TIE
    _, top, _, start, chorus = min(
        (f for f in found if f[0] >= limit_score), key=lambda f: (f[2], -f[0]))

    twin = max(matches[start])[1]
    starts = [start]
    for v, e in sorted(matches[start], reverse=True):
        if v < max(least, top - max(SAME_AS_BEST, 1 - top)):
            break
        if all(abs(e - o) >= lag for o in starts):
            starts.append(e)
    starts.sort()

    # Grow the hook while the bars around it still match in the best copy. One that
    # rekordbox calls a Chorus stays inside that Chorus.
    def holds(a: int, b: int) -> bool:
        return starts[0] + a >= 0 and starts[-1] + b <= n and (
            np.mean([sim[twin + k, start + k] for k in range(a, b)]) >= top - GROW_SLACK)

    first, last = 0, n
    if chorus:
        first = last = start
        for s, p in every:
            if p.label == "Chorus" and s.start == last:
                last = s.end
        for s, p in reversed(every):
            if p.label == "Chorus" and s.end == first:
                first = s.start
    room = min((b - a for a, b in zip(starts, starts[1:])), default=n)
    limit = min(MAX_HOOK_BARS * bars.unit, room)
    lo, hi = 0, size
    # Backwards only to where a part starts in one of the copies, or by whole 8 bars
    borders = {x.start for x, _ in every}
    for k in range(1, limit - size + 1):
        if start - k < first:
            break
        if (k % 8 == 0 or any(o - k in borders for o in starts)) and holds(-k, 0):
            lo = -k
    while hi - lo + 4 <= limit and start + hi + 4 <= last and holds(hi, hi + 4):
        hi += 4
    hooks = [Span(o + lo, o + hi) for o in starts]

    # A sung hook is never exactly the same twice: a Chorus that is only roughly
    # alike counts too, unless the others are exact copies.
    if chorus and top < PASTED_REPEAT:
        for s, p in parts:
            if (p.label == "Chorus" and s.start in loud
                    and all(abs(s.start - o) >= lag for h in hooks for o in (h.start, h.start - lo))
                    and max(alike(s.start, o) for o in starts) >= top - ROUGHLY_ALIKE):
                hooks.append(Span(s.start, s.start + hi - lo))
        hooks.sort(key=lambda h: h.start)
    return hooks, top, False


def labelled_hooks(track: Track, bars: _Bars) -> list[Span]:
    """Rekordbox's Chorus phrases, the ones in a row joined."""
    out: list[Span] = []
    for s, p in _parts(track, bars):
        if p.label != "Chorus" or bars.sound(s.start, s.end)[0] < BREAK_LEVEL:
            continue
        if out and out[-1].end == s.start:
            out[-1].end = s.end
        else:
            out.append(Span(s.start, s.end))
    return [] if out and out[0].start > LATEST_FIRST_HOOK * bars.end else out


def _overlap(a: Span, b: Span) -> int:
    return max(0, min(a.end, b.end) - max(a.start, b.start))


def propose_songs(
    track: Track, loop: int = LOOP_BARS, warn: int = WARNING_BARS, colors=None,
    style: str = "hiphop", max_memory_cues: int = 0,
) -> SongCues:
    """Positions, loops and memory cues for one song. *colors*: role -> color code.
    *max_memory_cues*: 0 = no limit, else the least important ones are dropped."""
    bars = _Bars(track)
    bg, u = bars.bg, bars.unit
    names, hook = PAD_NAMES[style], "Drop" if style == "funk" else "Peak"
    pos: dict[str, float] = {"A": bg.beat_to_ms(1)}
    conf = {pad: 0.0 for pad in "ABCDEFGH"}
    conf["A"] = 1.0
    notes, warnings = ["A (Start): beat 1"], []
    long = loop if style == "kizomba" else loop * u
    loops = {"B": long, "H": long}
    if u > 1:
        notes.append(f"{track.bpm:.0f} BPM is counted as double speed: all lengths doubled")
    parts = _parts(track, bars)
    if not parts:
        notes.append("no phrases: only A placed")
        return SongCues(pos, loops, conf, [], list(track.phrases), notes, warnings)

    # --- Hooks ---
    hooks, match, pasted = repeated_hooks(track, bars)
    sure = bool(hooks)
    if not hooks:
        named = labelled_hooks(track, bars)
        if sum(h.end - h.start for h in named) >= ALL_CHORUS * bars.end:
            hooks, match, _ = repeated_hooks(track, bars, LOOSE_REPEAT)
            warnings.append("rekordbox calls almost everything Chorus: check D and F by ear")
        if not hooks:
            hooks = named
            if pasted and hooks:
                warnings.append("one block repeats through the whole song, the hooks are only "
                                "rekordbox's names: check D and F by ear")
            elif not warnings and track.waveform_detail is not None:
                warnings.append("no part repeats clearly, the hooks are only rekordbox's names: "
                                "check D and F by ear" if hooks else "no hook found: D and F are empty")
    if match:
        notes.append(f"Hooks: repeated part ({match:.0%} alike) at bars "
                     + ", ".join(str(h.start + 1) for h in hooks))
    else:
        notes.append("Hooks: no clear repeat, using rekordbox's Chorus names")

    # --- Every other part: break or verse ---
    def is_break(s: Span) -> bool:
        lv, bs = bars.sound(s.start, s.end)
        return lv < BREAK_LEVEL or (bs < BREAK_BASS and lv < BREAK_BASS_LEVEL)

    rest = []
    for s, p in parts:
        covered = sum(_overlap(s, h) for h in hooks)
        quiet = is_break(s) and all(s.start != h.start for h in hooks)
        if covered * 2 < s.end - s.start or quiet:
            rest.append((s, p))
    first_hook = hooks[0].start if hooks else None

    # A break sits between two loud parts: a quiet opening or ending isn't one
    full = [s for s, _ in parts if not is_break(s)]
    inner = [(s, p) for s, p in rest if p.label not in ("Intro", "Outro")
             and any(f.end <= s.start for f in full) and any(f.start >= s.end for f in full)]
    breaks = [s for s, _ in inner if is_break(s)]
    after = [(s, p) for s, p in inner if first_hook is None or s.start > first_hook]
    e_conf = 0.8
    if not any(first_hook is None or s.start > first_hook for s in breaks) and after:
        soft = [s for s, p in after if p.label in ("Down", "Bridge")
                and bars.sound(s.start, s.end)[0] < SOFT_BREAK_LEVEL]
        usual = float(np.median(bars.level[:max(1, bars.end)]))
        low = min(after, key=lambda x: bars.sound(x[0].start, x[0].end)[0])[0]
        if soft:
            breaks.append(soft[0])
            e_conf = 0.6
        elif bars.sound(low.start, low.end)[0] <= usual - DIP:
            breaks.append(low)
            e_conf = 0.5
    breaks.sort(key=lambda s: s.start)
    taken = {s.start for s in breaks}
    joined: list[Span] = []
    for s in breaks:
        if joined and joined[-1].end == s.start:
            joined[-1].end = s.end
        else:
            joined.append(Span(s.start, s.end))
    breaks = joined
    verses = [s for s, p in rest if p.label not in ("Intro", "Outro") and s.start not in taken
              and s.start < bars.end]

    # --- Baile funk: the beat's own drops and cuts, when it has them ---
    beats = find_beats(bars, {s.start for s, _ in parts}) if style == "funk" else None
    if beats:
        warnings.clear()
        notes[:] = [n for n in notes if not n.startswith("Hooks:")]
        notes.append("Beat drops in at bars " + ", ".join(str(a + 1) for a, _ in beats.drops))
        hooks = [Span(a, b) for a, b in beats.drops]
        breaks = [Span(a, b) for a, b in beats.cuts[1:] if a > 0]
        verses, sure, e_conf = [], True, 0.8
        if beats.lead is not None:
            verses = [Span(beats.lead, beats.drops[beats.first][0])]
    elif style == "funk":
        warnings[:] = ["the beat never clearly cuts out, D and F are rekordbox's Chorus names or "
                       "repeats: check them by ear"]

    # --- C: first verse, before the first hook if there is one ---
    sung = [s for s in verses if bars.vocal(s.start, s.end) >= 0.5
            and bars.sound(s.start, s.end)[0] >= AUDIBLE]
    early = [s for s in sung if first_hook is None or s.start < first_hook]

    def pick(found: list[Span]) -> Span | None:
        with_bass = (s for s in found if bars.sound(s.start, s.end)[1] >= BREAK_BASS)
        return next(with_bass, found[0] if found else None)

    verse = pick(early) or pick(sung)
    c_name = "Verse"
    if verse and len(hooks) > 1 and verse.start > hooks[1].start:
        # Waiting for this verse would cost both hooks: use the build-up instead
        lead = [s for s in verses if s.start < hooks[0].start
                and bars.sound(s.start, s.end)[0] >= AUDIBLE]
        if lead:
            verse, c_name = lead[-1], "Build-up"

    if beats:
        verse, c_name = (verses[0], "MC alone") if verses else (None, "")

    # --- D, F: the first two hooks after C ---
    opening = [h for h in hooks if verse and h.start < verse.start]
    if len(opening) == len(hooks):  # no hook after the verse: D matters more than C
        opening = []
        if hooks and verse and verse.start > hooks[0].start:
            verse = None
    if beats:
        opening = hooks[:beats.first]
    main = hooks[len(opening):]
    first_vocal, cuts = verse, []
    if style != "funk":
        # Peaks: the hooks, and the beat coming back after a cut
        power = beat_power(bars)
        borders = {s.start for s, p in parts if p.label not in ("Intro", "Outro")}
        drops, gaps = beat_parts(bars, borders, 1)
        backs = []
        for (at, _), (cut, cut_end) in zip(drops, gaps):
            if cut == 0:
                continue  # the song starting, not the beat coming back
            low = float(power[cut:cut_end].mean())
            cut = max((x for x in borders if cut - CUT_SNAP_BARS <= x <= cut
                       and all(x != h.start for h in hooks)), default=cut)
            cuts.append(Span(cut, cut_end))
            for x in sorted(x for x in borders if at <= x <= at + RETURN_SEARCH_BARS):
                back = float(power[x:x + 8].mean())
                if back >= RETURN_POWER and back - low >= RETURN_LEAP:
                    # The next part may be the real peak, this one only its build-up
                    later = [y for y in borders if x < y <= at + RETURN_SEARCH_BARS
                             and float(power[y:y + 8].mean()) >= back + COME_DOWN]
                    x = min(later, default=x)
                    if all(abs(x - h.start) >= SAME_PEAK_BARS for h in hooks + backs):
                        backs.append(Span(x, x + 8))
                    break
        peaks = sorted(hooks + backs, key=lambda s: s.start)
        # C is the first vocal: a verse, or the hook when the song opens with it
        if hooks and (verse is None or verse.start > hooks[0].start) and (sung or backs):
            first_vocal, c_name = hooks[0], "Opening hook"
        main = [s for s in peaks if first_vocal is None or s.start > first_vocal.start]
        if not main:
            main, first_vocal = peaks, None
        opening = [h for h in hooks if first_vocal and h.start <= first_vocal.start]
        notes.append("Peaks (hooks, beat coming back) at bars "
                     + ", ".join(str(s.start + 1) for s in peaks))
    if opening and beats:
        notes.append("D waits for the first drop with the MC alone before it")
    elif opening:
        notes.append("The song opens with a hook: it gets C, D is the next peak")
    for pad, h, name in zip("DF", main, (names["D"], names["F"])):
        pos[pad] = bars.ms(h.start)
        conf[pad] = 0.9 if sure else 0.6
        notes.append(f"{pad} ({name}): bar {h.start + 1}")
    if first_vocal:
        pos["C"], conf["C"] = bars.ms(first_vocal.start), 0.7 if c_name != "Build-up" else 0.5
        notes.append(f"C ({c_name}): bar {first_vocal.start + 1}")
    else:
        notes.append(f"C ({names['C']}): none found before D")

    # --- B: loop at the opening, on a downbeat and never on silence ---
    stop = hooks[0].start if hooks else bars.end
    steps = list(range(0, max(1, stop), 4))
    b = next((i for i in steps if bars.sound(i, i + 4)[0] >= AUDIBLE), None)
    if b is None:
        b = max(steps, key=lambda i: bars.sound(i, i + 4)[0])
        warnings.append("the opening is almost silent: B loops its loudest bars, check it by ear")
    if style == "kizomba":  # start with the first part you can hear, and end before the verse
        b = next((s.start for s, _ in parts if s.start <= stop
                  and bars.sound(s.start, s.start + 2)[0] >= AUDIBLE), b)
        if first_vocal and b < first_vocal.start:
            stop = min(stop, first_vocal.start)
    while loops["B"] > 1 and hooks and b < stop < b + loops["B"]:
        loops["B"] //= 2
    pos["B"], conf["B"] = bars.ms(b), 0.8
    notes.append(f"B (Loop): bar {b + 1}, {loops['B']} bars")

    # --- E: first break after D, else the last one before it ---
    d = main[0].start if main else None
    brk = next((s for s in breaks if d is None or s.start > d), None)
    if brk is None and opening:
        brk = next((s for s in reversed(breaks) if s.start > opening[0].start), None)
    if style != "funk" and d is not None:
        # E is where the song comes down after D, before F
        f = main[1].start if len(main) > 1 else None
        limit = f if f is not None else bars.end

        def strength(s: Span) -> float:
            return float(power[s.start:max(s.start + 1, min(s.end, bars.end))].mean())

        between = [(s, p) for s, p in parts if d + 2 <= s.start < limit
                   and p.label not in ("Intro", "Outro")]
        downs = [s for s, p in between if p.label in ("Down", "Bridge")]
        downs += [c for c in cuts if d + 2 <= c.start < limit]
        peak = strength(Span(d, d + 8))
        lower = [s for s, _ in between if strength(s) <= peak - COME_DOWN]
        after_hook = [s for s in verses if d + 2 <= s.start < limit] if f is not None else []
        before = [s for s in cuts + breaks if s.start < d
                  and (first_vocal is None or s.start > first_vocal.start)]
        if downs:
            brk, e_conf = min(downs, key=lambda s: s.start), 0.8
        elif lower:
            brk, e_conf = lower[0], 0.6
        elif after_hook:
            brk, e_conf = after_hook[0], 0.5
        else:
            brk, e_conf = max(before, key=lambda s: s.start, default=None), 0.5
        known = {s.start for s in breaks}
        for s in [*cuts, *([brk] if brk else [])]:
            if s.start not in known:
                known.add(s.start)
                breaks.append(s)
        breaks.sort(key=lambda s: s.start)
        breaks = [s for i, s in enumerate(breaks)
                  if not i or s.start >= breaks[i - 1].end or (brk and s.start == brk.start)]
        verses = [s for s in verses if s.start not in known]
        taken |= known
    if brk:
        pos["E"], conf["E"] = bars.ms(brk.start), e_conf
        notes.append(f"E (Break): bar {brk.start + 1}")
    else:
        notes.append("E (Break): none found")

    # --- G, H: near the end, while there is still energy to mix over ---
    def mixable(i: int) -> bool:
        return bars.sound(i, i + need)[0] >= MIX_LEVEL

    need, room = 4 * u, MIX_BARS * u
    floor = max([h.start for h in main[:2]] + [verse.start if verse else 0]) + 1
    outro = next((s for s, p in parts if p.label == "Outro"), None)
    lively = [i for i in range(bars.end) if bars.level[i] >= MIX_LEVEL]
    energy_end = lively[-1] + 1 if lively else bars.end
    # One loud hit in a fading end is not energy: at least half of the last bars must have it
    while energy_end > floor + need and not mixable(energy_end - need):
        energy_end -= 1
    ends = [s.start for s, _ in parts if s.start >= floor and s.start + room <= energy_end
            and mixable(s.start)]
    if (outro and outro.start >= floor and mixable(outro.start)
            and outro.start + OUTRO_MIX_BARS * u <= energy_end):
        g, conf["G"] = outro.start, 0.8
    elif ends:
        g, conf["G"] = ends[-1], 0.7
        # A long last part: start nearer the end, on the same 8-bar steps
        while g + 8 * u + room <= energy_end and mixable(g + 8 * u):
            g += 8 * u
        notes.append("G (Outro): rekordbox's outro is too quiet or too short to mix over, "
                     "using the last part with energy")
    else:
        g, conf["G"] = max(floor, energy_end - room), 0.4
        warnings.append("no good place to mix out: check G and H by ear")
    pos["G"] = pos["H"] = bars.ms(g)
    if style != "funk" and brk and brk.start >= g:  # the song ending, not a break
        brk = None
        del pos["E"]
        conf["E"] = 0.0
        notes[:] = [n for n in notes if not n.startswith("E (")] + ["E (Break): none before the outro"]
    conf["H"] = conf["G"]
    while loops["H"] > 1 and g + loops["H"] > max(energy_end, g + 1):
        loops["H"] //= 2
    notes.append(f"G/H (Outro): bar {g + 1}, {loops['H']} bars")

    # --- Memory cues: (ms, priority, role, comment, pad, offset) ---
    cands: list[tuple[float, int, str, str, str | None, int]] = [
        (pos["A"], PRIO_PAD, "mix_point", "Start", "A", 0),
        (pos["G"], PRIO_PAD, "mix_point", "Outro", "G", 0),
    ]

    def warning(target: int, text: str, pad: str | None) -> None:
        if target - warn * u >= 0:
            cands.append((bars.ms(target - warn * u), PRIO_WARNING, "warning",
                          f"{text} in {warn}", pad, warn * u))

    for h in opening:
        on_c = first_vocal is not None and h.start == first_vocal.start
        cands.append((bars.ms(h.start), PRIO_PAD if on_c else PRIO_SECTION, "drop",
                      f"Opening {hook.lower()}", "C" if on_c else None, 0))
        warning(h.start, hook, "C" if on_c else None)
    for i, h in enumerate(main):
        pad = "DF"[i] if i < 2 else None
        cands.append((bars.ms(h.start), PRIO_PAD if pad else PRIO_SECTION, "drop",
                      f"{hook} {i + 1}", pad, 0))
        warning(h.start, hook, pad)
    warning(g, "Outro", "G")
    for s in breaks:
        on_pad = brk is not None and s.start == brk.start
        cands.append((bars.ms(s.start), PRIO_PAD if on_pad else PRIO_SECTION, "breakdown",
                      names["E"], "E" if on_pad else None, 0))
    ends_at = None
    for s in verses:
        if s.start != ends_at:  # one cue per verse, however many phrases it has
            on_pad = first_vocal is not None and s.start == first_vocal.start
            cands.append((bars.ms(s.start), PRIO_VERSE, "structure", "MC" if beats else "Verse",
                          "C" if on_pad else None, 0))
        ends_at = s.end

    merge = MERGE_BARS * u * bars.bar_ms
    kept: list[tuple[float, int, str, str, str | None, int]] = []
    for c in sorted(cands, key=lambda c: (-c[1], c[4] is None, c[0])):
        if c[0] <= pos["G"] + 1 and all(abs(c[0] - k[0]) >= merge - 1 for k in kept):
            kept.append(c)
    if max_memory_cues > 0:  # kept is in priority order
        kept = kept[:max_memory_cues]
    memory = [
        CuePoint(kind=0, position_ms=ms, loop_end_ms=None, color_table_index=None,
                 color=(colors or {}).get(role, 0), comment=text, role=role,
                 anchor=pad, offset_bars=off)
        for ms, _, role, text, pad, off in sorted(kept)
    ]

    # Names for the timeline: what each part was taken for
    phrases = []
    for s, p in parts:
        if beats:
            held = sum(_overlap(s, h) for h in hooks)
            label = "Chorus" if held * 2 >= s.end - s.start else "Down"
        elif s.start in taken:
            label = "Down"
        elif any(_overlap(s, h) * 2 >= s.end - s.start for h in hooks):
            label = "Chorus"
        elif p.label in ("Intro", "Outro"):
            label = p.label
        else:
            label = "Up"
        phrases.append(p if p.label == label else replace(p, label=label))
    return SongCues(pos, loops, conf, memory, phrases, notes, warnings)
