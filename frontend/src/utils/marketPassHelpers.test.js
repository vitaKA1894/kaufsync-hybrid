import test from 'node:test';
import assert from 'node:assert/strict';
import {
  getPersonInitial,
  getCardParticipants,
  getCategoryOrderForList,
  getCardOpenPreviewItems
} from './marketPassHelpers.js';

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
