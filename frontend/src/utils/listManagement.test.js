import assert from 'node:assert';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendDir = path.resolve(__dirname, '../..');
const rootDir = path.resolve(frontendDir, '..');
const srcDir = path.join(frontendDir, 'src');

console.log('Testing list create/delete hardening and Kaufpilot rebranding...');

// 1. Dashboard create/delete list resilience
const dashboardSrc = fs.readFileSync(path.join(srcDir, 'views/Dashboard.vue'), 'utf-8');
assert.ok(dashboardSrc.includes('isCreatingList'), 'Dashboard must guard list creation against double-submit');
assert.ok(dashboardSrc.includes('isDeletingList'), 'Dashboard must guard list deletion against double-submit');
assert.ok(dashboardSrc.includes('extractErrorDetail'), 'Dashboard must extract backend detail message on failure');
assert.ok(dashboardSrc.includes('upsertLocalList(created)') && dashboardSrc.includes('removeLocalList(deletedListId)'), 'Dashboard must persist list create/delete to Dexie cleanly');
assert.ok(/if \(deleted\) \{\r?\n\s+showDeleteMarketConfirm\.value = false;/.test(dashboardSrc), 'Delete ConfirmModal must remain open until deletion completes');
assert.ok(dashboardSrc.includes('requestDeleteMarket(selectedListForOptions); closeActionSheet();'), 'Options sheet delete must use ConfirmModal');

// 2. Complete Kaufpilot rebranding & Android applicationId
const rebrandChecks = [
  ['frontend/index.html', ['<title>Kaufpilot</title>'], ['<title>KaufSync</title>']],
  ['frontend/vite.config.js', ["name: 'Kaufpilot'", "short_name: 'Kaufpilot'", "title: 'Kaufpilot'"], ["name: 'KaufSync'"]],
  ['frontend/capacitor.config.json', ['"appId": "com.kaufpilot.app"', '"appName": "Kaufpilot"'], ['"appId": "com.kaufsync.app"', '"appName": "KaufSync"']],
  ['frontend/android/app/build.gradle', ['applicationId "com.kaufpilot.app"', 'storeFile file(\'kaufsync.keystore\')'], ['applicationId "com.kaufsync.app"']],
  ['frontend/android/app/src/main/res/values/strings.xml', ['>Kaufpilot<', '>com.kaufpilot.app<', 'Kaufpilot Einkaufsliste'], ['>KaufSync<', '>com.kaufsync.app<', 'KaufSync Einkaufsliste']],
  ['frontend/android/app/src/main/res/xml/shortcuts.xml', ['android:targetPackage="com.kaufpilot.app"'], ['android:targetPackage="com.kaufsync.app"']],
  ['frontend/android/app/src/main/java/com/kaufsync/app/KaufSyncWidgetProvider.java', ['"Bitte in Kaufpilot anmelden"', '"Erste Liste in Kaufpilot erstellen"'], ['"Bitte in KaufSync anmelden"']],
  ['.github/workflows/build-apk.yml', ['Kaufpilot.apk', 'name: Kaufpilot-APK', 'Kaufpilot App '], ['KaufSync.apk', 'name: KaufSync-APK', 'KaufSync App ']],
  ['frontend/src/views/Login.vue', ['<h1>Kaufpilot</h1>', 'alt="Kaufpilot Logo"'], ['<h1>KaufSync</h1>', 'alt="KaufSync Logo"']],
  ['frontend/src/views/DeleteAccount.vue', ['Kaufpilot-Kontos', 'alt="Kaufpilot Logo"'], ['KaufSync-Kontos', 'alt="KaufSync Logo"']],
  ['frontend/src/views/PublicListView.vue', ['>Kaufpilot<', 'alt="Kaufpilot Logo"'], ['>KaufSync<', 'alt="KaufSync Logo"']],
  ['frontend/src/views/ResetPassword.vue', ['>Kaufpilot</h1>', 'alt="Kaufpilot Logo"'], ['>KaufSync</h1>']],
  ['frontend/src/views/Dashboard.vue', ['auf Kaufpilot bei!', 'alt="Kaufpilot Logo"'], ['auf KaufSync bei!', 'https://kaufsync.de']],
  ['frontend/src/views/ListView.vue', ['auf Kaufpilot bei!', 'alt="Kaufpilot Logo"'], ['auf KaufSync bei!']],
  ['frontend/src/views/Profile.vue', ["title: 'Kaufpilot Test'"], ["title: 'KaufSync Test'"]],
  ['frontend/src/views/AdminView.vue', ['Kaufpilot Passwort-Reset-Link', 'Kaufpilot Katalog-Lücken'], ['KaufSync Passwort-Reset-Link']],
  ['frontend/src/sw.js', ["'Kaufpilot'"], ["'KaufSync'"]],
  ['backend/main.py', ['title="Kaufpilot API"', 'Kaufpilot Backend läuft!', 'title="Kaufpilot Test"'], ['title="KaufSync API"', 'KaufSync Backend läuft!']]
];

for (const [relPath, mustHave, mustNotHave] of rebrandChecks) {
  const content = fs.readFileSync(path.join(rootDir, relPath), 'utf-8');
  for (const needle of mustHave) {
    assert.ok(content.includes(needle), `${relPath} must include ${needle}`);
  }
  for (const forbidden of mustNotHave) {
    assert.strictEqual(content.includes(forbidden), false, `${relPath} must not include legacy ${forbidden}`);
  }
}

// 3. Preserved infrastructure
const apiJs = fs.readFileSync(path.join(srcDir, 'config/api.js'), 'utf-8');
assert.ok(apiJs.includes('https://einkaufsliste.kotrini.de'), 'Production backend URL must remain intact');

const dbJs = fs.readFileSync(path.join(srcDir, 'db/index.js'), 'utf-8');
assert.ok(dbJs.includes("new Dexie('KaufSyncDB')"), 'Offline Dexie DB name must be preserved');

console.log('All listManagement & rebranding tests PASSED!');
