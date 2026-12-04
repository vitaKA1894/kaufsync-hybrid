import { resolveStorePreset } from './categories.js';
import { isItemCompleted, isItemOpenOnly, isItemUnavailable } from './itemTransfer.js';

export const STORE_APP_REGISTRY = {
  aldi: {
    primary: [
      { label: 'ALDI SÜD', packageIds: ['de.apptelligence.aldi'] },
      { label: 'ALDI Nord', packageIds: ['de.aldi.android'] }
    ],
    partner: []
  },
  dm: {
    primary: [{ label: 'Mein dm', packageIds: ['de.dm.meindm.android'] }],
    partner: [{ label: 'PAYBACK', packageIds: ['de.payback.client.android'] }]
  },
  edeka: {
    primary: [{ label: 'EDEKA App', packageIds: ['de.edeka.genuss'] }],
    partner: [{ label: 'PAYBACK', packageIds: ['de.payback.client.android'] }]
  },
  kaufland: {
    primary: [{ label: 'Kaufland App', packageIds: ['com.kaufland.Kaufland'] }],
    partner: []
  },
  lidl: {
    primary: [{ label: 'Lidl Plus', packageIds: ['com.lidl.eci.lidlplus'] }],
    partner: []
  },
  metro: {
    primary: [{ label: 'METRO', packageIds: ['com.metro.companion', 'de.metro.app'] }],
    partner: []
  },
  mueller: {
    primary: [{ label: 'Müller App', packageIds: ['de.mueller.app'] }],
    partner: []
  },
  netto: {
    primary: [{ label: 'Netto-App', packageIds: ['com.valuephone.netto', 'de.netto.app'] }],
    partner: [{ label: 'PAYBACK', packageIds: ['de.payback.client.android'] }]
  },
  penny: {
    primary: [{ label: 'PENNY App', packageIds: ['de.penny.app'] }],
    partner: [{ label: 'PAYBACK', packageIds: ['de.payback.client.android'] }]
  },
  rewe: {
    primary: [{ label: 'REWE App', packageIds: ['de.rewe.app.mobile'] }],
    partner: []
  },
  rossmann: {
    primary: [{ label: 'ROSSMANN App', packageIds: ['de.rossmann.app.android'] }],
    partner: []
  },
  selgros: {
    primary: [{ label: 'Selgros', packageIds: ['de.selgros.app', 'com.transgourmet.selgros'] }],
    partner: []
  }
};

export function resolveStoreAppEntryConfig(storePreset = null, listName = null) {
  const canonicalPreset = resolveStorePreset(storePreset, listName);
  if (!canonicalPreset) return null;
  return STORE_APP_REGISTRY[canonicalPreset] || null;
}

export function getCandidatePackageIdsForStore(storePreset = null, listName = null) {
  const cfg = resolveStoreAppEntryConfig(storePreset, listName);
  if (!cfg) return [];
  const seen = new Set();
  const ids = [];
  for (const group of [cfg.primary || [], cfg.partner || []]) {
    for (const candidate of group) {
      for (const pkg of candidate.packageIds || []) {
        if (pkg && !seen.has(pkg)) {
          seen.add(pkg);
          ids.push(pkg);
        }
      }
    }
  }
  return ids;
}

export function resolveInstalledMarketApps(
  storePreset = null,
  listName = null,
  installedPackageIds = [],
  { isNativeAndroid = true } = {}
) {
  if (!isNativeAndroid) return [];
  const cfg = resolveStoreAppEntryConfig(storePreset, listName);
  if (!cfg) return [];

  const installedSet = new Set(Array.isArray(installedPackageIds) ? installedPackageIds : []);
  if (installedSet.size === 0) return [];

  const resolved = [];

  // Primary: take the first installed & launchable candidate entry and its first installed packageId
  for (const candidate of cfg.primary || []) {
    const matchedPkg = (candidate.packageIds || []).find((pkg) => installedSet.has(pkg));
    if (matchedPkg) {
      resolved.push({
        label: candidate.label,
        packageId: matchedPkg,
        isPartner: false
      });
      break;
    }
  }

  // Partner: include each installed partner app (e.g. PAYBACK)
  for (const partner of cfg.partner || []) {
    const matchedPkg = (partner.packageIds || []).find((pkg) => installedSet.has(pkg));
    if (matchedPkg) {
      resolved.push({
        label: partner.label,
        packageId: matchedPkg,
        isPartner: true
      });
    }
  }

  return resolved;
}

