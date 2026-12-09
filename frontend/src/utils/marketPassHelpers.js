import {
  DEFAULT_CATEGORY_ORDER,
  getStorePresetOrder,
  normalizeCategory,
  normalizeCategoryOrder
} from './categories.js';
import { isItemUnavailable, isItemVisibleActive } from './itemTransfer.js';

/**
 * Returns the uppercase first letter of a person's display name for small circular avatar badges.
 */
export function getPersonInitial(name) {
  const cleaned = String(name || '').trim();
  return cleaned ? cleaned.charAt(0).toUpperCase() : '?';
}

/**
 * Returns top-right avatar entries for an Einkaufspass market card.
 * Includes the creator plus unique members, falling back to `currentUser` on private lists
 * so even unshared lists show the owner's initial in the top-right corner.
 */
export function getCardParticipants(list, currentUser = null, maxAvatars = 3) {
  const seenKeys = new Set();
  const all = [];

  const pushPerson = (person, isCreator = false) => {
    if (!person || typeof person !== 'object') return;
    const rawName = String(person.display_name || person.username || '').trim();
    const idKey = person.id != null ? `id:${String(person.id)}` : null;
    const nameKey = rawName ? `name:${rawName.toLowerCase()}` : null;
    const dedupKey = idKey || nameKey;
    if (!dedupKey || seenKeys.has(dedupKey)) return;
    seenKeys.add(dedupKey);
    if (nameKey) seenKeys.add(nameKey);
    all.push({
      key: idKey || `p-${all.length}`,
      initial: getPersonInitial(rawName),
      displayName: rawName || 'Mitglied',
      isCreator
    });
  };

  if (list?.creator) {
    pushPerson(list.creator, true);
  }
  if (Array.isArray(list?.members)) {
    for (const member of list.members) {
      const isCreator =
        list?.created_by != null && member?.id != null
          ? String(member.id) === String(list.created_by)
          : false;
      pushPerson(member, isCreator);
    }
  }
  if (all.length === 0 && currentUser) {
    pushPerson(currentUser, true);
  }

  const limit = Math.max(1, Number(maxAvatars) || 3);
  return {
    visible: all.slice(0, limit),
    overflowCount: Math.max(0, all.length - limit),
    totalCount: all.length
  };
}

/**
 * Reads the persisted per-list aisle sort order if valid, falling back to server list order
 * or the matched store-specific default order.
 */
export function getCategoryOrderForList(listId, storage = globalThis.localStorage, list = null) {
  const fallback = list
    ? getStorePresetOrder(list.store_preset, list.name)
    : [...DEFAULT_CATEGORY_ORDER];
  if (!listId) return fallback;
  if (storage) {
    try {
      const raw = storage.getItem(`ks_sort_${listId}`);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed) && parsed.length > 0) {
          return normalizeCategoryOrder(parsed, fallback);
        }
      }
    } catch {
      // ignore malformed localStorage cache and fall back to server/store default
    }
  }
  if (list && Array.isArray(list.category_order) && list.category_order.length > 0) {
    return normalizeCategoryOrder(list.category_order, fallback);
  }
  return fallback;
}

/**
 * Synchronizes a list's server-provided aisle order into localStorage cache (`ks_sort_<id>`).
 */
export function syncListCategoryOrderCache(list, storage = globalThis.localStorage) {
  if (!list || !list.id || !storage) return;
  if (!Array.isArray(list.category_order) || list.category_order.length === 0) return;
  try {
    const normalized = normalizeCategoryOrder(
      list.category_order,
      getStorePresetOrder(list.store_preset, list.name)
    );
    storage.setItem(`ks_sort_${list.id}`, JSON.stringify(normalized));
  } catch {
    // ignore storage errors
  }
}

/**
 * Extracts up to `maxItems` (hard cap 6) open items for a market card's live preview strip,
 * ordered by the list's category aisle order with unavailable items trailing open ones
 * inside the same category.
 */
