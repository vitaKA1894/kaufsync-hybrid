import { Capacitor, registerPlugin } from '@capacitor/core';
import { apiUrl, getApiBaseUrl } from '../config/api';
import { tryClaimNotificationDelivery } from './inboxService';

const KaufpilotPush = Capacitor.isNativePlatform() ? registerPlugin('KaufpilotPush') : null;
const FCM_TOKEN_STORAGE_KEY = 'ks_fcm_token';
const DEFAULT_NATIVE_API_BASE = 'https://einkaufsliste.kotrini.de';

function urlBase64ToUint8Array(base64String) {
  const padding = '='.repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
  const rawData = window.atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; ++i) {
    outputArray[i] = rawData.charCodeAt(i);
  }
  return outputArray;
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

export async function unregisterPushOnLogout({ skipServerDelete = false } = {}) {
  const authToken = getValidAuthToken();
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

export async function requestNotificationPermission() {
  let granted = false;

  if (Capacitor.isNativePlatform() && KaufpilotPush) {
    try {
      const res = await KaufpilotPush.requestPermission();
      granted = Boolean(res?.granted || res?.receive === 'granted');
      if (granted) {
        await setupNotificationChannels();
        await syncNativePushRegistration({ enabled: true });
      }
    } catch (e) {
      console.error('Error requesting native notification permission:', e);
    }
    return granted;
  }

  if (typeof window !== 'undefined' && 'Notification' in window) {
    const res = await Notification.requestPermission();
    granted = res === 'granted';
  }

  if (granted) {
    await registerWebPushSubscription().catch(err => {
      console.warn('Web push subscription failed or not supported in this context:', err);
    });
  }

  return granted;
}

export async function registerWebPushSubscription() {
  if (Capacitor.isNativePlatform()) return null;
  if (!('serviceWorker' in navigator) || !('PushManager' in window)) {
    return null;
  }

  const token = getValidAuthToken();
  if (!token) return null;

  try {
    const pubKeyRes = await fetch(apiUrl('/api/push/public-key'));
    if (!pubKeyRes.ok) return null;
    const { public_key } = await pubKeyRes.json();
    if (!public_key) return null;

    const registration = await navigator.serviceWorker.ready;
    const convertedKey = urlBase64ToUint8Array(public_key);

    const subscription = await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: convertedKey
    });

    const subData = JSON.parse(JSON.stringify(subscription));

    await fetch(apiUrl('/api/push/subscribe'), {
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

    return subscription;
  } catch (err) {
    console.warn('registerWebPushSubscription error:', err);
    return null;
  }
}

/**
 * Single delivery owner per platform with strict notification_id deduplication.
 * Native Android deliveries are handled exclusively by KaufpilotFirebaseMessagingService -> KaufpilotNotificationHelper;
 * this function only dispatches Web/PWA fallback notifications.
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

  try {
    if (Capacitor.isNativePlatform()) {
      await setupNotificationChannels();
      await syncNativePushRegistration();
      return;
    }
    const status = await getNotificationPermissionStatus();
    if (status === 'granted') {
      await registerWebPushSubscription();
    }
  } catch (err) {
    console.warn('ensurePushSubscription error:', err);
  }
}

let listenersRegistered = false;

export function setupNotificationListeners(_router) {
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
  }
}

export async function triggerTestNotification({
  title = 'Kaufpilot Test',
  body = 'Benachrichtigungen funktionieren einwandfrei!'
} = {}) {
  const result = {
    triggered: false,
    subscriptionsCount: 0,
    fcmTokensCount: 0,
    permissionStatus: await getNotificationPermissionStatus()
  };
  const token = getValidAuthToken();
  if (!token) return result;

  if (Capacitor.isNativePlatform()) {
    await ensurePushSubscription();
    result.permissionStatus = await getNotificationPermissionStatus();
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
      const notifId = data?.notification_id || null;
      result.triggered = true;
      result.subscriptionsCount = data?.subscriptions_count ?? 0;
      result.fcmTokensCount = data?.fcm_tokens_count ?? 0;

      // On Web/PWA without an active Web Push subscription, display a deduplicated local fallback
      if (!Capacitor.isNativePlatform() && result.subscriptionsCount === 0) {
        await showIncomingNotification({ notificationId: notifId, title, body, url: '/' });
      }
    }
  } catch (e) {
    console.warn('Backend push test error:', e);
  }

  return result;
}
