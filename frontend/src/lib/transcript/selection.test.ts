import { describe, expect, it } from 'vitest';
import { domSelectionAction } from './selection';

const words = { kind: 'words' as const };

describe('domSelectionAction', () => {
  it('a text selection inside the transcript selects', () => {
    expect(domSelectionAction({ hasRange: true, collapsed: false, inside: true }, null, 'transcript')).toBe('select');
  });

  it('clicking in the transcript clears a word selection made on the timeline', () => {
    expect(domSelectionAction({ hasRange: true, collapsed: true, inside: true }, words, 'timeline')).toBe('clear');
  });

  it('a collapsed transcript selection clears its own word selection', () => {
    expect(domSelectionAction({ hasRange: false, collapsed: true, inside: false }, words, 'transcript')).toBe('clear');
  });

  it('activity elsewhere keeps a timeline selection', () => {
    expect(domSelectionAction({ hasRange: false, collapsed: true, inside: false }, words, 'timeline')).toBe('keep');
    expect(domSelectionAction({ hasRange: true, collapsed: true, inside: false }, words, 'timeline')).toBe('keep');
  });

  it('clicking in the transcript also clears a waveform range selection', () => {
    expect(domSelectionAction({ hasRange: true, collapsed: true, inside: true }, { kind: 'range' }, 'timeline')).toBe('clear');
  });
});
