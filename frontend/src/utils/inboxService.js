import { ref, computed } from 'vue';
import { apiUrl } from '../config/api.js';
import { fetchWithTimeout } from './httpClient.js';
import { isOnline, upsertLocalList } from '../services/syncService.js';
import { syncListCategoryOrderCache } from './marketPassHelpers.js';

export const incomingJoinRequests = ref([]);
export const pendingInvitations = ref([]);
export const notifications = ref([]);
export const pendingRouteOptimizations = ref([]);
export const knownContacts = ref([]);
export const isLoadingInbox = ref(false);

export const requestsByListId = computed(() => {
  const map = {};
  for (const req of incomingJoinRequests.value) {
    if (!req?.list_id) continue;
    if (!map[req.list_id]) map[req.list_id] = [];
    map[req.list_id].push(req);
  }
  return map;
});

export function parseUtcTimestamp(iso) {
  if (!iso) return null;
  const str = String(iso).trim();
  if (!str) return null;
  const hasTz = /([zZ]|[+-]\d{2}:?\d{2})$/.test(str);
  const normalized = hasTz ? str : `${str}Z`;
  const ms = Date.parse(normalized);
  return Number.isNaN(ms) ? null : ms;
}

export function formatRelativeTime(iso) {
  const ms = parseUtcTimestamp(iso);
  if (ms === null) return '';
  const diffSec = Math.max(0, Math.floor((Date.now() - ms) / 1000));
  if (diffSec < 60) return 'Gerade eben';
  const mins = Math.floor(diffSec / 60);
  if (mins < 60) return `vor ${mins} Min.`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `vor ${hrs} Std.`;
  const days = Math.floor(hrs / 24);
  return `vor ${days} T.`;
}

export async function refreshKnownContacts() {
  const token = localStorage.getItem('token');
  if (!token || token === 'undefined' || !isOnline.value) return;
  try {
    const res = await fetchWithTimeout(apiUrl('/api/users/me/known-contacts'), {
      headers: { Authorization: `Bearer ${token}` }
    }, 9000);
    if (res.ok) {
      const data = await res.json();
      knownContacts.value = Array.isArray(data) ? data : [];
    }
  } catch (err) {
    console.warn('Error refreshing known contacts:', err);
  }
}

export const unreadNotificationsCount = computed(() =>
  notifications.value.filter(n => !n.is_read).length
);

// Badge strictly counts open/pending list join requests + pending owner route optimizations.
// Regular notifications remain excluded from the badge.
export const openRequestsCount = computed(() =>
  incomingJoinRequests.value.length
);

export const pendingOptimizationsCount = computed(() =>
  pendingRouteOptimizations.value.length
);

export const optimizationsById = computed(() => {
  const map = {};
  for (const sug of pendingRouteOptimizations.value) {
    if (sug?.id) map[sug.id] = sug;
  }
  return map;
});

export const totalBadgeCount = computed(() =>
  openRequestsCount.value + pendingOptimizationsCount.value
);

export const formattedBadgeCount = computed(() =>
  totalBadgeCount.value > 9 ? '9+' : String(totalBadgeCount.value)
);

const ALERTED_IDS_KEY = 'ks_alerted_notif_ids';
const MAX_ALERTED_IDS = 100;

