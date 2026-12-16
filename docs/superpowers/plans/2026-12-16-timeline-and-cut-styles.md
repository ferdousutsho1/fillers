# Timeline Editing and Cut Styles Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the timeline into an interactive editor tied both ways to the transcript, showing the final edit, and give every cut a style (plain, silence, gap, crossfade). Filler removal stops swallowing the pause after a filler.

**Architecture:** The backend's kept ranges become an **output plan**: ordered source segments with a `muted` flag and crossfade lengths, computed once in `edits.py` and used by playback, the transcript, the WAV, SRT/TXT and FCPXML. The frontend timeline is rebuilt on a canvas in edited time (word strip, divider, waveform) with a shared selection store linking it to the transcript.

**Tech Stack:** Python 3.10, FastAPI, pydantic v2, numpy, soundfile, pytest. Svelte 5 runes, TypeScript 6, Vite, vitest, Web Audio.

**Spec:** `docs/superpowers/specs/2026-12-16-timeline-and-cut-styles-design.md` (read it first). Resolve result: `docs/superpowers/notes/resolve-fcpxml-test.md`, section "Muted segments".

## Global Constraints

- Default cut style is always `plain`. Nothing applies another style unless the user chose it.
- Existing projects load unchanged: `Cut.style` defaults to `"plain"`. A plan made only of plain cuts must play and export **exactly** as today (same WAV bytes, same SRT, same FCPXML).
- Silence and gap are muted *source* audio: a gap is `[a, a + min(N, b − a))` of the cut `[a, b)`. Gaps are never longer than the cut.
- Crossfades borrow N/2 from inside the cut on each side. Output length equals the plain cut's. Crossfade UI range 5–100 ms; effective length shrinks to fit the cut and both neighbours; below 2 ms there's no crossfade (plain join).
- Merge rule: overlapping cuts form one region; a non-plain style beats plain; among non-plain, the highest `style_rev` wins (ties: later in the list). Setting a style from a marker sets it on every cut in the region with a new `style_rev`, as one undo step.
- Filler removal (Fillers panel single remove, Remove all, repeated words): the cut ends at the filler's own end. Transcript/timeline word deletions keep today's rule.
- Config defaults: `gap_ms = 250`, `crossfade_ms = 20`.
- Fillers panel style starts on Plain each time a project opens.
- Muted segments in FCPXML: `<adjust-volume amount="-96dB"/>` inside the clip (verified in Resolve 21.1). Audio-only projects write the same (keeps the code path single). Crossfades are written as plain cuts.
- Performance on the 90-minute file: open ≤ 0.3 s, cut ≤ 100 ms round trip, scroll render ≤ 16 ms.
- Both themes, widths down to 900 px. Existing design tokens only (`--accent`, `--wave`, `--wave-cut`, `--line`, `--faint`, …).
- Tests: backend `backend/.venv/Scripts/python -m pytest -q` (run in `backend/`); frontend `npx vitest run`, `npx svelte-check`, `npm run build` (in `frontend/`).

## Review Focus

1. **Crossfade at a cut that touches the start or end of the file**, or whose neighbour segment is shorter than N/2: the handle must not read before sample 0 or past `total`, and the fade must shrink, never produce clicks or NaNs.
2. **A muted segment followed immediately by a crossfaded join** (silence cut overlapping a crossfade cut): the merge rule must yield one style; playback, WAV and SRT must agree on output length.
3. **Seeking or starting playback inside a muted segment or a crossfade overlap**: the playhead must start at the right output time and play silence or the fade, not skip or double audio.
4. **Undo/redo across style changes and range cuts**: one Ctrl+Z restores exactly the previous styles and cuts.
5. **Timeline click in a pause between words, and drag selection that ends in a cut marker region**: snapping picks the nearest kept word; Delete never cuts a word the user didn't select.

---

### Task 1: Cut style fields and config defaults

**Files:**
- Modify: `backend/textcut/models.py` (Cut), `backend/textcut/config.py` (AppConfig), `backend/textcut/api.py` (ConfigUpdate)
- Test: `backend/tests/test_edits.py`, `backend/tests/test_config.py`

**Interfaces:**
- Produces: `Cut.style: Literal["plain","silence","gap","crossfade"] = "plain"`, `Cut.style_ms: int | None = None`, `Cut.style_rev: int = 0`; `Cut.origin` adds `"range"`. `AppConfig.gap_ms: int = 250`, `AppConfig.crossfade_ms: int = 20`; both accepted by `PUT /api/config`.

