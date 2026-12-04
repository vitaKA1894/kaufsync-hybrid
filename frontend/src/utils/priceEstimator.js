import { findTaxonomyItem } from './search.js';
import { isItemCompleted, isItemUnavailable } from './itemTransfer.js';

const BULK_PACK_REGEX = /(?:^|[\s,(])(?:kasten|kiste|tr[äa]ger|20er|24er|12er|6er\s*tr[äa]ger|vorratspack|megapack|sparpaket|x\s*(?:12|20|24))(?:$|[\s,)])/i;

const URGENCY_TAGS = new Set(['dringend', 'angebot', "wenn's passt"]);

const CRATE_DEFAULT_20 = new Set(['bier']);
const CRATE_DEFAULT_12 = new Set([
  'mineralwasser', 'limonade', 'cola', 'cola light / zero',
  'zuckerfreie limonade', 'apfelschorle', 'eistee', 'mate',
  'sportgetränk', 'tonic water'
]);
const CRATE_DEFAULT_6 = new Set([
  'apfelsaft', 'orangensaft', 'saft',
  'wein', 'sekt', 'prosecco', 'hugo', 'glühwein'
]);

const BEER_REUSABLE_NAMES = new Set(['bier']);
const BEVERAGE_REUSABLE_NAMES = new Set([
  'mineralwasser', 'limonade', 'cola', 'cola light / zero',
  'zuckerfreie limonade', 'apfelschorle', 'eistee', 'mate',
  'sportgetränk', 'tonic water'
]);
const CAN_SINGLE_USE_NAMES = new Set(['energy drink']);

export function parseGermanPriceInput(raw) {
  const str = String(raw ?? '').replace(/€/g, '').trim();
  if (!str) {
    return { valid: false, value: null, isEmpty: true };
  }
  const normalized = str.replace(/\s+/g, '').replace(',', '.');
  if (!/^\d+(?:\.\d{1,4})?$/.test(normalized)) {
    return { valid: false, value: null, isEmpty: false };
  }
  const num = Number(normalized);
  if (!Number.isFinite(num) || num <= 0 || num > 9999) {
    return { valid: false, value: null, isEmpty: false };
  }
  return { valid: true, value: Math.round(num * 100) / 100, isEmpty: false };
}

export function formatEurExact(amount) {
  if (typeof amount !== 'number' || !Number.isFinite(amount)) return '– €';
  return `${amount.toFixed(2).replace('.', ',')} €`;
}

export function formatEurPill(amount, hasAnyPriced = true) {
  if (!hasAnyPriced || typeof amount !== 'number' || !Number.isFinite(amount)) {
    return '~ – €';
  }
  return `~${formatEurExact(amount)}`;
}

function roundMoney(val) {
  return Math.round(val * 100) / 100;
}

export function extractItemMetaText(item) {
  if (!item) return '';
  const parts = [];
  if (item.notes) parts.push(String(item.notes));
  if (item.note) parts.push(String(item.note));
  if (item.subtitle) parts.push(String(item.subtitle));
  const tagsRaw = item.tags;
  if (Array.isArray(tagsRaw)) {
    for (const t of tagsRaw) {
      const s = String(t || '').trim();
      if (s && !URGENCY_TAGS.has(s.toLowerCase())) parts.push(s);
    }
  } else if (typeof tagsRaw === 'string' && tagsRaw.trim()) {
    try {
      const parsed = JSON.parse(tagsRaw);
      if (Array.isArray(parsed)) {
        for (const t of parsed) {
          const s = String(t || '').trim();
          if (s && !URGENCY_TAGS.has(s.toLowerCase())) parts.push(s);
        }
      } else {
        parts.push(tagsRaw);
      }
    } catch {
      parts.push(tagsRaw);
    }
  }
  return parts.join(' ').trim();
}

export function isBulkPackItem(tagsRaw) {
  if (!tagsRaw) return false;
  const text = extractItemMetaText({ tags: tagsRaw });
  return BULK_PACK_REGEX.test(text);
}

