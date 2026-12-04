import assert from 'node:assert';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendDir = path.resolve(__dirname, '../..');
const srcDir = path.join(frontendDir, 'src');

const {
  STORE_APP_REGISTRY,
  getCandidatePackageIdsForStore,
  resolveInstalledMarketApps,
  evaluateCheckoutLaunchBehavior,
  resolveMarketLauncherUiState,
  executeMarketAppLaunch
} = await import('./marketAppRegistry.js');
const { partitionItemsOnCheckout } = await import('./checkoutCompletion.js');

console.log('Testing Android Market App Launcher (Variante A, installed apps only)...');

// 1. All 12 presets mapped cleanly & PAYBACK partner rules
const expectedPresets = [
  'aldi', 'dm', 'edeka', 'kaufland', 'lidl', 'metro',
  'mueller', 'netto', 'penny', 'rewe', 'rossmann', 'selgros'
];
assert.deepStrictEqual(Object.keys(STORE_APP_REGISTRY).sort(), [...expectedPresets].sort());

assert.deepStrictEqual(getCandidatePackageIdsForStore('lidl', 'Lidl Plus'), ['com.lidl.eci.lidlplus']);
assert.deepStrictEqual(getCandidatePackageIdsForStore(null, 'Aldi Süd'), ['de.apptelligence.aldi', 'de.aldi.android']);
assert.deepStrictEqual(getCandidatePackageIdsForStore(null, 'Wochenmarkt'), []);

// 2. Strict Web / PWA / non-Android suppression
assert.deepStrictEqual(
  resolveInstalledMarketApps('lidl', 'Lidl', ['com.lidl.eci.lidlplus'], { isNativeAndroid: false }),
  []
);
const pwaUi = resolveMarketLauncherUiState({
  isNativeAndroid: false,
  installedApps: [{ label: 'Lidl Plus', packageId: 'com.lidl.eci.lidlplus', isPartner: false }],
  items: [{ id: '1', status: 'completed' }]
});
assert.strictEqual(pwaUi.visible, false);
assert.strictEqual(pwaUi.mode, 'hidden');

// 3. Candidate priority & partner resolution on native Android
const aldiBoth = resolveInstalledMarketApps('aldi', 'Aldi Süd', ['de.aldi.android', 'de.apptelligence.aldi'], { isNativeAndroid: true });
assert.deepStrictEqual(aldiBoth, [{ label: 'ALDI SÜD', packageId: 'de.apptelligence.aldi', isPartner: false }]);

const aldiNordOnly = resolveInstalledMarketApps('aldi', 'Aldi', ['de.aldi.android'], { isNativeAndroid: true });
assert.deepStrictEqual(aldiNordOnly, [{ label: 'ALDI Nord', packageId: 'de.aldi.android', isPartner: false }]);

const dmBoth = resolveInstalledMarketApps(null, 'dm Drogerie', ['de.dm.meindm.android', 'de.payback.client.android'], { isNativeAndroid: true });
assert.deepStrictEqual(dmBoth, [
  { label: 'Mein dm', packageId: 'de.dm.meindm.android', isPartner: false },
  { label: 'PAYBACK', packageId: 'de.payback.client.android', isPartner: true }
]);

const nettoPaybackOnly = resolveInstalledMarketApps('netto', 'Netto', ['de.payback.client.android'], { isNativeAndroid: true });
assert.deepStrictEqual(nettoPaybackOnly, [{ label: 'PAYBACK', packageId: 'de.payback.client.android', isPartner: true }]);

const kauflandNone = resolveInstalledMarketApps('kaufland', 'Kaufland', ['com.lidl.eci.lidlplus'], { isNativeAndroid: true });
assert.deepStrictEqual(kauflandNone, []);

// 4. Open items vs auto-complete subtitle & partition protection for unavailable items
const openState = evaluateCheckoutLaunchBehavior([
  { id: '1', status: 'active' },
  { id: '2', status: 'completed' },
  { id: '3', status: 'unavailable' }
]);
assert.strictEqual(openState.shouldCompleteCheckout, false);
assert.strictEqual(openState.subtitle, 'Coupons & Bonus öffnen');

const onlyUnavailableState = evaluateCheckoutLaunchBehavior([
  { id: '3', status: 'unavailable' }
]);
assert.strictEqual(onlyUnavailableState.shouldCompleteCheckout, false);
assert.strictEqual(onlyUnavailableState.subtitle, 'Coupons & Bonus öffnen');

const allCheckedWithUnavailableState = evaluateCheckoutLaunchBehavior([
  { id: '1', status: 'completed' },
  { id: '2', status: 'completed' },
  { id: '3', status: 'unavailable' }
]);
assert.strictEqual(allCheckedWithUnavailableState.shouldCompleteCheckout, true);
assert.strictEqual(allCheckedWithUnavailableState.subtitle, 'Schließt Einkauf ab & öffnet App');

