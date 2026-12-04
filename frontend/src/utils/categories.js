import taxonomyData from '../assets/taxonomy.json' with { type: 'json' };

export const CATEGORIES = [
  { name: 'Obst & Gemüse', color: '#22C55E', defaultOrder: 1 },
  { name: 'Brot & Backwaren', color: '#D97706', defaultOrder: 2 },
  { name: 'Kühlregal & Molkerei', color: '#38BDF8', defaultOrder: 3 },
  { name: 'Fleisch, Wurst & Fisch', color: '#EF4444', defaultOrder: 4 },
  { name: 'Trockenvorrat & Konserven', color: '#F59E0B', defaultOrder: 5 },
  { name: 'Öle, Saucen & Gewürze', color: '#EA580C', defaultOrder: 6 },
  { name: 'Backen', color: '#FBBF24', defaultOrder: 7 },
  { name: 'Frühstück & Kaffee', color: '#A16207', defaultOrder: 8 },
  { name: 'Drogerie & Pflege', color: '#A855F7', defaultOrder: 9 },
  { name: 'Haushalt & Putzen', color: '#14B8A6', defaultOrder: 10 },
  { name: 'Tierbedarf', color: '#84CC16', defaultOrder: 11 },
  { name: 'Getränke', color: '#2563EB', defaultOrder: 12 },
  { name: 'Süßigkeiten & Snacks', color: '#EC4899', defaultOrder: 13 },
  { name: 'Tiefkühlkost', color: '#67E8F9', defaultOrder: 14 },
  { name: 'Sonstiges & Saison', color: '#94A3B8', defaultOrder: 15 }
];

// Generic fallback order places frozen goods near checkout (pos 14) before Sonstiges & Saison.
export const GENERIC_DEFAULT_CATEGORY_ORDER = CATEGORIES.map(c => c.name);
export const DEFAULT_CATEGORY_ORDER = [...GENERIC_DEFAULT_CATEGORY_ORDER];

export const CATEGORY_COLORS = Object.fromEntries(CATEGORIES.map(c => [c.name, c.color]));

export const VALID_CATEGORIES = new Set(DEFAULT_CATEGORY_ORDER);

export const DEFAULT_FALLBACK_CATEGORY = 'Sonstiges & Saison';

const REWE_EDEKA_ORDER = [...GENERIC_DEFAULT_CATEGORY_ORDER];

const NETTO_PENNY_ORDER = [
  'Obst & Gemüse',
  'Brot & Backwaren',
  'Fleisch, Wurst & Fisch',
  'Kühlregal & Molkerei',
  'Trockenvorrat & Konserven',
  'Öle, Saucen & Gewürze',
  'Backen',
  'Frühstück & Kaffee',
  'Drogerie & Pflege',
  'Haushalt & Putzen',
  'Tierbedarf',
  'Getränke',
  'Süßigkeiten & Snacks',
  'Tiefkühlkost',
  'Sonstiges & Saison'
];

const DM_ROSSMANN_ORDER = [
  'Drogerie & Pflege',
  'Haushalt & Putzen',
  'Tierbedarf',
  'Sonstiges & Saison',
  'Frühstück & Kaffee',
  'Süßigkeiten & Snacks',
  'Trockenvorrat & Konserven',
  'Öle, Saucen & Gewürze',
  'Backen',
  'Getränke',
  'Brot & Backwaren',
  'Kühlregal & Molkerei',
  'Obst & Gemüse',
  'Fleisch, Wurst & Fisch',
  'Tiefkühlkost'
];

const METRO_SELGROS_ORDER = [
  'Sonstiges & Saison',
  'Haushalt & Putzen',
  'Drogerie & Pflege',
  'Trockenvorrat & Konserven',
  'Öle, Saucen & Gewürze',
  'Backen',
  'Frühstück & Kaffee',
  'Süßigkeiten & Snacks',
  'Tierbedarf',
  'Getränke',
  'Obst & Gemüse',
  'Brot & Backwaren',
  'Kühlregal & Molkerei',
  'Fleisch, Wurst & Fisch',
  'Tiefkühlkost'
];

