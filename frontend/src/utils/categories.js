import taxonomyData from '../assets/taxonomy.json' with { type: 'json' };

export const CATEGORIES = [
  { name: 'Obst & Gemüse', color: '#22C55E', defaultOrder: 1 },
  { name: 'Brot & Backwaren', color: '#D97706', defaultOrder: 2 },
  { name: 'Fleisch, Wurst & Fisch', color: '#EF4444', defaultOrder: 3 },
  { name: 'Kühlregal & Molkerei', color: '#38BDF8', defaultOrder: 4 },
  { name: 'Trockenvorrat & Konserven', color: '#F59E0B', defaultOrder: 5 },
  { name: 'Öle, Saucen & Gewürze', color: '#EA580C', defaultOrder: 6 },
  { name: 'Backen', color: '#FBBF24', defaultOrder: 7 },
  { name: 'Frühstück & Kaffee', color: '#A16207', defaultOrder: 8 },
  { name: 'Süßigkeiten & Snacks', color: '#EC4899', defaultOrder: 9 },
  { name: 'Getränke', color: '#2563EB', defaultOrder: 10 },
  { name: 'Tiefkühlkost', color: '#67E8F9', defaultOrder: 11 },
  { name: 'Drogerie & Pflege', color: '#A855F7', defaultOrder: 12 },
  { name: 'Haushalt & Putzen', color: '#14B8A6', defaultOrder: 13 },
  { name: 'Tierbedarf', color: '#84CC16', defaultOrder: 14 },
  { name: 'Sonstiges & Saison', color: '#94A3B8', defaultOrder: 15 }
];

export const DEFAULT_CATEGORY_ORDER = CATEGORIES.map(c => c.name);

export const CATEGORY_COLORS = Object.fromEntries(CATEGORIES.map(c => [c.name, c.color]));

export const VALID_CATEGORIES = new Set(DEFAULT_CATEGORY_ORDER);

export const DEFAULT_FALLBACK_CATEGORY = 'Sonstiges & Saison';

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
