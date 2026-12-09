"""Cue placement strategy engine — maps PSSI phrases to cue points."""

from __future__ import annotations

from djcues.constants import build_cue_system
from djcues.models import BeatGrid, CuePoint, CueProposal, Phrase, Section, Track
from djcues.settings import Settings, get_settings

# Phrase labels that mean "groove / build" (High mood: Up; Mid/Low mood: Verse).
GROOVE_LABELS = ("Up", "Verse1", "Verse2", "Verse3", "Verse4", "Verse5", "Verse6")
# Phrase labels that mean "low energy".
LOW_LABELS = ("Down", "Bridge")
# H (Outro Loop) sits this many bars before the end of the track.
OUTRO_LOOP_FROM_END_BARS = 16

# Memory cue priorities: when two cues fall within merge_within_bars of each
# other, the higher one is kept.
PRIO_HOT_EVENT = 100  # on a hot cue: start, drop, breakdown, drop 2, outro
PRIO_SECTION_EVENT = 90  # other drop / breakdown / outro sections
PRIO_WARNING = 80  # N bars before drop, breakdown, drop 2, outro
PRIO_STRUCTURE = 50  # other phrase changes
PRIO_FILL = 30  # fill-in markers inside long sections


def build_sections(phrases: list[Phrase], bg: BeatGrid) -> list[Section]:
    """Join consecutive phrases that share a label into sections."""
    sections: list[Section] = []
    for p in phrases:
        if sections and sections[-1].label == p.label:
            last = sections[-1]
            last.beat_end = p.beat_end
            last.end_ms = p.position_ms + p.duration_ms
        else:
            sections.append(Section(
                label=p.label, beat_start=p.beat_start, beat_end=p.beat_end,
                position_ms=p.position_ms, end_ms=p.position_ms + p.duration_ms,
            ))
    return sections