export function cleanBarcodeDigits(barcode) {
  return String(barcode || '').replace(/\D+/g, '');
}

export function resolveArticlePriceKeys(item, findTaxFn = findTaxonomyItem) {
  const name = String(item?.name || '').trim();
  const lowerName = name.toLowerCase();
  const taxMatch = name && findTaxFn ? findTaxFn(name) : null;
  const taxId = item?.taxonomy_id || taxMatch?.id || null;
  return {
    primaryKey: taxId ? String(taxId).toLowerCase() : lowerName,
    lowerName,
    taxMatch
  };
}

export function detectItemPackInfo(item, taxMatch = null) {
  const mode = taxMatch?.pricingBasis?.mode || 'single';
  if (mode === 'pack') {
    return { packCount: 1, packType: 'single', packLabel: null };
  }

  const unit = String(item?.unit || '').trim();
  const unitLower = unit.toLowerCase();
  const metaText = extractItemMetaText(item);
  // Strip volumes and weights so "0,33 L", "0,5l", "1,5 L", "5 L", "500ml", "500 g", "1 kg" are never parsed as pack counts
  const cleanedText = metaText.replace(/\b\d+(?:[.,]\d+)?\s*(?:ml|cl|dl|l|g|kg|mg|%|€|eur|cm|mm|m)\b/gi, ' ');

  let packCount = 1;

  // 1. Explicit count patterns (2..48)
  const erOrPackMatch = cleanedText.match(/\b(\d{1,2})\s*(?:er(?:\s*(?:kasten|kiste|tr[äa]ger|pack|karton))?|-\s*pack)\b/i);
  const timesMatch = cleanedText.match(/\b(\d{1,2})\s*x(?:\s|$|\d)/i);
  const hasSixpack = /\bsixpack\b/i.test(cleanedText);

  if (erOrPackMatch) {
    const n = parseInt(erOrPackMatch[1], 10);
    if (n >= 2 && n <= 48) packCount = n;
  } else if (timesMatch) {
    const n = parseInt(timesMatch[1], 10);
    if (n >= 2 && n <= 48) packCount = n;
  } else if (hasSixpack) {
    packCount = 6;
  }

  const hasCrateWord = unitLower === 'kasten' || /\b(?:kasten|kiste)\b/i.test(cleanedText);
  const hasCarrierWord = /\b(?:tr[äa]ger|sixpack)\b/i.test(cleanedText);
  const hasCartonWord = /\bkarton\b/i.test(cleanedText);

  // 2. Container without explicit count -> Industry Defaults
  if (packCount === 1) {
    const articleNameLower = String(taxMatch?.name || item?.name || '').trim().toLowerCase();
    if (hasCrateWord) {
      if (CRATE_DEFAULT_20.has(articleNameLower)) {
        packCount = 20;
      } else if (CRATE_DEFAULT_12.has(articleNameLower)) {
        packCount = 12;
      } else if (CRATE_DEFAULT_6.has(articleNameLower)) {
        packCount = 6;
      } else {
        packCount = 12;
      }
    } else if (hasCarrierWord || hasCartonWord) {
      packCount = 6;
    }
  }

  if (packCount <= 1) {
    return { packCount: 1, packType: 'single', packLabel: null };
  }

  let packType = 'case';
  let packLabel = hasCartonWord ? `${packCount}er Karton` : `${packCount}er`;
  if (hasCrateWord) {
    packType = 'crate';
    packLabel = `${packCount}er Kasten`;
  } else if (hasCarrierWord) {
    packType = 'carrier';
    packLabel = `${packCount}er Träger`;
  }

  return { packCount, packType, packLabel };
}

