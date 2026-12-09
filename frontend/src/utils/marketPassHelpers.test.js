import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  getPersonInitial,
  getCardParticipants,
  getCategoryOrderForList,
  getCardOpenPreviewItems,
  computeFittingPreviewItems
} from './marketPassHelpers.js';
import {
  DEFAULT_STORE_KEYS,
  DEFAULT_STORE_PRESETS,
  STORE_THEMES,
  resolveStoreThemeKey,
  getStoreTheme,
  getStoreMonogramMeta
} from './storeMonogram.js';

test('getCardParticipants falls back to currentUser on private lists and deduplicates creator/members', () => {
  const priv = getCardParticipants(
    { id: 1, name: 'Lidl', creator: null, members: [] },
    { id: 7, display_name: 'Vitali' }
  );
  assert.equal(priv.totalCount, 1);
  assert.deepEqual(priv.visible.map((v) => v.initial), ['V']);
  assert.equal(priv.visible[0].isCreator, true);
  assert.equal(priv.overflowCount, 0);

  const shared = getCardParticipants(
    {
      id: 2,
      name: 'Edeka',
      created_by: 7,
      creator: { id: 7, display_name: 'Vitali' },
      members: [
        { id: 7, display_name: 'Vitali' },
        { id: 8, display_name: 'Karo' },
        { id: 9, display_name: 'Max' },
        { id: 10, display_name: 'Anna' }
      ]
    },
    { id: 7, display_name: 'Vitali' },
    3
  );
  assert.equal(shared.totalCount, 4);
  assert.deepEqual(shared.visible.map((v) => v.initial), ['V', 'K', 'M']);
  assert.equal(shared.overflowCount, 1);
});

test('getPersonInitial handles whitespace and missing names safely', () => {
  assert.equal(getPersonInitial('  vitali '), 'V');
  assert.equal(getPersonInitial(''), '?');
  assert.equal(getPersonInitial(null), '?');
});

test('getCategoryOrderForList reads valid order and ignores corrupt storage', () => {
  const memStorage = {
    getItem(key) {
      if (key === 'ks_sort_42') return JSON.stringify(['Getränke', 'Obst & Gemüse']);
      if (key === 'ks_sort_bad') return '{broken-json';
      return null;
    }
  };
  const custom = getCategoryOrderForList(42, memStorage);
  assert.equal(custom[0], 'Getränke');
  assert.equal(custom[1], 'Obst & Gemüse');
  assert.ok(custom.length >= 15);

  const fallback = getCategoryOrderForList('bad', memStorage);
  assert.equal(fallback[0], 'Obst & Gemüse');
});

test('getCardOpenPreviewItems orders by aisle, excludes completed/deleted, and computes +N overflow', () => {
  const list = {
    id: 1,
    items: [
      { id: 1, name: 'Done Milk', category: 'Kühlregal & Molkerei', status: 'completed' },
      { id: 2, name: 'Deleted Beer', category: 'Getränke', status: 'active', is_deleted: true },
      { id: 3, name: 'Cola', category: 'Getränke', status: 'active', created_at: '2026-01-01T10:00:00Z' },
      { id: 4, name: 'Äpfel', category: 'Obst & Gemüse', status: 'active', created_at: '2026-01-01T10:01:00Z' },
      { id: 5, name: 'Baguette', category: 'Brot & Backwaren', status: 'active', created_at: '2026-01-01T10:02:00Z' },
      { id: 6, name: 'Käse', category: 'Kühlregal & Molkerei', status: 'unavailable', created_at: '2026-01-01T10:03:00Z' }
    ]
  };

  const result = getCardOpenPreviewItems(list, ['Getränke', 'Obst & Gemüse', 'Brot & Backwaren', 'Kühlregal & Molkerei'], 3);
  assert.equal(result.totalOpen, 4);
  assert.equal(result.overflowCount, 1);
  assert.deepEqual(result.items.map((i) => i.name), ['Cola', 'Äpfel', 'Baguette']);

  const empty = getCardOpenPreviewItems({ id: 9, items: [{ id: 1, name: 'Done', status: 'completed' }] });
  assert.equal(empty.totalOpen, 0);
  assert.equal(empty.overflowCount, 0);
  assert.deepEqual(empty.items, []);
});

test('getCardOpenPreviewItems and computeFittingPreviewItems enforce max 6 open items and fit-aware +N overflow', () => {
  const tenShortItems = [
    'Milch', 'Eier', 'Brot', 'Äpfel', 'Käse',
    'Butter', 'Mehl', 'Zucker', 'Reis', 'Cola'
  ].map((name, idx) => ({
    id: idx + 1,
    name,
    category: 'Vorratskammer',
    status: 'active',
    created_at: `2026-01-01T10:0${idx}:00Z`
  }));

  const raw6 = getCardOpenPreviewItems({ id: 5, items: tenShortItems });
  assert.equal(raw6.items.length, 6);
  assert.equal(raw6.totalOpen, 10);
  assert.equal(raw6.overflowCount, 4);

  // On spacious card width, all 6 short pills fit inside 2 rows with +4 overflow
  const fitWide = computeFittingPreviewItems(raw6.items, raw6.totalOpen, 640, { maxItems: 6, maxRows: 2 });
  assert.equal(fitWide.items.length, 6);
  assert.equal(fitWide.overflowCount, 4);

  // On narrow mobile width with very long names, fit count drops below 6 so pills never clip or exceed 2 rows
  const longItems = [
    'Dinkelvollkornbrötchen',
    'Laktosefreie Schlagsahne',
    'Extra Natives Olivenöl',
    'Bio Freiland Eier Groß',
    'Geriebener Mozzarella',
    'Gewürzmischung Mediterran'
  ].map((name, idx) => ({ id: idx + 20, name, category: 'Vorratskammer', isUnavailable: false }));

  const fitNarrow = computeFittingPreviewItems(longItems, 9, 310, { maxItems: 6, maxRows: 2 });
  assert.ok(fitNarrow.items.length >= 1 && fitNarrow.items.length < 6, `Expected < 6 pills on 310px, got ${fitNarrow.items.length}`);
  assert.equal(fitNarrow.items.length + fitNarrow.overflowCount, 9);
});

