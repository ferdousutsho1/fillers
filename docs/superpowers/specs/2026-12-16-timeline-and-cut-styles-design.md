# Timeline editing and cut styles: design

Date: 2026-12-16. Builds on `2026-12-16-descript-alternative-design.md` (the app, now called "𝙵̶ Fillers").

## Intent

The user edits interviews and talks (20 to 90 minutes, one file per project) by removing fillers, then
finishes in DaVinci Resolve. Two things bother them today:

1. **The timeline is a passive picture.** They want it to behave like a real editor, closer to Descript and
   Resolve: resizable, always showing words, tied both ways to the transcript, Resolve-style navigation,
   and showing the edit *as it will sound* after cuts.
2. **Removed fillers can sound harsh.** A plain cut between two pieces of speech can click or jump. They want
   Descript-style options to soften a cut (silence, a gap or a crossfade), with a plain cut staying the
   default.

They also want filler removal to keep the pause after the filler. Today it removes it.

Success: they can remove the fillers in a 60-minute interview, find any join that sounds rough by looking or
listening on the timeline, and soften just that join, without leaving the app.

## Goals

1. **Resizable timeline.** Drag the timeline's top border to make it taller or shorter. The height is
   remembered between sessions.
2. **Word boundaries on the timeline.** Each word is drawn as a box from its start to its end, so its edges
   are visible.
3. **Click a word, the timeline follows.** Clicking a word in the transcript moves the playhead to it and
   scrolls the timeline so the playhead is visible. Playback already seeks today; the scrolling is new.
4. **Transcript selection shows on the timeline.** Words selected in the transcript are highlighted on the
   timeline.
5. **Resolve-style wheel controls** over the timeline:
   - **Ctrl+scroll** moves through the timeline (pan).
   - **Alt+scroll** zooms in and out, around the mouse position.
   - **Shift+scroll** makes the waveform taller or shorter, like track height in Resolve. It changes the same
     height as dragging the top border.
   - Plain scroll also pans. The page must never zoom (Ctrl+scroll is browser zoom by default).
6. **Timeline selection shows in the transcript.** Clicking anywhere on the timeline selects the word there,
   snapping to the nearest word. Dragging across the word strip selects whole words. Backspace or Delete then
   cuts them, exactly as deleting in the transcript does.
7. **Fillers and repeated words underlined by default.** Without opening the Fillers panel, words in the
   ticked filler categories (by default um, uh, hm and mm) and repeated words are underlined in the
   transcript. Repeated words are underlined even though the "Repeated words" category stays unticked for
   removal.
8. **Words always visible.** The timeline has a word strip above the waveform at every zoom level, with a
   clear dividing line between the two. When zoomed out too far for text to fit, words still show as boxes,
   with text wherever it fits.
9. **Free range selection.** Dragging on the waveform (not the word strip) selects an exact time range,
   not snapped to words, which can then be deleted. This is for cutting breaths, noises or parts of words.
10. **The timeline shows the final edit.** After a cut, the cut part disappears from the timeline, which is
    laid out in edited time. Each cut leaves a small marker where it was.
11. **Cut styles.** Each cut has a style:
    - **Plain cut** (default): the removed part is gone, as today.
    - **Silence**: the removed part keeps its length but is muted.
    - **Gap**: the removed part becomes a muted pause of a chosen length (ms).
    - **Crossfade**: the two sides of the cut fade into each other over a chosen length (ms).

    The style can be chosen in the Fillers panel when removing fillers, and changed for any single cut by
    clicking its marker on the timeline.
12. **Filler removal no longer swallows the pause after the filler.** Today, removing a filler also removes
    any pause that followed it, up to the next word, so a long pause after an "um" disappears with it.
    Removing a filler (from the Fillers panel, including Remove all and repeated words) now hard-cuts only the
    filler itself; the pause that followed stays as it was. Nothing is left in the filler's place unless the
    user picks a style for that cut. The default is always a hard (plain) cut.

## Non-goals

- Drag and drop of files (tried and reverted: finding a dropped file was too slow).
- Multi-track editing, B-roll, music or more than one media file per project.
- Room tone generation or noise reduction.
- Rendering video in the app.
- Changing what happens when words are deleted from the transcript or the timeline. That still removes the
  gap after the deleted words (keeping the padding before the next word), as today.

## Anti-goals (would be a failure even if it works)

- Playback, the WAV, the subtitles and the Resolve timeline disagreeing about where anything is. One edit
  model must drive all four, as today.
- A 90-minute file becoming sluggish. Today: open in about 0.2 s, a cut updates in about 50 ms, scroll
  renders in 5 to 10 ms. These must hold.
- Changing the sound of existing projects. Every existing cut loads as a plain cut and sounds exactly as
  before.
- Any style other than plain being applied without the user choosing it.

## Constraints

- Existing stack: FastAPI backend (Python 3.10), Svelte 5 frontend, canvas timeline, Web Audio playback
  engine that schedules PCM chunks from the backend. The edit model is integer sample indices.
