import { Capacitor, registerPlugin } from '@capacitor/core';
import { apiUrl, getApiBaseUrl } from '../config/api.js';
import { tryClaimNotificationDelivery } from './inboxService.js';

const KaufpilotPush = Capacitor.isNativePlatform() ? registerPlugin('KaufpilotPush') : null;
const FCM_TOKEN_STORAGE_KEY = 'ks_fcm_token';
const WEB_PUSH_ENDPOINT_STORAGE_KEY = 'ks_web_push_endpoint';
const DEFAULT_NATIVE_API_BASE = 'https://einkaufsliste.kotrini.de';

export function urlBase64ToUint8Array(base64String) {
  const clean = String(base64String || '').trim();
  const padding = '='.repeat((4 - (clean.length % 4)) % 4);
  const base64 = (clean + padding).replace(/-/g, '+').replace(/_/g, '/');
  const rawData = window.atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; ++i) {
    outputArray[i] = rawData.charCodeAt(i);
  }
  return outputArray;
}

export function uint8ArraysEqual(a, b) {
  if (!a || !b || a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) {
    if (a[i] !== b[i]) return false;
  }
  return true;
}

function getValidAuthToken() {
  if (typeof localStorage === 'undefined') return '';
  const token = (localStorage.getItem('token') || '').trim();
  if (!token || token === 'undefined' || token === 'null') return '';
  return token;
}

