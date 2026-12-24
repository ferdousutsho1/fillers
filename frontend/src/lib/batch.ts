/** Transcribing every open project: what runs, and what ElevenLabs charges for it. */

/** An open project, as its tab shows it. */
export interface Tab {
  id: string;
  name: string;
  duration: number; // seconds
  transcribed: boolean;
  missing: boolean; // its media file has moved
}

export const SCRIBE_PER_HOUR = 0.2; // US dollars, billed per second: https://elevenlabs.io/pricing/api

export const scribeCost = (seconds: number) => (Math.max(0, seconds) / 3600) * SCRIBE_PER_HOUR;

/** Dollars, with enough digits that a short clip never looks free. */
export function money(usd: number): string {
  if (usd <= 0) return '$0.00';
  if (usd < 0.001) return 'under $0.001';
  return `$${usd.toFixed(usd < 0.1 ? 3 : 2)}`;
}

/** Projects "Transcribe All" would run: open ones without a transcript, unless ticked or unticked by hand. */
export function batchPlan(tabs: Tab[], picked: Record<string, boolean>, busy: (id: string) => boolean) {
  const run = tabs.filter((t) => !t.missing && !busy(t.id) && (picked[t.id] ?? !t.transcribed));
  const seconds = run.reduce((s, t) => s + t.duration, 0);
  return { run, seconds, cost: scribeCost(seconds) };
}

/** The tab to show after closing `id`: the one that takes its place, else the last one, else none. */
export function afterClose(tabs: Tab[], id: string): string | null {
  const i = tabs.findIndex((t) => t.id === id);
  const rest = tabs.filter((t) => t.id !== id);
  return (rest[Math.max(0, i)] ?? rest.at(-1))?.id ?? null;
}

export function parseTabs(raw: string | null): Tab[] {
  try {
    const list = JSON.parse(raw ?? '[]');
    if (!Array.isArray(list)) return [];
    const seen = new Set<string>();
    return list.filter((t) => typeof t?.id === 'string' && typeof t.name === 'string' && !seen.has(t.id) && !!seen.add(t.id))
      .map((t) => ({ id: t.id, name: t.name, duration: Number(t.duration) || 0, transcribed: !!t.transcribed, missing: !!t.missing }));
  } catch { return []; }
}
