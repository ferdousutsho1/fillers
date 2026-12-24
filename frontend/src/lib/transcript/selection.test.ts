import { describe, expect, it } from 'vitest';
import { domSelectionAction } from './selection';

const words = { kind: 'words' as const };

describe('domSelectionAction', () => {
  it('a text selection inside the transcript selects', () => {
    expect(domSelectionAction({ hasRange: true, collapsed: false, inside: true }, null)).toBe('select');
  });

  it('clicking in the transcript clears a word selection made on the timeline', () => {
    expect(domSelectionAction({ hasRange: true, collapsed: true, inside: true }, words)).toBe('clear');
  });

  it("a click's own caret does not undo the word it just selected", () => {
    expect(domSelectionAction({ hasRange: true, collapsed: true, inside: true, onSelected: true }, words)).toBe('keep');
  });

  it('activity elsewhere keeps a timeline selection', () => {
    expect(domSelectionAction({ hasRange: false, collapsed: true, inside: false }, words)).toBe('keep');
    expect(domSelectionAction({ hasRange: true, collapsed: true, inside: false }, words)).toBe('keep');
  });

  it('clicking in the transcript also clears a waveform range selection', () => {
    expect(domSelectionAction({ hasRange: true, collapsed: true, inside: true }, { kind: 'range' })).toBe('clear');
  });
});
