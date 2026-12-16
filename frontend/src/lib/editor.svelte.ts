import { app } from './app.svelte';
import { clampDock, loadDock, saveDock } from './timeline/dock';
import type { CutStyle } from './types';

export interface Match { category: string; first: number; last: number }

/** What is selected, shared by the transcript and the timeline. Range bounds are source samples. */
export type Selection =
  | { kind: 'words'; first: number; last: number }
  | { kind: 'range'; start: number; end: number };

export type SelectionSource = 'transcript' | 'timeline';

/** UI state shared by the transcript, filler panel and top bar. */
class EditorState {
  fillerOpen = $state(false);
  findOpen = $state(false);
  hideDeleted = $state(false);
  follow = $state(true);
  /** Filler categories ticked in the panel; null until the panel first loads (then defaults apply). */
  selected = $state<Set<string> | null>(null);
  matchIndex = $state(-1);
  /** Word index requested to scroll into view (bumped object so repeated requests fire). */
  scrollTo = $state<{ index: number } | null>(null);

  /** Timeline height in px (top-border drag or Shift+scroll), remembered between sessions. */
  dockHeight = $state(loadDock(localStorage, window.innerHeight));

  setDockHeight(h: number) {
    this.dockHeight = clampDock(h, window.innerHeight);
    saveDock(localStorage, this.dockHeight);
  }

  selection = $state<Selection | null>(null);
  /** Where the current selection was made (the other view follows it). */
  selectionSource = $state<SelectionSource>('transcript');
  /** Bumped when the timeline should scroll to show the playhead (e.g. a word was clicked). */
  revealPlayhead = $state(0);
  /** Style for cuts made from the Fillers panel; starts on a plain cut every time a project opens. */
  fillerStyle = $state<{ style: CutStyle; ms: number | null }>({ style: 'plain', ms: null });

  selectWords(first: number, last: number, from: SelectionSource) {
    if (first > last) [first, last] = [last, first];
    const cur = this.selection;
    if (cur?.kind === 'words' && cur.first === first && cur.last === last && this.selectionSource === from) return;
    this.selection = { kind: 'words', first, last };
    this.selectionSource = from;
  }

  selectRange(start: number, end: number) {
    if (start > end) [start, end] = [end, start];
    this.selection = { kind: 'range', start, end };
    this.selectionSource = 'timeline';
  }

  clearSelection() {
    this.selection = null;
  }

  /** Words underlined in the transcript: ticked filler categories plus repeated words, always on. */
  underlined = $derived.by(() => {
    const s = new Set<number>();
    for (const [cat, g] of Object.entries(app.fillers)) {
      if (cat !== 'repeated' && !this.selectedCats.has(cat)) continue;
      for (const m of g.matches) for (let i = m.first; i <= m.last; i++) s.add(i);
    }
    return s;
  });

  /** Words touched by a range selection (shown highlighted in the transcript). */
  rangeWords = $derived.by(() => {
    const s = new Set<number>();
    const sel = this.selection;
    const words = app.project?.transcript?.words;
    if (sel?.kind !== 'range' || !words) return s;
    const sr = app.sampleRate;
    for (let i = 0; i < words.length; i++) {
      const a = words[i].start * sr, b = words[i].end * sr;
      if (a >= sel.end) break;
      if (b > sel.start) s.add(i);
    }
    return s;
  });

  selectedCats = $derived.by(() => {
    if (this.selected) return this.selected;
    return new Set(Object.entries(app.fillers).filter(([, g]) => g.default_on).map(([k]) => k));
  });

  matches = $derived.by(() => {
    const out: Match[] = [];
    for (const [cat, g] of Object.entries(app.fillers)) {
      if (!this.selectedCats.has(cat)) continue;
      for (const m of g.matches) out.push({ category: cat, first: m.first, last: m.last });
    }
    out.sort((a, b) => a.first - b.first || a.last - b.last);
    // de-duplicate overlapping matches (e.g. "um" inside a repeated pair)
    return out.filter((m, i) => i === 0 || m.first > out[i - 1].last);
  });

  highlighted = $derived.by(() => {
    const s = new Set<number>();
    if (!this.fillerOpen) return s;
    for (const m of this.matches) for (let i = m.first; i <= m.last; i++) s.add(i);
    return s;
  });

  current = $derived(this.matchIndex >= 0 && this.matchIndex < this.matches.length ? this.matches[this.matchIndex] : null);

  toggleCat(cat: string) {
    const s = new Set(this.selectedCats);
    if (s.has(cat)) s.delete(cat); else s.add(cat);
    this.selected = s;
    this.matchIndex = -1;
  }

  selectAll(on: boolean) {
    this.selected = new Set(on ? Object.keys(app.fillers) : []);
    this.matchIndex = -1;
  }

  reset() {
    this.selected = null;
    this.matchIndex = -1;
    this.findOpen = false;
    this.selection = null;
    this.fillerStyle = { style: 'plain', ms: null };
  }
}

export const editor = new EditorState();