- Existing projects must load unchanged (new fields need defaults).
- Undo and redo cover every new edit, including style changes.
- Both themes (dark and light) and widths down to about 900 px.
- Resolve's timeline import floors clip starts to whole frames (found earlier). The WAV export stays the
  sample-accurate path; the Resolve timeline export stays frame-accurate.

## Approaches considered for cut styles

1. **A style on each cut (chosen).** Each cut stores its own style and length. Filler removal picks a style
   for the fillers it removes; any single cut can be changed from its timeline marker. Most work, but it is
   the per-join control the user asked for, and plain stays the default.
2. **One style for the whole project.** A single setting for all joins plus a filler-removal mode. Simpler,
   but you can't fix one harsh join without changing every join.
3. **Smoother plain cuts only.** A short crossfade at every join, no new options. Cheapest, but no silence
   or gap, and it changes how every existing cut sounds.

The user chose approach 1.

## Design decisions (the how)

### The edit model: from kept ranges to an output plan

Today the backend turns cuts into **kept ranges** (source sample ranges played back to back), and playback,
the transcript's deleted-word display, the WAV, the SRT and the Resolve timeline all read them.

This becomes an **output plan**: an ordered list of **segments**, each a source sample range
`[start, end)` with:

- `muted`: true for the part of a cut styled as silence or gap. It keeps its place in time but makes no sound.
- `fade_in` / `fade_out`: crossfade lengths in samples at the segment's start or end, set when the
  neighbouring cut is a crossfade.

Each style maps onto segments like this, for a cut covering source `[a, b)`:

| Style | Output |
|---|---|
| Plain | nothing for `[a, b)`. The kept parts on either side join directly (with today's tiny join fade). |
| Silence | one muted segment `[a, b)`. Output length unchanged. |
| Gap of N ms | one muted segment `[a, a + min(N, b − a))`. The gap can't be longer than the cut. |
| Crossfade of N ms | nothing for `[a, b)`, but the segment before the cut gets `fade_out = N` and the one after gets `fade_in = N`. |

**Why muted source rather than inserted silence:** for audio files it is plain silence. For video it keeps
the original picture under the muted sound, so the video never needs black frames or freeze frames, and
every segment stays a simple source range. That keeps the existing time mapping (`TimeMapper`), video frame
logic (`frame_segments`) and chunked playback working with small changes. The cost is the gap cap: a gap
can't be longer than what it replaces. The user confirmed gaps only ever need to be shorter.

**Crossfades use handles from inside the cut.** The outgoing side continues N/2 into the removed part while
fading out; the incoming side starts N/2 before its kept start while fading in. They overlap, centred on the
join, so **the output length is exactly the same as a plain cut**. Subtitles, the timeline and the
transport clock need no change for crossfades. If the cut (or either kept neighbour) is shorter than N, the
crossfade shrinks to fit.

**Crossfade sound (my call).** Like a crossfade in Resolve, the handles are the removed audio, so the first
and last N/2 of the filler are heard fading out or in. At the 20 ms default that is a faint tail, not an
audible "um". The crossfade length is limited to 5 to 100 ms in the UI.

**Overlapping cuts with different styles (my call)** merge into one region, as today. A chosen style is never
lost silently: a non-plain style beats plain, so deleting words next to a crossfaded join keeps the
crossfade. Among non-plain styles, the most recently *set* style wins. Changing the style from a marker sets
it on every cut in that merged region, as one undoable edit.

The transcript's deleted words are the words not covered by an **unmuted** segment (a silenced filler still
shows as deleted).

The backend computes the plan in one place (`edits.py`) and sends it in the edit view the frontend already
receives. The frontend no longer derives edited time from kept ranges alone.

### Data model

- `Cut` gains `style: "plain" | "silence" | "gap" | "crossfade"` (default `"plain"`) and `style_ms: int | None`
  (the gap or crossfade length; ignored for plain and silence). Old projects load as plain.
- New config defaults: gap 250 ms and crossfade 20 ms, editable in Settings. These pre-fill the length boxes.
- The Fillers panel's style choice (my call) starts on **Plain cut** every time a project opens. Within the
  session it stays on what the user picked, shown next to the Remove buttons, so a later Remove all can't use
  a style the user didn't see.
- Cut origins gain `"range"` for free range cuts from the waveform.

### Filler removal keeps the pause after

A filler cut covers `[filler start, filler end)`. The start keeps today's rule (never before the previous
spoken word ends, so a filler glued to a word is fully removed); the end is the filler's own end, not the
next word's start. This applies to all filler-panel removals (single, Remove all, repeated words). Transcript
and timeline word deletions keep today's rule (remove the gap after, keeping the padding).

### Timeline layout

```
┌──────────────────────────────────────────────────── drag this edge to resize ───┐
│ 00:12:04.1            00:12:05.0            00:12:06.0          (time ruler)     │
│ [ So ][ we ][ started ]  ▲  [ the ][ project ][ in ]        ← word strip         │
│───────────────────────────────────────────────────── clear dividing line ────────│
│ ▁▃▅▇▅▃▁▂▄▆▄▂▁   ▁▂▃▅▃▂▁▂▃▄▃▂▁▁▂▄▆▇▆▄▂                  ← waveform (edited time)   │
└──────────────────────────────────────────────────────────────────────────────────┘
   ▲ = cut marker (shape or colour shows its style). Muted segments draw as a flat, dimmed band.
```

