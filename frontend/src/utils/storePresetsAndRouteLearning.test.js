import assert from 'node:assert';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const srcDir = path.resolve(__dirname, '..');

const store = new Map();
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
  clear: () => store.clear(),
  get length() { return store.size; },
  key: (i) => Array.from(store.keys())[i] ?? null
};

const {
  CATEGORIES,
  DEFAULT_CATEGORY_ORDER,
  STORE_PRESETS,
  STORE_TEMPLATE_OPTIONS,
  VALID_CATEGORIES,
  resolveStorePreset,
  getStorePresetOrder,
  getStorePresetLabel
} = await import('./categories.js');
const {
  CLIENT_MIGRATION_STORE_PRESETS_KEY,
  runClientStorePresetMigration,
  isValid15CategoryOrder
} = await import('./clientMigration.js');
const { getCategoryOrderForList } = await import('./marketPassHelpers.js');
const { getDefaultCategoryOrderForList, inferStoreKey } = await import('./widgetSnapshot.js');

console.log('Testing 12 store presets, alias resolution, client migration, and UI requirements...');

// 1. All 12 store presets & generic fallback have valid, distinct/complete 15-category arrays
assert.strictEqual(CATEGORIES.length, 15);
assert.strictEqual(Object.keys(STORE_PRESETS).length, 12);
assert.strictEqual(STORE_TEMPLATE_OPTIONS.length, 13);
assert.strictEqual(DEFAULT_CATEGORY_ORDER[13], 'Tiefkühlkost');
assert.strictEqual(DEFAULT_CATEGORY_ORDER[14], 'Sonstiges & Saison');

for (const [key, preset] of Object.entries(STORE_PRESETS)) {
  assert.strictEqual(preset.order.length, 15, `${key} must have 15 categories`);
  assert.strictEqual(isValid15CategoryOrder(preset.order), true, `${key} order must contain all 15 valid categories once`);
  for (const cat of preset.order) {
    assert.ok(VALID_CATEGORIES.has(cat));
  }
}

assert.strictEqual(STORE_PRESETS.dm.order[0], 'Drogerie & Pflege');
assert.strictEqual(STORE_PRESETS.rossmann.order[0], 'Drogerie & Pflege');
assert.strictEqual(STORE_PRESETS.mueller.order[2], 'Sonstiges & Saison');
assert.strictEqual(STORE_PRESETS.aldi.order[4], 'Frühstück & Kaffee');
assert.strictEqual(STORE_PRESETS.kaufland.order[2], 'Trockenvorrat & Konserven');
assert.strictEqual(STORE_PRESETS.metro.order[0], 'Sonstiges & Saison');
assert.strictEqual(STORE_PRESETS.selgros.order[14], 'Tiefkühlkost');

// 2. Store alias matching (case-insensitive, German umlauts, boundary-safe)
assert.strictEqual(resolveStorePreset(null, 'Aldi Süd'), 'aldi');
assert.strictEqual(resolveStorePreset(null, 'dm Drogerie'), 'dm');
assert.strictEqual(resolveStorePreset(null, 'REWE Center'), 'rewe');
assert.strictEqual(resolveStorePreset(null, 'Lidl Plus'), 'lidl');
assert.strictEqual(resolveStorePreset(null, 'Edeka Meyer'), 'edeka');
assert.strictEqual(resolveStorePreset(null, 'Müller'), 'mueller');
assert.strictEqual(resolveStorePreset(null, 'mueller'), 'mueller');
assert.strictEqual(resolveStorePreset(null, 'Radmarkt'), null);
assert.strictEqual(resolveStorePreset(null, 'Wochenmarkt'), null);
assert.strictEqual(getStorePresetLabel('mueller'), 'Müller');
assert.strictEqual(getStorePresetLabel('default'), 'Standard');

assert.deepStrictEqual(getStorePresetOrder(null, 'dm Drogerie'), STORE_PRESETS.dm.order);
assert.deepStrictEqual(getStorePresetOrder(null, 'Wochenmarkt'), DEFAULT_CATEGORY_ORDER);
assert.strictEqual(inferStoreKey('Müller'), 'mueller');
assert.deepStrictEqual(getDefaultCategoryOrderForList('Kaufland'), STORE_PRESETS.kaufland.order);

// 3. Server list fallback resolution in marketPassHelpers
assert.deepStrictEqual(
  getCategoryOrderForList('list-dm', localStorage, { id: 'list-dm', name: 'dm', store_preset: 'dm' }),
  STORE_PRESETS.dm.order
);

// 4. One-time client store-preset migration clears legacy local overrides once & stays idempotent
localStorage.clear();
localStorage.setItem('ks_sort_legacy-1', JSON.stringify([...DEFAULT_CATEGORY_ORDER]));
const didMigrate = await runClientStorePresetMigration();
assert.strictEqual(didMigrate, true);
assert.strictEqual(localStorage.getItem('ks_sort_legacy-1'), null);
assert.strictEqual(localStorage.getItem(CLIENT_MIGRATION_STORE_PRESETS_KEY), '1');

const customAfter = [...STORE_PRESETS.aldi.order].reverse();
localStorage.setItem('ks_sort_legacy-1', JSON.stringify(customAfter));
const didMigrateAgain = await runClientStorePresetMigration();
assert.strictEqual(didMigrateAgain, false);
assert.deepStrictEqual(JSON.parse(localStorage.getItem('ks_sort_legacy-1')), customAfter);

// 5. Required German UI labels & zero emojis across Profile, ListView, and Dashboard
const profileVue = fs.readFileSync(path.join(srcDir, 'views/Profile.vue'), 'utf-8');
const listViewVue = fs.readFileSync(path.join(srcDir, 'views/ListView.vue'), 'utf-8');
const dashboardVue = fs.readFileSync(path.join(srcDir, 'views/Dashboard.vue'), 'utf-8');

assert.ok(profileVue.includes('Laufweg automatisch lernen'));
assert.ok(
  profileVue.includes(
    'Analysiert deine Abhak-Reihenfolge beim Einkaufen und schlägt dir als Listen-Ersteller regelmäßig Laufweg-Optimierungen vor (nur bei Einzel-Einkäufen).'
  )
);
assert.ok(profileVue.includes('Vorschlag prüfen'));
assert.ok(profileVue.includes('Laufweg übernehmen'));
assert.ok(profileVue.includes('Verwerfen'));
assert.ok(profileVue.includes('Später'));
assert.strictEqual(/🛒|🎉|🚀|✨|🧭/.test(profileVue), false, 'Profile route learning UI must not contain emojis');

assert.ok(listViewVue.includes('Markt-Vorlage anwenden'));
assert.ok(listViewVue.includes('Auf Markt-Standard zurücksetzen'));
assert.ok(dashboardVue.includes('Markt-Vorlage anwenden'));
assert.ok(dashboardVue.includes('Auf Markt-Standard zurücksetzen'));

console.log('All storePresetsAndRouteLearning tests PASSED!');