function getStoredUserObject() {
  if (typeof localStorage === 'undefined') return null;
  const raw = localStorage.getItem('user') || localStorage.getItem('cachedUser');
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

export function isWebPushSupported() {
  if (Capacitor.isNativePlatform()) return false;
  if (typeof window === 'undefined' || typeof navigator === 'undefined') return false;
  return Boolean(
    window.isSecureContext !== false &&
    'Notification' in window &&
    'serviceWorker' in navigator &&
    'PushManager' in window
  );
}

async function getReadyServiceWorkerRegistration(timeoutMs = 5000) {
  if (typeof navigator === 'undefined' || !('serviceWorker' in navigator)) return null;
  try {
    let reg = await navigator.serviceWorker.getRegistration();
    if (!reg) {
      reg = await navigator.serviceWorker.register('/sw.js').catch(() => null);
    }
    const readyPromise = navigator.serviceWorker.ready;
    const timeoutPromise = new Promise((resolve) => setTimeout(() => resolve(reg || null), timeoutMs));
    return await Promise.race([readyPromise, timeoutPromise]);
  } catch {
    return null;
  }
}

export async function setupNotificationChannels() {
  if (Capacitor.isNativePlatform() && KaufpilotPush) {
    try {
      await KaufpilotPush.setupChannel();
    } catch (e) {
      console.warn('Could not create notification channel:', e);
    }
  }
}

export async function getNotificationPermissionStatus() {
  if (Capacitor.isNativePlatform() && KaufpilotPush) {
    try {
      const res = await KaufpilotPush.checkPermission();
      if (res?.granted || res?.receive === 'granted') return 'granted';
      if (res?.receive === 'denied') return 'denied';
      return 'prompt';
    } catch (e) {
      console.warn('Error checking native notification permissions:', e);
      return 'prompt';
    }
  }

  if (typeof window !== 'undefined' && 'Notification' in window) {
    if (Notification.permission === 'granted') return 'granted';
    if (Notification.permission === 'denied') return 'denied';
    return 'prompt';
  }

  return 'denied';
}

export async function registerNativeFcmToken(fcmToken) {
  const cleanFcm = (fcmToken || '').trim();
  const authToken = getValidAuthToken();
  if (!cleanFcm || !authToken) return false;

  try {
    const res = await fetch(apiUrl('/api/push/fcm/register'), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${authToken}`
      },
      body: JSON.stringify({
        token: cleanFcm,
        platform: 'android'
      })
    });
    if (res.ok) {
      try {
        localStorage.setItem(FCM_TOKEN_STORAGE_KEY, cleanFcm);
      } catch {}
      return true;
    }
  } catch (err) {
    console.warn('registerNativeFcmToken error:', err);
  }
  return false;
}

export async function unsubscribeWebPush({ skipServerDelete = false } = {}) {
  if (Capacitor.isNativePlatform()) return { ok: false, deleted: 0 };
  const authToken = getValidAuthToken();
  let endpoint = '';
  try {
    endpoint = (localStorage.getItem(WEB_PUSH_ENDPOINT_STORAGE_KEY) || '').trim();
  } catch {}

  try {
    const reg = await getReadyServiceWorkerRegistration(3000);
    if (reg?.pushManager) {
      const existingSub = await reg.pushManager.getSubscription();
      if (existingSub) {
        if (existingSub.endpoint) {
          endpoint = existingSub.endpoint;
        }
        await existingSub.unsubscribe().catch(() => {});
      }
    }
  } catch (err) {
    console.warn('unsubscribeWebPush local error:', err);
  }

  let deleted = 0;
  if (!skipServerDelete && authToken && endpoint) {
    try {
      const res = await fetch(apiUrl(`/api/push/unsubscribe?endpoint=${encodeURIComponent(endpoint)}`), {
        method: 'DELETE',
        headers: {
          Authorization: `Bearer ${authToken}`
        }
      });
      if (res.ok) {
        const body = await res.json().catch(() => ({}));
        deleted = body?.deleted || 0;
      }
    } catch (err) {
      console.warn('unsubscribeWebPush server error:', err);
    }
  }

  try {
    localStorage.removeItem(WEB_PUSH_ENDPOINT_STORAGE_KEY);
  } catch {}

  return { ok: true, deleted, endpoint };
}

export async function unregisterPushOnLogout({ skipServerDelete = false } = {}) {
  const authToken = getValidAuthToken();
  if (!Capacitor.isNativePlatform()) {
    await unsubscribeWebPush({ skipServerDelete });
    return;
  }

  let cachedFcm = '';
  try {
    cachedFcm = (localStorage.getItem(FCM_TOKEN_STORAGE_KEY) || '').trim();
  } catch {}

  if (!skipServerDelete && authToken && Capacitor.isNativePlatform()) {
    try {
      const suffix = cachedFcm ? `?token=${encodeURIComponent(cachedFcm)}` : '';
      await fetch(apiUrl(`/api/push/fcm/unregister${suffix}`), {
        method: 'DELETE',
        headers: {
          Authorization: `Bearer ${authToken}`
        }
      });
    } catch (err) {
      console.warn('unregisterPushOnLogout network error:', err);
    }
  }

  try {
    localStorage.removeItem(FCM_TOKEN_STORAGE_KEY);
  } catch {}

  if (Capacitor.isNativePlatform() && KaufpilotPush) {
    try {
      await KaufpilotPush.clearPushState();
    } catch (err) {
      console.warn('clearPushState error:', err);
    }
  }
}

export async function syncNativePushRegistration({ enabled } = {}) {
  if (!Capacitor.isNativePlatform() || !KaufpilotPush) {
    return { synced: false, permissionStatus: await getNotificationPermissionStatus(), fcmConfigured: false, hasFcmToken: false };
  }

  const authToken = getValidAuthToken();
  const user = getStoredUserObject();
  const effectiveEnabled = typeof enabled === 'boolean'
    ? enabled
    : (user?.settings_push_async_events !== false);

  if (!authToken || !effectiveEnabled) {
    await unregisterPushOnLogout({ skipServerDelete: !authToken });
    return {
      synced: false,
      permissionStatus: await getNotificationPermissionStatus(),
      fcmConfigured: false,
      hasFcmToken: false
    };
  }

  try {
    const apiBaseUrl = getApiBaseUrl() || DEFAULT_NATIVE_API_BASE;
    await KaufpilotPush.syncPushState({
      authToken,
      apiBaseUrl,
      userId: String(user?.id || ''),
      enabled: true
    });
  } catch (e) {
    console.warn('syncPushState error:', e);
  }

  const permissionStatus = await getNotificationPermissionStatus();
  if (permissionStatus !== 'granted') {
    return { synced: true, permissionStatus, fcmConfigured: false, hasFcmToken: false };
  }

  try {
    const tokenRes = await KaufpilotPush.getFcmToken();
    const fcmToken = (tokenRes?.token || '').trim();
    const fcmConfigured = Boolean(tokenRes?.configured);
    let hasFcmToken = false;
    if (fcmToken) {
      hasFcmToken = await registerNativeFcmToken(fcmToken);
    }
    return {
      synced: true,
      permissionStatus,
      fcmConfigured,
      hasFcmToken
    };
  } catch (e) {
    console.warn('getFcmToken error:', e);
    return { synced: true, permissionStatus, fcmConfigured: false, hasFcmToken: false };
  }
}

export async function registerWebPushSubscription({ returnDetails = false } = {}) {
  const fail = (reason) => (returnDetails ? { ok: false, reason, subscription: null } : null);

  if (Capacitor.isNativePlatform()) return fail('native');
  if (!isWebPushSupported()) return fail('unsupported');

  if (Notification.permission === 'denied') return fail('denied');
  if (Notification.permission !== 'granted') return fail('not_granted');

  const token = getValidAuthToken();
  if (!token) return fail('unauthenticated');

  try {
    const pubKeyRes = await fetch(apiUrl('/api/push/public-key'));
    if (!pubKeyRes.ok) return fail('vapid_fetch_failed');
    const { public_key } = await pubKeyRes.json();
    if (!public_key) return fail('missing_vapid');

    const registration = await getReadyServiceWorkerRegistration(5000);
    if (!registration?.pushManager) return fail('no_service_worker');

    const convertedKey = urlBase64ToUint8Array(public_key);
    let subscription = await registration.pushManager.getSubscription();

    // Unsubscribe cleanly if existing subscription was created with a rotated/old VAPID key
    if (subscription) {
      const existingRawKey = subscription.options?.applicationServerKey;
      const existingKeyBytes = existingRawKey ? new Uint8Array(existingRawKey) : null;
      if (!existingKeyBytes || !uint8ArraysEqual(existingKeyBytes, convertedKey)) {
        await subscription.unsubscribe().catch(() => {});
        subscription = null;
      }
    }

    if (!subscription) {
      subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: convertedKey
      });
    }

    const subData = JSON.parse(JSON.stringify(subscription));
    if (!subData?.endpoint) return fail('invalid_subscription');

    const regRes = await fetch(apiUrl('/api/push/subscribe'), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`
      },
      body: JSON.stringify({
        endpoint: subData.endpoint,
        p256dh: subData.keys?.p256dh || '',
        auth: subData.keys?.auth || ''
      })
    });
    if (!regRes.ok) return fail('backend_register_failed');

    try {
      localStorage.setItem(WEB_PUSH_ENDPOINT_STORAGE_KEY, subData.endpoint);
    } catch {}

    return returnDetails
      ? { ok: true, reason: null, subscription, endpoint: subData.endpoint }
      : subscription;
  } catch (err) {
    console.warn('registerWebPushSubscription error:', err);
    return fail(err?.name === 'NotAllowedError' ? 'denied' : 'subscribe_error');
  }
}

