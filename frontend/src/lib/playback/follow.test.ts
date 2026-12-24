import { describe, expect, it } from 'vitest';
import { follow } from './follow';

describe('follow', () => {
  it('plays at normal speed when picture and sound agree', () => {
    expect(follow(10.01, 10, 0.05, 9)).toEqual({ seekTo: null, rate: 1 });
  });
  it('jumps over a cut, aiming ahead by what the jump costs', () => {
    expect(follow(10, 10.6, 0.08, 9).seekTo).toBeCloseTo(10.68);
  });
  it('does not pile up jumps while one is still landing', () => {
    expect(follow(10, 10.6, 0.3, 0.4).seekTo).toBeNull();
  });
  it('closes small gaps by speed, in the right direction', () => {
    expect(follow(9.9, 10, 0.05, 9).rate).toBeGreaterThan(1.2);
    expect(follow(10.1, 10, 0.05, 9).rate).toBeLessThan(0.8);
  });
  it('settles within half a second from any small gap', () => {
    let pic = 0, snd = 0.14;
    for (let i = 0; i < 60; i++) { const r = follow(pic, snd, 0.05, 9); pic += r.rate / 60; snd += 1 / 60; }
    expect(Math.abs(pic - snd)).toBeLessThan(0.025);
  });
});
