import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  parseUtcEpochMs,
  computeListRecencyMeta,
  compareListsByRecency,
  sortShoppingListsByRecency
} from './listSorting.js';
import { applyDashboardRealtimeEvent } from './dashboardRealtime.js';
import { applyTransferOptimistically } from './itemTransfer.js';

test('parseUtcEpochMs normalizes naive ISO strings as UTC and safely rejects invalid values', () => {
  const withZ = parseUtcEpochMs('2026-12-09T14:30:00Z');
  const naive = parseUtcEpochMs('2026-12-09T14:30:00');
  const spaceNaive = parseUtcEpochMs('2026-12-09 14:30:00');
  assert.equal(naive, withZ);
  assert.equal(spaceNaive, withZ);
  assert.equal(parseUtcEpochMs(withZ), withZ);
  assert.equal(parseUtcEpochMs(null), null);
  assert.equal(parseUtcEpochMs(''), null);
  assert.equal(parseUtcEpochMs('not-a-date'), null);
});

test('Acceptance 1 & 2: Active lists sort descending by lastItemAddedAt; empty lists stay at bottom alphabetically', () => {
  const lists = [
    { id: 'netto', name: 'Netto', items: [] },
    {
      id: 'dm',
      name: 'dm',
      items: [{ id: '1', name: 'Shampoo', status: 'active', added_at: '2026-12-08T10:00:00Z' }]
    },
    {
      id: 'edeka',
      name: 'Edeka',
      items: [{ id: '2', name: 'Tomaten', status: 'active', added_at: '2026-12-09T15:00:00Z' }]
    },
    { id: 'kaufland', name: 'Kaufland', items: [{ id: '3', name: 'Erledigt', status: 'completed', added_at: '2026-12-09T16:00:00Z' }] },
    {
      id: 'lidl',
      name: 'Lidl',
      items: [{ id: '4', name: 'Milch', status: 'active', added_at: '2026-12-09T14:00:00Z' }]
    }
  ];

  const ordered = sortShoppingListsByRecency(lists);
  assert.deepEqual(
    ordered.map((l) => l.name),
    ['Edeka', 'Lidl', 'dm', 'Kaufland', 'Netto']
  );
  assert.equal(computeListRecencyMeta(lists.find(l => l.id === 'kaufland')).lastItemAddedAt, null);
});

test('Acceptance 3 & 4: Completing non-final article does not promote list; completing last moves it to bottom', () => {
  const edeka = {
    id: 'edeka',
    name: 'Edeka',
    items: [
      { id: 'e1', name: 'Brot', status: 'active', added_at: '2026-12-09T15:00:00Z' }
    ]
  };
  const lidl = {
    id: 'lidl',
    name: 'Lidl',
    items: [
      { id: 'l1', name: 'Äpfel', status: 'active', added_at: '2026-12-09T13:00:00Z' },
      { id: 'l2', name: 'Käse', status: 'active', added_at: '2026-12-09T14:00:00Z' },
      { id: 'l3', name: 'Butter', status: 'active', added_at: '2026-12-09T14:15:00Z' }
    ]
  };

  assert.deepEqual(sortShoppingListsByRecency([lidl, edeka]).map(l => l.id), ['edeka', 'lidl']);

  // Check off non-final article l3 in Lidl (completed_at / updated_at is later, added_at unchanged) -> Lidl stays #2
  const lidlAfterNonFinal = {
    ...lidl,
    items: [
      lidl.items[0],
      lidl.items[1],
      { ...lidl.items[2], status: 'completed', updated_at: '2026-12-09T16:00:00Z' }
    ]
  };
  const orderAfterNonFinal = sortShoppingListsByRecency([lidlAfterNonFinal, edeka]);
  assert.deepEqual(orderAfterNonFinal.map(l => l.id), ['edeka', 'lidlAfterNonFinal'.replace('AfterNonFinal', '')]);
  assert.equal(computeListRecencyMeta(lidlAfterNonFinal).lastItemAddedAt, '2026-12-09T14:00:00.000Z');

  // Check off last open article e1 in Edeka -> Edeka drops to bottom empty section
  const edekaEmpty = {
    ...edeka,
    items: [{ ...edeka.items[0], status: 'completed', updated_at: '2026-12-09T16:05:00Z' }]
  };
  assert.deepEqual(sortShoppingListsByRecency([edekaEmpty, lidlAfterNonFinal]).map(l => l.id), ['lidl', 'edeka']);

  // Reactivating completed item promotes Edeka back to #1
  const edekaReactivated = {
    ...edekaEmpty,
    items: [{ ...edeka.items[0], status: 'active', added_at: '2026-12-09T16:10:00Z' }]
  };
  assert.deepEqual(sortShoppingListsByRecency([lidlAfterNonFinal, edekaReactivated]).map(l => l.id), ['edeka', 'lidl']);
});

