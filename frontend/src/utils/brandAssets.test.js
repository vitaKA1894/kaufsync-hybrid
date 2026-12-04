import assert from 'node:assert';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendDir = path.resolve(__dirname, '../..');
const publicDir = path.join(frontendDir, 'public');
const srcDir = path.join(frontendDir, 'src');
const androidResDir = path.join(frontendDir, 'android/app/src/main/res');

console.log('Testing unified Kaufpilot brand assets, manifest, notifications, and Android configs...');

// 1. Verify required brand files in public/
const requiredPublicFiles = [
  'transparent_app_logo_512x512.png',
  'kaufsync-logo.png',
  'kaufsync-icon-any-192.png',
  'kaufsync-icon-any-512.png',
  'kaufsync-icon-maskable-192.png',
  'kaufsync-icon-maskable-512.png',
  'apple-touch-icon-180.png',
  'apple-touch-icon.png',
  'favicon.ico',
  'favicon-16x16.png',
  'favicon-32x32.png',
  'kaufsync-badge-96.png',
  'badge.png'
];
for (const file of requiredPublicFiles) {
  const fullPath = path.join(publicDir, file);
  assert.ok(fs.existsSync(fullPath), `Missing public brand asset: ${file}`);
  assert.ok(fs.statSync(fullPath).size > 0, `Empty public brand asset: ${file}`);
}
assert.strictEqual(fs.existsSync(path.join(publicDir, 'favicon.svg')), false, 'Broken empty favicon.svg must be removed');

// 2. Verify index.html metadata & Midnight-Slate theme
const indexHtml = fs.readFileSync(path.join(frontendDir, 'index.html'), 'utf-8');
assert.ok(indexHtml.includes('<title>Kaufpilot</title>'), 'index.html title must be Kaufpilot');
assert.ok(indexHtml.includes('/favicon-32x32.png?v=2'), 'index.html must reference cache-busted 32x32 favicon');
assert.ok(indexHtml.includes('/kaufsync-icon-any-192.png'), 'index.html must reference transparent 192 icon');
assert.ok(indexHtml.includes('/apple-touch-icon-180.png'), 'index.html must reference opaque apple-touch-icon-180');
assert.ok(indexHtml.includes('name="theme-color" content="#0a0f1a"'), 'index.html must set Midnight-Slate theme-color');
assert.strictEqual(indexHtml.includes('/android-chrome-'), false, 'index.html must not reference legacy android-chrome-* icons');

