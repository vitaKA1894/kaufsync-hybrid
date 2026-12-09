import { isItemVisibleActive } from './itemTransfer.js';

/**
 * Parses an ISO-8601 timestamp string, Date, or epoch ms into UTC epoch milliseconds.
 * Naive ISO timestamps without an explicit timezone offset are treated as UTC to prevent
 * device timezone drift across shared users. Returns null if missing or invalid.
 */
export function parseUtcEpochMs(tsValue) {
  if (tsValue == null || tsValue === '') return null;
  if (typeof tsValue === 'number') {
    return Number.isFinite(tsValue) ? tsValue : null;
  }
  if (tsValue instanceof Date) {
    const ms = tsValue.getTime();
    return Number.isFinite(ms) ? ms : null;
  }

  let s = String(tsValue).trim();
  if (!s) return null;

  // Treat timezone-naive SQLite / ISO strings like "2026-12-09T14:00:00" as UTC
  if (/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$/.test(s)) {
    s = `${s.replace(' ', 'T')}Z`;
  }

  const ms = Date.parse(s);
  return Number.isFinite(ms) ? ms : null;
}

/**
 * Derives `{ openItemCount, lastItemAddedAt, lastItemAddedAtMs }` for a shopping list.
 * Empty/completed lists always resolve to `openItemCount: 0, lastItemAddedAt: null`.
 * Active lists resolve `lastItemAddedAt` from the newest open item's `added_at`
 * (falling back cleanly to legacy `created_at` or list-level `last_item_added_at`).
 */
export function computeListRecencyMeta(list) {
  if (!list || typeof list !== 'object') {
    return { openItemCount: 0, lastItemAddedAt: null, lastItemAddedAtMs: null };
  }

  const rawItems = Array.isArray(list.items) ? list.items : [];
  let maxAddedMs = null;
  let countedOpen = 0;

  for (const item of rawItems) {
    if (!item || item.is_deleted || !isItemVisibleActive(item)) continue;
    countedOpen += 1;
    const itemMs = parseUtcEpochMs(
      item.added_at ?? item.addedAt ?? item.created_at ?? item.createdAt
    );
    if (itemMs !== null && (maxAddedMs === null || itemMs > maxAddedMs)) {
      maxAddedMs = itemMs;
    }
  }

  const hasRealtimeOverride = typeof list._realtime_open_count === 'number';
  const hasExplicitServerCount = typeof list.open_item_count === 'number' && rawItems.length === 0;
  const openItemCount = hasRealtimeOverride
    ? Math.max(0, list._realtime_open_count)
    : (hasExplicitServerCount ? Math.max(0, list.open_item_count) : countedOpen);

  if (openItemCount === 0) {
    return { openItemCount: 0, lastItemAddedAt: null, lastItemAddedAtMs: null };
  }

  const listLevelMs = parseUtcEpochMs(list.last_item_added_at ?? list.lastItemAddedAt);
  // Prefer item-derived max when live items exist unless an optimistic realtime summary is newer
  let effectiveMs = maxAddedMs;
  if (effectiveMs === null) {
    effectiveMs = listLevelMs;
  } else if (hasRealtimeOverride && listLevelMs !== null && listLevelMs > effectiveMs) {
    effectiveMs = listLevelMs;
  }

  return {
    openItemCount,
    lastItemAddedAt: effectiveMs !== null ? new Date(effectiveMs).toISOString() : null,
    lastItemAddedAtMs: effectiveMs
  };
}

function compareGermanListNames(aName, bName) {
  const nameA = String(aName || '').trim();
  const nameB = String(bName || '').trim();
  const primary = nameA.localeCompare(nameB, 'de', { sensitivity: 'base' });
  if (primary !== 0) return primary;
  return nameA.localeCompare(nameB, 'de');
}

/**
 * Deterministic comparator for "Meine Listen":
 * 1. Lists with >= 1 open item always precede empty/completed lists (`openItemCount === 0`).
 * 2. Active lists sort descending by `lastItemAddedAt` (newest added/reactivated item first).
 *    Legacy active lists without timestamps trail timestamped active lists (still above empty ones).
 * 3. Ties and all empty lists sort alphabetically A-Z (German locale, case-insensitive).
 */
export function compareListsByRecency(a, b) {
  const metaA = computeListRecencyMeta(a);
  const metaB = computeListRecencyMeta(b);
  const aActive = metaA.openItemCount > 0;
  const bActive = metaB.openItemCount > 0;

  if (aActive !== bActive) {
    return aActive ? -1 : 1;
  }

  if (!aActive && !bActive) {
    return compareGermanListNames(a?.name, b?.name);
  }

  const msA = metaA.lastItemAddedAtMs;
  const msB = metaB.lastItemAddedAtMs;

  if (msA !== null && msB !== null) {
    if (msA !== msB) return msB - msA;
    return compareGermanListNames(a?.name, b?.name);
  }
  if (msA !== null || msB !== null) {
    return msA !== null ? -1 : 1;
  }

  return compareGermanListNames(a?.name, b?.name);
}

/**
 * Returns a new array of shopping lists sorted dynamically by recency-first rules.
 */
export function sortShoppingListsByRecency(lists = []) {
  return (Array.isArray(lists) ? lists : [])
    .filter(Boolean)
    .slice()
    .sort(compareListsByRecency);
}
