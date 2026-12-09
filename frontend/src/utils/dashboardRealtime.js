import { countActiveItems, isItemCompleted } from './itemTransfer.js';
import { syncListCategoryOrderCache } from './marketPassHelpers.js';
import { computeListRecencyMeta } from './listSorting.js';

export function getListDisplayActiveCount(list) {
  if (list && typeof list._realtime_open_count === 'number') {
    return list._realtime_open_count;
  }
  return countActiveItems(list);
}

export function formatActiveShoppersLabel(activeShoppers) {
  if (!Array.isArray(activeShoppers) || activeShoppers.length === 0) return '';
  const first = String(activeShoppers[0]?.display_name || activeShoppers[0]?.user_name || 'Mitglied').trim();
  if (activeShoppers.length === 1) {
    return `${first} kauft ein`;
  }
  return `${first} + ${activeShoppers.length - 1} kaufen ein`;
}

function mergeActiveShoppers(existingShoppers, msgEvent, payload) {
  if (Array.isArray(payload?.active_shoppers)) {
    return payload.active_shoppers;
  }
  const current = Array.isArray(existingShoppers) ? [...existingShoppers] : [];
  const uid = payload?.user_id ? String(payload.user_id) : '';
  if (!uid) return current;
  if (msgEvent === 'SHOPPING_STARTED') {
    if (!current.some((s) => String(s?.user_id) === uid)) {
      current.push({
        user_id: uid,
        display_name: payload?.user_name || 'Mitglied'
      });
    }
    return current;
  }
  if (msgEvent === 'SHOPPING_FINISHED') {
    return current.filter((s) => String(s?.user_id) !== uid);
  }
  return current;
}