export const STORE_PRESETS = {
  aldi: {
    id: 'aldi',
    label: 'Aldi',
    order: [
      'Obst & Gemüse',
      'Brot & Backwaren',
      'Fleisch, Wurst & Fisch',
      'Kühlregal & Molkerei',
      'Frühstück & Kaffee',
      'Trockenvorrat & Konserven',
      'Öle, Saucen & Gewürze',
      'Backen',
      'Sonstiges & Saison',
      'Drogerie & Pflege',
      'Haushalt & Putzen',
      'Tierbedarf',
      'Getränke',
      'Süßigkeiten & Snacks',
      'Tiefkühlkost'
    ]
  },
  dm: {
    id: 'dm',
    label: 'dm',
    order: [...DM_ROSSMANN_ORDER]
  },
  edeka: {
    id: 'edeka',
    label: 'Edeka',
    order: [...REWE_EDEKA_ORDER]
  },
  kaufland: {
    id: 'kaufland',
    label: 'Kaufland',
    order: [
      'Obst & Gemüse',
      'Brot & Backwaren',
      'Trockenvorrat & Konserven',
      'Öle, Saucen & Gewürze',
      'Backen',
      'Frühstück & Kaffee',
      'Kühlregal & Molkerei',
      'Fleisch, Wurst & Fisch',
      'Drogerie & Pflege',
      'Haushalt & Putzen',
      'Tierbedarf',
      'Sonstiges & Saison',
      'Getränke',
      'Süßigkeiten & Snacks',
      'Tiefkühlkost'
    ]
  },
  lidl: {
    id: 'lidl',
    label: 'Lidl',
    order: [
      'Obst & Gemüse',
      'Brot & Backwaren',
      'Fleisch, Wurst & Fisch',
      'Kühlregal & Molkerei',
      'Trockenvorrat & Konserven',
      'Öle, Saucen & Gewürze',
      'Backen',
      'Frühstück & Kaffee',
      'Drogerie & Pflege',
      'Haushalt & Putzen',
      'Tierbedarf',
      'Sonstiges & Saison',
      'Getränke',
      'Süßigkeiten & Snacks',
      'Tiefkühlkost'
    ]
  },
  metro: {
    id: 'metro',
    label: 'Metro',
    order: [...METRO_SELGROS_ORDER]
  },
  mueller: {
    id: 'mueller',
    label: 'Müller',
    order: [
      'Drogerie & Pflege',
      'Haushalt & Putzen',
      'Sonstiges & Saison',
      'Tierbedarf',
      'Süßigkeiten & Snacks',
      'Frühstück & Kaffee',
      'Trockenvorrat & Konserven',
      'Öle, Saucen & Gewürze',
      'Backen',
      'Getränke',
      'Brot & Backwaren',
      'Kühlregal & Molkerei',
      'Obst & Gemüse',
      'Fleisch, Wurst & Fisch',
      'Tiefkühlkost'
    ]
  },
  netto: {
    id: 'netto',
    label: 'Netto',
    order: [...NETTO_PENNY_ORDER]
  },
  penny: {
    id: 'penny',
    label: 'Penny',
    order: [...NETTO_PENNY_ORDER]
  },
  rewe: {
    id: 'rewe',
    label: 'REWE',
    order: [...REWE_EDEKA_ORDER]
  },
  rossmann: {
    id: 'rossmann',
    label: 'Rossmann',
    order: [...DM_ROSSMANN_ORDER]
  },
  selgros: {
    id: 'selgros',
    label: 'Selgros',
    order: [...METRO_SELGROS_ORDER]
  }
};

export const STORE_TEMPLATE_OPTIONS = [
  ...Object.values(STORE_PRESETS).map(p => ({ id: p.id, label: p.label })),
  { id: 'default', label: 'Standard' }
];

const STORE_PRESET_PATTERNS = [
  ['aldi', /\baldi(?:\s*(?:sued|nord|markt|s))?\b/],
  ['edeka', /\bedeka\b/],
  ['kaufland', /\bkaufland\b/],
  ['lidl', /\blidl\b/],
  ['metro', /\bmetro\b/],
  ['mueller', /\b(?:mueller|muller)\b/],
  ['netto', /\bnetto\b/],
  ['penny', /\bpenny\b/],
  ['rewe', /\brewe\b/],
  ['rossmann', /\brossmann\b/],
  ['selgros', /\bselgros\b/],
  ['dm', /(?:^|\b)dm(?:\b|\s*[-_]?\s*drogerie)/]
];