function resolveDepositProfile(item, taxMatch) {
  if (taxMatch?.depositProfile) {
    return taxMatch.depositProfile;
  }
  const nameLower = String(taxMatch?.name || item?.name || '').trim().toLowerCase();
  if (BEER_REUSABLE_NAMES.has(nameLower)) return 'beer_reusable';
  if (BEVERAGE_REUSABLE_NAMES.has(nameLower)) return 'beverage_reusable';
  if (CAN_SINGLE_USE_NAMES.has(nameLower)) return 'can_single_use';
  return 'none';
}

export function computeItemDeposit(item, taxMatch, packInfo, depositEnabled = true) {
  if (!depositEnabled) {
    return { depositPerPack: 0, depositTotal: 0, depositBreakdown: null };
  }

  const qty = Math.max(1, Number(item?.quantity) || 1);
  const packCount = Math.max(1, Number(packInfo?.packCount) || 1);
  const packType = packInfo?.packType || 'single';
  const metaText = extractItemMetaText(item);

  const hasDose = /\bdose(?:n)?\b/i.test(metaText);
  const hasEinweg = /\beinweg\b/i.test(metaText);
  const hasPet = /\bpet\b/i.test(metaText);
  const isFass = /\b(?:5\s*l|fass)\b/i.test(metaText);

  const profile = resolveDepositProfile(item, taxMatch);
  let depositPerPack = 0;
  let depositBreakdown = null;

  if (profile === 'beer_reusable') {
    if (isFass) {
      depositPerPack = 0;
    } else if (hasDose || hasEinweg) {
      depositPerPack = packCount * 0.25;
      depositBreakdown = packCount > 1
        ? `${packCount} × 0,25 € ${hasDose ? 'Dose' : 'Einweg'}`
        : `0,25 € ${hasDose ? 'Dose' : 'Einweg'}`;
    } else {
      const crateBonus = packType === 'crate' ? 1.5 : 0;
      depositPerPack = packCount * 0.08 + crateBonus;
      if (packType === 'crate') {
        depositBreakdown = `${packCount} × 0,08 € + 1,50 € Kasten`;
      } else if (packCount > 1) {
        depositBreakdown = `${packCount} × 0,08 €`;
      } else {
        depositBreakdown = '0,08 € Mehrweg';
      }
    }
  } else if (profile === 'beverage_reusable') {
    if (hasDose || hasEinweg) {
      depositPerPack = packCount * 0.25;
      depositBreakdown = packCount > 1
        ? `${packCount} × 0,25 € ${hasDose ? 'Dose' : 'Einweg'}`
        : `0,25 € ${hasDose ? 'Dose' : 'Einweg'}`;
    } else if (packType === 'crate') {
      depositPerPack = packCount * 0.15 + 1.5;
      depositBreakdown = `${packCount} × 0,15 € + 1,50 € Kasten`;
    } else if (hasPet) {
      depositPerPack = packCount * 0.25;
      depositBreakdown = packCount > 1 ? `${packCount} × 0,25 € PET` : '0,25 € PET';
    } else {
      depositPerPack = packCount * 0.15;
      depositBreakdown = packCount > 1 ? `${packCount} × 0,15 €` : '0,15 € Mehrweg';
    }
  } else if (profile === 'can_single_use') {
    depositPerPack = packCount * 0.25;
    depositBreakdown = packCount > 1 ? `${packCount} × 0,25 € Dose` : '0,25 € Dose';
  } else if (hasDose) {
    // Deposit-free items only carry deposit if notes explicitly indicate Dose (0,25 € per unit)
    depositPerPack = packCount * 0.25;
    depositBreakdown = packCount > 1 ? `${packCount} × 0,25 € Dose` : '0,25 € Dose';
  }

  depositPerPack = roundMoney(depositPerPack);
  const depositTotal = roundMoney(qty * depositPerPack);

  return {
    depositPerPack,
    depositTotal,
    depositBreakdown: depositPerPack > 0 ? depositBreakdown : null
  };
}

export const MIN_CROWD_QUORUM = 1;
const CROWD_WINDOW_MS = 120 * 24 * 60 * 60 * 1000;

