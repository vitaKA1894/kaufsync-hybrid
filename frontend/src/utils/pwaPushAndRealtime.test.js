import assert from 'node:assert';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendDir = path.resolve(__dirname, '../..');
const srcDir = path.join(frontendDir, 'src');

const {
  applyDashboardRealtimeEvent,
  formatActiveShoppersLabel,
  getListDisplayActiveCount
} = await import('./dashboardRealtime.js');

console.log('Testing PWA Web Push client, SW lifecycle, and Meine Listen realtime updates...');

// 1. Live Meine Listen overview updates via dashboardRealtime
const initialLists = [
  {
    id: 'list-1',
    name: 'REWE',
    items: [
      { id: 'i1', name: 'Milch', status: 'active', is_deleted: false },
      { id: 'i2', name: 'Brot', status: 'completed', is_deleted: false }
    ],
    active_shoppers: []
  },
  {
    id: 'list-2',
    name: 'dm',
    items: [],
    active_shoppers: []
  }
];

assert.strictEqual(getListDisplayActiveCount(initialLists[0]), 1);
assert.strictEqual(formatActiveShoppersLabel([]), '');

// 1a. Other device adds an item -> count updates instantaneously in-place
const afterAdd = applyDashboardRealtimeEvent(initialLists, {
  event: 'LIST_SUMMARY_UPDATED',
  payload: {
    list_id: 'list-1',
    action: 'item_created',
    open_items_count: 2,
    checked_items_count: 1,
    item: { id: 'i3', name: 'Käse', status: 'active', category: 'Milch & Käse' }
  }
});
assert.strictEqual(afterAdd.changed, true);
assert.strictEqual(afterAdd.reloadListId, null);
assert.strictEqual(getListDisplayActiveCount(afterAdd.lists[0]), 2);

// 1b. Other device toggles item completed
const afterToggle = applyDashboardRealtimeEvent(afterAdd.lists, {
  event: 'LIST_SUMMARY_UPDATED',
  payload: {
    list_id: 'list-1',
    action: 'item_toggled',
    open_items_count: 1,
    checked_items_count: 2,
    item: { id: 'i1', name: 'Milch', status: 'completed', category: 'Milch & Käse' }
  }
});
assert.strictEqual(getListDisplayActiveCount(afterToggle.lists[0]), 1);

// 1c. Bulk sync from ListView triggers immediate server count + debounced single-list fetch
const afterSync = applyDashboardRealtimeEvent(afterToggle.lists, {
  event: 'LIST_SUMMARY_UPDATED',
  payload: {
    list_id: 'list-1',
    action: 'items_synced',
    open_items_count: 4
  }
});
assert.strictEqual(afterSync.changed, true);
assert.strictEqual(afterSync.reloadListId, 'list-1');
assert.strictEqual(getListDisplayActiveCount(afterSync.lists[0]), 4);

// 1d. Shopping started / finished updates active shopper pill cleanly
const afterShopStart = applyDashboardRealtimeEvent(afterToggle.lists, {
  event: 'SHOPPING_STARTED',
  payload: {
    list_id: 'list-1',
    user_id: 'u-karo',
    user_name: 'Karo'
  }
});
assert.strictEqual(formatActiveShoppersLabel(afterShopStart.lists[0].active_shoppers), 'Karo kauft ein');

const afterShopEnd = applyDashboardRealtimeEvent(afterShopStart.lists, {
  event: 'SHOPPING_FINISHED',
  payload: {
    list_id: 'list-1',
    user_id: 'u-karo'
  }
});
assert.strictEqual(formatActiveShoppersLabel(afterShopEnd.lists[0].active_shoppers), '');

// 1e. Deleted shared list disappears immediately
const afterDelete = applyDashboardRealtimeEvent(afterShopEnd.lists, {
  event: 'LIST_DELETED',
  payload: { list_id: 'list-2' }
});
assert.strictEqual(afterDelete.lists.length, 1);
assert.strictEqual(afterDelete.lists[0].id, 'list-1');

