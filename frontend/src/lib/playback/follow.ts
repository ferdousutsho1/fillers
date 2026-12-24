/** How the muted picture keeps up with the sound: a jump for big gaps (cuts, seeks), speed for small ones. */
export interface Follow { seekTo: number | null; rate: number }

const JUMP = 0.15; // seconds: past this, catching up by speed would be seen as bad lip sync
const SETTLED = 0.02; // under a frame

/**
 * `picture` and `sound` are source seconds. `seekCost` is how long a jump takes on this file: aim that far
 * ahead, so the picture lands where the sound will be. `sinceSeek` stops a slow file from jumping forever.
 */
export function follow(picture: number, sound: number, seekCost: number, sinceSeek: number): Follow {
  const drift = picture - sound;
  const wait = Math.max(0.35, seekCost * 2);
  if (Math.abs(drift) > JUMP && sinceSeek > wait) return { seekTo: sound + seekCost, rate: 1 };
  if (Math.abs(drift) < SETTLED) return { seekTo: null, rate: 1 };
  return { seekTo: null, rate: Math.min(2, Math.max(0.5, 1 - drift * 3)) }; // most of it gone in a third of a second
}
