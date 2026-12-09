/**
 * Single source of truth for Kaufpilot store visual themes, tolerant name matching,
 * custom trademark-safe emblem identifiers, and Variant 6 decorative motif categories.
 */

export const STORE_THEMES = {
  aldi: {
    storeKey: 'aldi',
    displayName: 'Aldi',
    aliases: ['aldi', 'aldi sued', 'aldi süd', 'aldi nord', 'aldi markt'],
    letters: 'A',
    accentColor: '#0ea5e9',
    secondaryAccentColor: '#f97316',
    badgeBg: '#0b2948',
    surfaceTint: '#112238',
    fgColor: '#e0f2fe',
    emblemId: 'aldi',
    motifCategory: 'aldi'
  },
  dm: {
    storeKey: 'dm',
    displayName: 'dm',
    aliases: ['dm', 'dm drogerie', 'dm-drogerie', 'dm drogerie markt', 'dm markt'],
    letters: 'dm',
    accentColor: '#818cf8',
    secondaryAccentColor: '#fb7185',
    badgeBg: '#232056',
    surfaceTint: '#171a33',
    fgColor: '#e0e7ff',
    emblemId: 'dm',
    motifCategory: 'dm'
  },
  edeka: {
    storeKey: 'edeka',
    displayName: 'Edeka',
    aliases: ['edeka', 'edeka center', 'e center', 'edeka aktiv'],
    letters: 'E',
    accentColor: '#eab308',
    secondaryAccentColor: '#38bdf8',
    badgeBg: '#172554',
    surfaceTint: '#1a1e2e',
    fgColor: '#fef08a',
    emblemId: 'edeka',
    motifCategory: 'edeka'
  },
  kaufland: {
    storeKey: 'kaufland',
    displayName: 'Kaufland',
    aliases: ['kaufland', 'kaufland markt'],
    letters: 'K',
    accentColor: '#dc2626',
    secondaryAccentColor: '#f8fafc',
    badgeBg: '#5c1418',
    surfaceTint: '#221420',
    fgColor: '#fecaca',
    emblemId: 'kaufland',
    motifCategory: 'kaufland'
  },
  lidl: {
    storeKey: 'lidl',
    displayName: 'Lidl',
    aliases: ['lidl', 'lidl markt'],
    letters: 'L',
    accentColor: '#3b82f6',
    secondaryAccentColor: '#facc15',
    badgeBg: '#17357a',
    surfaceTint: '#111d36',
    fgColor: '#fef08a',
    emblemId: 'lidl',
    motifCategory: 'lidl'
  },
  metro: {
    storeKey: 'metro',
    displayName: 'Metro',
    aliases: ['metro', 'metro deutschland', 'metro cash'],
    letters: 'Me',
    accentColor: '#14b8a6',
    secondaryAccentColor: '#facc15',
    badgeBg: '#0f3f4c',
    surfaceTint: '#0f222d',
    fgColor: '#ccfbf1',
    emblemId: 'metro',
    motifCategory: 'metro'
  },
  mueller: {
    storeKey: 'mueller',
    displayName: 'Müller',
    aliases: ['müller', 'mueller', 'muller', 'müller drogerie', 'mueller drogerie'],
    letters: 'M',
    accentColor: '#fb923c',
    secondaryAccentColor: '#f472b6',
    badgeBg: '#58220f',
    surfaceTint: '#221922',
    fgColor: '#fed7aa',
    emblemId: 'mueller',
    motifCategory: 'mueller'
  },
  netto: {
    storeKey: 'netto',
    displayName: 'Netto',
    aliases: ['netto', 'netto marken-discount', 'netto marken discount', 'netto city'],
    letters: 'N',
    accentColor: '#f59e0b',
    secondaryAccentColor: '#ef4444',
    badgeBg: '#522e08',
    surfaceTint: '#201a1c',
    fgColor: '#fde68a',
    emblemId: 'netto',
    motifCategory: 'netto'
  },
  penny: {
    storeKey: 'penny',
    displayName: 'Penny',
    aliases: ['penny', 'penny markt'],
    letters: 'P',
    accentColor: '#f43f5e',
    secondaryAccentColor: '#facc15',
    badgeBg: '#66112d',
    surfaceTint: '#221424',
    fgColor: '#fecdd3',
    emblemId: 'penny',
    motifCategory: 'penny'
  },
  rewe: {
    storeKey: 'rewe',
    displayName: 'REWE',
    aliases: ['rewe', 'rewe city', 'rewe center', 'rewe to go'],
    letters: 'R',
    accentColor: '#ef4444',
    secondaryAccentColor: '#22c55e',
    badgeBg: '#5e1416',
    surfaceTint: '#201622',
    fgColor: '#fecaca',
    emblemId: 'rewe',
    motifCategory: 'rewe'
  },
  rossmann: {
    storeKey: 'rossmann',
    displayName: 'Rossmann',
    aliases: ['rossmann', 'rossmann drogerie'],
    letters: 'Ro',
    accentColor: '#ec4899',
    secondaryAccentColor: '#fda4af',
    badgeBg: '#5e1439',
    surfaceTint: '#211527',
    fgColor: '#fbcfe8',
    emblemId: 'rossmann',
    motifCategory: 'rossmann'
  },
  selgros: {
    storeKey: 'selgros',
    displayName: 'Selgros',
    aliases: ['selgros', 'selgros cash', 'selgros grosshandel'],
    letters: 'S',
    accentColor: '#e11d48',
    secondaryAccentColor: '#fbbf24',
    badgeBg: '#561322',
    surfaceTint: '#211420',
    fgColor: '#fecdd3',
    emblemId: 'selgros',
    motifCategory: 'selgros'
  },
  payback: {
    storeKey: 'payback',
    displayName: 'PAYBACK',
    aliases: ['payback'],
    letters: 'PB',
    accentColor: '#0284c7',
    secondaryAccentColor: '#facc15',
    badgeBg: '#0b2d5b',
    surfaceTint: '#111d33',
    fgColor: '#bae6fd',
    emblemId: 'payback',
    motifCategory: 'default'
  },
  default: {
    storeKey: 'default',
    displayName: 'Eigene Liste',
    aliases: [],
    letters: 'K',
    accentColor: '#38bdf8',
    secondaryAccentColor: '#f59e0b',
    badgeBg: '#16243d',
    surfaceTint: '#131d31',
    fgColor: '#e0f2fe',
    emblemId: 'default',
    motifCategory: 'default'
  }
};