test('Tie-breaking, German locale sorting, and legacy open items without timestamps', () => {
  const lists = [
    {
      id: 'legacy-z',
      name: 'Zoo Markt',
      items: [{ id: 'lz', name: 'Futter', status: 'active' }] // neither added_at nor created_at
    },
    {
      id: 'legacy-a',
      name: 'Ähre Bäcker',
      items: [{ id: 'la', name: 'Brötchen', status: 'active' }]
    },
    {
      id: 'created-fallback',
      name: 'Metzger',
      items: [{ id: 'cf', name: 'Wurst', status: 'active', created_at: '2026-12-09T11:00:00Z' }]
    },
    {
      id: 'tie-b',
      name: 'Penny',
      items: [{ id: 'tb', name: 'Saft', status: 'active', added_at: '2026-12-09T12:00:00Z' }]
    },
    {
      id: 'tie-a',
      name: 'Aldi',
      items: [{ id: 'ta', name: 'Eier', status: 'active', added_at: '2026-12-09T12:00:00Z' }]
    },
    { id: 'empty-b', name: 'REWE', items: [] },
    { id: 'empty-a', name: 'Änderungsshop', items: [] }
  ];

  const sorted = sortShoppingListsByRecency(lists);
  assert.deepEqual(
    sorted.map((l) => l.name),
    [
      'Aldi',          // 12:00 tie -> A before P
      'Penny',         // 12:00
      'Metzger',       // 11:00 via legacy created_at fallback
      'Ähre Bäcker',   // legacy no-ts active Group 1 (Ä before Z)
      'Zoo Markt',     // legacy no-ts active Group 1
      'Änderungsshop', // empty Group 2 (Ä before R)
      'REWE'           // empty Group 2
    ]
  );
  assert.equal(compareListsByRecency(lists[0], lists[0]), 0);
});

test('Acceptance 5: Realtime LIST_SUMMARY_UPDATED and optimistic transfer resort lists instantaneously', () => {
  const initial = [
    {
      id: 'l1',
      name: 'Lidl',
      open_item_count: 1,
      last_item_added_at: '2026-12-09T12:00:00Z',
      items: [{ id: 'i1', name: 'Milch', status: 'active', added_at: '2026-12-09T12:00:00Z' }]
    },
    {
      id: 'l2',
      name: 'REWE',
      open_item_count: 0,
      last_item_added_at: null,
      items: []
    }
  ];

  const afterMemberAdd = applyDashboardRealtimeEvent(initial, {
    event: 'LIST_SUMMARY_UPDATED',
    payload: {
      list_id: 'l2',
      action: 'item_created',
      open_item_count: 1,
      open_items_count: 1,
      last_item_added_at: '2026-12-09T15:30:00Z',
      item: { id: 'i2', name: 'Basilikum', status: 'active', added_at: '2026-12-09T15:30:00Z' }
    }
  });
  assert.equal(afterMemberAdd.changed, true);
  assert.deepEqual(sortShoppingListsByRecency(afterMemberAdd.lists).map(l => l.id), ['l2', 'l1']);

  // Last item completed on REWE via realtime event moves it back to bottom
  const afterLastCompleted = applyDashboardRealtimeEvent(afterMemberAdd.lists, {
    event: 'LIST_SUMMARY_UPDATED',
    payload: {
      list_id: 'l2',
      action: 'item_toggled',
      open_item_count: 0,
      open_items_count: 0,
      last_item_added_at: null,
      item: { id: 'i2', name: 'Basilikum', status: 'completed' }
    }
  });
  assert.deepEqual(sortShoppingListsByRecency(afterLastCompleted.lists).map(l => l.id), ['l1', 'l2']);

  // Transferring item from l1 to l2 sets added_at on target and removes from source
  const xfer = applyTransferOptimistically({
    sourceListId: 'l1',
    targetListId: 'l2',
    sourceItems: [{ id: 'i1', name: 'Milch', status: 'active', quantity: 1 }],
    targetItems: [],
    itemIdsToMove: ['i1']
  });
  assert.equal(xfer.updatedSourceItems.length, 0);
  assert.equal(xfer.updatedTargetItems.length, 1);
  assert.ok(xfer.updatedTargetItems[0].added_at);
});

test('Dashboard.vue wires sortShoppingListsByRecency instead of alphabetical sort', () => {
  const here = path.dirname(fileURLToPath(import.meta.url));
  const dashboardSrc = fs.readFileSync(path.join(here, '../views/Dashboard.vue'), 'utf-8');
  assert.ok(dashboardSrc.includes('sortShoppingListsByRecency'));
  assert.strictEqual(dashboardSrc.includes('a.name || \'\').localeCompare'), false);
});