export async function requestNotificationPermissionDetailed() {
  if (Capacitor.isNativePlatform() && KaufpilotPush) {
    try {
      const res = await KaufpilotPush.requestPermission();
      const granted = Boolean(res?.granted || res?.receive === 'granted');
      if (granted) {
        await setupNotificationChannels();
        await syncNativePushRegistration({ enabled: true });
        return { granted: true, status: 'granted', supported: true, subscribed: true, reason: null };
      }
      return {
        granted: false,
        status: res?.receive === 'denied' ? 'denied' : 'prompt',
        supported: true,
        subscribed: false,
        reason: res?.receive === 'denied' ? 'denied' : 'dismissed'
      };
    } catch (e) {
      console.error('Error requesting native notification permission:', e);
      return { granted: false, status: 'denied', supported: true, subscribed: false, reason: 'error' };
    }
  }

  if (!isWebPushSupported()) {
    return { granted: false, status: 'unsupported', supported: false, subscribed: false, reason: 'unsupported' };
  }

  let permission = Notification.permission;
  if (permission !== 'granted') {
    permission = await Notification.requestPermission();
  }
  const granted = permission === 'granted';
  if (!granted) {
    return {
      granted: false,
      status: permission === 'denied' ? 'denied' : 'prompt',
      supported: true,
      subscribed: false,
      reason: permission === 'denied' ? 'denied' : 'dismissed'
    };
  }

  const subRes = await registerWebPushSubscription({ returnDetails: true });
  return {
    granted: true,
    status: 'granted',
    supported: true,
    subscribed: Boolean(subRes?.ok),
    reason: subRes?.ok ? null : (subRes?.reason || 'subscribe_error')
  };
}

export async function requestNotificationPermission() {
  const details = await requestNotificationPermissionDetailed();
  return details.granted;
}

/**
 * Single delivery owner per platform with strict notification_id deduplication.
 * Native Android deliveries are handled exclusively by KaufpilotFirebaseMessagingService -> KaufpilotNotificationHelper;
 * Web/PWA background deliveries are handled by sw.js Web Push.
 */