export function applyDashboardRealtimeEvent(lists, msg) {
  const safeLists = Array.isArray(lists) ? lists : [];
  const event = msg?.event;
  const payload = msg?.payload || {};
  const listId = payload?.list_id;

  if (!event) {
    return { lists: safeLists, changed: false, reloadListId: null, reloadAll: false };
  }

  if (event === 'LIST_DELETED') {
    if (!listId) {
      return { lists: safeLists, changed: false, reloadListId: null, reloadAll: true };
    }
    const next = safeLists.filter((l) => l && l.id !== listId);
    return {
      lists: next,
      changed: next.length !== safeLists.length,
      reloadListId: null,
      reloadAll: false
    };
  }

  if (event === 'JOIN_REQUEST_RECEIVED') {
    return { lists: safeLists, changed: false, reloadListId: null, reloadAll: false };
  }

  if (event === 'JOIN_REQUEST_RESOLVED') {
    return {
      lists: safeLists,
      changed: false,
      reloadListId: payload?.status === 'approved' ? null : (listId || null),
      reloadAll: payload?.status === 'approved'
    };
  }

  if (event === 'LIST_UPDATED') {
    if (!listId || payload?.action === 'list_created' || payload?.action === 'member_joined' || payload?.action === 'join_approved') {
      return { lists: safeLists, changed: false, reloadListId: null, reloadAll: true };
    }
    const exists = safeLists.some((l) => l && l.id === listId);
    return {
      lists: safeLists,
      changed: false,
      reloadListId: exists ? listId : null,
      reloadAll: !exists
    };
  }

  if (event === 'SHOPPING_STARTED' || event === 'SHOPPING_FINISHED') {
    if (!listId) {
      return { lists: safeLists, changed: false, reloadListId: null, reloadAll: false };
    }
    const idx = safeLists.findIndex((l) => l && l.id === listId);
    if (idx === -1) {
      return { lists: safeLists, changed: false, reloadListId: null, reloadAll: false };
    }
    const target = safeLists[idx];
    const nextShoppers = mergeActiveShoppers(target.active_shoppers, event, payload);
    const next = [...safeLists];
    next[idx] = { ...target, active_shoppers: nextShoppers };
    return { lists: next, changed: true, reloadListId: null, reloadAll: false };
  }

  if (event === 'AISLE_ORDER_UPDATED') {
    if (!listId) {
      return { lists: safeLists, changed: false, reloadListId: null, reloadAll: false };
    }
    const idx = safeLists.findIndex((l) => l && l.id === listId);
    if (idx === -1) {
      return { lists: safeLists, changed: false, reloadListId: null, reloadAll: false };
    }
    const nextList = {
      ...safeLists[idx],
      store_preset: payload?.store_preset !== undefined ? payload.store_preset : safeLists[idx].store_preset,
      category_order: Array.isArray(payload?.category_order) ? payload.category_order : safeLists[idx].category_order
    };
    syncListCategoryOrderCache(nextList);
    const next = [...safeLists];
    next[idx] = nextList;
    return { lists: next, changed: true, reloadListId: null, reloadAll: false };
  }

  if (event === 'LIST_SUMMARY_UPDATED') {
    if (!listId) {
      return { lists: safeLists, changed: false, reloadListId: null, reloadAll: false };
    }
    const idx = safeLists.findIndex((l) => l && l.id === listId);
    if (idx === -1) {
      const joiningActions = ['list_created', 'join_approved', 'member_joined', 'member_granted'];
      return {
        lists: safeLists,
        changed: false,
        reloadListId: null,
        reloadAll: joiningActions.includes(payload?.action)
      };
    }

    const target = safeLists[idx];
    let updatedItems = Array.isArray(target.items) ? [...target.items] : [];
    let needsFetch = false;
    let appliedItemDelta = false;

    if (payload.item && payload.item.id) {
      const incoming = { ...payload.item, is_deleted: false };
      const existingIdx = updatedItems.findIndex((i) => i && i.id === incoming.id);
      if (existingIdx !== -1) {
        const prevItem = updatedItems[existingIdx];
        const reactivated = isItemCompleted(prevItem) && !isItemCompleted(incoming);
        updatedItems[existingIdx] = {
          ...prevItem,
          ...incoming,
          added_at:
            incoming.added_at
            || incoming.addedAt
            || (reactivated ? (payload.updated_at || new Date().toISOString()) : (prevItem.added_at || prevItem.created_at || incoming.created_at || null))
        };
      } else {
        updatedItems.push({
          ...incoming,
          added_at: incoming.added_at || incoming.addedAt || incoming.created_at || payload.updated_at || new Date().toISOString()
        });
      }
      appliedItemDelta = true;
    } else if (payload.item_id) {
      updatedItems = updatedItems.filter((i) => i && i.id !== payload.item_id);
      appliedItemDelta = true;
    }

    const payloadOpenCount =
      typeof payload.open_item_count === 'number'
        ? payload.open_item_count
        : (typeof payload.open_items_count === 'number' ? payload.open_items_count : null);

    if (appliedItemDelta) {
      const localCount = countActiveItems({ items: updatedItems });
      if (payloadOpenCount !== null && localCount !== payloadOpenCount) {
        needsFetch = true;
      }
    } else if (['items_synced', 'items_transferred', 'item_created', 'member_joined', 'member_granted', 'member_left'].includes(payload.action)) {
      needsFetch = true;
    }

    const derivedMeta = computeListRecencyMeta({ items: updatedItems });
    const hasExplicitRecency = Object.prototype.hasOwnProperty.call(payload, 'last_item_added_at');
    const resolvedOpenCount = payloadOpenCount !== null ? payloadOpenCount : derivedMeta.openItemCount;
    const resolvedLastAdded = resolvedOpenCount === 0
      ? null
      : (hasExplicitRecency ? payload.last_item_added_at : derivedMeta.lastItemAddedAt);

    const nextList = {
      ...target,
      items: updatedItems,
      store_preset: payload.store_preset !== undefined ? payload.store_preset : target.store_preset,
      category_order: Array.isArray(payload.category_order) ? payload.category_order : target.category_order,
      open_item_count: resolvedOpenCount,
      last_item_added_at: resolvedLastAdded,
      updated_at: payload.updated_at || target.updated_at,
      active_shoppers: Array.isArray(payload.active_shoppers) ? payload.active_shoppers : target.active_shoppers
    };
    if (Array.isArray(payload.category_order)) {
      syncListCategoryOrderCache(nextList);
    }
    if (needsFetch && payloadOpenCount !== null) {
      nextList._realtime_open_count = payloadOpenCount;
    } else if (!needsFetch) {
      delete nextList._realtime_open_count;
    }

    const next = [...safeLists];
    next[idx] = nextList;
    return {
      lists: next,
      changed: true,
      reloadListId: needsFetch ? listId : null,
      reloadAll: false
    };
  }

  return { lists: safeLists, changed: false, reloadListId: null, reloadAll: false };
}