export function evaluateCheckoutLaunchBehavior(items = []) {
  let openRegularCount = 0;
  let completedCount = 0;
  let unavailableCount = 0;

  for (const item of items || []) {
    if (!item || item.is_deleted) continue;
    if (isItemCompleted(item)) {
      completedCount++;
    } else if (isItemUnavailable(item)) {
      unavailableCount++;
    } else if (isItemOpenOnly(item)) {
      openRegularCount++;
    }
  }

  const shouldCompleteCheckout = openRegularCount === 0 && completedCount > 0;
  const subtitle = shouldCompleteCheckout
    ? 'Schließt Einkauf ab & öffnet App'
    : 'Coupons & Bonus öffnen';

  return {
    openRegularCount,
    completedCount,
    unavailableCount,
    hasOpenRegularItems: openRegularCount > 0,
    hasCompletedItems: completedCount > 0,
    shouldCompleteCheckout,
    subtitle
  };
}

export function resolveMarketLauncherUiState({
  isNativeAndroid = false,
  installedApps = [],
  isLaunching = false,
  items = []
} = {}) {
  const safeApps = Array.isArray(installedApps) ? installedApps : [];
  const behavior = evaluateCheckoutLaunchBehavior(items);

  if (!isNativeAndroid || safeApps.length === 0) {
    return {
      visible: false,
      mode: 'hidden',
      apps: [],
      ...behavior
    };
  }

  const mode = isLaunching
    ? 'launching'
    : behavior.shouldCompleteCheckout
      ? 'auto_complete_eligible'
      : 'open_items_remaining';

  return {
    visible: true,
    mode,
    apps: safeApps,
    ...behavior
  };
}

/**
 * Pure orchestrator ensuring:
 * 1. Strictly native Android only.
 * 2. Launchability is verified immediately before clearing completed items.
 * 3. Only completed items are cleared during auto-complete (never unavailable items).
 * 4. If external launch fails (launched === false), checkout is rolled back / preserved untouched.
 */
export async function executeMarketAppLaunch({
  appEntry,
  items = [],
  isNativeAndroid = false,
  verifyInstalled,
  completeCheckout,
  launchNativeApp,
  rollbackCheckout
} = {}) {
  if (!isNativeAndroid || !appEntry?.packageId) {
    return { ok: false, reason: 'not_native_android', completedCheckout: false };
  }

  const stillInstalled = await verifyInstalled(appEntry.packageId);
  if (!stillInstalled) {
    return {
      ok: false,
      reason: 'not_installed',
      removedPackageId: appEntry.packageId,
      completedCheckout: false
    };
  }

  const behavior = evaluateCheckoutLaunchBehavior(items);
  let rollbackToken = null;
  let didComplete = false;

  if (behavior.shouldCompleteCheckout && typeof completeCheckout === 'function') {
    rollbackToken = await completeCheckout();
    didComplete = true;
  }

  const launched = await launchNativeApp(appEntry.packageId);
  if (!launched) {
    if (didComplete && typeof rollbackCheckout === 'function') {
      await rollbackCheckout(rollbackToken);
    }
    return {
      ok: false,
      reason: 'launch_failed',
      removedPackageId: appEntry.packageId,
      completedCheckout: false
    };
  }

  return {
    ok: true,
    completedCheckout: didComplete,
    packageId: appEntry.packageId
  };
}