export function getCardOpenPreviewItems(list, categoryOrder = DEFAULT_CATEGORY_ORDER, maxItems = 6) {
  const rawItems = Array.isArray(list?.items) ? list.items : [];
  const active = [];
  for (let i = 0; i < rawItems.length; i++) {
    const item = rawItems[i];
    if (!item || item.is_deleted || !isItemVisibleActive(item)) continue;
    const category = normalizeCategory(item.category, item.name, item.taxonomy_id);
    active.push({
      item,
      index: i,
      category,
      isUnavailable: isItemUnavailable(item)
    });
  }

  const orderMap = new Map();
  const orderList = Array.isArray(categoryOrder) && categoryOrder.length > 0
    ? categoryOrder
    : DEFAULT_CATEGORY_ORDER;
  orderList.forEach((cat, idx) => {
    const norm = normalizeCategory(cat);
    if (!orderMap.has(norm)) orderMap.set(norm, idx);
  });

  active.sort((a, b) => {
    const catIdxA = orderMap.get(a.category) ?? 999;
    const catIdxB = orderMap.get(b.category) ?? 999;
    if (catIdxA !== catIdxB) return catIdxA - catIdxB;
    if (a.isUnavailable !== b.isUnavailable) return a.isUnavailable ? 1 : -1;
    const tA = a.item.created_at ? Date.parse(a.item.created_at) || 0 : 0;
    const tB = b.item.created_at ? Date.parse(b.item.created_at) || 0 : 0;
    if (tA !== tB) return tA - tB;
    return a.index - b.index;
  });

  const limit = Math.min(6, Math.max(1, Number(maxItems) || 6));
  const preview = active.slice(0, limit).map(({ item, category, isUnavailable }) => ({
    id: item.id,
    name: String(item.name || '').trim() || 'Artikel',
    category,
    isUnavailable
  }));

  return {
    items: preview,
    totalOpen: active.length,
    overflowCount: Math.max(0, active.length - preview.length)
  };
}

function estimateFallbackTextWidth(text) {
  let width = 0;
  for (const ch of String(text || '')) {
    if ('ilIjtf1.,!|:; '.includes(ch)) width += 3.8;
    else if ('mwMW@%&ÄÖÜ'.includes(ch)) width += 9.2;
    else if (/[A-Z]/.test(ch)) width += 7.8;
    else width += 6.6;
  }
  return Math.ceil(width);
}

/**
 * Estimates rendered pixel width of a single article preview pill.
 */
export function estimatePreviewChipWidth(name, maxChipWidth = 148, measureTextWidthFn = null) {
  const cleanName = String(name || '').trim() || 'Artikel';
  const rawTextWidth = typeof measureTextWidthFn === 'function'
    ? Number(measureTextWidthFn(cleanName)) || estimateFallbackTextWidth(cleanName)
    : estimateFallbackTextWidth(cleanName);
  // 15px icon + 5px gap + 15px horizontal padding + 2px border + 2px safety cushion
  const totalWidth = 39 + rawTextWidth;
  return Math.min(maxChipWidth, Math.max(54, Math.ceil(totalWidth)));
}

/**
 * Selects up to `maxItems` (max 6) open preview items that fit cleanly inside `containerWidthPx`
 * across `maxRows` rows without overflowing or clipping mid-pill, accurately computing `+N`.
 */
export function computeFittingPreviewItems(
  candidates = [],
  totalOpen = 0,
  containerWidthPx = 320,
  {
    maxItems = 6,
    maxRows = 2,
    gapPx = 6,
    maxChipWidth = 148,
    measureTextWidthFn = null
  } = {}
) {
  const openTotal = Math.max(0, Number(totalOpen) || 0);
  if (!Array.isArray(candidates) || candidates.length === 0 || openTotal === 0) {
    return {
      items: [],
      totalOpen: openTotal,
      overflowCount: openTotal
    };
  }

  const cap = Math.min(6, Math.max(1, Number(maxItems) || 6), candidates.length);
  const availWidth = Math.max(180, Number(containerWidthPx) || 320);
  const rowsLimit = Math.max(1, Number(maxRows) || 2);
  const effectiveMaxChip = Math.min(maxChipWidth, Math.max(108, Math.floor(availWidth * 0.46)));

  const chipWidths = candidates
    .slice(0, cap)
    .map((item) => estimatePreviewChipWidth(item?.name, effectiveMaxChip, measureTextWidthFn));

  const fitsCount = (k) => {
    let row = 1;
    let rowWidth = 0;

    for (let i = 0; i < k; i++) {
      const w = chipWidths[i];
      const nextWidth = rowWidth === 0 ? w : rowWidth + gapPx + w;
      if (nextWidth <= availWidth) {
        rowWidth = nextWidth;
      } else {
        row += 1;
        if (row > rowsLimit) return false;
        rowWidth = w;
      }
    }

    const overflow = Math.max(0, openTotal - k);
    if (overflow > 0) {
      const overflowText = `+${overflow}`;
      const overflowWidth = 22 + overflowText.length * 7;
      const nextWidth = rowWidth === 0 ? overflowWidth : rowWidth + gapPx + overflowWidth;
      if (nextWidth > availWidth) {
        row += 1;
        if (row > rowsLimit) return false;
      }
    }
    return true;
  };

  let bestK = 1;
  for (let k = cap; k >= 1; k--) {
    if (fitsCount(k)) {
      bestK = k;
      break;
    }
  }

  const chosen = candidates.slice(0, bestK);
  return {
    items: chosen,
    totalOpen: openTotal,
    overflowCount: Math.max(0, openTotal - chosen.length)
  };
}