function isCrowdAggregateFresh(agg) {
  if (!agg) return false;
  const ts = agg.computed_at || agg.updated_at;
  if (!ts) return true;
  const parsed = Date.parse(ts);
  if (!Number.isFinite(parsed)) return true;
  return (Date.now() - parsed) <= CROWD_WINDOW_MS;
}

export function getPriceSourceLabel(priceSource, crowdSource = null) {
  switch (priceSource) {
    case 'user':
    case 'scaled_user':
      return 'Eigener Preis';
    case 'global':
    case 'scaled_global':
    case 'community':
      return crowdSource === 'external_open_prices' ? 'Open Prices' : 'Ø Community';
    case 'reference':
    case 'scaled_reference':
      return 'Richtpreis';
    default:
      return 'Ohne Preis';
  }
}

function lookupMapSlot(map, keyType, key, packCount) {
  if (!map || !key) return undefined;
  const normalized = String(key).toLowerCase();
  const slottedKey = `${keyType}:${normalized}#${packCount}`;
  if (map.has(slottedKey)) return map.get(slottedKey);
  if (packCount === 1) {
    const legacyKey = `${keyType}:${normalized}`;
    if (map.has(legacyKey)) return map.get(legacyKey);
  }
  return undefined;
}

function resolveSlotPrice({ cleanCode, primaryKey, lowerName, packCount, userPricesMap, crowdPricesMap }) {
  // Tier 1: User slot
  if (cleanCode.length >= 8) {
    const rawUserBc = lookupMapSlot(userPricesMap, 'barcode', cleanCode, packCount);
    if (rawUserBc != null && Number.isFinite(Number(rawUserBc)) && Number(rawUserBc) > 0) {
      return { price: Number(rawUserBc), priceSource: 'user', crowdSource: null };
    }
  }
  const rawUserArt =
    lookupMapSlot(userPricesMap, 'article', primaryKey, packCount) ??
    lookupMapSlot(userPricesMap, 'article', lowerName, packCount);
  if (rawUserArt != null && Number.isFinite(Number(rawUserArt)) && Number(rawUserArt) > 0) {
    return { price: Number(rawUserArt), priceSource: 'user', crowdSource: null };
  }

  // Tier 2: Global community median slot
  if (cleanCode.length >= 8) {
    const aggBc = lookupMapSlot(crowdPricesMap, 'barcode', cleanCode, packCount);
    const isEligible = aggBc && isCrowdAggregateFresh(aggBc) && (
      aggBc.source === 'external_open_prices' || Number(aggBc.contributor_count || 0) >= MIN_CROWD_QUORUM
    );
    if (isEligible && Number.isFinite(Number(aggBc.median_price_eur)) && Number(aggBc.median_price_eur) > 0) {
      return { price: Number(aggBc.median_price_eur), priceSource: 'global', crowdSource: aggBc.source };
    }
  }

  const aggArt =
    lookupMapSlot(crowdPricesMap, 'article', primaryKey, packCount) ??
    lookupMapSlot(crowdPricesMap, 'article', lowerName, packCount);
  if (
    aggArt &&
    isCrowdAggregateFresh(aggArt) &&
    Number(aggArt.contributor_count || 0) >= MIN_CROWD_QUORUM &&
    Number.isFinite(Number(aggArt.median_price_eur)) &&
    Number(aggArt.median_price_eur) > 0
  ) {
    return { price: Number(aggArt.median_price_eur), priceSource: 'global', crowdSource: aggArt.source };
  }

  return null;
}

/**
 * Resolves a single item's goods price (strictly excluding deposit) & deposit breakdown:
 * 1. User price for (article/barcode, resolvedPackCount)
 * 2. Global community median for (article/barcode, resolvedPackCount)
 * 3. Linear scaled fallback (for packCount > 1) or Taxonomy reference price (packCount === 1)
 */