- **Edited time on the x-axis.** The timeline lays the output plan end to end. A cut marker sits at each join
  (plain or crossfade) and around each muted segment.
- **Cut marker click** opens a small popover: style choice (Plain cut, Silence, Gap [ms], Crossfade [ms]),
  and **Restore** (removes the cut, same as restoring in the transcript). Changing the style is one undoable
  edit.
- **Adjusting a cut's edges.** In edited time a cut has no width to drag. Today's edge dragging (the orange
  handles, with audition) moves to an **Original** view: a toggle next to the zoom controls switches the
  timeline between **Edited** (default) and **Original** (the full recording with cuts shaded, as today).
  Original view (my call) is today's timeline plus the word strip: click to seek, edge dragging, and the same
  wheel controls. Selection, Delete and the cut-style popover work in Edited view only.
- **Selection** (shared between transcript and timeline):
  - Selecting words in the transcript highlights their boxes on the timeline.
  - Clicking the word strip or waveform selects the word under the pointer (nearest word if in a pause) and
    selects it in the transcript, scrolling it into view.
  - Dragging across the word strip selects whole words, both places.
  - Dragging on the waveform selects an exact range, shown as a shaded band. It maps to the transcript as the
    words it touches, shown highlighted but not as a text selection.
  - Backspace or Delete cuts the current selection: words with the word rule, an exact range as an exact cut
    with origin `range`.
- **Playhead and clicking:** a plain click selects and moves the playhead. Clicking a word in the transcript
  scrolls the timeline to keep the playhead in view (centred if it was off screen).
- **Resizing:** a drag handle on the top border. Minimum about 90 px, maximum about 60% of the window.
  Remembered in local storage. Shift+scroll changes the same height.
- **Zoom limits:** zoomed fully out shows the whole edit; zoomed fully in about 0.5 ms per pixel, as today.

### Playback

The engine plays the output plan instead of kept ranges:

- Muted segments advance the clock without fetching audio.
- Crossfaded joins fetch the extra N/2 handle on each side and schedule the overlap with gain ramps
  (equal-power curves), on the same audio clock as today.
- Plain joins behave exactly as today.

### Exports

- **WAV:** renders the plan: kept audio, muted segments as digital silence, crossfades with equal-power
  overlap from handles. Plain joins keep today's 2 ms join fade, so existing projects export identically.
- **Subtitles (SRT):** timing maps through the plan. Words inside muted or removed parts are left out.
  Crossfades don't change timing.
- **Resolve timeline (FCPXML), frame-snapped:**
  - Muted segments: for audio-only projects a `gap` of that length; for video the picture clip continues and
    its audio is silenced (volume adjustment). Rounded to whole frames like everything else.
  - Crossfades are written as plain cuts. Resolve's import of audio transitions from a timeline file is not
    reliable, and the WAV has the crossfades baked in. The export dialog says so in one line.
  - Whether Resolve 21.1 honours the audio volume adjustment on import must be checked in Resolve **before**
    the FCPXML work is planned in detail. The user approved doing this through the DaVinci Resolve
    connector: save their open project, switch to a throwaway test project, then reopen theirs. If Resolve
    ignores the adjustment, video muted segments are written as separate picture and sound clips, with a gap
    on the sound track; that restructure of the frame-snapped writer then becomes part of the plan.

### Underlines

Underlined (not highlighted) words: those in the ticked filler categories plus repeated words, always on.
The existing highlight when the Fillers panel is open stays. Underline colour: the accent, thin, so it reads
in both themes without shouting.

## Left to the builder

- Exact colours, marker shapes per style, popover styling, within the existing design tokens.
- Wheel sensitivity, zoom curves, and how the word strip abbreviates text that doesn't fit.
- How the transcript's DOM selection and the shared selection stay in sync, including scrolling
  virtualized paragraphs into view before selecting.
- Equal-power curve shape and the minimum crossfade (suggest 2 ms) when a cut is shorter than the
  requested length.
- Merging rules when frame snapping makes a muted segment touch a kept one.
- API shapes for setting a cut's style and for range cuts, as long as each is one undoable edit.

## Verification

- Backend tests for the output plan (each style, overlaps, merges, caps, old projects), WAV rendering of each
  style (lengths, silence, crossfade continuity), SRT timing with muted segments, and the filler-cut rule.
- Frontend tests for the playback plan (muted segments, crossfade scheduling) and timeline mapping between
  edited time and source time.
- Live check on the user's sample: remove the fillers, change one join to each style, listen, export the WAV
  and confirm its length equals the edited length shown.
- Resolve check of the timeline export with muted segments.
- Performance on the 90-minute file: open, cut and scroll times stay within today's numbers.
