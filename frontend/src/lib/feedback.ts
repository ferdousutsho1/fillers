export const REPO = 'https://github.com/ferdousutsho1/fillers';

export type FeedbackKind = 'bug' | 'feature';
export interface Feedback { kind: FeedbackKind; title: string; details: string; system: string }

/** Windows cuts off or refuses longer links. */
const LONGEST = 1900;
const PASTE = 'The details were too long for a link. Click here, select this text and press Ctrl+V.';

function link(f: Feedback): string {
  const q = new URLSearchParams({ template: `${f.kind}.yml`, title: f.title.trim(), details: f.details.trim() });
  if (f.kind === 'bug') q.set('system', f.system);
  return `${REPO}/issues/new?${q}`;
}

/** The filled-in GitHub page. `copy` is set when the details don't fit in a link and have to be pasted. */
export function issueLink(f: Feedback): { url: string; copy: string | null } {
  const url = link(f);
  if (url.length <= LONGEST) return { url, copy: null };
  return { url: link({ ...f, title: f.title.trim().slice(0, 120), details: PASTE }), copy: f.details.trim() };
}

export function systemText(about: { version: string; windows: string; graphics: string }, engine: string | null): string {
  return [`Fillers ${about.version}`, about.windows, about.graphics, engine ? `Transcribed with ${engine}` : '']
    .filter(Boolean).join('\n');
}
