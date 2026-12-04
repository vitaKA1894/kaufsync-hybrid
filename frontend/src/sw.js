import { clientsClaim } from 'workbox-core';
import { precacheAndRoute, cleanupOutdatedCaches } from 'workbox-precaching';

self.skipWaiting();
clientsClaim();
cleanupOutdatedCaches();
precacheAndRoute(self.__WB_MANIFEST || []);

self.addEventListener('activate', (event) => {
    event.waitUntil(self.clients.claim());
});

const DEDUP_CACHE_NAME = 'ks-push-dedup-v1';
const MAX_DEDUP_ENTRIES = 100;

function sanitizeSwNotificationText(raw, fallback = '') {
    const cleaned = String(raw || '')
        .replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\uFE0E\uFE0F\u200D]/gu, '')
        .replace(/\s+/g, ' ')
        .trim();
    if (!cleaned) return fallback;
    if (cleaned === 'KaufSync Test') return 'Kaufpilot Test';
    return cleaned;
}

async function isDuplicatePushNotification(notificationId) {
    if (!notificationId) return false;
    try {
        const cache = await caches.open(DEDUP_CACHE_NAME);
        const keyUrl = new URL(`/__ks_notif_dedup/${encodeURIComponent(String(notificationId))}`, self.location.origin).href;
        const existing = await cache.match(keyUrl);
        if (existing) {
            return true;
        }
        await cache.put(keyUrl, new Response(String(Date.now())));
        const keys = await cache.keys();
        if (keys.length > MAX_DEDUP_ENTRIES) {
            const excess = keys.slice(0, keys.length - MAX_DEDUP_ENTRIES);
            await Promise.all(excess.map(k => cache.delete(k)));
        }
        return false;
    } catch {
        return false;
    }
}

self.addEventListener('push', function(event) {
    let data = {};
    if (event.data) {
        try {
            data = event.data.json();
        } catch {
            data = { title: 'Kaufpilot', body: event.data.text() || '' };
        }
    } else {
        data = { title: 'Kaufpilot', body: 'Neue Mitteilung verfügbar' };
    }

    const notifId = data.notification_id || data.id || null;
    const tag = notifId ? `ks-notif-${String(notifId)}` : undefined;
    const title = sanitizeSwNotificationText(data.title, 'Kaufpilot');
    const body = sanitizeSwNotificationText(data.body, '');
    const targetUrl = (typeof data.url === 'string' && data.url.trim()) ? data.url.trim() : '/';

    const options = {
        body,
        icon: data.icon || '/kaufsync-icon-any-192.png',
        badge: data.badge || '/kaufsync-badge-96.png',
        tag,
        renotify: false,
        data: {
            url: targetUrl,
            notificationId: notifId
        }
    };

    event.waitUntil(
        isDuplicatePushNotification(notifId).then((isDup) => {
            if (isDup) return;
            return self.registration.showNotification(title, options);
        })
    );
});

self.addEventListener('notificationclick', function(event) {
    event.notification.close();
    const rawTarget = event.notification?.data?.url || '/';
    const targetPath = rawTarget.startsWith('/') ? rawTarget : `/${rawTarget}`;
    const resolvedUrl = new URL(targetPath, self.location.origin).href;

    event.waitUntil(
        clients.matchAll({ type: 'window', includeUncontrolled: true }).then(async (windowClients) => {
            const sameOrigin = windowClients.filter((c) => {
                try {
                    return new URL(c.url).origin === self.location.origin;
                } catch {
                    return false;
                }
            });
            const preferred = sameOrigin.find((c) => c.focused) || sameOrigin[0] || null;
            if (preferred && 'focus' in preferred) {
                try {
                    await preferred.focus();
                } catch {}
                try {
                    preferred.postMessage({ type: 'KP_NOTIFICATION_CLICK', url: targetPath });
                    return;
                } catch {
                    if ('navigate' in preferred) {
                        return preferred.navigate(resolvedUrl).catch(() => {});
                    }
                }
            }
            if (clients.openWindow) {
                return clients.openWindow(resolvedUrl);
            }
        })
    );
});

self.addEventListener('pushsubscriptionchange', function(event) {
    event.waitUntil((async () => {
        try {
            const appServerKey = event.oldSubscription?.options?.applicationServerKey;
            if (appServerKey) {
                await self.registration.pushManager.subscribe({
                    userVisibleOnly: true,
                    applicationServerKey: appServerKey
                });
            }
            const windowClients = await clients.matchAll({ type: 'window', includeUncontrolled: true });
            for (const client of windowClients) {
                client.postMessage({ type: 'KP_PUSH_SUBSCRIPTION_CHANGED' });
            }
        } catch {}
    })());
});
