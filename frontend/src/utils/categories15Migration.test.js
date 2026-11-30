import assert from 'node:assert';

const store = new Map();
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => { store.set(k, String(v)); },
  removeItem: (k) => { store.delete(k); },
  clear: () => { store.clear(); },
  get length() { return store.size; },
  key: (i) => Array.from(store.keys())[i] ?? null
};

const {
  CATEGORIES,
  DEFAULT_CATEGORY_ORDER,
  CATEGORY_COLORS,
  migrateItemCategory,
  normalizeCategory
} = await import('./categories.js');
const { inferCategoryFallback } = await import('./clientRecipeParser.js');
const {
  CLIENT_MIGRATION_15_CATEGORIES_KEY,
  isValid15CategoryOrder,
  runClient15CategoryMigration
} = await import('./clientMigration.js');

console.log('Testing 15-category config, guarded matching, and client migration...');

// 1. Authoritative 15 categories & colors
assert.strictEqual(CATEGORIES.length, 15);
assert.strictEqual(DEFAULT_CATEGORY_ORDER.length, 15);
assert.strictEqual(CATEGORY_COLORS['Obst & Gemüse'], '#22C55E');
assert.strictEqual(CATEGORY_COLORS['Tiefkühlkost'], '#67E8F9');
assert.strictEqual(CATEGORY_COLORS['Sonstiges & Saison'], '#94A3B8');
assert.strictEqual(isValid15CategoryOrder(DEFAULT_CATEGORY_ORDER), true);
assert.strictEqual(isValid15CategoryOrder(['Obst & Gemüse', 'Sonstiges']), false);

// 2. Guarded keyword matching (Section 2.3)
assert.strictEqual(inferCategoryFallback('Haarspülung'), 'Drogerie & Pflege');
assert.strictEqual(inferCategoryFallback('Mundspülung'), 'Drogerie & Pflege');
assert.strictEqual(inferCategoryFallback('Gewürzgurken'), 'Trockenvorrat & Konserven');
assert.strictEqual(inferCategoryFallback('Eistee'), 'Getränke');
assert.strictEqual(inferCategoryFallback('Teewurst'), 'Fleisch, Wurst & Fisch');
assert.strictEqual(inferCategoryFallback('Milchpulver'), 'Drogerie & Pflege');
assert.strictEqual(inferCategoryFallback('Kokosmilch'), 'Trockenvorrat & Konserven');
assert.strictEqual(inferCategoryFallback('Rinderbrühe'), 'Öle, Saucen & Gewürze');
assert.strictEqual(inferCategoryFallback('Honigmelone'), 'Obst & Gemüse');
assert.strictEqual(inferCategoryFallback('Kräutermischung'), 'Öle, Saucen & Gewürze');
assert.strictEqual(inferCategoryFallback('Kräuterbutter'), 'Kühlregal & Molkerei');
assert.strictEqual(inferCategoryFallback('Kräuterquark'), 'Kühlregal & Molkerei');
assert.strictEqual(inferCategoryFallback('Kräuterseitlinge'), 'Obst & Gemüse');
assert.strictEqual(inferCategoryFallback('Petersilienwurzel'), 'Obst & Gemüse');
assert.strictEqual(inferCategoryFallback('Basmatireis'), 'Trockenvorrat & Konserven');
assert.strictEqual(inferCategoryFallback('Rindfleisch'), 'Fleisch, Wurst & Fisch');
assert.strictEqual(inferCategoryFallback('Speiseeis'), 'Tiefkühlkost');
assert.strictEqual(inferCategoryFallback('Unbekanntes Ding'), 'Sonstiges & Saison');

// 3. Priority 1 -> Priority 2 -> Priority 3 migration & normalization
assert.strictEqual(migrateItemCategory('Fleisch & Fisch', 'Fischstäbchen'), 'Tiefkühlkost');
assert.strictEqual(migrateItemCategory('Vorratskammer', 'Hummus'), 'Kühlregal & Molkerei');
assert.strictEqual(migrateItemCategory('Vorratskammer', 'Unbekannte Konserve'), 'Trockenvorrat & Konserven');
assert.strictEqual(migrateItemCategory('Unbekannt', 'Unbekannt XYZ'), 'Sonstiges & Saison');
assert.strictEqual(normalizeCategory('Backen', 'Unbekannt XYZ'), 'Backen');

// 4. One-time market order reset & idempotency
localStorage.clear();
localStorage.setItem('ks_sort_list-1', JSON.stringify(['Obst & Gemüse', 'Sonstiges']));
localStorage.setItem('ks_user_mappings_u1', JSON.stringify([
  { id: 'm1', preferred_name: 'Hummus', preferred_category: 'Vorratskammer' }
]));

const didRun = await runClient15CategoryMigration();
assert.strictEqual(didRun, true);
assert.strictEqual(localStorage.getItem('ks_sort_list-1'), null, 'Old market sort order must be reset once');
assert.strictEqual(localStorage.getItem(CLIENT_MIGRATION_15_CATEGORIES_KEY), '1');

const migratedMappings = JSON.parse(localStorage.getItem('ks_user_mappings_u1'));
assert.strictEqual(migratedMappings[0].preferred_category, 'Kühlregal & Molkerei');

// User customizes market order after migration; second run must NOT reset it
const customOrder = [...DEFAULT_CATEGORY_ORDER].reverse();
localStorage.setItem('ks_sort_list-1', JSON.stringify(customOrder));
const didRunAgain = await runClient15CategoryMigration();
assert.strictEqual(didRunAgain, false);
assert.deepStrictEqual(JSON.parse(localStorage.getItem('ks_sort_list-1')), customOrder);

console.log('All 15-category migration & guarded matching tests PASSED!');