test('storeMonogram single source of truth defines all 12 stores, tolerant matching, and fallback', () => {
  assert.equal(DEFAULT_STORE_PRESETS.length, 12);
  assert.deepEqual(
    DEFAULT_STORE_KEYS,
    ['aldi', 'dm', 'edeka', 'kaufland', 'lidl', 'metro', 'mueller', 'netto', 'penny', 'rewe', 'rossmann', 'selgros']
  );

  for (const key of DEFAULT_STORE_KEYS) {
    const theme = STORE_THEMES[key];
    assert.ok(theme, `Missing theme for ${key}`);
    assert.equal(theme.emblemId, key);
    assert.ok(theme.accentColor.startsWith('#'));
    assert.ok(theme.secondaryAccentColor.startsWith('#'));
    assert.ok(theme.motifCategory);
  }

  assert.equal(resolveStoreThemeKey('Aldi Süd'), 'aldi');
  assert.equal(resolveStoreThemeKey('Aldi Nord'), 'aldi');
  assert.equal(resolveStoreThemeKey('dm-drogerie'), 'dm');
  assert.equal(resolveStoreThemeKey('Mueller'), 'mueller');
  assert.equal(resolveStoreThemeKey('Netto Marken-Discount'), 'netto');
  assert.equal(resolveStoreThemeKey('Rewe City'), 'rewe');
  // Must not false-match substrings like "Erdmandel" -> dm
  assert.equal(resolveStoreThemeKey('Erdmandel Laden'), 'default');

  const customTheme = getStoreTheme('Wochenmarkt');
  assert.equal(customTheme.storeKey, 'default');
  assert.equal(customTheme.emblemId, 'default');
  assert.equal(customTheme.accentColor, '#38bdf8');
  assert.equal(customTheme.secondaryAccentColor, '#f59e0b');

  const backCompat = getStoreMonogramMeta('Müller');
  assert.equal(backCompat.key, 'mueller');
  assert.equal(backCompat.accent, STORE_THEMES.mueller.accentColor);
});

test('Variant 6 overview cards, StoreLogo emblems, and styles enforce width, opacity, and zero banned tags', () => {
  const here = path.dirname(fileURLToPath(import.meta.url));
  const storeLogoSrc = fs.readFileSync(path.join(here, '../components/StoreLogo.vue'), 'utf-8');
  const motifsSrc = fs.readFileSync(path.join(here, '../components/MarketCardMotifs.vue'), 'utf-8');
  const dashboardSrc = fs.readFileSync(path.join(here, '../views/Dashboard.vue'), 'utf-8');
  const styleCssSrc = fs.readFileSync(path.join(here, '../style.css'), 'utf-8');

  for (const key of [...DEFAULT_STORE_KEYS, 'payback']) {
    assert.ok(storeLogoSrc.includes(`'${key}'`), `StoreLogo.vue missing custom SVG emblem for ${key}`);
    if (key !== 'payback') {
      assert.ok(motifsSrc.includes(`${key}:`), `MarketCardMotifs.vue missing motif config for ${key}`);
    }
  }
  assert.strictEqual(/https?:\/\/|\.png\b/.test(storeLogoSrc), false, 'StoreLogo must render pure bundled SVG vectors');

  // Uniform ~1.5x wider layout, 44px 3-dot target, unified DEFAULT_STORE_PRESETS & motifs
  assert.ok(dashboardSrc.includes('--ks-page-width: 1320px'));
  assert.ok(dashboardSrc.includes('padding-inline: 6px'));
  assert.ok(dashboardSrc.includes('DEFAULT_STORE_PRESETS'));
  assert.ok(dashboardSrc.includes('<MarketCardMotifs'));
  assert.ok(dashboardSrc.includes('width: 44px;'));

  // Zero washed-out glass blur transparency on overview cards in both modes
  const glassCardBlock = styleCssSrc.match(/:root\[data-design-style="glass"\]\s*\.market-pass-card\s*\{[\s\S]*?\}/)?.[0] || '';
  assert.ok(glassCardBlock.includes('backdrop-filter: none'));
  assert.ok(glassCardBlock.includes('#0f172a'));

  // Strictly forbid unnecessary static tags on overview cards
  for (const bannedTag of ['Frischemarkt', 'Wocheneinkauf', 'Großeinkauf', 'Drogeriemarkt', 'Marken-Discounter', 'Vorratsliste', 'Markt-Favorit']) {
    assert.equal(dashboardSrc.includes(bannedTag), false, `Dashboard.vue must not contain extra card tag '${bannedTag}'`);
  }
});