// 1f. Approved join request triggers full list reload so new card appears
const afterJoinApproved = applyDashboardRealtimeEvent(afterDelete.lists, {
  event: 'JOIN_REQUEST_RESOLVED',
  payload: { list_id: 'list-3', status: 'approved' }
});
assert.strictEqual(afterJoinApproved.reloadAll, true);

// 2. Mock Browser Environment to test notificationService PWA Push subscription self-healing & unsubscribe
const storage = new Map();
storage.set('token', 'jwt-test-token');
globalThis.localStorage = {
  getItem: (k) => (storage.has(k) ? storage.get(k) : null),
  setItem: (k, v) => storage.set(k, String(v)),
  removeItem: (k) => storage.delete(k)
};

// Known 65-byte uncompressed VAPID key in base64url
const vapidKeyBytes = new Uint8Array(65);
vapidKeyBytes[0] = 4;
for (let i = 1; i < 65; i++) vapidKeyBytes[i] = i;
const newKeyB64 = Buffer.from(vapidKeyBytes)
  .toString('base64')
  .replace(/\+/g, '-')
  .replace(/\//g, '_')
  .replace(/=+$/, '');

const oldKeyBytes = new Uint8Array(65).fill(9);
let unsubscribedOld = false;
let subscribedCalls = 0;
let unsubscribedNew = false;

const activeRegistration = {
  pushManager: {
    getSubscription: async () => ({
      endpoint: 'https://push.example/old-endpoint',
      options: { applicationServerKey: oldKeyBytes.buffer },
      unsubscribe: async () => { unsubscribedOld = true; return true; }
    }),
    subscribe: async ({ applicationServerKey }) => {
      subscribedCalls += 1;
      assert.strictEqual(Buffer.from(applicationServerKey).equals(Buffer.from(vapidKeyBytes)), true);
      return {
        endpoint: 'https://push.example/new-endpoint',
        toJSON: () => ({
          endpoint: 'https://push.example/new-endpoint',
          keys: { p256dh: 'pub123', auth: 'auth123' }
        }),
        unsubscribe: async () => { unsubscribedNew = true; return true; }
      };
    }
  }
};

const fetchCalls = [];
globalThis.fetch = async (url, opts = {}) => {
  fetchCalls.push({ url, method: opts.method || 'GET', body: opts.body || null });
  if (url.endsWith('/api/push/public-key')) {
    return { ok: true, json: async () => ({ public_key: newKeyB64 }) };
  }
  if (url.endsWith('/api/push/subscribe')) {
    return { ok: true, json: async () => ({ status: 'ok' }) };
  }
  if (url.includes('/api/push/unsubscribe')) {
    return { ok: true, json: async () => ({ status: 'ok', deleted: 1 }) };
  }
  if (url.endsWith('/api/push/test')) {
    return {
      ok: true,
      json: async () => ({
        status: 'ok',
        notification_id: 'n-test-1',
        subscriptions_count: 1,
        web_push_sent: 1,
        web_push_failed: 0,
        vapid_configured: true,
        fcm_tokens_count: 0
      })
    };
  }
  return { ok: false, status: 404, json: async () => ({}) };
};

globalThis.window = {
  isSecureContext: true,
  PushManager: class PushManager {},
  atob: (s) => Buffer.from(s, 'base64').toString('binary'),
  addEventListener: () => {},
  removeEventListener: () => {},
  Notification: { permission: 'granted', requestPermission: async () => 'granted' }
};
globalThis.Notification = globalThis.window.Notification;
Object.defineProperty(globalThis, 'navigator', {
  value: {
    serviceWorker: {
      getRegistration: async () => activeRegistration,
      ready: Promise.resolve(activeRegistration),
      addEventListener: () => {}
    }
  },
  configurable: true
});

const {
  isWebPushSupported,
  registerWebPushSubscription,
  unsubscribeWebPush,
  triggerTestNotification
} = await import('./notificationService.js');

assert.strictEqual(isWebPushSupported(), true);
const subRes = await registerWebPushSubscription({ returnDetails: true });
assert.strictEqual(subRes.ok, true);
assert.strictEqual(unsubscribedOld, true, 'Stale PushSubscription with mismatched VAPID key must be unsubscribed first');
assert.strictEqual(subscribedCalls, 1, 'Fresh PushSubscription must be created with current VAPID key');
assert.ok(fetchCalls.some(c => c.url.endsWith('/api/push/subscribe') && c.body.includes('https://push.example/new-endpoint')));

// Update mock so active registration now returns the new subscription with matching key
activeRegistration.pushManager.getSubscription = async () => ({
  endpoint: 'https://push.example/new-endpoint',
  options: { applicationServerKey: vapidKeyBytes.buffer },
  unsubscribe: async () => { unsubscribedNew = true; return true; }
});

const testFeedback = await triggerTestNotification();
assert.strictEqual(testFeedback.triggered, true);
assert.strictEqual(testFeedback.subscriptionsCount, 1);
assert.strictEqual(testFeedback.webPushSent, 1);
assert.strictEqual(subscribedCalls, 1, 'Matching VAPID subscription must be reused without unnecessary churn');

const unsubRes = await unsubscribeWebPush();
assert.strictEqual(unsubRes.ok, true);
assert.strictEqual(unsubscribedNew, true);
assert.ok(fetchCalls.some(c => c.method === 'DELETE' && c.url.includes('/api/push/unsubscribe')));

// Simulate unsupported browser (e.g., iOS Safari before Add to Home Screen)
const savedPushManager = globalThis.window.PushManager;
delete globalThis.window.PushManager;
assert.strictEqual(isWebPushSupported(), false, 'Missing PushManager must be detected as unsupported');
const unsupportedFeedback = await triggerTestNotification();
assert.strictEqual(unsupportedFeedback.unsupported, true);
globalThis.window.PushManager = savedPushManager;

// 3. Source hygiene checks across sw.js, App.vue, Dashboard.vue, Profile.vue
const swSrc = fs.readFileSync(path.join(srcDir, 'sw.js'), 'utf-8');
assert.ok(swSrc.includes('sanitizeSwNotificationText'), 'sw.js must strip emojis from push payloads');
assert.ok(swSrc.includes('KP_NOTIFICATION_CLICK'), 'sw.js must send KP_NOTIFICATION_CLICK message on notification tap');
assert.ok(swSrc.includes('pushsubscriptionchange'), 'sw.js must listen for pushsubscriptionchange');

const appVue = fs.readFileSync(path.join(srcDir, 'App.vue'), 'utf-8');
assert.ok(appVue.includes('ks-realtime-event'), 'App.vue must forward user WebSocket events globally');
assert.ok(appVue.includes('ks-realtime-reconnected'), 'App.vue must notify listeners on WebSocket reconnect');

const dashVue = fs.readFileSync(path.join(srcDir, 'views/Dashboard.vue'), 'utf-8');
assert.ok(dashVue.includes('ks-realtime-event'), 'Dashboard.vue must react live to ks-realtime-event');
assert.ok(dashVue.includes('visibilitychange'), 'Dashboard.vue must reconcile lists when returning to foreground');
assert.ok(dashVue.includes('formatActiveShoppersLabel'), 'Dashboard.vue must render live shopping status indicator');

const profVue = fs.readFileSync(path.join(srcDir, 'views/Profile.vue'), 'utf-8');
assert.ok(profVue.includes('unsubscribeWebPush'), 'Profile.vue must clean up Web Push endpoint when toggling notifications off');
assert.ok(profVue.includes('requestNotificationPermissionDetailed'), 'Profile.vue must surface detailed unsupported/blocked error messages');

console.log('All pwaPushAndRealtime tests PASSED!');
