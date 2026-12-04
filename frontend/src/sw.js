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
    if (event.data) {
        let data = {};
        try {
            data = event.data.json();
        } catch {
            data = { title: 'Kaufpilot', body: event.data.text() || '' };
        }

        const notifId = data.notification_id || data.id || null;
        const tag = notifId ? `ks-notif-${String(notifId)}` : undefined;
        const options = {
            body: data.body || '',
            icon: data.icon || '/kaufsync-icon-any-192.png',
            badge: data.badge || '/kaufsync-badge-96.png',
            tag,
            renotify: false,
            data: {
                url: data.url || '/',
                notificationId: notifId
            }
        };

        event.waitUntil(
            isDuplicatePushNotification(notifId).then((isDup) => {
                if (isDup) return;
                return self.registration.showNotification(data.title || 'Kaufpilot', options);
            })
        );
    }
});

self.addEventListener('notificationclick', function(event) {
    event.notification.close();
    const targetUrl = event.notification?.data?.url || '/';
    event.waitUntil(
        clients.matchAll({ type: 'window', includeUncontrolled: true }).then(windowClients => {
            for (let i = 0; i < windowClients.length; i++) {
                const client = windowClients[i];
                if ('focus' in client) {
                    if ('navigate' in client && !client.url.endsWith(targetUrl)) {
                        return client.navigate(targetUrl).then(c => (c ? c.focus() : client.focus()));
                    }
                    return client.focus();
                }
            }
            if (clients.openWindow) {
                return clients.openWindow(targetUrl);
            }
        })
    );
});
