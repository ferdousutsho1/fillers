/** What a change of the page's text selection means for the selection shared with the timeline. */
export interface DomSelectionState {
  hasRange: boolean; // the page has a selection range at all
  collapsed: boolean; // it's just a caret (a click), not a selection
  inside: boolean; // it's inside the transcript
  onSelected?: boolean; // the caret is in a word that is selected already
}

export type SelectionAction = 'select' | 'clear' | 'keep';

/** Selected words are always drawn as selected, so a selection only goes away when something else is clicked. */
export function domSelectionAction(dom: DomSelectionState, current: { kind: 'words' | 'range' } | null): SelectionAction {
  if (dom.hasRange && !dom.collapsed && dom.inside) return 'select';
  if (!current) return 'keep';
  // A click in the transcript is a new intent: whatever was selected (here or on the timeline) is let go.
  // The click selects its own word; its caret event may arrive after that, and must not undo it.
  if (dom.hasRange && dom.collapsed && dom.inside) return dom.onSelected ? 'keep' : 'clear';
  return 'keep';
}
