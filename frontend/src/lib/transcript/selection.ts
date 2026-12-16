/** What a change of the page's text selection means for the selection shared with the timeline. */
export interface DomSelectionState {
  hasRange: boolean; // the page has a selection range at all
  collapsed: boolean; // it's just a caret (a click), not a selection
  inside: boolean; // it's inside the transcript
}

export type SelectionAction = 'select' | 'clear' | 'keep';

export function domSelectionAction(dom: DomSelectionState, current: { kind: 'words' | 'range' } | null,
  source: 'transcript' | 'timeline'): SelectionAction {
  if (dom.hasRange && !dom.collapsed && dom.inside) return 'select';
  if (!current) return 'keep';
  // A click in the transcript is a new intent: whatever was selected (here or on the timeline) is let go,
  // so Delete can never cut something that no longer looks selected.
  if (dom.hasRange && dom.collapsed && dom.inside) return 'clear';
  // Our own word selection collapsed some other way (e.g. focus moved): let it go too.
  if (source === 'transcript' && current.kind === 'words') return 'clear';
  return 'keep';
}