// 5. Execution pipeline: happy path clears ONLY completed items, preserves unavailable items
{
  let items = [
    { id: 'i1', name: 'Milch', status: 'completed' },
    { id: 'i2', name: 'Brot', status: 'completed' },
    { id: 'i3', name: 'Eier', status: 'unavailable' }
  ];
  let launchedPkg = null;

  const res = await executeMarketAppLaunch({
    appEntry: { label: 'Lidl Plus', packageId: 'com.lidl.eci.lidlplus', isPartner: false },
    items,
    isNativeAndroid: true,
    verifyInstalled: async () => true,
    completeCheckout: async () => {
      const snap = [...items];
      const { remainingItems } = partitionItemsOnCheckout(items);
      items = remainingItems;
      return snap;
    },
    launchNativeApp: async (pkg) => {
      launchedPkg = pkg;
      return true;
    },
    rollbackCheckout: async (snap) => {
      items = snap;
    }
  });

  assert.strictEqual(res.ok, true);
  assert.strictEqual(res.completedCheckout, true);
  assert.strictEqual(launchedPkg, 'com.lidl.eci.lidlplus');
  assert.deepStrictEqual(items.map((x) => x.id), ['i3'], 'Only unavailable items must survive auto-checkout');
}

// 6. Failure cases: pre-flight missing OR launch failure preserves ALL items untouched
{
  let items = [
    { id: 'i1', name: 'Milch', status: 'completed' },
    { id: 'i2', name: 'Eier', status: 'unavailable' }
  ];
  let completedCalled = false;

  const notInstalledRes = await executeMarketAppLaunch({
    appEntry: { label: 'Lidl Plus', packageId: 'com.lidl.eci.lidlplus', isPartner: false },
    items,
    isNativeAndroid: true,
    verifyInstalled: async () => false,
    completeCheckout: async () => { completedCalled = true; },
    launchNativeApp: async () => true
  });
  assert.strictEqual(notInstalledRes.ok, false);
  assert.strictEqual(notInstalledRes.removedPackageId, 'com.lidl.eci.lidlplus');
  assert.strictEqual(completedCalled, false);
  assert.strictEqual(items.length, 2);

  let rollbackRan = false;
  const launchFailedRes = await executeMarketAppLaunch({
    appEntry: { label: 'Lidl Plus', packageId: 'com.lidl.eci.lidlplus', isPartner: false },
    items,
    isNativeAndroid: true,
    verifyInstalled: async () => true,
    completeCheckout: async () => {
      const snap = [...items];
      items = partitionItemsOnCheckout(items).remainingItems;
      return snap;
    },
    launchNativeApp: async () => false,
    rollbackCheckout: async (snap) => {
      rollbackRan = true;
      items = snap;
    }
  });
  assert.strictEqual(launchFailedRes.ok, false);
  assert.strictEqual(launchFailedRes.completedCheckout, false);
  assert.strictEqual(rollbackRan, true);
  assert.deepStrictEqual(items.map((x) => x.id), ['i1', 'i2'], 'Failed app launch must keep all items untouched');
}

// 7. Android manifest, native Java plugin & Vue hygiene checks
const manifestXml = fs.readFileSync(path.join(frontendDir, 'android/app/src/main/AndroidManifest.xml'), 'utf-8');
assert.strictEqual(manifestXml.includes('QUERY_ALL_PACKAGES'), false, 'QUERY_ALL_PACKAGES must never be added');
assert.ok(manifestXml.includes('<queries>'));
const expectedManifestPackages = [
  'de.apptelligence.aldi', 'de.aldi.android', 'de.dm.meindm.android', 'de.payback.client.android',
  'de.edeka.genuss', 'com.kaufland.Kaufland', 'com.lidl.eci.lidlplus', 'com.metro.companion',
  'de.metro.app', 'de.mueller.app', 'com.valuephone.netto', 'de.netto.app', 'de.penny.app',
  'de.rewe.app.mobile', 'de.rossmann.app.android', 'de.selgros.app', 'com.transgourmet.selgros'
];
for (const pkg of expectedManifestPackages) {
  assert.ok(manifestXml.includes(`android:name="${pkg}"`), `Manifest <queries> missing ${pkg}`);
}

const pluginJava = fs.readFileSync(
  path.join(frontendDir, 'android/app/src/main/java/com/kaufsync/app/MarketAppLauncherPlugin.java'),
  'utf-8'
);
assert.strictEqual(pluginJava.includes('play.google.com'), false, 'No Play Store web fallback allowed');
assert.strictEqual(pluginJava.includes('market://'), false, 'No market:// URI Play Store redirect allowed');

const mainActivityJava = fs.readFileSync(
  path.join(frontendDir, 'android/app/src/main/java/com/kaufsync/app/MainActivity.java'),
  'utf-8'
);
assert.ok(mainActivityJava.includes('registerPlugin(MarketAppLauncherPlugin.class);'));

const launcherVue = fs.readFileSync(path.join(srcDir, 'components/MarketAppLauncher.vue'), 'utf-8');
assert.strictEqual(/🛒|🎉|🚀|✨|💳/.test(launcherVue), false, 'Launcher UI must contain zero Unicode emojis');
assert.strictEqual(launcherVue.includes('backdrop-filter'), false, 'Launcher UI must contain zero nested backdrop-filter rules');

const loyaltyModalVue = fs.readFileSync(path.join(srcDir, 'components/LoyaltyCardModal.vue'), 'utf-8');
assert.ok(loyaltyModalVue.includes('<MarketAppLauncher'));
assert.ok(loyaltyModalVue.indexOf('wallet-deck-viewport') < loyaltyModalVue.indexOf('wallet-launcher-section'));

const listViewVue = fs.readFileSync(path.join(srcDir, 'views/ListView.vue'), 'utf-8');
assert.ok(listViewVue.includes('App konnte nicht geöffnet werden'));
assert.ok(listViewVue.includes('isNativeAndroidPlatform'));

console.log('All marketAppRegistry & Android launcher tests PASSED!');
