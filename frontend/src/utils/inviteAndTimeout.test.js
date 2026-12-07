import assert from 'node:assert';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendDir = path.resolve(__dirname, '../..');
const rootDir = path.resolve(frontendDir, '..');
const srcDir = path.join(frontendDir, 'src');

const { DEFAULT_REQUEST_TIMEOUT_MS, RECIPE_PARSE_TIMEOUT_MS, fetchWithTimeout, RequestTimeoutError } = await import('./httpClient.js');
const { extractInviteCodeFromInput } = await import('./inviteService.js');

console.log('Testing httpClient timeouts, inviteService parsing, confirmation modal, and Android App Links...');

// 1. fetchWithTimeout cleanly aborts stalled requests within bounded timeout
{
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (_url, opts) => new Promise((_resolve, reject) => {
    opts.signal.addEventListener('abort', () => {
      const err = new Error('Aborted');
      err.name = 'AbortError';
      reject(err);
    });
  });

  let caught = null;
  try {
    await fetchWithTimeout('https://example.test/api/lists', {}, 40);
  } catch (err) {
    caught = err;
  } finally {
    globalThis.fetch = originalFetch;
  }

  assert.ok(caught instanceof RequestTimeoutError, 'Must throw RequestTimeoutError on timeout');
  assert.strictEqual(caught.isTimeout, true);
  assert.ok(caught.message.includes('Zeitüberschreitung'));
}

// 1b. RecipeImportModal keeps default 11s timeout intact while giving /api/recipes/parse a 20s timeout
{
  assert.strictEqual(DEFAULT_REQUEST_TIMEOUT_MS, 11000);
  assert.strictEqual(RECIPE_PARSE_TIMEOUT_MS, 20000);
  const recipeModalSrc = fs.readFileSync(path.join(srcDir, 'components/RecipeImportModal.vue'), 'utf-8');
  assert.ok(recipeModalSrc.includes('RECIPE_PARSE_TIMEOUT_MS'), 'RecipeImportModal must use RECIPE_PARSE_TIMEOUT_MS');
  assert.ok(recipeModalSrc.includes('fetchWithTimeout'), 'RecipeImportModal must call fetchWithTimeout for /api/recipes/parse');
  assert.strictEqual(recipeModalSrc.includes('11500'), false, 'RecipeImportModal must not hardcode 11500ms abort timeout');
}

// 2. extractInviteCodeFromInput handles invite URLs and preserves read-only /s/ links
assert.strictEqual(extractInviteCodeFromInput('https://einkaufsliste.kotrini.de/join?code=abc123'), 'ABC123');
assert.strictEqual(extractInviteCodeFromInput('/join?code=XyZ987'), 'XYZ987');
assert.strictEqual(extractInviteCodeFromInput('https://einkaufsliste.kotrini.de/invite/k9m2p1'), 'K9M2P1');
assert.strictEqual(extractInviteCodeFromInput('https://einkaufsliste.kotrini.de/lists/invite/q7w8e9'), 'Q7W8E9');
assert.strictEqual(extractInviteCodeFromInput('https://einkaufsliste.kotrini.de/s/readonlytoken123456'), null);

// 3. No silent auto-join remains in Login.vue or Dashboard.vue
const loginSrc = fs.readFileSync(path.join(srcDir, 'views/Login.vue'), 'utf-8');
assert.strictEqual(loginSrc.includes('/api/lists/join'), false, 'Login.vue must never silently auto-join');
assert.ok(loginSrc.includes('Melde dich an, um der eingeladenen Liste beizutreten'), 'Login.vue must show invite sign-in prompt');

const dashboardSrc = fs.readFileSync(path.join(srcDir, 'views/Dashboard.vue'), 'utf-8');
assert.strictEqual(dashboardSrc.includes('/api/lists/join'), false, 'Dashboard.vue must delegate join to InviteConfirmModal');
assert.ok(dashboardSrc.includes('InviteConfirmModal'), 'Dashboard.vue must render InviteConfirmModal');
assert.ok(dashboardSrc.includes('!isOnline || isCreatingList'), 'Create presets and buttons must lock while creating');
assert.ok(dashboardSrc.includes('fetchWithTimeout'), 'Dashboard write mutations must use bounded timeouts');
assert.ok(dashboardSrc.includes('upsertLocalList'), 'Dashboard create must persist single list quickly without full-DB block');
assert.ok(dashboardSrc.includes('removeIncomingJoinRequest'), 'Dashboard approve/reject must update inbox optimistically');

// 4. InviteConfirmModal contract, Android WebView zero-nested-blur, zero emojis
const modalSrc = fs.readFileSync(path.join(srcDir, 'components/InviteConfirmModal.vue'), 'utf-8');
for (const expectedText of [
  'Einladung zur Einkaufsliste',
  'Um dieser Liste beizutreten, musst du zunächst eine Freigabe anfordern',
  'Freigabe anfordern',
  'Wird angefragt...',
  'Abbrechen',
  'Anfrage gesendet',
  'Zu meinen Listen',
  'Liste öffnen',
  'Dieser Einladungslink ist ungültig oder abgelaufen.'
]) {
  assert.ok(modalSrc.includes(expectedText), `InviteConfirmModal must contain "${expectedText}"`);
}
assert.strictEqual(/backdrop-filter/.test(modalSrc), false, 'InviteConfirmModal must avoid nested backdrop-filter');
assert.strictEqual(/🛒|🎉|⚠️|✅/.test(modalSrc), false, 'InviteConfirmModal must not use Unicode emojis');

const styleSrc = fs.readFileSync(path.join(srcDir, 'style.css'), 'utf-8');
const scrimBlock = styleSrc.match(/\.ks-sheet-scrim,\s*\.ks-dialog-scrim\s*\{[^}]*\}/)?.[0] || '';
assert.strictEqual(scrimBlock.includes('backdrop-filter'), false, 'Scrim behind sheets/dialogs must not apply backdrop-filter');

// 5. Android App Links, cold/warm deep links & CI deterministic signing fallback
const manifestXml = fs.readFileSync(path.join(frontendDir, 'android/app/src/main/AndroidManifest.xml'), 'utf-8');
assert.ok(manifestXml.includes('android:autoVerify="true"'), 'AndroidManifest must declare autoVerify="true" App Links');
assert.ok(manifestXml.includes('android:host="einkaufsliste.kotrini.de"'));
assert.ok(manifestXml.includes('android:pathPrefix="/join"'));
assert.ok(manifestXml.includes('android:pathPrefix="/invite"'));
assert.ok(manifestXml.includes('android:pathPrefix="/lists/invite"'));

const appVue = fs.readFileSync(path.join(srcDir, 'App.vue'), 'utf-8');
assert.ok(appVue.includes('getLaunchUrl'), 'App.vue must handle cold-start Android App Link launch URLs');
assert.ok(appVue.includes('appUrlOpen'), 'App.vue must handle warm-resume Android App Links');

const routerSrc = fs.readFileSync(path.join(srcDir, 'router.js'), 'utf-8');
assert.ok(routerSrc.includes("path: '/join'") && routerSrc.includes("path: '/invite/:token'") && routerSrc.includes("path: '/lists/invite/:token'"));

const workflowYml = fs.readFileSync(path.join(rootDir, '.github/workflows/build-apk.yml'), 'utf-8');
assert.ok(workflowYml.includes('ANDROID_KEYSTORE_BASE64'), 'CI must support persistent keystore secret');
assert.ok(workflowYml.includes('falling back to repository debug keystore'), 'CI must fall back cleanly to repository debug keystore');

console.log('All invite, App Links, timeout, and UI hardening tests PASSED!');
