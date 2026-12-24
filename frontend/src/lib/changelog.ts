export interface Span { text: string; kind: 'plain' | 'bold' | 'code' }
export type Block = { kind: 'heading' | 'text'; spans: Span[] } | { kind: 'list'; items: Span[][] };

/** Bold, code and links inside a line. Links keep only their words: notes never lead anywhere. */
function spans(line: string): Span[] {
  const text = line.replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1');
  const out: Span[] = [];
  for (const part of text.split(/(\*\*[^*]+\*\*|`[^`]+`)/)) {
    if (!part) continue;
    if (part.startsWith('**') && part.length > 4) out.push({ text: part.slice(2, -2), kind: 'bold' });
    else if (part.startsWith('`') && part.length > 2) out.push({ text: part.slice(1, -1), kind: 'code' });
    else out.push({ text: part, kind: 'plain' });
  }
  return out;
}

/** The little Markdown release notes use, as data. It's drawn as text, so nothing in it can run. */
export function parseNotes(md: string): Block[] {
  const out: Block[] = [];
  let joinable = false; // the next plain line continues the one before
  for (const raw of md.replace(/\r/g, '').replace(/<!--[\s\S]*?-->/g, '').split('\n')) {
    const line = raw.trim();
    const last = out[out.length - 1];
    if (!line) { joinable = false; continue; }
    const heading = /^#{1,6}\s+(.*)$/.exec(line);
    const item = /^[-*]\s+(.*)$/.exec(line);
    if (heading) { out.push({ kind: 'heading', spans: spans(heading[1]) }); joinable = false; continue; }
    if (item) {
      if (last?.kind === 'list') last.items.push(spans(item[1]));
      else out.push({ kind: 'list', items: [spans(item[1])] });
    } else if (joinable && last?.kind === 'list') last.items[last.items.length - 1].push(...spans(' ' + line));
    else if (joinable && last?.kind === 'text') last.spans.push(...spans(' ' + line));
    else out.push({ kind: 'text', spans: spans(line) });
    joinable = true;
  }
  return out;
}
