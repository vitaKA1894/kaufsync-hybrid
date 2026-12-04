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
 * Extracts up to `maxItems` open items for a market card's live preview strip,
 * ordered by the list's category aisle order with unavailable items trailing open ones
 * inside the same category.
 */
export function getCardOpenPreviewItems(list, categoryOrder = DEFAULT_CATEGORY_ORDER, maxItems = 3) {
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

  const limit = Math.max(1, Number(maxItems) || 3);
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
