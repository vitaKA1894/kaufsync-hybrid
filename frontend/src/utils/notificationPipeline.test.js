import assert from 'node:assert';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendDir = path.resolve(__dirname, '../..');
const srcDir = path.join(frontendDir, 'src');

// Mock localStorage in Node so inboxService imports and deduplication helpers run cleanly
const memStore = new Map();
globalThis.localStorage = {
  getItem: (k) => (memStore.has(k) ? memStore.get(k) : null),
  setItem: (k, v) => memStore.set(k, String(v)),
  removeItem: (k) => memStore.delete(k)
};

const {
  incomingJoinRequests,
  pendingInvitations,
  notifications,
  pendingRouteOptimizations,
  totalBadgeCount,
  openRequestsCount,
  pendingOptimizationsCount,
  tryClaimNotificationDelivery
} = await import('./inboxService.js');

console.log('Testing notificationPipeline (badge rules, dedup, banner removal, Android service)...');

// 1. Badge strictly counts open join requests only; regular notifications contribute 0
notifications.value = [
  { id: 'n1', title: 'Neuer Artikel', body: 'Milch', is_read: false },
  { id: 'n2', title: 'Ich gehe einkaufen!', body: 'Karo', is_read: false },
  { id: 'n3', title: 'Kaufpilot Test', body: 'OK', is_read: false }
];
pendingInvitations.value = [{ id: 'inv-1', list_name: 'Aldi' }];
incomingJoinRequests.value = [];
pendingRouteOptimizations.value = [];
assert.strictEqual(openRequestsCount.value, 0);
assert.strictEqual(pendingOptimizationsCount.value, 0);
assert.strictEqual(totalBadgeCount.value, 0, 'Regular notifications must contribute 0 to badge count');

incomingJoinRequests.value = [{ id: 'jr-1', list_id: 'l1' }, { id: 'jr-2', list_id: 'l2' }];
assert.strictEqual(totalBadgeCount.value, 2, 'Badge must equal pending join request count');

pendingRouteOptimizations.value = [{ id: 'opt-1', list_id: 'l1', list_name: 'Aldi' }];
assert.strictEqual(totalBadgeCount.value, 3, 'Badge must equal join requests + pending route optimizations');

incomingJoinRequests.value = [];
pendingRouteOptimizations.value = [];
assert.strictEqual(totalBadgeCount.value, 0, 'Clearing join requests and optimizations immediately clears badge');

// 2. Client delivery deduplication store (bounded to 100 IDs)
assert.strictEqual(tryClaimNotificationDelivery('evt-100'), true);
assert.strictEqual(tryClaimNotificationDelivery('evt-100'), false, 'Duplicate notification_id must be rejected');
for (let i = 0; i < 105; i++) {
  assert.strictEqual(tryClaimNotificationDelivery(`bulk-${i}`), true);
}
const storedIds = JSON.parse(globalThis.localStorage.getItem('ks_alerted_notif_ids'));
assert.strictEqual(storedIds.length, 100, 'Delivered ID store must stay bounded to 100 entries');

// 3. In-app floating notification banner removed; bottom functional pill intact
const appVue = fs.readFileSync(path.join(srcDir, 'App.vue'), 'utf-8');
assert.strictEqual(appVue.includes('ks-global-toast'), false, 'Floating in-app notification banner must be completely removed');
assert.strictEqual(appVue.includes('triggerInAppToast'), false, 'triggerInAppToast must be completely removed');
assert.ok(appVue.includes('ks-bottom-pill-toast'), 'Functional bottom-pill feedback toast must remain intact');

// 4. Profile UI rules: no Alle gelesen, no unread dot, Leeren present, battery hint removed
const profileVue = fs.readFileSync(path.join(srcDir, 'views/Profile.vue'), 'utf-8');
assert.strictEqual(profileVue.includes('Alle gelesen'), false, 'Alle gelesen button must be removed');
assert.strictEqual(profileVue.includes('inbox-unread-dot'), false, 'Unread blue dot must be removed from log rows');
assert.ok(profileVue.includes('clearAllNotifications'), 'Leeren action must clear notification log');
assert.strictEqual(profileVue.includes('openAndroidBatterySettings'), false, 'Battery optimization hint/button must be removed with foreground service');
assert.strictEqual(profileVue.includes('syncNativeNotificationService'), false, 'Profile must not reference removed foreground service bridge');
assert.strictEqual(/🛒|🎉/.test(profileVue), false, 'Profile notifications must not contain emojis');

// 5. Service Worker deduplication & complete removal of Android Foreground Service
const swSrc = fs.readFileSync(path.join(srcDir, 'sw.js'), 'utf-8');
assert.ok(swSrc.includes('isDuplicatePushNotification'), 'Service Worker must deduplicate push notifications');
assert.ok(swSrc.includes('ks-notif-'), 'Service Worker must assign deterministic notification tag');

const manifestXml = fs.readFileSync(path.join(frontendDir, 'android/app/src/main/AndroidManifest.xml'), 'utf-8');
assert.strictEqual(manifestXml.includes('FOREGROUND_SERVICE'), false, 'FOREGROUND_SERVICE permissions must be removed');
assert.strictEqual(manifestXml.includes('RECEIVE_BOOT_COMPLETED'), false, 'RECEIVE_BOOT_COMPLETED permission must be removed');
assert.strictEqual(manifestXml.includes('REQUEST_IGNORE_BATTERY_OPTIMIZATIONS'), false, 'Battery exemption permission must be removed');
assert.strictEqual(manifestXml.includes('.KaufSyncNotificationService'), false, 'Foreground service declaration must be removed');
assert.strictEqual(manifestXml.includes('.BootReceiver'), false, 'BootReceiver declaration must be removed');

const javaDir = path.join(frontendDir, 'android/app/src/main/java/com/kaufsync/app');
for (const deletedJava of ['KaufSyncNotificationService.java', 'KaufSyncNotificationPlugin.java', 'BootReceiver.java', 'NotificationPrefs.java']) {
  assert.strictEqual(fs.existsSync(path.join(javaDir, deletedJava)), false, `${deletedJava} must be deleted`);
}

const mainActivityJava = fs.readFileSync(path.join(javaDir, 'MainActivity.java'), 'utf-8');
assert.strictEqual(mainActivityJava.includes('KaufSyncNotificationPlugin'), false, 'MainActivity must not register removed notification plugin');
assert.strictEqual(mainActivityJava.includes('KaufSyncNotificationService'), false, 'MainActivity must not reference removed foreground service');

const notifJs = fs.readFileSync(path.join(srcDir, 'utils/notificationService.js'), 'utf-8');
assert.strictEqual(notifJs.includes('KaufSyncNotifications'), false, 'notificationService must not reference removed native plugin');
assert.strictEqual(notifJs.includes('syncNativeNotificationService'), false, 'syncNativeNotificationService must be removed');
assert.strictEqual(notifJs.includes('stopNativeNotificationService'), false, 'stopNativeNotificationService must be removed');
assert.strictEqual(notifJs.includes('LocalNotifications'), false, 'LocalNotifications exact-alarm plugin usage must be removed');

console.log('All notificationPipeline tests PASSED!');