- [ ] **Step 1: Write failing tests**
  - `test_old_cut_json_loads_as_plain`: `Cut.model_validate({"id":"a","start":0,"end":10,"origin":"text"})` → `style == "plain"`, `style_ms is None`, `style_rev == 0`.
  - `test_range_origin_allowed`: `Cut(id="a", start=0, end=1, origin="range")` validates.
  - `test_config_cut_style_defaults`: `AppConfig().gap_ms == 250 and AppConfig().crossfade_ms == 20`; an old config file without these keys loads with the defaults.
- [ ] **Step 2:** Run them; expect FAIL (attribute/validation errors).
- [ ] **Step 3:** Add the fields.
- [ ] **Step 4:** Run full backend suite; expect PASS.
- [ ] **Step 5:** Commit `feat: cut style fields and gap/crossfade defaults`.

### Task 2: Filler cuts keep the following pause

**Files:**
- Modify: `backend/textcut/edits.py`, `backend/textcut/api.py` (`cut` route when `origin == "filler"`, `remove_fillers`)
- Test: `backend/tests/test_edits.py`, `backend/tests/test_api.py`

**Interfaces:**
- Produces: `cut_for_filler(words: list[Word], first: int, last: int, sr: int, total: int) -> Cut` with `origin="filler"`: start = today's start rule (first word start, never before the previous spoken word's end); end = `round(words[last].end * sr)`, clamped to `total`.

- [ ] **Step 1: Write failing tests**
  - `test_filler_cut_ends_at_filler_end`: words `So(0.1–0.4) um(0.7–0.9) hello(2.5–2.9)`, sr 1000: `cut_for_filler(words,1,1,1000,4000)` → `(start,end) == (700, 900)`.
  - `test_filler_glued_to_previous_word_starts_at_its_end`: previous word ends 0.75, filler 0.7–0.9 → start 750.
  - `test_text_cut_still_removes_following_gap`: `cut_for_words(..., origin="text")` on the same words still ends at `2500 - pad`.
  - API `test_remove_fillers_keeps_pause_after`: using `make_project` words (`um` 0.7–0.9, `hello` 1.2): after `/fillers/remove` with `["um"]`, the `um` cut is `(round(0.7*sr), round(0.9*sr))`.
- [ ] **Step 2:** Run; expect FAIL.
- [ ] **Step 3:** Implement `cut_for_filler`; use it in `remove_fillers` and in `cut` when `origin == "filler"`.
- [ ] **Step 4:** Full suite PASS.
- [ ] **Step 5:** Commit `feat: removing a filler keeps the pause after it`.

### Task 3: The output plan