export function resolveItemPrice(
  item,
  { userPricesMap = new Map(), crowdPricesMap = new Map(), findTaxFn = findTaxonomyItem, includeDeposit = true } = {}
) {
  const qty = Math.max(1, Number(item?.quantity) || 1);
  const cleanCode = cleanBarcodeDigits(item?.scanned_barcode);
  const { primaryKey, lowerName, taxMatch } = resolveArticlePriceKeys(item, findTaxFn);
  const packInfo = detectItemPackInfo(item, taxMatch);
  const { packCount, packType, packLabel } = packInfo;
  const depositInfo = computeItemDeposit(item, taxMatch, packInfo, includeDeposit);

  // Check slot-specific Tier 1 / Tier 2 for resolved packCount
  const slotHit = resolveSlotPrice({
    cleanCode,
    primaryKey,
    lowerName,
    packCount,
    userPricesMap,
    crowdPricesMap
  });

  if (slotHit) {
    const resolvedPackPrice = roundMoney(slotHit.price);
    const goodsTotal = roundMoney(resolvedPackPrice * qty);
    return {
      packCount,
      packType,
      packLabel,
      unitPrice: resolvedPackPrice,
      resolvedPackPrice,
      goodsTotal,
      priceSource: slotHit.priceSource,
      sourceLabel: getPriceSourceLabel(slotHit.priceSource, slotHit.crowdSource),
      ...depositInfo,
      // Backward-compatible aliases
      unitPriceEur: resolvedPackPrice,
      lineTotalEur: goodsTotal,
      source: slotHit.priceSource === 'global' ? 'community' : slotHit.priceSource
    };
  }

  // If packCount > 1 and no slot-specific price exists -> Tier 3 linear scaled fallback from single-unit (packCount = 1)
  if (packCount > 1) {
    const singleSlotHit = resolveSlotPrice({
      cleanCode,
      primaryKey,
      lowerName,
      packCount: 1,
      userPricesMap,
      crowdPricesMap
    });
    let baseUnit = null;
    let scaledSource = 'unknown';
    let crowdSource = null;

    if (singleSlotHit) {
      baseUnit = singleSlotHit.price;
      scaledSource = singleSlotHit.priceSource === 'user' ? 'scaled_user' : 'scaled_global';
      crowdSource = singleSlotHit.crowdSource;
    } else if (typeof taxMatch?.reference_price_eur === 'number' && Number.isFinite(taxMatch.reference_price_eur) && taxMatch.reference_price_eur > 0) {
      baseUnit = taxMatch.reference_price_eur;
      scaledSource = 'scaled_reference';
    }

    if (baseUnit !== null) {
      const resolvedPackPrice = roundMoney(packCount * baseUnit);
      const goodsTotal = roundMoney(qty * resolvedPackPrice);
      return {
        packCount,
        packType,
        packLabel,
        unitPrice: baseUnit,
        resolvedPackPrice,
        goodsTotal,
        priceSource: scaledSource,
        sourceLabel: getPriceSourceLabel(scaledSource, crowdSource),
        ...depositInfo,
        unitPriceEur: resolvedPackPrice,
        lineTotalEur: goodsTotal,
        source: scaledSource === 'scaled_user' ? 'user' : scaledSource === 'scaled_global' ? 'community' : 'reference'
      };
    }
  } else {
    // Single unit (packCount === 1) fallback to Taxonomy Reference Price
    const refPrice = taxMatch?.reference_price_eur;
    if (typeof refPrice === 'number' && Number.isFinite(refPrice) && refPrice > 0) {
      const resolvedPackPrice = roundMoney(refPrice);
      const goodsTotal = roundMoney(qty * resolvedPackPrice);
      return {
        packCount: 1,
        packType: 'single',
        packLabel: null,
        unitPrice: resolvedPackPrice,
        resolvedPackPrice,
        goodsTotal,
        priceSource: 'reference',
        sourceLabel: getPriceSourceLabel('reference'),
        ...depositInfo,
        unitPriceEur: resolvedPackPrice,
        lineTotalEur: goodsTotal,
        source: 'reference'
      };
    }
  }

  return {
    packCount,
    packType,
    packLabel,
    unitPrice: null,
    resolvedPackPrice: null,
    goodsTotal: null,
    priceSource: 'unknown',
    sourceLabel: getPriceSourceLabel('unknown'),
    ...depositInfo,
    unitPriceEur: null,
    lineTotalEur: null,
    source: 'none'
  };
}