export function getAlertedNotifIds() {
  try {
    const raw = localStorage.getItem(ALERTED_IDS_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return new Set(Array.isArray(parsed) ? parsed : []);
  } catch {
    return new Set();
  }
}

export function markNotifAlertedLocally(id) {
  if (!id) return;
  try {
    const set = getAlertedNotifIds();
    set.add(String(id));
    const trimmed = Array.from(set).slice(-MAX_ALERTED_IDS);
    localStorage.setItem(ALERTED_IDS_KEY, JSON.stringify(trimmed));
  } catch {}
}

export function tryClaimNotificationDelivery(id) {
  if (!id) return true;
  const key = String(id);
  const set = getAlertedNotifIds();
  if (set.has(key)) return false;
  markNotifAlertedLocally(key);
  return true;
}

export async function refreshInbox({ includeNotifications = true } = {}) {
  const token = localStorage.getItem('token');
  if (!token || token === 'undefined' || !isOnline.value) return;

  isLoadingInbox.value = true;
  try {
    const headers = { Authorization: `Bearer ${token}` };
    const reqPromise = fetchWithTimeout(apiUrl('/api/join-requests/incoming'), { headers }, 9000);
    const invPromise = fetchWithTimeout(apiUrl('/api/invitations'), { headers }, 9000);
    const optPromise = fetchWithTimeout(apiUrl('/api/route-optimizations'), { headers }, 9000);
    const notifPromise = includeNotifications
      ? fetchWithTimeout(apiUrl('/api/notifications?limit=10'), { headers }, 9000)
      : Promise.resolve(null);

    const [reqRes, invRes, optRes, notifRes] = await Promise.allSettled([
      reqPromise,
      invPromise,
      optPromise,
      notifPromise
    ]);

    if (reqRes.status === 'fulfilled' && reqRes.value.ok) {
      const data = await reqRes.value.json();
      incomingJoinRequests.value = Array.isArray(data) ? data : [];
    }
    if (invRes.status === 'fulfilled' && invRes.value.ok) {
      const data = await invRes.value.json();
      pendingInvitations.value = Array.isArray(data) ? data : [];
    }
    if (optRes.status === 'fulfilled' && optRes.value.ok) {
      const data = await optRes.value.json();
      pendingRouteOptimizations.value = Array.isArray(data) ? data : [];
    }
    if (notifRes.status === 'fulfilled' && notifRes.value && notifRes.value.ok) {
      const data = await notifRes.value.json();
      notifications.value = Array.isArray(data) ? data : [];
    }
  } catch (err) {
    console.warn('Error refreshing inbox:', err);
  } finally {
    isLoadingInbox.value = false;
  }
}

export async function markNotificationRead(notificationId) {
  if (!notificationId) return;
  const target = notifications.value.find(n => n.id === notificationId);
  if (target) target.is_read = true;
  const token = localStorage.getItem('token');
  if (!token || !isOnline.value) return;
  try {
    await fetchWithTimeout(apiUrl(`/api/notifications/${notificationId}/read`), {
      method: 'PATCH',
      headers: { Authorization: `Bearer ${token}` }
    }, 9000);
  } catch {}
}

export async function markAllNotificationsRead() {
  notifications.value = notifications.value.map(n => ({ ...n, is_read: true }));
  const token = localStorage.getItem('token');
  if (!token || !isOnline.value) return;
  try {
    await fetch(apiUrl('/api/notifications/mark-all-read'), {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` }
    });
  } catch {}
}

export async function clearAllNotifications() {
  const pendingSugIds = new Set(pendingRouteOptimizations.value.map(s => String(s.id)));
  notifications.value = notifications.value.filter(
    n => n?.event_type === 'route_optimization' && n?.suggestion_id && pendingSugIds.has(String(n.suggestion_id))
  );
  const token = localStorage.getItem('token');
  if (!token || !isOnline.value) return;
  try {
    await fetchWithTimeout(apiUrl('/api/notifications'), {
      method: 'DELETE',
      headers: { Authorization: `Bearer ${token}` }
    }, 9000);
  } catch {}
}

export async function applyRouteOptimization(suggestionId) {
  if (!suggestionId) return null;
  const token = localStorage.getItem('token');
  if (!token || !isOnline.value) {
    throw new Error('Keine Internetverbindung.');
  }
  const res = await fetchWithTimeout(apiUrl(`/api/route-optimizations/${suggestionId}/apply`), {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}` }
  }, 10000);
  if (!res.ok) {
    let detail = 'Laufweg konnte nicht übernommen werden.';
    try {
      const errData = await res.json();
      if (errData?.detail) detail = String(errData.detail);
    } catch {}
    throw new Error(detail);
  }
  const updatedList = await res.json();
  pendingRouteOptimizations.value = pendingRouteOptimizations.value.filter(s => s.id !== suggestionId);
  notifications.value = notifications.value.filter(
    n => !(n?.event_type === 'route_optimization' && String(n?.suggestion_id) === String(suggestionId))
  );
  syncListCategoryOrderCache(updatedList);
  localStorage.removeItem(`ks_sort_dirty_${updatedList.id}`);
  try {
    const cached = JSON.parse(localStorage.getItem('cachedLists') || '[]');
    if (Array.isArray(cached)) {
      const next = cached.map(l => (l.id === updatedList.id ? { ...l, ...updatedList } : l));
      localStorage.setItem('cachedLists', JSON.stringify(next));
    }
  } catch {}
  upsertLocalList(updatedList).catch(() => {});
  return updatedList;
}

export async function dismissRouteOptimization(suggestionId) {
  if (!suggestionId) return false;
  const token = localStorage.getItem('token');
  if (!token || !isOnline.value) {
    throw new Error('Keine Internetverbindung.');
  }
  const res = await fetchWithTimeout(apiUrl(`/api/route-optimizations/${suggestionId}/dismiss`), {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}` }
  }, 10000);
  if (!res.ok) {
    let detail = 'Vorschlag konnte nicht verworfen werden.';
    try {
      const errData = await res.json();
      if (errData?.detail) detail = String(errData.detail);
    } catch {}
    throw new Error(detail);
  }
  pendingRouteOptimizations.value = pendingRouteOptimizations.value.filter(s => s.id !== suggestionId);
  notifications.value = notifications.value.filter(
    n => !(n?.event_type === 'route_optimization' && String(n?.suggestion_id) === String(suggestionId))
  );
  return true;
}

export function removeIncomingJoinRequest(requestId) {
  if (!requestId) return;
  incomingJoinRequests.value = incomingJoinRequests.value.filter(r => r.id !== requestId);
}

export function removePendingInvitation(inviteId) {
  if (!inviteId) return;
  pendingInvitations.value = pendingInvitations.value.filter(inv => inv.id !== inviteId);
}

export function clearInboxState() {
  incomingJoinRequests.value = [];
  pendingInvitations.value = [];
  notifications.value = [];
  pendingRouteOptimizations.value = [];
}