**Files:**
- Modify: `backend/textcut/edits.py`
- Test: `backend/tests/test_plan.py` (new)

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class PlanSeg: start: int; end: int; muted: bool = False; fade_in: int = 0; fade_out: int = 0` (fades in samples, the full crossfade length N; the handle is N//2 each side).
  - `output_plan(edits: EditState, total: int, sr: int) -> list[PlanSeg]` — ordered, non-overlapping, contiguous in output.
  - `unmuted_ranges(plan: list[PlanSeg]) -> list[Range]` — what is *heard*; for an all-plain project equals `keep_ranges`.
  - `plan_length(plan) -> int`.
  - `MIN_XFADE_MS = 2`.
- Algorithm: group cuts into merged regions (as `merged_cuts`), pick each region's effective style by the merge rule, then emit: kept range before the region; for `silence` a muted seg `[a,b)`; for `gap` a muted seg `[a, a+min(N,b−a))`; for `crossfade` set `fade_out` on the previous kept seg and `fade_in` on the next with `N_eff = min(N, b−a, 2*len(prev), 2*len(next))` (0 if `< MIN_XFADE_MS*sr/1000`, and 0 if there's no kept seg on either side). N comes from the winning cut's `style_ms`; the API always stores `style_ms` when it sets gap or crossfade, so `output_plan` needs no config.

- [ ] **Step 1: Write failing tests** (sr = 1000, total = 10000, one cut `[2000,3000)` unless stated)
  - `test_plain_plan_equals_keep_ranges`: segs `[(0,2000),(3000,10000)]`, all unmuted, no fades; `unmuted_ranges == keep_ranges`.
  - `test_silence_mutes_whole_cut`: `[(0,2000),(2000,3000,muted),(3000,10000)]`, `plan_length == 10000`.
  - `test_gap_mutes_first_n_ms`: style gap 250 → muted `(2000,2250)`; `plan_length == 9250`.
  - `test_gap_never_longer_than_cut`: gap 5000 on a 1000-sample cut → muted `(2000,3000)`.
  - `test_crossfade_sets_fades_and_keeps_length`: crossfade 20 → prev `fade_out == 20`, next `fade_in == 20`, `plan_length == 9000`.
  - `test_crossfade_shrinks_to_fit`: cut of 10 samples with crossfade 20 → fades 10; kept neighbour of 4 samples → fades ≤ 8.
  - `test_crossfade_below_minimum_is_plain`: 1-sample cut → fades 0.
  - `test_crossfade_at_file_start_is_plain`: cut `[0,1000)` crossfade → no fade on the only kept seg.
  - `test_nonplain_beats_plain_in_merge`: crossfade cut `[2000,3000)` rev 1 + plain cut `[2500,4000)` → one region `[2000,4000)` crossfaded.
  - `test_latest_style_rev_wins`: silence rev 2 + crossfade rev 1 overlapping → silence.
- [ ] **Step 2:** Run; FAIL (import error).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** PASS, full suite.
- [ ] **Step 5:** Commit `feat: output plan with cut styles`.

### Task 4: API: plan in the view, style and range edits, edited peaks

**Files:**
- Modify: `backend/textcut/api.py`, `backend/textcut/media.py`
- Test: `backend/tests/test_api.py`, `backend/tests/test_media.py`

**Interfaces:**
- Consumes: Task 3.
- Produces:
  - `State.view()` adds `"segments": [[start, end, muted(0|1), fade_in, fade_out], ...]` and sets `"keep_ranges"` to `unmuted_ranges(plan)`.
  - `POST /api/projects/{pid}/cut-style` body `{start:int, end:int, style, ms:int|None}`: every cut overlapping `[start,end)` gets `style`, `style_ms` (`ms` or config default for gap/crossfade, `None` otherwise), `style_rev = max_rev + 1`. 400 if no cut overlaps. One undo step.
  - `POST /api/projects/{pid}/cut-range` body `{start, end}`: adds `Cut(origin="range", word_ids=[ids of words fully inside])`, clamped to `[0,total]`, 400 if empty.
  - `CutReq` and `FillerRemoveReq` gain `style` (default `"plain"`) and `ms: int | None`; new cuts get that style (and `style_rev` = max+1 when non-plain).
  - `GET /api/projects/{pid}/peaks-edited?out_start&out_end&buckets` → `media.edited_peaks(wav, plan, out_start, out_end, buckets)`: buckets laid over output time; each bucket's min/max from the source audio it maps to; muted output → `(0,0)`.
- [ ] **Step 1: Write failing tests**
  - `test_view_has_segments_and_unmuted_keep_ranges` (silence cut → `keep_ranges` excludes it, `segments` contains it muted).
  - `test_cut_style_sets_region_and_undoes` (cut a word, set crossfade 30 → segment fades 30; undo → plain).
  - `test_cut_style_without_cut_is_400`.
  - `test_cut_range_cuts_exact_samples` (range `[1000,1500)` → a `range` cut with those bounds; `word_ids` only of fully covered words).
  - `test_remove_fillers_with_style` (`style="silence"` → the filler cuts are silence).
  - `test_edited_peaks_matches_source_when_nothing_cut` (media test: for a one-seg plan, `edited_peaks` equals `peaks` over the same span).
  - `test_edited_peaks_muted_span_is_zero` (a muted seg's buckets are `(0, 0)`).
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. **Step 5:** Commit `feat: cut style, range cut and edited peaks API`.

### Task 5: WAV export from the plan

**Files:**
- Modify: `backend/textcut/export/wav.py`, `backend/textcut/api.py` (export)
- Test: `backend/tests/test_export.py`

**Interfaces:**
- Produces: `render_plan(src_wav: Path, plan: list[PlanSeg], out: Path, fade_ms: float = 2.0) -> Path`. Unmuted segs as today (2 ms inner join fades at plain joins only). Muted segs: zeros of their length. Crossfade joins: equal-power (`cos`/`sin` over the overlap), outgoing seg continues `N//2` past its end, incoming starts `N - N//2` before its start, overlapped and summed, output length unchanged; handles clamped to `[0, frames)`. `render_wav` stays for callers that pass ranges and must produce identical bytes for all-plain plans.
- [ ] **Step 1: Write failing tests**
  - `test_plain_plan_renders_identically` (bytes equal to `render_wav` on the same ranges).
  - `test_silence_segment_is_zero_and_length_kept`.
  - `test_crossfade_keeps_length_and_is_continuous` (DC-ish input: a constant 0.5 signal → output around the join within ±0.05 of 0.5, no sample > 0.75; length == `plan_length`).
  - `test_crossfade_handles_clamped_at_file_edges` (no exception, correct length).