/**
 * Resolves fallback reference/community estimate (excluding personal user override)
 * so placeholders show what lower tier assumes when personal override is cleared.
 */
export function resolveBaseEstimatePrice(item, { crowdPricesMap = new Map(), findTaxFn = findTaxonomyItem, includeDeposit = true } = {}) {
  return resolveItemPrice(item, {
    userPricesMap: new Map(),
    crowdPricesMap,
    findTaxFn,
    includeDeposit
  });
}

/**
 * Computes expected checkout summary for an open list:
 * Sums open + checked items, excludes unavailable items.
 */
export function computeListCheckoutSummary(items = [], priceContext = {}) {
  const depositEnabled = priceContext.includeDeposit !== undefined ? Boolean(priceContext.includeDeposit) : true;

  let goodsTotal = 0;
  let depositTotal = 0;
  let ratedCount = 0;
  let unpricedCount = 0;
  let excludedUnavailableCount = 0;
  const pricedRows = [];
  const unpricedRows = [];

  for (const item of (items || [])) {
    if (!item || item.is_deleted) continue;
    if (isItemUnavailable(item)) {
      excludedUnavailableCount++;
      continue;
    }

    const qty = Math.max(1, Number(item.quantity) || 1);
    const resolved = resolveItemPrice(item, { ...priceContext, includeDeposit: depositEnabled });
    const row = {
      item,
      id: item.id,
      name: item.name,
      category: item.category || 'Sonstiges & Saison',
      quantity: qty,
      isChecked: isItemCompleted(item),
      packCount: resolved.packCount,
      packType: resolved.packType,
      packLabel: resolved.packLabel,
      unitPrice: resolved.unitPrice,
      resolvedPackPrice: resolved.resolvedPackPrice,
      goodsTotal: resolved.goodsTotal,
      priceSource: resolved.priceSource,
      sourceLabel: resolved.sourceLabel,
      depositPerPack: resolved.depositPerPack,
      depositTotal: resolved.depositTotal,
      depositBreakdown: resolved.depositBreakdown,
      // Backward-compatible aliases
      unitPriceEur: resolved.unitPriceEur,
      lineTotalEur: resolved.lineTotalEur,
      source: resolved.source
    };

    if (resolved.goodsTotal !== null) {
      goodsTotal += resolved.goodsTotal;
      if (depositEnabled) {
        depositTotal += resolved.depositTotal;
      }
      ratedCount++;
      pricedRows.push(row);
    } else {
      if (depositEnabled && resolved.depositTotal > 0) {
        depositTotal += resolved.depositTotal;
      }
      unpricedCount++;
      unpricedRows.push(row);
    }
  }

  goodsTotal = roundMoney(goodsTotal);
  depositTotal = depositEnabled ? roundMoney(depositTotal) : 0;
  const checkoutTotal = roundMoney(goodsTotal + (depositEnabled ? depositTotal : 0));
  const totalCount = ratedCount + unpricedCount;

  return {
    goodsTotal,
    depositTotal,
    checkoutTotal,
    ratedCount,
    totalCount,
    depositEnabled,
    // Backward-compatible aliases
    totalEur: checkoutTotal,
    pricedCount: ratedCount,
    unpricedCount,
    totalCountableCount: totalCount,
    excludedUnavailableCount,
    hasCountableItems: totalCount > 0,
    hasAnyPriced: ratedCount > 0,
    pillLabel: formatEurPill(checkoutTotal, ratedCount > 0),
    rows: [...pricedRows, ...unpricedRows]
  };
}
