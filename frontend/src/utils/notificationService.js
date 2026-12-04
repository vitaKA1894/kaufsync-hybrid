import { Capacitor } from '@capacitor/core';
import { LocalNotifications } from '@capacitor/local-notifications';
import { apiUrl } from '../config/api';
import { tryClaimNotificationDelivery } from './inboxService';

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

export async function setupNotificationChannels() {
  if (Capacitor.isNativePlatform()) {
    try {
      await LocalNotifications.createChannel({
        id: 'kaufsync_alerts_channel',
        name: 'Kaufpilot Mitteilungen',
        description: 'Benachrichtigungen über neue Artikel, Einkäufe und Listen-Aktivitäten',
        importance: 4, // HIGH
        visibility: 1, // PUBLIC
        vibration: true,
        sound: undefined
      });
    } catch (e) {
      console.warn('Could not create notification channel:', e);
    }
  }
}

export async function getNotificationPermissionStatus() {
  if (Capacitor.isNativePlatform()) {
    try {
      const res = await LocalNotifications.checkPermissions();
      if (res.display === 'granted') return 'granted';
      if (res.display === 'denied') return 'denied';
      return 'prompt';
    } catch (e) {
      console.warn('Error checking local notification permissions:', e);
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

export async function requestNotificationPermission() {
  let granted = false;

  if (Capacitor.isNativePlatform()) {
    try {
      const res = await LocalNotifications.requestPermissions();
      granted = res.display === 'granted';
      if (granted) {
        await setupNotificationChannels();
      }
    } catch (e) {
      console.error('Error requesting LocalNotifications permission:', e);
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

  const token = localStorage.getItem('token');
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
 * Background Android delivery will use FCM in a follow-up step; active native tests use LocalNotifications.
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
    try {
      const perm = await getNotificationPermissionStatus();
      if (perm !== 'granted') return false;
      await setupNotificationChannels();
      const idNum = Math.abs(
        String(notificationId || Date.now())
          .split('')
          .reduce((acc, ch) => ((acc * 31 + ch.charCodeAt(0)) | 0), 17)
      ) || 1;
      await LocalNotifications.schedule({
        notifications: [
          {
            id: idNum,
            title,
            body,
            channelId: 'kaufsync_alerts_channel',
            smallIcon: 'ic_stat_kaufsync',
            iconColor: '#0EA5E9',
            extra: { url, notificationId }
          }
        ]
      });
      return true;
    } catch (e) {
      console.warn('Could not show native notification:', e);
      return false;
    }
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
  const token = localStorage.getItem('token');
  if (!token) return;

  try {
    if (Capacitor.isNativePlatform()) {
      await setupNotificationChannels();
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

export function setupNotificationListeners(router) {
  if (listenersRegistered) return;
  listenersRegistered = true;

  if (Capacitor.isNativePlatform()) {
    try {
      LocalNotifications.addListener('localNotificationActionPerformed', (action) => {
        const url = action.notification?.extra?.url;
        if (url && router) {
          router.push(url);
        }
      });
    } catch (err) {
      console.warn('Error setting up LocalNotifications listener:', err);
    }
  }
}

export async function triggerTestNotification({ title = 'Kaufpilot Test', body = 'Benachrichtigungen funktionieren einwandfrei!' } = {}) {
  let triggered = false;
  const token = localStorage.getItem('token');

  if (token) {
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
        triggered = true;

        // On Android (pending FCM rollout) or Web/PWA without an active push subscription, show a deduplicated OS notification
        if (Capacitor.isNativePlatform() || !data?.subscriptions_count || data.subscriptions_count === 0) {
          await showIncomingNotification({ notificationId: notifId, title, body, url: '/' });
        }
      }
    } catch (e) {
      console.warn('Backend push test error:', e);
    }
  }

  return triggered;
}
