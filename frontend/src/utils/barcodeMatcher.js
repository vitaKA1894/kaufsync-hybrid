import taxonomyData from '../assets/taxonomy.json' with { type: 'json' };
import { DEFAULT_FALLBACK_CATEGORY, normalizeCategory } from './categories.js';

export const GENERIC_RETAILER_BRANDS = new Set([
  'edeka',
  'rewe',
  'lidl',
  'aldi',
  'aldi nord',
  'aldi süd',
  'netto',
  'netto marken-discount',
  'penny',
  'kaufland',
  'dm',
  'rossmann',
  'müller',
  'mueller',
  'gut&günstig',
  'gut & günstig',
  'gut und günstig',
  'ja!',
  'ja',
  'k-classic',
  'k classic',
  'rewe beste wahl',
  'rewe bio',
  'alnatura',
  'spar',
  'real',
  'tegut',
  'globus',
  'norma',
  'metro',
  'selgros'
]);

const OFF_CATEGORY_MAP = [
  { match: /mineral[-_\s]?water|sparkling[-_\s]?water|mineralwasser|tafelwasser|sprudel/i, item: 'Mineralwasser', category: 'Getränke' },
  { match: /apple[-_\s]?juice|apfelsaft/i, item: 'Apfelsaft', category: 'Getränke' },
  { match: /orange[-_\s]?juice|orangensaft/i, item: 'Orangensaft', category: 'Getränke' },
  { match: /juice|saft|nektar|schorle/i, category: 'Getränke' },
  { match: /beverage|drink|soda|cola|limonade|wasser|water|beer|bier|wine|wein/i, category: 'Getränke' },
  { match: /milk|milch|dairy|molkerei|yogurt|joghurt|cheese|käse|butter|cream|sahne/i, category: 'Kühlregal & Molkerei' },
  { match: /bread|brot|brötchen|bakery|backwaren|buns|croissant/i, category: 'Brot & Backwaren' },
  { match: /meat|fleisch|wurst|sausage|poultry|geflügel|fish|fisch/i, category: 'Fleisch, Wurst & Fisch' },
  { match: /fruit|obst|vegetable|gemüse|salad|salat/i, category: 'Obst & Gemüse' },
  { match: /pasta|nudel|rice|reis|canned|konserve|legume|hülsenfrüchte/i, category: 'Trockenvorrat & Konserven' },
  { match: /oil|öl|vinegar|essig|sauce|ketchup|mayo|spice|gewürz/i, category: 'Öle, Saucen & Gewürze' },
  { match: /baking|backen|flour|mehl|sugar|zucker/i, category: 'Backen' },
  { match: /coffee|kaffee|tea|tee|cereal|müsli|haferflocken|jam|marmelade|honey|honig/i, category: 'Frühstück & Kaffee' },
  { match: /chocolate|schokolade|candy|süßigkeit|cookie|keks|snack|chips|biscuit/i, category: 'Süßigkeiten & Snacks' },
  { match: /frozen|tiefkühl|ice[-_\s]?cream|eiscreme/i, category: 'Tiefkühlkost' },
  { match: /shampoo|soap|seife|hygiene|cosmetic|drogerie|tooth|zahn/i, category: 'Drogerie & Pflege' },
  { match: /cleaning|putz|detergent|waschmittel|household|haushalt/i, category: 'Haushalt & Putzen' },
  { match: /pet|tier|dog|hund|cat|katze/i, category: 'Tierbedarf' }
];

function normText(val) {
  return String(val || '')
    .trim()
    .toLowerCase()
    .replace(/\s+/g, ' ');
}

export function isGenericRetailerBrand(brand) {
  const n = normText(brand);
  if (!n) return false;
  if (GENERIC_RETAILER_BRANDS.has(n)) return true;
  for (const blocked of GENERIC_RETAILER_BRANDS) {
    if (n === blocked) return true;
  }
  return false;
}

export function extractCleanBrands(brandsStr) {
  if (!brandsStr) return [];
  return String(brandsStr)
    .split(',')
    .map(b => b.trim())
    .filter(b => b.length > 0 && !isGenericRetailerBrand(b));
}

