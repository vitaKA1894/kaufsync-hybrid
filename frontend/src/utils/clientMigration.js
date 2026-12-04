import db from '../db/index.js';
import {
  DEFAULT_CATEGORY_ORDER,
  VALID_CATEGORIES,
  migrateItemCategory,
  normalizeCategory
} from './categories.js';

export const CLIENT_MIGRATION_15_CATEGORIES_KEY = 'ks_migration_15_categories_v1_done';
export const CLIENT_MIGRATION_STORE_PRESETS_KEY = 'ks_migration_store_presets_v1_done';

/**
 * Validates a saved category order array against the 15 target categories.
 */
export function isValid15CategoryOrder(order) {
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

/**
 * One-time idempotent client migration (localStorage + Dexie):
 * 1. Resets all saved market aisle orders (`ks_sort_*`) once to the 15-category default.
 * 2. Migrates cached Dexie items and pending syncQueue mutations.
 * 3. Migrates cached user mappings and templates in localStorage.
 */
export async function runClient15CategoryMigration() {
  try {
    const alreadyDone =
      typeof localStorage !== 'undefined' &&
      localStorage.getItem(CLIENT_MIGRATION_15_CATEGORIES_KEY) === '1';

    if (alreadyDone) return false;

    // 1. One-time market aisle order reset (`ks_sort_*`) + cached mappings/templates
    if (typeof localStorage !== 'undefined') {
      const keysToRemove = [];
      const keysToCheck = [];
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (!k) continue;
        if (k.startsWith('ks_sort_')) {
          keysToRemove.push(k);
        } else if (
          k.startsWith('ks_user_mappings') ||
          k.startsWith('ks_templates') ||
          k.startsWith('ks_purchase_history') ||
          k.startsWith('ks_article_notes')
        ) {
          keysToCheck.push(k);
        }
      }
      for (const k of keysToRemove) {
        localStorage.removeItem(k);
      }

      for (const k of keysToCheck) {
        try {
          const raw = localStorage.getItem(k);
          if (!raw) continue;
          const parsed = JSON.parse(raw);
          if (Array.isArray(parsed)) {
            let changed = false;
            const migrated = parsed.map((entry) => {
              if (!entry || typeof entry !== 'object') return entry;
              const copy = { ...entry };
              if ('category' in copy) {
                const nc = migrateItemCategory(copy.category, copy.name || copy.display_name || '', copy.taxonomy_id || null);
                if (nc !== copy.category) {
                  copy.category = nc;
                  changed = true;
                }
              }
              if ('preferred_category' in copy) {
                const nc = migrateItemCategory(copy.preferred_category, copy.preferred_name || '', copy.linked_taxonomy_id || null);
                if (nc !== copy.preferred_category) {
                  copy.preferred_category = nc;
                  changed = true;
                }
              }
              if (Array.isArray(copy.items)) {
                copy.items = copy.items.map((sub) => {
                  if (!sub || typeof sub !== 'object') return sub;
                  const nc = migrateItemCategory(sub.category, sub.name || '', sub.taxonomy_id || null);
                  if (nc !== sub.category) {
                    changed = true;
                    return { ...sub, category: nc };
                  }
                  return sub;
                });
              }
              return copy;
            });
            if (changed) {
              localStorage.setItem(k, JSON.stringify(migrated));
            }
          }
        } catch {
          // ignore malformed localStorage cache
        }
      }
    }

    // 2. Migrate Dexie items & pending syncQueue mutations
    try {
      const allItems = await db.items.toArray();
      const updatedItems = [];
      for (const item of allItems) {
        const nextCat = migrateItemCategory(item.category, item.name, item.taxonomy_id || null);
        if (nextCat !== item.category) {
          updatedItems.push({ ...item, category: nextCat });
        }
      }
      if (updatedItems.length > 0) {
        await db.items.bulkPut(updatedItems);
      }

      const queue = await db.syncQueue.toArray();
      for (const q of queue) {
        if (q?.payload && typeof q.payload === 'object' && 'category' in q.payload) {
          const nextCat = normalizeCategory(
            q.payload.category,
            q.payload.name || '',
            q.payload.taxonomy_id || null
          );
          if (nextCat !== q.payload.category) {
            await db.syncQueue.update(q.id, {
              payload: { ...q.payload, category: nextCat }
            });
          }
        }
      }

      await db.metadata.put({ key: CLIENT_MIGRATION_15_CATEGORIES_KEY, value: true });
    } catch {
      // ignore if IndexedDB is unavailable (e.g. Node test env)
    }

    if (typeof localStorage !== 'undefined') {
      localStorage.setItem(CLIENT_MIGRATION_15_CATEGORIES_KEY, '1');
    }
    return true;
  } catch {
    return false;
  }
}

/**
 * One-time idempotent client migration clearing legacy local sort overrides
 * (`ks_sort_*`) so lists initialize to their store-specific backend presets.
 */
export async function runClientStorePresetMigration() {
  try {
    const alreadyDone =
      typeof localStorage !== 'undefined' &&
      localStorage.getItem(CLIENT_MIGRATION_STORE_PRESETS_KEY) === '1';
    if (alreadyDone) return false;

    if (typeof localStorage !== 'undefined') {
      const sortKeys = [];
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (k && k.startsWith('ks_sort_')) {
          sortKeys.push(k);
        }
      }
      for (const k of sortKeys) {
        localStorage.removeItem(k);
      }
      localStorage.setItem(CLIENT_MIGRATION_STORE_PRESETS_KEY, '1');
    }
    try {
      await db.metadata.put({ key: CLIENT_MIGRATION_STORE_PRESETS_KEY, value: true });
    } catch {
      // ignore if IndexedDB is unavailable in Node test environment
    }
    return true;
  } catch {
    return false;
  }
}