export const DEFAULT_STORE_KEYS = [
  'aldi',
  'dm',
  'edeka',
  'kaufland',
  'lidl',
  'metro',
  'mueller',
  'netto',
  'penny',
  'rewe',
  'rossmann',
  'selgros'
];

export const DEFAULT_STORE_PRESETS = DEFAULT_STORE_KEYS.map((key) => STORE_THEMES[key]);

const STORE_MATCH_PATTERNS = [
  ['edeka', /\bedeka\b|\be center\b/],
  ['lidl', /\blidl\b/],
  ['rewe', /\brewe\b/],
  ['kaufland', /\bkaufland\b/],
  ['dm', /(?:^|\b)dm(?:\b|\s*[-_]?\s*drogerie)/],
  ['netto', /\bnetto\b/],
  ['penny', /\bpenny\b/],
  ['aldi', /\baldi\b/],
  ['mueller', /\b(?:mueller|muller)\b/],
  ['selgros', /\bselgros\b/],
  ['rossmann', /\brossmann\b/],
  ['metro', /\bmetro\b/],
  ['payback', /\bpayback\b/]
];

function normalizeStoreText(value) {
  return String(value || '')
    .trim()
    .toLowerCase()
    .replace(/ä/g, 'ae')
    .replace(/ö/g, 'oe')
    .replace(/ü/g, 'ue')
    .replace(/ß/g, 'ss')
    .replace(/[-_/.,+&|]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function extractCustomLetters(rawName) {
  const cleaned = String(rawName || '').trim();
  if (!cleaned) return 'K';
  const words = cleaned.split(/[\s\-_/]+/).filter(Boolean);
  if (words.length >= 2) {
    const first = Array.from(words[0]).find((ch) => /[a-z0-9äöüß]/i.test(ch));
    const second = Array.from(words[1]).find((ch) => /[a-z0-9äöüß]/i.test(ch));
    if (first && second) return `${first}${second}`.toUpperCase();
  }
  const alnum = Array.from(cleaned).filter((ch) => /[a-z0-9äöüß]/i.test(ch));
  if (alnum.length === 0) return 'K';
  if (alnum.length >= 2 && /\d/.test(alnum[0])) {
    return `${alnum[0]}${alnum[1]}`.toUpperCase();
  }
  return alnum[0].toUpperCase();
}

/**
 * Tolerantly resolves any list name or preset key to one of the unified store keys
 * (`aldi` .. `selgros`, `payback`, or `default`).
 */
export function resolveStoreThemeKey(name = '', explicitPreset = '') {
  const explicitNorm = normalizeStoreText(explicitPreset);
  if (explicitNorm && STORE_THEMES[explicitNorm] && explicitNorm !== 'default') {
    return explicitNorm;
  }

  const normalized = normalizeStoreText(name);
  if (!normalized) return 'default';

  for (const [key, pattern] of STORE_MATCH_PATTERNS) {
    if (pattern.test(normalized)) {
      return key;
    }
  }
  return 'default';
}

/**
 * Returns the complete unified store theme definition for any list name / preset.
 */
export function getStoreTheme(name = '', explicitPreset = '') {
  const storeKey = resolveStoreThemeKey(name, explicitPreset);
  const base = STORE_THEMES[storeKey] || STORE_THEMES.default;
  const customLetters = storeKey === 'default' ? extractCustomLetters(name) : base.letters;

  return {
    ...base,
    letters: customLetters,
    isDefaultFallback: storeKey === 'default'
  };
}

/**
 * Backward-compatible accessor returning `{ key, storeKey, emblemId, motifCategory, letters, accent, accentColor, secondaryAccentColor, bg, fg }`.
 */
export function getStoreMonogramMeta(name = '', explicitPreset = '') {
  const theme = getStoreTheme(name, explicitPreset);
  return {
    key: theme.storeKey === 'default' ? 'custom' : theme.storeKey,
    storeKey: theme.storeKey,
    emblemId: theme.emblemId,
    motifCategory: theme.motifCategory,
    letters: theme.letters,
    accent: theme.accentColor,
    accentColor: theme.accentColor,
    secondaryAccentColor: theme.secondaryAccentColor,
    surfaceTint: theme.surfaceTint,
    bg: theme.badgeBg,
    fg: theme.fgColor
  };
}