export async function showIncomingNotification({
  notificationId = null,
  title = 'Kaufpilot',
  body = '',
  url = '/'
} = {}) {
  if (notificationId && !tryClaimNotificationDelivery(notificationId)) {
    return false;
  }

  if (Capacitor.isNativePlatform()) {
    return false;
  }

  if (typeof window !== 'undefined' && 'Notification' in window && Notification.permission === 'granted') {
    try {
      const tag = notificationId ? `ks-notif-${String(notificationId)}` : undefined;
      if ('serviceWorker' in navigator) {
        const reg = await navigator.serviceWorker.ready;
        await reg.showNotification(title, {
          body,
          icon: '/kaufsync-icon-any-192.png',
          badge: '/kaufsync-badge-96.png',
          tag,
          renotify: false,
          data: { url, notificationId }
        });
        return true;
      } else {
        const n = new Notification(title, {
          body,
          icon: '/kaufsync-icon-any-192.png',
          tag
        });
        if (url) {
          n.onclick = () => {
            window.focus();
            if (window.location.pathname !== url) {
              window.location.href = url;
            }
          };
        }
        return true;
      }
    } catch (e) {
      console.warn('Could not show web notification:', e);
    }
  }

  return false;
}

export async function ensurePushSubscription() {
  const token = getValidAuthToken();
  if (!token) {
    if (Capacitor.isNativePlatform() && KaufpilotPush) {
      await KaufpilotPush.clearPushState().catch(() => {});
    }
    return;
  }

  const user = getStoredUserObject();
  const pushEnabled = user?.settings_push_async_events !== false;

  try {
    if (Capacitor.isNativePlatform()) {
      await setupNotificationChannels();
      await syncNativePushRegistration();
      return;
    }

    if (!isWebPushSupported()) return;

    if (!pushEnabled) {
      await unsubscribeWebPush();
      return;
    }

    const status = await getNotificationPermissionStatus();
    if (status === 'granted') {
      await registerWebPushSubscription({ returnDetails: true });
    }
  } catch (err) {
    console.warn('ensurePushSubscription error:', err);
  }
}

let listenersRegistered = false;

export function setupNotificationListeners(router) {
  if (listenersRegistered) return;
  listenersRegistered = true;

  if (Capacitor.isNativePlatform() && KaufpilotPush) {
    try {
      KaufpilotPush.addListener('fcmTokenRefreshed', (data) => {
        if (data?.token) {
          registerNativeFcmToken(data.token).catch(() => {});
        }
      });
    } catch (err) {
      console.warn('Error setting up KaufpilotPush listeners:', err);
    }
    return;
  }

  if (typeof navigator !== 'undefined' && 'serviceWorker' in navigator) {
    try {
      navigator.serviceWorker.addEventListener('message', (event) => {
        const msg = event?.data;
        if (!msg || typeof msg !== 'object') return;
        if (msg.type === 'KP_NOTIFICATION_CLICK' && typeof msg.url === 'string' && router) {
          router.push(msg.url).catch(() => {});
        } else if (msg.type === 'KP_PUSH_SUBSCRIPTION_CHANGED') {
          ensurePushSubscription().catch(() => {});
        }
      });
    } catch (err) {
      console.warn('Error setting up SW message listener:', err);
    }
  }
}

export async function triggerTestNotification() {
  const result = {
    triggered: false,
    unsupported: false,
    subscribeError: null,
    subscriptionsCount: 0,
    webPushSent: 0,
    webPushFailed: 0,
    vapidConfigured: true,
    fcmTokensCount: 0,
    permissionStatus: await getNotificationPermissionStatus()
  };
  const token = getValidAuthToken();
  if (!token) return result;

  if (Capacitor.isNativePlatform()) {
    await ensurePushSubscription();
    result.permissionStatus = await getNotificationPermissionStatus();
  } else {
    if (!isWebPushSupported()) {
      result.unsupported = true;
      result.permissionStatus = 'unsupported';
      return result;
    }
    if (result.permissionStatus !== 'granted') {
      return result;
    }
    const subRes = await registerWebPushSubscription({ returnDetails: true });
    if (!subRes?.ok) {
      result.subscribeError = subRes?.reason || 'subscribe_error';
      return result;
    }
  }

  try {
    const res = await fetch(apiUrl('/api/push/test'), {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${token}`
      }
    });
    if (res.ok) {
      const data = await res.json();
      result.triggered = true;
      result.subscriptionsCount = data?.subscriptions_count ?? 0;
      result.webPushSent = data?.web_push_sent ?? 0;
      result.webPushFailed = data?.web_push_failed ?? 0;
      result.vapidConfigured = data?.vapid_configured ?? true;
      result.fcmTokensCount = data?.fcm_tokens_count ?? 0;
    }
  } catch (e) {
    console.warn('Backend push test error:', e);
  }

  return result;
}