def _bar_beat(beat: int) -> int:
    """First beat of the bar containing *beat* (bars start at beat 1, 5, 9...)."""
    return ((beat - 1) // 4) * 4 + 1


def _section_role(label: str) -> tuple[str, int, str]:
    """Memory cue (role, priority, comment) for the start of a section."""
    if label == "Chorus":
        return "drop", PRIO_SECTION_EVENT, "Drop"
    if label in LOW_LABELS:
        return "breakdown", PRIO_SECTION_EVENT, "Breakdown"
    if label in ("Intro", "Outro"):
        return "mix_point", PRIO_SECTION_EVENT, label
    return "structure", PRIO_STRUCTURE, label


def _spectral_similarity(wf_points: list, i0: int, i_mid: int, i1: int) -> float:
    """Compare the RGB (bass/mid/treble) profile of two halves of a waveform section.

    Returns a similarity score from 0.0 (completely different) to 1.0 (identical).
    Uses mean-squared-error of the per-point RGB values, normalized.
    """
    half_len = min(i_mid - i0, i1 - i_mid)
    if half_len < 2:
        return 0.0

    first_half = wf_points[i0 : i0 + half_len]
    second_half = wf_points[i_mid : i_mid + half_len]

    total_mse = 0.0
    for a, b in zip(first_half, second_half):
        # RGB values are 0-7, normalize to 0-1
        dr = (a.red - b.red) / 7
        dg = (a.green - b.green) / 7
        db = (a.blue - b.blue) / 7
        dh = a.height - b.height  # already 0-1
        total_mse += dr * dr + dg * dg + db * db + dh * dh

    # Max possible MSE per point = 4 (all channels off by 1.0)
    mse = total_mse / half_len / 4
    return max(0.0, 1.0 - mse)


def _find_stable_loop(
    track: Track,
    search_start_ms: float,
    search_end_ms: float,
    bar_sizes: tuple[int, ...] = (8, 4, 2, 1),
    min_energy: float = 0.05,
    min_similarity: float = 0.7,
) -> tuple[float, int, float] | None:
    """Find a stable, loopable region using waveform energy and spectral similarity.

    Scans bar-aligned windows from search_start_ms forward. Tries 8 bars first,
    then falls back to 4, 2, 1. A good loop has non-trivial energy AND the
    second half spectrally matches the first half (so the loop repeats cleanly).

    Returns (position_ms, loop_bars, similarity_score) or None if nothing found.
    """
    if not track.waveform:
        return None

    bg = track.beat_grid
    n = len(track.waveform)
    total_ms = track.duration_ms
    if total_ms <= 0 or n == 0:
        return None

    for loop_bars in bar_sizes:
        loop_ms = bg.bars_to_ms(loop_bars)
        best_pos = None
        best_score = 0.0

        # Snap search start to bar boundary
        start_beat = bg.ms_to_beat(search_start_ms)
        bar_start = ((start_beat - 1) // 4) * 4 + 1
        pos_ms = bg.beat_to_ms(bar_start)

        while pos_ms + loop_ms <= search_end_ms and pos_ms + loop_ms <= total_ms:
            # Map to waveform indices
            i0 = int(n * pos_ms / total_ms)
            i1 = int(n * (pos_ms + loop_ms) / total_ms)
            i_mid = (i0 + i1) // 2
            if i1 - i0 < 4:
                pos_ms += bg.bars_to_ms(1)
                continue

            # Check energy
            heights = [p.height for p in track.waveform[i0:i1]]
            mean_e = sum(heights) / len(heights)
            if mean_e < min_energy:
                pos_ms += bg.bars_to_ms(1)
                continue

            # Check spectral similarity between halves
            similarity = _spectral_similarity(track.waveform, i0, i_mid, i1)
            if similarity > best_score:
                best_score = similarity
                best_pos = pos_ms

            pos_ms += bg.bars_to_ms(1)

        if best_pos is not None and best_score >= min_similarity:
            return (best_pos, loop_bars, best_score)

            pos_ms += bg.bars_to_ms(1)  # slide by 1 bar

    return None


class CueStrategy:
    """Proposes cue placements based on phrase analysis and the cue system."""

    def __init__(
        self,
        memory_offset_bars: int | None = None,
        loop_length_bars: int | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.memory_offset_bars = (
            memory_offset_bars if memory_offset_bars is not None else self.settings.warning_bars
        )
        self.loop_length_bars = (
            loop_length_bars if loop_length_bars is not None else self.settings.loop_bars
        )
        self.cue_system = build_cue_system(self.settings)

    def propose(self, track: Track) -> CueProposal:
        """Generate a cue proposal for a track based on its phrase structure."""
        bg = track.beat_grid
        phrases = track.phrases
        hot_cues: list[CuePoint] = []
        memory_cues: list[CuePoint] = []
        confidence: dict[str, float] = {}
        notes: list[str] = []

        sections = build_sections(phrases, bg)

        # Build positions dict keyed by pad letter
        positions: dict[str, float] = {}

        # --- A: First Beat ---
        positions["A"] = bg.beat_to_ms(1)
        confidence["A"] = 1.0
        notes.append("A (First Beat): beat 1")

        # --- D: Drop (first Chorus or Up after ~25% of track) ---
        # The Drop is the first major energy peak after the intro section.
        # Data shows it's typically around 30% into the track (median).
        # Look for the first Chorus (or Up preceded by a Chorus) that's
        # at least 25% into the track. Fallback to first Chorus after
        # the first Up→Chorus cycle.
        choruses = [p for p in phrases if p.label == "Chorus"]
        drop_candidates = [p for p in phrases if p.label in ("Chorus", "Up")]
        min_drop_ms = track.duration_ms * 0.20  # at least 20% into track
        if choruses:
            # Primary: first Chorus at or after 20% mark
            late_choruses = [c for c in choruses if c.position_ms >= min_drop_ms]
            if late_choruses:
                drop_phrase = late_choruses[0]
                notes.append(f"D (Drop): first Chorus after 20% at beat {drop_phrase.beat_start}")
            else:
                # All choruses are early — check for an Up after the last early Chorus
                last_early_chorus = choruses[-1]
                ups_after = [p for p in phrases
                             if p.label == "Up"
                             and p.position_ms > last_early_chorus.position_ms]
                if ups_after:
                    drop_phrase = ups_after[0]
                    notes.append(
                        f"D (Drop): Up after early Chorus, beat {drop_phrase.beat_start}"
                    )
                else:
                    # Last resort: last Chorus
                    drop_phrase = choruses[-1]
                    notes.append(f"D (Drop): last Chorus at beat {drop_phrase.beat_start}")
            positions["D"] = drop_phrase.position_ms
            confidence["D"] = 0.85
        else:
            notes.append("D (Drop): no Chorus found — skipped")
            confidence["D"] = 0.0

        # --- C: Vocal / Buildup ---
        # Primary: use PVDI vocal detection to find first strong vocal onset
        # before the Drop, snapped to nearest phrase boundary.
        # Fallback: phrase-based heuristic (last Up before Drop).
        vocal_placed = False
        c_drop_ms = positions.get("D", track.duration_ms)
        if track.vocal_track:
            frame_ms = 1024 / 22050 * 1000  # ~46.4ms per PVDI frame
            vt = track.vocal_track
            min_frames = int(2000 / frame_ms)  # require at least 2s of vocal
            i = 0
            while i < len(vt):
                if vt[i] >= 3:  # strong vocal confidence
                    start = i
                    while i < len(vt) and vt[i] > 0:
                        i += 1
                    region_ms = start * frame_ms
                    if i - start >= min_frames and region_ms < c_drop_ms:
                        # Snap to nearest phrase boundary
                        best_phrase = None
                        best_dist = float("inf")
                        for p in phrases:
                            dist = abs(p.position_ms - region_ms)
                            if dist < best_dist:
                                best_dist = dist
                                best_phrase = p
                        if best_phrase and best_dist < bg.bars_to_ms(4):
                            positions["C"] = best_phrase.position_ms
                            confidence["C"] = 0.85
                            notes.append(
                                f"C (Vocal/Buildup): vocal at {region_ms / 1000:.1f}s, "
                                f"snapped to {best_phrase.label} beat {best_phrase.beat_start}"
                            )
                        else:
                            snap_beat = bg.ms_to_beat(region_ms)
                            bar_beat = ((snap_beat - 1) // 4) * 4 + 1
                            positions["C"] = bg.beat_to_ms(bar_beat)
                            confidence["C"] = 0.8
                            notes.append(
                                f"C (Vocal/Buildup): vocal at {region_ms / 1000:.1f}s, "
                                f"snapped to beat {bar_beat}"
                            )
                        vocal_placed = True
                        break
                else:
                    i += 1

        if not vocal_placed:
            if "D" in positions:
                ups_before = [
                    p for p in phrases
                    if p.label in ("Up", "Verse1", "Verse2", "Verse3", "Verse4", "Verse5", "Verse6")
                    and p.position_ms < c_drop_ms
                ]
                if ups_before:
                    vocal_phrase = ups_before[-1]
                    positions["C"] = vocal_phrase.position_ms
                    confidence["C"] = 0.5
                    notes.append(f"C (Vocal/Buildup): no vocal data, {vocal_phrase.label} at beat {vocal_phrase.beat_start}")
                else:
                    before_drop = [p for p in phrases if p.position_ms < c_drop_ms]
                    if before_drop:
                        fallback = before_drop[-1]
                        positions["C"] = fallback.position_ms
                        confidence["C"] = 0.3
                        notes.append(f"C (Vocal/Buildup): fallback to {fallback.label} at beat {fallback.beat_start}")
                    else:
                        confidence["C"] = 0.0
                        notes.append("C (Vocal/Buildup): no phrase found before Drop")
            else:
                ups = [p for p in phrases if p.label in ("Up", "Verse1", "Verse2")]
                if ups:
                    positions["C"] = ups[0].position_ms
                    confidence["C"] = 0.3
                    notes.append(f"C (Vocal/Buildup): no Drop, using first Up at beat {ups[0].beat_start}")
                else:
                    confidence["C"] = 0.0
                    notes.append("C (Vocal/Buildup): no suitable phrase found")

        # --- B: Groove Loop (start of the first groove section before the Drop) ---
        # Placed where the groove is established rather than on the bare first
        # beat. If that would land on (or within merge_within_bars of) A or C,
        # or at/after the Drop, fall back to 16 bars after the first beat.
        near_ms = bg.bars_to_ms(max(1, self.settings.merge_within_bars))
        b_limit_ms = positions.get("D", track.duration_ms)

        def _b_clear(pos: float) -> bool:
            if pos >= b_limit_ms or pos >= track.duration_ms:
                return False
            if abs(pos - positions["A"]) < near_ms:
                return False
            if "C" in positions and abs(pos - positions["C"]) < near_ms:
                return False
            return True

        first_groove = next(
            (sec for sec in sections
             if sec.label in GROOVE_LABELS and sec.position_ms < b_limit_ms),
            None,
        )
        if first_groove and _b_clear(first_groove.position_ms):
            positions["B"] = first_groove.position_ms
            confidence["B"] = 0.7
            notes.append(f"B (Groove Loop): first {first_groove.label} at beat {first_groove.beat_start}")
        else:
            reason = "no groove section before the Drop" if first_groove is None else (
                f"first {first_groove.label} (beat {first_groove.beat_start}) collides with A/C or the Drop"
            )
            fallback_ms = None
            for bars in (16, 8, 24):
                cand = bg.beat_to_ms(1 + bars * 4)
                if _b_clear(cand):
                    fallback_ms = cand
                    break
            if fallback_ms is None:
                cand = bg.beat_to_ms(1 + 16 * 4)
                if cand < track.duration_ms:
                    fallback_ms = cand
            if fallback_ms is not None:
                positions["B"] = fallback_ms
                confidence["B"] = 0.4
                notes.append(
                    f"B (Groove Loop): {reason}; using beat {bg.ms_to_beat(fallback_ms)}"
                )
            else:
                confidence["B"] = 0.0
                notes.append("B (Groove Loop): track too short — skipped")

        # --- E: Breakdown (first Down/Bridge after Drop) ---
        if "D" in positions:
            drop_ms = positions["D"]
            downs_after = [p for p in phrases if p.label in ("Down", "Bridge") and p.position_ms > drop_ms]
            if downs_after:
                breakdown_phrase = downs_after[0]
                positions["E"] = breakdown_phrase.position_ms
                confidence["E"] = 0.85
                notes.append(f"E (Breakdown): {breakdown_phrase.label} at beat {breakdown_phrase.beat_start}")
            else:
                confidence["E"] = 0.0
                notes.append("E (Breakdown): no Down/Bridge found after Drop")
        else:
            downs = [p for p in phrases if p.label in ("Down", "Bridge")]
            if downs:
                positions["E"] = downs[0].position_ms
                confidence["E"] = 0.3
                notes.append(f"E (Breakdown): no Drop, using first Down at beat {downs[0].beat_start}")
            else:
                confidence["E"] = 0.0
                notes.append("E (Breakdown): no Down/Bridge found")

        # --- F: Drop 2 (combined: phrase labels first, energy as backup) ---
        # 1) The first drop section (Chorus) after the Breakdown, or after the
        #    Drop if there is no Breakdown. Sections join repeated Chorus
        #    phrases, so this never lands in the second half of the first drop.
        # 2) If no drop is labeled there, the first energy recovery after the
        #    Drop (per-phrase average waveform height dips below 75% of the
        #    peak, then comes back above 85%).
        f_placed = False
        f_anchor_pad = "E" if "E" in positions else ("D" if "D" in positions else None)
        if f_anchor_pad is not None:
            f_anchor_ms = positions[f_anchor_pad]
            later_drop = next(
                (sec for sec in sections if sec.label == "Chorus" and sec.position_ms > f_anchor_ms),
                None,
            )
            if later_drop is not None:
                positions["F"] = later_drop.position_ms
                confidence["F"] = 0.85 if f_anchor_pad == "E" else 0.7
                anchor_name = "Breakdown" if f_anchor_pad == "E" else "Drop"
                notes.append(
                    f"F (Drop 2): first Chorus after the {anchor_name}, beat {later_drop.beat_start}"
                )
                f_placed = True

        if not f_placed and "D" in positions and track.waveform and phrases and track.duration_ms > 0:
            drop_ms = positions["D"]
            n_wf = len(track.waveform)
            phrase_energy: list[tuple[Phrase, float]] = []
            for p in phrases:
                i0 = int(n_wf * p.position_ms / track.duration_ms)
                i1 = int(n_wf * (p.position_ms + p.duration_ms) / track.duration_ms)
                if i1 > i0:
                    heights = [pt.height for pt in track.waveform[i0:i1]]
                    phrase_energy.append((p, sum(heights) / len(heights)))
                else:
                    phrase_energy.append((p, 0.0))

            peak_energy = max((e for _, e in phrase_energy), default=0)
            if peak_energy > 0:
                dip_threshold = peak_energy * 0.75
                recovery_threshold = peak_energy * 0.85
                dip_found = False
                for p, energy in phrase_energy:
                    if p.position_ms <= drop_ms:
                        continue
                    if p.label == "Outro":
                        break
                    if energy < dip_threshold:
                        dip_found = True
                    elif dip_found and energy >= recovery_threshold:
                        positions["F"] = p.position_ms
                        confidence["F"] = 0.5
                        notes.append(
                            f"F (Drop 2): no Chorus labeled after the "
                            f"{'Breakdown' if 'E' in positions else 'Drop'}; "
                            f"energy recovery at {p.label} beat {p.beat_start}"
                        )
                        f_placed = True
                        break

        if not f_placed:
            confidence["F"] = 0.0
            notes.append("F (Drop 2): no second drop found — skipped")

        # --- G: Outro ---
        outros = [p for p in phrases if p.label == "Outro"]
        if outros:
            positions["G"] = outros[0].position_ms
            confidence["G"] = 0.9
            notes.append(f"G (Outro): Outro at beat {outros[0].beat_start}")
        elif phrases:
            positions["G"] = phrases[-1].position_ms
            confidence["G"] = 0.4
            notes.append(f"G (Outro): no Outro found, using last phrase at beat {phrases[-1].beat_start}")
        else:
            confidence["G"] = 0.0
            notes.append("G (Outro): no phrases at all")

        # --- H: Outro Loop (last 16 bars of the track) ---
        # The end of the outro is usually stripped back to kick and percussion,
        # the cleanest part to loop while bringing in the next track.
        # Falls back to the Outro start when the outro is shorter than that.
        if "G" in positions:
            g_beat = bg.ms_to_beat(positions["G"])
            end_beat = phrases[-1].beat_end if phrases else None
            h_beat = None
            if end_beat is not None:
                h_beat = _bar_beat(end_beat - OUTRO_LOOP_FROM_END_BARS * 4)
            if h_beat is not None and h_beat > g_beat:
                positions["H"] = bg.beat_to_ms(h_beat)
                confidence["H"] = 0.6
                notes.append(
                    f"H (Outro Loop): {OUTRO_LOOP_FROM_END_BARS} bars before the end, beat {h_beat}"
                )
            else:
                positions["H"] = positions["G"]
                confidence["H"] = 0.5
                notes.append(
                    f"H (Outro Loop): outro shorter than {OUTRO_LOOP_FROM_END_BARS} bars; "
                    f"using Outro start"
                )
        else:
            confidence["H"] = 0.0
            notes.append("H (Outro Loop): no Outro to anchor from")

        # --- Hot cues ---
        for slot in self.cue_system:
            pad = slot.pad
            if pad not in positions:
                continue
            pos_ms = positions[pad]
            loop_end = None
            if slot.is_loop:
                loop_end = pos_ms + bg.bars_to_ms(self.loop_length_bars)
            hot_cues.append(CuePoint(
                kind=slot.kind,
                position_ms=pos_ms,
                loop_end_ms=loop_end,
                color_table_index=slot.hot_cue_color_table_index,
                color=slot.hot_cue_color,
                comment=slot.hot_cue_label,
            ))

        memory_cues = self._memory_cues(track, positions, sections)

        return CueProposal(
            track=track,
            hot_cues=hot_cues,
            memory_cues=memory_cues,
            confidence=confidence,
            notes=notes,
        )

    def _memory_cues(
        self, track: Track, positions: dict[str, float], sections: list[Section]
    ) -> list[CuePoint]:
        """Generate memory cues: mix points, events, warnings, phrase changes, fills.

        Every candidate gets a role (which decides its color) and a priority.
        Candidates within merge_within_bars of a higher-priority cue are dropped,
        then the list is capped to max_memory_cues (lowest priority dropped first).
        """
        bg = track.beat_grid
        st = self.settings
        first_beat_ms = bg.beat_to_ms(1)
        # (position_ms, priority, role, comment, anchor_pad, offset_bars)
        cands: list[tuple[float, int, str, str, str | None, int]] = []

        # Mix points and events on hot cues (they follow the hot cue in review)
        hot_events = (
            ("A", "mix_point", "Start"),
            ("D", "drop", "Drop"),
            ("E", "breakdown", "Breakdown"),
            ("F", "drop", "Drop 2"),
            ("G", "mix_point", "Outro"),
        )
        for pad, role, comment in hot_events:
            if pad in positions:
                cands.append((positions[pad], PRIO_HOT_EVENT, role, comment, pad, 0))

        # Warnings N bars before drop, breakdown, drop 2 and outro.
        # A warning that would fall before the first beat is left out.
        warn = self.memory_offset_bars
        for pad, comment in (("D", "Drop"), ("E", "Breakdown"), ("F", "Drop 2"), ("G", "Outro")):
            if pad not in positions:
                continue
            target_beat = bg.ms_to_beat(positions[pad])
            warn_beat = _bar_beat(target_beat - warn * 4) if target_beat - warn * 4 >= 1 else None
            if warn_beat is None:
                continue
            warn_ms = bg.beat_to_ms(warn_beat)
            if warn_ms < first_beat_ms:
                continue
            cands.append((warn_ms, PRIO_WARNING, "warning", f"{comment} in {warn}", pad, warn))

        # Section starts (phrase changes, with repeated labels joined)
        for sec in sections:
            role, prio, comment = _section_role(sec.label)
            cands.append((sec.position_ms, prio, role, comment, None, 0))

            # Fill-in markers inside long sections
            fill = st.fill_every_bars
            if fill > 0:
                k = fill
                while k < sec.bars:
                    beat = sec.beat_start + k * 4
                    cands.append((bg.beat_to_ms(beat), PRIO_FILL, "structure",
                                  f"{sec.label} +{k}", None, 0))
                    k += fill

        # Merge: keep the highest priority (anchored first on ties)
        merge_ms = bg.bars_to_ms(st.merge_within_bars) if st.merge_within_bars > 0 else 1.0
        cands.sort(key=lambda c: (-c[1], c[4] is None, c[0]))
        kept: list[tuple[float, int, str, str, str | None, int]] = []
        for c in cands:
            if c[0] < first_beat_ms - 1 or c[0] >= track.duration_ms > 0:
                continue
            if any(abs(c[0] - k[0]) < merge_ms for k in kept):
                continue
            kept.append(c)

        # Cap (kept is already in priority order)
        if st.max_memory_cues > 0:
            kept = kept[: st.max_memory_cues]

        kept.sort(key=lambda c: c[0])
        return [
            CuePoint(
                kind=0,
                position_ms=pos,
                loop_end_ms=None,
                color_table_index=None,
                color=st.memory_color_code(role),
                comment=comment,
                role=role,
                anchor=anchor,
                offset_bars=offset,
            )
            for pos, _prio, role, comment, anchor, offset in kept
        ]
