import assert from 'node:assert';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendDir = path.resolve(__dirname, '../..');
const rootDir = path.resolve(frontendDir, '..');
const srcDir = path.join(frontendDir, 'src');
const androidDir = path.join(frontendDir, 'android/app');
const javaDir = path.join(androidDir, 'src/main/java/com/kaufsync/app');

console.log('Testing FCM privacy-mode push, exact-alarm removal, CI signing, and cache lifecycle...');

// 1. Complete removal of @capacitor/local-notifications & exact-alarm scheduling
const pkgJson = JSON.parse(fs.readFileSync(path.join(frontendDir, 'package.json'), 'utf-8'));
assert.strictEqual(Boolean(pkgJson.dependencies?.['@capacitor/local-notifications']), false, '@capacitor/local-notifications must be uninstalled');

const notifJs = fs.readFileSync(path.join(srcDir, 'utils/notificationService.js'), 'utf-8');
assert.strictEqual(notifJs.includes('LocalNotifications'), false, 'notificationService must not reference LocalNotifications');
assert.strictEqual(notifJs.includes('.schedule('), false, 'notificationService must not call .schedule()');
assert.ok(notifJs.includes("registerPlugin('KaufpilotPush')"), 'notificationService must bridge KaufpilotPush plugin');
assert.ok(notifJs.includes('/api/push/fcm/register'), 'notificationService must register FCM device tokens');
assert.ok(notifJs.includes('/api/push/fcm/unregister'), 'notificationService must unregister FCM tokens on logout');

const manifestXml = fs.readFileSync(path.join(androidDir, 'src/main/AndroidManifest.xml'), 'utf-8');
assert.ok(manifestXml.includes('android.permission.SCHEDULE_EXACT_ALARM" tools:node="remove"'), 'AndroidManifest must remove SCHEDULE_EXACT_ALARM');
assert.ok(manifestXml.includes('android.permission.USE_EXACT_ALARM" tools:node="remove"'), 'AndroidManifest must remove USE_EXACT_ALARM');
assert.ok(manifestXml.includes('.KaufpilotFirebaseMessagingService'), 'AndroidManifest must declare KaufpilotFirebaseMessagingService');
assert.ok(manifestXml.includes('com.google.firebase.MESSAGING_EVENT'), 'AndroidManifest must filter MESSAGING_EVENT');

// 2. Native Android Java classes: privacy-mode FCM, 100-ID dedup, 401 silent abort, neutral fallback, zero AlarmManager
const pushPrefsJava = fs.readFileSync(path.join(javaDir, 'PushPrefs.java'), 'utf-8');
const helperJava = fs.readFileSync(path.join(javaDir, 'KaufpilotNotificationHelper.java'), 'utf-8');
const fcmServiceJava = fs.readFileSync(path.join(javaDir, 'KaufpilotFirebaseMessagingService.java'), 'utf-8');
const pushPluginJava = fs.readFileSync(path.join(javaDir, 'KaufpilotPushPlugin.java'), 'utf-8');
const mainActivityJava = fs.readFileSync(path.join(javaDir, 'MainActivity.java'), 'utf-8');

for (const javaSrc of [pushPrefsJava, helperJava, fcmServiceJava, pushPluginJava, mainActivityJava]) {
  assert.strictEqual(javaSrc.includes('AlarmManager'), false, 'Android code must never reference AlarmManager');
  assert.strictEqual(javaSrc.includes('SCHEDULE_EXACT_ALARM'), false, 'Android code must never reference SCHEDULE_EXACT_ALARM');
}

assert.ok(pushPrefsJava.includes('MAX_DEDUP_IDS = 100'), 'PushPrefs must enforce 100-ID bounded deduplication');
assert.ok(pushPrefsJava.includes('tryClaimNotificationId'), 'PushPrefs must expose tryClaimNotificationId');
assert.ok(pushPrefsJava.includes('clearAuthState'), 'PushPrefs must support clearing auth state on logout');

assert.ok(fcmServiceJava.includes('!"wakeup".equals(msgType)'), 'FCM service must handle wakeup data messages');
assert.ok(fcmServiceJava.includes('/api/notifications/'), 'FCM service must fetch details directly from backend');
assert.ok(fcmServiceJava.includes('HTTP_TIMEOUT_MS = 5000'), 'FCM HTTP client must use bounded 5s timeout');
assert.ok(fcmServiceJava.includes('code == 401'), 'FCM service must abort silently on 401');
assert.ok(fcmServiceJava.includes('"Neue Mitteilung verfügbar"'), 'FCM service must provide neutral privacy-safe fallback');
assert.ok(fcmServiceJava.includes('tryClaimNotificationId'), 'FCM service must deduplicate delivered IDs');
assert.ok(fcmServiceJava.includes('/api/push/fcm/register'), 'FCM service must sync refreshed tokens in onNewToken');

