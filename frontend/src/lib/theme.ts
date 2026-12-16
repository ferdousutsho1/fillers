export type ThemePref = 'system' | 'dark' | 'light';
export type Theme = 'dark' | 'light';

export function resolveTheme(pref: ThemePref, systemDark: boolean): Theme {
  if (pref === 'system') return systemDark ? 'dark' : 'light';
  return pref;
}

/** The toggle flips what you see and pins it (no longer follows the system). */
export function nextTheme(pref: ThemePref, systemDark: boolean): ThemePref {
  return resolveTheme(pref, systemDark) === 'dark' ? 'light' : 'dark';
}