// 3. Verify vite.config.js strictly separates "any" and "maskable" manifest entries
const viteConfig = fs.readFileSync(path.join(frontendDir, 'vite.config.js'), 'utf-8');
assert.ok(viteConfig.includes("name: 'Kaufpilot'"), 'Manifest name must be Kaufpilot');
assert.ok(viteConfig.includes("short_name: 'Kaufpilot'"), 'Manifest short_name must be Kaufpilot');
assert.strictEqual(/purpose:\s*['"]any maskable['"]/.test(viteConfig), false, 'Manifest must never combine "any maskable"');
assert.ok(viteConfig.includes("theme_color: '#0a0f1a'"), 'Manifest theme_color must be Midnight-Slate');
assert.ok(viteConfig.includes("background_color: '#0a0f1a'"), 'Manifest background_color must be Midnight-Slate');
assert.ok(viteConfig.includes('/kaufsync-icon-any-192.png'), 'Manifest must include transparent 192 any icon');
assert.ok(viteConfig.includes('/kaufsync-icon-any-512.png'), 'Manifest must include transparent 512 any icon');
assert.ok(viteConfig.includes('/kaufsync-icon-maskable-192.png'), 'Manifest must include padded 192 maskable icon');
assert.ok(viteConfig.includes('/kaufsync-icon-maskable-512.png'), 'Manifest must include padded 512 maskable icon');

// 4. Verify Web Push (sw.js + notificationService.js) + native Android notification helper use brand assets cleanly
const swSrc = fs.readFileSync(path.join(srcDir, 'sw.js'), 'utf-8');
assert.ok(swSrc.includes('/kaufsync-icon-any-192.png'), 'sw.js must use transparent KaufSync icon');
assert.ok(swSrc.includes('/kaufsync-badge-96.png'), 'sw.js must use monochrome white KaufSync badge');
assert.strictEqual(swSrc.includes('/android-chrome-'), false, 'sw.js must not reference legacy android-chrome icons');

const notifSrc = fs.readFileSync(path.join(srcDir, 'utils/notificationService.js'), 'utf-8');
assert.strictEqual(notifSrc.includes('@capacitor/local-notifications'), false, 'notificationService must not import @capacitor/local-notifications');
assert.strictEqual(notifSrc.includes("smallIcon: 'ic_launcher'"), false, 'notificationService must not use ic_launcher as smallIcon');
assert.ok(notifSrc.includes('/kaufsync-icon-any-192.png'), 'Web Notification fallback must use transparent KaufSync icon');
assert.ok(notifSrc.includes('/kaufsync-badge-96.png'), 'Web Notification fallback must use monochrome white badge');
assert.ok(notifSrc.includes("title = 'Kaufpilot'"), 'Default notification title must be Kaufpilot');

const helperJava = fs.readFileSync(path.join(frontendDir, 'android/app/src/main/java/com/kaufsync/app/KaufpilotNotificationHelper.java'), 'utf-8');
assert.ok(helperJava.includes('R.drawable.ic_stat_kaufsync'), 'Android helper must use ic_stat_kaufsync as smallIcon');
assert.ok(helperJava.includes('R.drawable.ic_kaufsync_logo'), 'Android helper must use ic_kaufsync_logo as largeIcon');
assert.ok(helperJava.includes('R.color.notification_accent'), 'Android helper must use notification_accent');
assert.strictEqual(fs.existsSync(path.join(frontendDir, 'android/app/src/main/java/com/kaufsync/app/KaufSyncNotificationService.java')), false, 'Foreground notification service must be removed');

// 5. Verify In-App views use transparent /kaufsync-logo.png and zero generic cart SVG
const appVue = fs.readFileSync(path.join(srcDir, 'App.vue'), 'utf-8');
assert.strictEqual(appVue.includes('M3 3h2l.4 2M7 13h10'), false, 'App.vue must not render generic shopping-cart SVG');

const deleteVue = fs.readFileSync(path.join(srcDir, 'views/DeleteAccount.vue'), 'utf-8');
assert.ok(deleteVue.includes('/kaufsync-logo.png'), 'DeleteAccount.vue must render transparent KaufSync logo');
assert.strictEqual(deleteVue.includes('M1 1h4l2.68 13.39'), false, 'DeleteAccount.vue must not render generic shopping-cart SVG');

for (const viewRel of [
  'views/Dashboard.vue',
  'views/ListView.vue',
  'views/PublicListView.vue',
  'views/Login.vue',
  'views/ResetPassword.vue',
  'views/PendingView.vue',
  'views/LockedView.vue'
]) {
  const content = fs.readFileSync(path.join(srcDir, viewRel), 'utf-8');
  assert.ok(content.includes('/kaufsync-logo.png'), `${viewRel} must render transparent /kaufsync-logo.png`);
  assert.strictEqual(content.includes('/android-chrome-'), false, `${viewRel} must not reference legacy /android-chrome-*`);
}

// 6. Verify Native Android resources & widget
for (const density of ['mdpi', 'hdpi', 'xhdpi', 'xxhdpi', 'xxxhdpi']) {
  assert.ok(fs.existsSync(path.join(androidResDir, `mipmap-${density}/ic_launcher_foreground.png`)));
  assert.ok(fs.existsSync(path.join(androidResDir, `mipmap-${density}/ic_launcher.png`)));
  assert.ok(fs.existsSync(path.join(androidResDir, `mipmap-${density}/ic_launcher_round.png`)));
  assert.ok(fs.existsSync(path.join(androidResDir, `drawable-${density}/ic_stat_kaufsync.png`)));
  assert.ok(fs.existsSync(path.join(androidResDir, `drawable-${density}/ic_kaufsync_logo.png`)));
  assert.ok(fs.existsSync(path.join(androidResDir, `drawable-${density}/ic_launcher_monochrome.png`)));
}

assert.strictEqual(fs.existsSync(path.join(androidResDir, 'drawable/ic_widget_store.xml')), false, 'Generic cart ic_widget_store.xml must be removed');
assert.strictEqual(fs.existsSync(path.join(androidResDir, 'drawable-v24/ic_launcher_foreground.xml')), false, 'Legacy Bugdroid foreground must be removed');
assert.strictEqual(fs.existsSync(path.join(androidResDir, 'drawable/ic_launcher_background.xml')), false, 'Legacy teal grid background must be removed');

const widgetXml = fs.readFileSync(path.join(androidResDir, 'layout/widget_kaufsync.xml'), 'utf-8');
assert.ok(widgetXml.includes('@drawable/ic_kaufsync_logo'), 'Widget header must use @drawable/ic_kaufsync_logo');
assert.ok(widgetXml.includes('android:text="Kaufpilot"'), 'Widget header label must be Kaufpilot');

const manifestXml = fs.readFileSync(path.join(frontendDir, 'android/app/src/main/AndroidManifest.xml'), 'utf-8');
assert.ok(manifestXml.includes('com.google.firebase.messaging.default_notification_icon'), 'AndroidManifest must set default notification icon');
assert.ok(manifestXml.includes('@drawable/ic_stat_kaufsync'), 'AndroidManifest must reference @drawable/ic_stat_kaufsync');
assert.ok(manifestXml.includes('@color/notification_accent'), 'AndroidManifest must reference @color/notification_accent');

const bgXml = fs.readFileSync(path.join(androidResDir, 'values/ic_launcher_background.xml'), 'utf-8');
assert.ok(bgXml.includes('#0A0F1A'), 'Adaptive launcher background must be Midnight-Slate #0A0F1A');

const stylesXml = fs.readFileSync(path.join(androidResDir, 'values/styles.xml'), 'utf-8');
assert.ok(stylesXml.includes('windowSplashScreenBackground'), 'Splash theme must define Midnight-Slate windowSplashScreenBackground');

console.log('All brandAssets tests PASSED!');