function escapeRegex(str) {
  return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function containsWholeTerm(haystackNorm, termNorm) {
  if (!haystackNorm || !termNorm || termNorm.length < 2) return false;
  if (haystackNorm === termNorm) return true;
  const pattern = new RegExp(`(^|[^a-z0-9äöüß])${escapeRegex(termNorm)}($|[^a-z0-9äöüß])`, 'i');
  return pattern.test(haystackNorm);
}

function findBestTaxonomyMatchByText(candidates, taxonomyItems) {
  let best = null;
  let bestScore = -1;

  for (const rawCandidate of candidates) {
    const cand = normText(rawCandidate);
    if (!cand) continue;

    for (const item of taxonomyItems) {
      const terms = [item.name, ...(Array.isArray(item.aliases) ? item.aliases : [])];
      for (const t of terms) {
        const termNorm = normText(t);
        if (!termNorm) continue;

        let score = 0;
        if (cand === termNorm) {
          score = 10000 + termNorm.length;
        } else if (containsWholeTerm(cand, termNorm)) {
          score = 1000 + termNorm.length;
        }

        if (score > bestScore) {
          bestScore = score;
          best = item;
        }
      }
    }
    if (best && bestScore >= 1000) {
      return best;
    }
  }
  return null;
}

function findTaxonomyMatchByCategoryTags(categoriesTags, taxonomyItems) {
  if (!Array.isArray(categoriesTags) || categoriesTags.length === 0) return { item: null, category: null };
  const reversed = [...categoriesTags].reverse();

  // Pass 1: Direct taxonomy name/alias match from specific tag
  for (const tag of reversed) {
    const cleaned = normText(String(tag).replace(/^(de|en|fr):/i, '').replace(/-/g, ' '));
    if (!cleaned) continue;
    for (const item of taxonomyItems) {
      if (normText(item.name) === cleaned) {
        return { item, category: item.category };
      }
      if (Array.isArray(item.aliases) && item.aliases.some(a => normText(a) === cleaned)) {
        return { item, category: item.category };
      }
    }
  }

  // Pass 2: OFF category slug map
  for (const tag of reversed) {
    for (const rule of OFF_CATEGORY_MAP) {
      if (rule.match.test(tag)) {
        if (rule.item) {
          const found = taxonomyItems.find(x => normText(x.name) === normText(rule.item));
          if (found) return { item: found, category: found.category };
        }
        return { item: null, category: rule.category };
      }
    }
  }

  return { item: null, category: null };
}

function findTaxonomyMatchByCleanBrands(cleanBrands, taxonomyItems) {
  for (const brand of cleanBrands) {
    const bNorm = normText(brand);
    for (const item of taxonomyItems) {
      if (Array.isArray(item.brands) && item.brands.some(b => normText(b) === bNorm)) {
        return item;
      }
    }
  }
  return null;
}

function inferCategoryFromText(text) {
  const n = normText(text);
  for (const rule of OFF_CATEGORY_MAP) {
    if (rule.match.test(n)) return rule.category;
  }
  return null;
}

function extractTagsForMatchedItem(matchedItem, productName, cleanBrands, quantityStr) {
  const tags = [];
  const itemNameNorm = normText(matchedItem.name);
  const pNorm = normText(productName);

  // Match known variants/attributes/packSizes from taxonomy item inside productName
  const knownDescriptors = [
    ...(Array.isArray(matchedItem.variants) ? matchedItem.variants : []),
    ...(Array.isArray(matchedItem.attributes) ? matchedItem.attributes : []),
    ...(Array.isArray(matchedItem.packSizes) ? matchedItem.packSizes : [])
  ];
  for (const desc of knownDescriptors) {
    const dNorm = normText(desc);
    if (dNorm && dNorm !== itemNameNorm && containsWholeTerm(pNorm, dNorm)) {
      if (!tags.some(t => normText(t) === dNorm)) {
        tags.push(desc);
      }
    }
  }

  if (cleanBrands.length > 0) {
    const brand = cleanBrands[0];
    if (normText(brand) !== itemNameNorm && !itemNameNorm.includes(normText(brand))) {
      if (!tags.some(t => normText(t) === normText(brand))) {
        tags.push(brand);
      }
    }
  }

  if (quantityStr) {
    const qNorm = normText(quantityStr);
    if (qNorm && !itemNameNorm.includes(qNorm) && !tags.some(t => normText(t) === qNorm)) {
      tags.push(quantityStr);
    }
  }

  return tags;
}

/**
 * Resolves an Open Food Facts product payload to a taxonomy item or clean custom item.
 * @param {object} productData
 * @param {Array} taxonomyItems
 * @param {Function|null} userResolveFn
 * @returns {{ item: object, extractedTags: string[], isCustomNew: boolean }}
 */
export function resolveOpenFoodFactsProduct(productData, taxonomyItems = taxonomyData, userResolveFn = null) {
  const productName = String(
    productData?.product_name_de ||
    productData?.product_name ||
    productData?.abbreviated_product_name ||
    ''
  ).trim();
  const genericName = String(
    productData?.generic_name_de ||
    productData?.generic_name ||
    ''
  ).trim();
  const cleanBrands = extractCleanBrands(productData?.brands || '');
  const quantityStr = String(productData?.quantity || '').trim();
  const categoriesTags = Array.isArray(productData?.categories_tags) ? productData.categories_tags : [];

  // 1. User mapping override on exact product/generic name (only if userResolveFn returns a user_mapping)
  if (typeof userResolveFn === 'function') {
    for (const cand of [genericName, productName]) {
      if (!cand) continue;
      const u = userResolveFn(cand);
      if (u && u.source === 'user_mapping') {
        const taxMatch = u.taxonomyId ? taxonomyItems.find(x => x.id === u.taxonomyId) : null;
        const item = {
          ...(taxMatch || {}),
          id: u.taxonomyId || undefined,
          name: u.name || cand,
          category: normalizeCategory(u.category, u.name || cand, u.taxonomyId),
          icon: u.icon || taxMatch?.icon || null
        };
        return {
          item,
          extractedTags: extractTagsForMatchedItem(item, productName, cleanBrands, quantityStr),
          isCustomNew: !u.taxonomyId
        };
      }
    }
  }

  // 2. Deterministic word-boundary token-aware match on productName & genericName
  let matched = findBestTaxonomyMatchByText([productName, genericName], taxonomyItems);
  let inferredCategory = null;

  // 3. Open Food Facts categories_tags match
  if (!matched) {
    const catRes = findTaxonomyMatchByCategoryTags(categoriesTags, taxonomyItems);
    if (catRes.item) matched = catRes.item;
    if (catRes.category) inferredCategory = catRes.category;
  }

  // 4. Non-generic brand match (never generic retailer brands)
  if (!matched && cleanBrands.length > 0) {
    matched = findTaxonomyMatchByCleanBrands(cleanBrands, taxonomyItems);
  }

  if (matched) {
    return {
      item: matched,
      extractedTags: extractTagsForMatchedItem(matched, productName || genericName, cleanBrands, quantityStr),
      isCustomNew: false
    };
  }

  // 5. Clean custom item fallback
  const fallbackName = productName || genericName || 'Unbekanntes Produkt';
  const keywordCat = inferCategoryFromText(`${productName} ${genericName}`);
  const finalCategory = normalizeCategory(inferredCategory || keywordCat || DEFAULT_FALLBACK_CATEGORY, fallbackName);
  const customTags = [];
  if (cleanBrands.length > 0 && normText(cleanBrands[0]) !== normText(fallbackName)) {
    customTags.push(cleanBrands[0]);
  }
  if (quantityStr && !normText(fallbackName).includes(normText(quantityStr))) {
    customTags.push(quantityStr);
  }

  return {
    item: {
      name: fallbackName,
      category: finalCategory,
      icon: null,
      _isCustomNew: true,
      tags: { constellations: [] }
    },
    extractedTags: customTags,
    isCustomNew: true
  };
}
