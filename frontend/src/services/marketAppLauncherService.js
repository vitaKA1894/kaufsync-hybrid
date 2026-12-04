import { Capacitor, registerPlugin } from '@capacitor/core';
import { getCandidatePackageIdsForStore } from '../utils/marketAppRegistry.js';

const MarketAppLauncher = registerPlugin('MarketAppLauncher');

export function isNativeAndroidPlatform() {
  try {
    return Capacitor.isNativePlatform() && Capacitor.getPlatform() === 'android';
  } catch {
    return false;
  }
}

export async function probeInstalledMarketApps(storePreset = null, listName = null) {
  if (!isNativeAndroidPlatform()) return [];
  const packageIds = getCandidatePackageIdsForStore(storePreset, listName);
  if (packageIds.length === 0) return [];
  try {
    const res = await MarketAppLauncher.getInstalledApps({ packageIds });
    return Array.isArray(res?.installed) ? res.installed : [];
  } catch {
    return [];
  }
}

export async function verifySingleMarketAppInstalled(packageId) {
  if (!isNativeAndroidPlatform() || !packageId) return false;
  try {
    const res = await MarketAppLauncher.getInstalledApps({ packageIds: [packageId] });
    return Array.isArray(res?.installed) && res.installed.includes(packageId);
  } catch {
    return false;
  }
}

export async function launchNativeMarketApp(packageId) {
  if (!isNativeAndroidPlatform() || !packageId) return false;
  try {
    const res = await MarketAppLauncher.launchApp({ packageId });
    return Boolean(res?.launched);
  } catch {
    return false;
  }
}
