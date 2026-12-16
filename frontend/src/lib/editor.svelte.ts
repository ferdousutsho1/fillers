import { app } from './app.svelte';

export interface Match { category: string; first: number; last: number }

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
  }
}

export const editor = new EditorState();
