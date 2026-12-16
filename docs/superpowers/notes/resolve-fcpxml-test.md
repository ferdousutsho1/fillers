# Resolve FCPXML precision test — 2026-12-16

**Setup:** DaVinci Resolve Studio 21.1, new project "TextCut precision test" at 25 fps.
Sample: `Test File/sample.wav` (48 kHz, 5:13).
20 kept ranges whose edges fall 7/13/19 ms past frame boundaries
(`backend/scripts/resolve_test.py make`). Imported with `MediaPool.ImportTimelineFromFile`, clip positions
read back with `TimelineItem.GetStart/GetEnd/GetLeftOffset(subframePrecision=True)`.

## Results

**Audio-only FCPXML import:** works (both files imported; Resolve adds an empty video track).

**Snapped mode:** 20 clips on one audio track, every start/end/in-point a whole frame, matching
`snap_ranges` exactly. ✅

**Precise mode:** ❌ Resolve keeps sub-frame **source in-points** and sub-frame **clip ends**, but **floors
each clip's timeline start to a whole frame**:

| clip | expected start (frames) | Resolve start | source in (expected = Resolve) | end (expected = Resolve) |
|---|---|---|---|---|
| 1 | 0.00 | 0.0 | 93.175 | 186.15 |
| 2 | 186.15 | 186.0 | 465.325 | 373.30 |
| 3 | 373.30 | 373.0 | 838.475 | 559.00 (rounded) |

Because the start moves earlier while the in-point stays, each clip's audio plays up to one frame
(0–40 ms) early and overlaps the previous clip; Resolve then moves overlapping clips to a second audio
track (20 clips spread over 2 tracks). Errors of up to 40 ms fail the ≤ 1 ms criterion.

## Decision

- `PRECISE_FCPXML_SUPPORTED = False`: the Export dialog offers only the frame-snapped timeline.
- **The rendered cut WAV is the sample-accurate path into Resolve** (as the spec planned).
- Video projects: picture is frame-cut anyway; the frame-snapped timeline is used for video too.
  The "precise video" FCPXML writer (video clips + connected exact audio) stays in the code but is
  not offered, since Resolve would floor the connected audio clips the same way.