assert.ok(pushPluginJava.includes('@CapacitorPlugin(\n    name = "KaufpilotPush"'), 'KaufpilotPushPlugin must expose KaufpilotPush');
assert.ok(pushPluginJava.includes('Manifest.permission.POST_NOTIFICATIONS'), 'KaufpilotPushPlugin must request POST_NOTIFICATIONS');
assert.ok(pushPluginJava.includes('FirebaseApp.getApps(ctx).isEmpty()'), 'getFcmToken must guard against missing google-services.json');

assert.ok(mainActivityJava.includes('registerPlugin(KaufpilotPushPlugin.class)'), 'MainActivity must register KaufpilotPushPlugin');
assert.ok(mainActivityJava.includes('clearCache(true)'), 'MainActivity must clear Chromium HTTP cache on upgrade');
assert.ok(mainActivityJava.includes('getLongVersionCode'), 'MainActivity must track launched versionCode');
assert.ok(mainActivityJava.includes('EXTRA_NOTIFICATION_URL'), 'MainActivity must route notification tap URLs');
assert.ok(mainActivityJava.includes('appNotificationNavigate'), 'MainActivity must emit appNotificationNavigate event');

// 3. Frontend App, Profile, main.js & sw.js cache/push lifecycle
const appVue = fs.readFileSync(path.join(srcDir, 'App.vue'), 'utf-8');
assert.ok(appVue.includes('appNotificationNavigate'), 'App.vue must listen for appNotificationNavigate');
assert.ok(appVue.includes('__pendingNotificationUrl'), 'App.vue must handle cold-start __pendingNotificationUrl');

const profileVue = fs.readFileSync(path.join(srcDir, 'views/Profile.vue'), 'utf-8');
assert.ok(profileVue.includes('unregisterPushOnLogout'), 'Profile.vue must unregister push on logout/account deletion');
assert.ok(profileVue.includes('syncNativePushRegistration'), 'Profile.vue must sync native push toggle state');

const mainJs = fs.readFileSync(path.join(srcDir, 'main.js'), 'utf-8');
assert.ok(mainJs.includes('Capacitor.isNativePlatform()'), 'main.js must branch native vs PWA cache lifecycle');
assert.ok(mainJs.includes('caches.delete(k)'), 'main.js must purge all WebView Cache Storage entries on native');
assert.ok(mainJs.includes('controllerchange'), 'main.js must reload PWA when new SW controller takes over');
assert.ok(mainJs.includes('hadController'), 'main.js must guard controllerchange reload to avoid first-visit reload');
assert.ok(mainJs.includes('visibilitychange'), 'main.js must check SW updates when returning to PWA foreground');

const swJs = fs.readFileSync(path.join(srcDir, 'sw.js'), 'utf-8');
assert.ok(swJs.includes('self.skipWaiting()'), 'sw.js must skipWaiting immediately');
assert.ok(swJs.includes('clientsClaim()'), 'sw.js must claim clients immediately');
assert.ok(swJs.includes('cleanupOutdatedCaches()'), 'sw.js must clean outdated precaches');

// 4. Gradle, CI workflow & secret gitignore rules
const appGradle = fs.readFileSync(path.join(androidDir, 'build.gradle'), 'utf-8');
assert.ok(appGradle.includes('com.google.firebase:firebase-messaging:'), 'app/build.gradle must depend on firebase-messaging');
assert.ok(appGradle.includes('ANDROID_VERSION_CODE'), 'app/build.gradle must honor monotonic ANDROID_VERSION_CODE');
assert.ok(appGradle.includes('100 + ciRunNumber'), 'app/build.gradle fallback versionCode must exceed historical baseline');

const workflowYml = fs.readFileSync(path.join(rootDir, '.github/workflows/build-apk.yml'), 'utf-8');
assert.ok(workflowYml.includes('GOOGLE_SERVICES_JSON_BASE64'), 'CI workflow must support GOOGLE_SERVICES_JSON_BASE64');
assert.ok(workflowYml.includes('ANDROID_KEYSTORE_BASE64'), 'CI workflow must support persistent keystore signing');
assert.ok(workflowYml.includes('assembleRelease'), 'CI workflow must build Release APK when keystore is configured');
assert.ok(workflowYml.includes('assembleDebug'), 'CI workflow must keep Debug APK fallback when secrets are absent');
assert.ok(workflowYml.includes('if: always()') && workflowYml.includes('rm -f frontend/android/app/google-services.json'), 'CI workflow must clean up decoded secrets');

const gitignore = fs.readFileSync(path.join(rootDir, '.gitignore'), 'utf-8');
assert.ok(gitignore.includes('frontend/android/app/google-services.json'), '.gitignore must ignore google-services.json');
assert.ok(gitignore.includes('frontend/android/app/kaufpilot-signing.keystore'), '.gitignore must ignore kaufpilot-signing.keystore');
assert.ok(gitignore.includes('*.jks'), '.gitignore must ignore *.jks');

console.log('All pushAndCacheLifecycle tests PASSED!');