- [ ] **Step 2–5:** FAIL → implement → PASS → commit `feat: WAV export renders silence, gaps and crossfades`.

### Task 6: SRT and TXT from the plan

**Files:**
- Modify: `backend/textcut/export/common.py`, `srt.py`, `txt.py`, `backend/textcut/edits.py`, `backend/textcut/api.py`
- Test: `backend/tests/test_export.py`, `backend/tests/test_edits.py`

**Interfaces:**
- Produces:
  - `kept_words(transcript, plan: list[PlanSeg], sr)`: maps through **all** segs (muted ones take output time) but skips words not overlapping an unmuted seg.
  - `snap_plan(plan, sr, fps, total) -> list[PlanSeg]`: frame-snaps for the timeline export. Unmuted segs not adjacent to a muted seg round outward as `snap_ranges` does. A muted seg shares its boundaries with its neighbours: those boundaries round to the nearest frame; zero-length segs after snapping are dropped.
  - `write_srt` / `write_txt` take `plan` instead of `ranges`; the export route passes `output_plan(...)` or `snap_plan(...)` for `srt_timing == "timeline"`.
- [ ] **Step 1: Write failing tests**
  - `test_srt_with_silence_keeps_later_timing` (silence over a filler: the next word's subtitle time equals its source time).
  - `test_srt_all_plain_unchanged` (string equal to today's output for the same project).
  - `test_snap_plan_shared_boundaries` (muted seg between two kept segs: snapped segs contiguous, boundaries on frames).
- [ ] **Step 2–5:** FAIL → implement → PASS → commit `feat: subtitles and text follow the output plan`.

### Task 7: FCPXML from the plan

**Files:**
- Modify: `backend/textcut/export/fcpxml.py`, `backend/textcut/api.py`
- Test: `backend/tests/test_export.py`

**Interfaces:**
- Produces: `write_fcpxml(project, plan: list[PlanSeg], mode, fps, out)`. Snapped mode iterates `snap_plan(...)`; each seg is an `asset-clip` as today, and muted segs get a child `<adjust-volume amount="-96dB"/>`. Fades are ignored (written as plain). Precise modes (hidden) use `unmuted_ranges(plan)` exactly as today.
- [ ] **Step 1: Write failing tests**
  - `test_fcpxml_plain_plan_unchanged` (XML string equal to today's for an all-plain project).
  - `test_fcpxml_silence_clip_has_adjust_volume` (one clip with `adjust-volume amount="-96dB"`, others without; total duration in frames equals snapped plan length).
  - `test_fcpxml_crossfade_written_plain` (no transition elements; clip count as plain).
- [ ] **Step 2–5:** FAIL → implement → PASS → commit `feat: Resolve timeline mutes silenced parts`.
- [ ] **Step 6: Resolve check.** Export a project with one silence cut, one gap and one crossfade from the sample, import it in Resolve the approved way (save the user's open project, switch to "TextCut precision test", import, read `AudioVolume` of each audio item, delete the test timeline, save, reopen the user's project). Expected: only the muted items at −96 dB; timeline length equals the snapped plan. Record in `docs/superpowers/notes/resolve-fcpxml-test.md`.

### Task 8: Frontend plan state and time mapping

**Files:**
- Create: `frontend/src/lib/timeline/map.ts`, `frontend/src/lib/timeline/map.test.ts`
- Modify: `frontend/src/lib/types.ts`, `frontend/src/lib/app.svelte.ts`, `frontend/src/components/Transport.svelte`, `frontend/src/lib/api.ts`

**Interfaces:**
- Produces:
  - `type Seg = { start: number; end: number; muted: boolean; fadeIn: number; fadeOut: number }`; `EditView.segments: [number, number, number, number, number][]`; `app.segments: Seg[]` set in `applyView`; `app.editedSamples` = sum of seg lengths.
  - `class TimeMap { constructor(segs: Seg[]); length: number; toEdited(src: number): number | null /* null inside a plain cut */; nearestEdited(src: number): number /* clamps into the next seg */; toSource(out: number): number; segAt(out: number): number /* index */ }` — O(log n) via prefix offsets.
  - `api.cutStyle(id, start, end, style, ms)`, `api.cutRange(id, start, end)`, `api.peaksEdited(id, outStart, outEnd, buckets)`, `api.cut(id, a, b, origin, style?, ms?)`, `api.removeFillers(id, cats, style?, ms?)`.
  - Transport's edited clock uses `TimeMap.nearestEdited`.
- [ ] **Step 1: Write failing tests** (`map.test.ts`): round trip `toSource(toEdited(x)) == x` for samples in segs; `toEdited` inside a plain cut → null; muted segs count toward length; `segAt` at boundaries.
- [ ] **Step 2–5:** FAIL → implement → PASS (`vitest`, `svelte-check`) → commit `feat: frontend output plan and time map`.

### Task 9: Playback of muted segments and crossfades

**Files:**
- Modify: `frontend/src/lib/playback/schedule.ts`, `engine.ts`, `player.svelte.ts`, tests `schedule.test.ts`, `engine.test.ts`

**Interfaces:**
- Consumes: `Seg`.
- Produces:
  - `planSchedule(segs: Seg[], from: number, chunk: number, stop?: number): Entry[]` where `Entry = { srcStart; srcEnd; outStart; muted: boolean; fadeIn: number; fadeOut: number; leadIn: number /* handle samples before srcStart */; tailOut: number /* after srcEnd */ }`. Chunks split long segs; only the first chunk of a seg carries `fadeIn`/`leadIn`, only the last carries `fadeOut`/`tailOut`. Same split as the WAV (Task 5): `tailOut = N // 2` on the outgoing side, `leadIn = N − N // 2` on the incoming side.
  - Engine: muted entries are not fetched; the clock simply passes them. Entries with handles fetch `[srcStart − leadIn, srcEnd + tailOut)`, start at `outStart − leadIn`, and get a per-source `GainNode` with equal-power ramps over the overlap. `setRanges` becomes `setSegments(segs)`; `nextKept`/`sourceAt` work on segs (a muted seg is "kept" for seeking).
- [ ] **Step 1: Write failing tests**
  - schedule: muted seg produces a muted entry with correct `outStart` and following entries shifted by its length; crossfade produces `leadIn`/`tailOut` on the right entries; chunk splitting keeps fades only on the outer chunks.
  - engine (fake AudioContext): muted entries never call the fetcher; a crossfade entry fetches the extended range and starts `leadIn` samples early; seeking into a muted seg starts the clock there.
- [ ] **Step 2–5:** FAIL → implement → PASS → commit `feat: playback plays silence, gaps and crossfades`.

### Task 10: Shared selection, underlines, click-to-reveal

**Files:**
- Modify: `frontend/src/lib/editor.svelte.ts`, `frontend/src/components/Transcript.svelte`, `frontend/src/components/Editor.svelte`, `frontend/src/lib/transcript/virtual.ts` (+ test)

**Interfaces:**
- Produces in `editor`:
  - `selection = $state<{ kind: 'words'; first: number; last: number } | { kind: 'range'; start: number; end: number } | null>(null)`.
  - `selectWords(first, last, from: 'timeline' | 'transcript')`; `selectRange(start, end)`; `clearSelection()`.
  - `revealPlayhead = $state<{ n: number }>` bumped on transcript word click (timeline listens and scrolls).
  - `underlined: Set<number>` derived = ticked categories' matches ∪ `repeated` matches (independent of `fillerOpen`).
  - `filler style for the session`: `fillerStyle = $state<{ style: CutStyle; ms: number | null }>({ style: 'plain', ms: null })`, reset in `reset()`.
- Transcript: on `selectionchange` inside the transcript → `selectWords(…, 'transcript')`; when `selection` changes from the timeline, scroll the first word into view, wait a tick, then set the DOM selection over the rendered word spans; range selections highlight touched words with a `.rsel` class, no DOM selection. Underline class `.u` (thin accent underline, `text-underline-offset: 3px`).
- Delete/Backspace (Editor): words → today's cut/restore logic; range → `api.cutRange`.
- `wordNear(words, deleted, sample, sr): number` in `virtual.ts`: nearest non-deleted word to a source sample (prefer the word containing it).
- [ ] **Step 1: Write failing tests** (`virtual.test.ts`): `wordNear` inside a word, in a pause (nearest by distance to edges), skipping deleted words.
- [ ] **Step 2–5:** FAIL → implement → PASS → commit `feat: shared selection and default underlines`.

### Task 11: Timeline rebuild

**Files:**
- Modify: `frontend/src/components/Waveform.svelte` (rename to `Timeline.svelte` and update `Editor.svelte`)
- Create: `frontend/src/lib/timeline/view.ts` (+ `view.test.ts`) for pure geometry

**Interfaces:**
- Consumes: Tasks 8–10.
- Produces: `view.ts` pure helpers — `zoomAround(view, factor, anchorOut, frac, minSpan, length)`, `pan(view, delta, length)`, `wordBoxes(words, deleted, map, view, width): {i, x0, x1}[]` (edited view: only words with an unmuted part; in Original view by source time), `cutMarkers(segs): {out: number, style, start, end}[]`.
- Behaviour per spec: lanes (ruler 16 px, word strip 22 px, 1 px divider in `--line-strong`, waveform rest); edited/original toggle; peaks from `peaksEdited` in edited view, `peaks` in original; muted segs flat and dimmed; markers per style (plain: accent tick; crossfade: small "×"; silence/gap: bracket over the muted band); word boxes with edges and text when it fits; selection highlight; wheel: Ctrl → pan, Alt → zoom at pointer, Shift → `editor.dockHeight` ±, plain → pan, always `preventDefault`; click → `selectWords(nearest)` + seek; drag in word strip → word selection; drag in waveform → `selectRange` (edited coords mapped to source; a range spanning a cut is clamped to the seg under the drag start); Original view: today's edge dragging + click to seek; follow `revealPlayhead`.
- [ ] **Step 1: Write failing tests** (`view.test.ts`): zoom keeps the anchor under the pointer and clamps to length; pan clamps; `wordBoxes` drops deleted words in edited view and places a word after a cut at its edited position; `cutMarkers` gives one marker per region with its style.
- [ ] **Step 2–5:** FAIL → implement → PASS → `svelte-check`, build → commit `feat: interactive timeline in edited time`.

### Task 12: Style controls and resizable dock

**Files:**
- Create: `frontend/src/components/CutStylePopover.svelte`
- Modify: `frontend/src/components/Timeline.svelte`, `FillerPanel.svelte`, `SettingsPage.svelte`, `Editor.svelte`, `frontend/src/lib/editor.svelte.ts`, `frontend/src/app.css`

**Interfaces:**
- Popover: choices Plain cut / Silence / Gap [ms] / Crossfade [ms] (5–100), Restore; calls `api.cutStyle` or `api.restore` via `app.edit`.
- Fillers panel: "Remove as" select (Plain cut, Silence, Gap, Crossfade) + ms box when relevant, bound to `editor.fillerStyle`; passed to `api.cut(…, 'filler', style, ms)` and `api.removeFillers(…)`.
- Settings: Gap and Crossfade default lengths.
- Dock: `editor.dockHeight = $state(Number(localStorage['fillers-dock-h']) || 148)`, clamped 90 – 60% of window, persisted; a 6 px drag handle on the dock's top border (`cursor: ns-resize`); the editor grid uses it instead of `--dock-h`.
- [ ] **Step 1: Write failing test** (`editor` store): `setDockHeight` clamps and persists; `reset()` returns `fillerStyle` to plain.
- [ ] **Step 2–5:** FAIL → implement → PASS → commit `feat: cut style picker, popover and resizable timeline`.

### Task 13: End-to-end check, performance, docs

- [ ] Restart the app; on the sample project: transcribe if needed (CrisperWhisper medium), Remove all fillers (plain) and confirm pauses after fillers remain; set one join to crossfade, one to silence, one to gap 100 ms from markers; listen; undo/redo each.
- [ ] Exercise timeline: resize, Ctrl/Alt/Shift/plain wheel, click in a pause selects the nearest word in the transcript, drag-select words and Delete, drag-select a waveform range and Delete, Original view edge drag.
- [ ] Export WAV + SRT + FCPXML; WAV length equals the edited length shown; Resolve check from Task 7 step 6 if not yet done.
- [ ] 90-minute file (`scripts/seed_demo.py` style long file in a temp data dir): open, cut, scroll timings within the Global Constraints.
- [ ] README: timeline controls and cut styles. Commit `docs: timeline controls and cut styles`.