function normStoreText(val) {
  return String(val || '')
    .trim()
    .toLowerCase()
    .replace(/ä/g, 'ae')
    .replace(/ö/g, 'oe')
    .replace(/ü/g, 'ue')
    .replace(/ß/g, 'ss')
    .replace(/[-_/]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

export function resolveStorePreset(storePreset = null, listName = null) {
  const explicit = normStoreText(storePreset);
  if (explicit) {
    if (explicit === 'default' || explicit === 'standard' || explicit === 'generic') {
      return null;
    }
    if (STORE_PRESETS[explicit]) {
      return explicit;
    }
    for (const [presetId, pattern] of STORE_PRESET_PATTERNS) {
      if (pattern.test(explicit)) return presetId;
    }
  }

  const normList = normStoreText(listName);
  if (normList) {
    if (STORE_PRESETS[normList]) return normList;
    for (const [presetId, pattern] of STORE_PRESET_PATTERNS) {
      if (pattern.test(normList)) return presetId;
    }
  }
  return null;
}

export function getStorePresetOrder(presetOrName = null, listName = null) {
  const presetId = resolveStorePreset(presetOrName, listName);
  if (presetId && STORE_PRESETS[presetId]) {
    return [...STORE_PRESETS[presetId].order];
  }
  return [...GENERIC_DEFAULT_CATEGORY_ORDER];
}

export function getStorePresetLabel(presetId) {
  const resolved = resolveStorePreset(presetId);
  if (resolved && STORE_PRESETS[resolved]) {
    return STORE_PRESETS[resolved].label;
  }
  return 'Standard';
}

export function isValidCategoryOrder(order) {
  if (!Array.isArray(order) || order.length !== DEFAULT_CATEGORY_ORDER.length) {
    return false;
  }
  const seen = new Set();
  for (const cat of order) {
    if (!VALID_CATEGORIES.has(cat) || seen.has(cat)) return false;
    seen.add(cat);
  }
  return true;
}

export function normalizeCategoryOrder(order, fallbackOrder = null) {
  const fallback = isValidCategoryOrder(fallbackOrder)
    ? [...fallbackOrder]
    : [...GENERIC_DEFAULT_CATEGORY_ORDER];
  if (!Array.isArray(order) || order.length === 0) {
    return fallback;
  }
  const seen = new Set();
  const normalized = [];
  for (const entry of order) {
    const mapped = normalizeCategory(entry);
    if (VALID_CATEGORIES.has(mapped) && !seen.has(mapped)) {
      seen.add(mapped);
      normalized.push(mapped);
    }
  }
  for (const cat of fallback) {
    if (!seen.has(cat)) {
      seen.add(cat);
      normalized.push(cat);
    }
  }
  return normalized;
}

export const LEGACY_CATEGORY_MAP = {
  'Obst & Gemüse': 'Obst & Gemüse',
  'Brot & Backwaren': 'Brot & Backwaren',
  'Fleisch & Fisch': 'Fleisch, Wurst & Fisch',
  'Milchprodukte & Tiefkühlkost': 'Kühlregal & Molkerei',
  'Vorratskammer': 'Trockenvorrat & Konserven',
  'Getränke & Genussmittel': 'Getränke',
  'Drogerie, Haushalt & Tierbedarf': 'Haushalt & Putzen',
  'Sonstiges': 'Sonstiges & Saison'
};

function normName(val) {
  return String(val || '').trim().replace(/\s+/g, ' ').toLowerCase();
}

const taxonomyById = new Map();
const taxonomyByName = new Map();

for (const item of taxonomyData) {
  if (item.id) taxonomyById.set(item.id, item);
  const nk = normName(item.name);
  if (nk) taxonomyByName.set(nk, item);
  for (const alias of item.aliases || []) {
    const ak = normName(alias);
    if (ak && !taxonomyByName.has(ak)) {
      taxonomyByName.set(ak, item);
    }
  }
}

export function lookupTaxonomyCategory(itemName = '', taxonomyId = null) {
  if (taxonomyId && taxonomyById.has(taxonomyId)) {
    const cat = taxonomyById.get(taxonomyId).category;
    if (VALID_CATEGORIES.has(cat)) return cat;
  }
  const key = normName(itemName);
  if (key && taxonomyByName.has(key)) {
    const cat = taxonomyByName.get(key).category;
    if (VALID_CATEGORIES.has(cat)) return cat;
  }
  return null;
}

/**
 * Normalizes a category to one of the 15 valid target categories.
 * Priority 1: Exact taxonomy lookup (by taxonomyId or normalized name/alias) when category is legacy/unknown.
 * Priority 2: Legacy 8-category lookup table.
 * Priority 3: Safety fallback 'Sonstiges & Saison'.
 * Items already carrying one of the 15 valid categories remain untouched.
 */
export function normalizeCategory(category, itemName = '', taxonomyId = null) {
  if (VALID_CATEGORIES.has(category)) {
    return category;
  }
  const taxCat = lookupTaxonomyCategory(itemName, taxonomyId);
  if (taxCat) return taxCat;
  if (category && LEGACY_CATEGORY_MAP[category]) {
    return LEGACY_CATEGORY_MAP[category];
  }
  return DEFAULT_FALLBACK_CATEGORY;
}

/**
 * One-time migration mapping for existing stored items:
 * Priority 1 (taxonomy) -> Priority 2 (legacy map) -> Priority 3 (fallback).
 */
export function migrateItemCategory(category, itemName = '', taxonomyId = null) {
  const taxCat = lookupTaxonomyCategory(itemName, taxonomyId);
  if (taxCat) return taxCat;
  if (category && LEGACY_CATEGORY_MAP[category]) {
    return LEGACY_CATEGORY_MAP[category];
  }
  if (VALID_CATEGORIES.has(category)) {
    return category;
  }
  return DEFAULT_FALLBACK_CATEGORY;
}

export function getCategoryColor(category) {
  return CATEGORY_COLORS[category] || CATEGORY_COLORS[DEFAULT_FALLBACK_CATEGORY];
}
