import { describe, expect, it } from 'vitest';
import { parseNotes } from './changelog';

const plain = (text: string) => ({ text, kind: 'plain' });

describe('parseNotes', () => {
  it('reads headings, lists and text', () => {
    expect(parseNotes('Hello\nthere.\n\n### New\n\n- One\n- Two\n  goes on\n')).toEqual([
      { kind: 'text', spans: [plain('Hello'), plain(' there.')] },
      { kind: 'heading', spans: [plain('New')] },
      { kind: 'list', items: [[plain('One')], [plain('Two'), plain(' goes on')]] },
    ]);
  });
  it('keeps bold and code, and only the words of a link', () => {
    expect(parseNotes('- **Big** `x` [site](https://bad.example)')).toEqual([
      { kind: 'list', items: [[{ text: 'Big', kind: 'bold' }, plain(' '), { text: 'x', kind: 'code' }, plain(' site')]] },
    ]);
  });
  it('treats HTML as plain words', () => {
    expect(parseNotes('<img src=x onerror=alert(1)>')).toEqual([{ kind: 'text', spans: [plain('<img src=x onerror=alert(1)>')] }]);
    expect(parseNotes('')).toEqual([]);
  });
});
