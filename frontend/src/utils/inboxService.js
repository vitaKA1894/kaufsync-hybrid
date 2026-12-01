import { ref, computed } from 'vue';
import { apiUrl } from '../config/api';
import { isOnline } from '../services/syncService';

export const incomingJoinRequests = ref([]);
export const pendingInvitations = ref([]);
export const notifications = ref([]);
export const isLoadingInbox = ref(false);

export const unreadNotificationsCount = computed(() =>
  notifications.value.filter(n => !n.is_read).length
);

export const openRequestsCount = computed(() =>
  incomingJoinRequests.value.length + pendingInvitations.value.length
);

export const totalBadgeCount = computed(() =>
  openRequestsCount.value + unreadNotificationsCount.value
);

export const formattedBadgeCount = computed(() =>
  totalBadgeCount.value > 9 ? '9+' : String(totalBadgeCount.value)
);

const ALERTED_IDS_KEY = 'ks_alerted_notif_ids';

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
    const trimmed = Array.from(set).slice(-120);
    localStorage.setItem(ALERTED_IDS_KEY, JSON.stringify(trimmed));
  } catch {}
}

export async function refreshInbox({ includeNotifications = true } = {}) {
  const token = localStorage.getItem('token');
  if (!token || token === 'undefined' || !isOnline.value) return;

  isLoadingInbox.value = true;
  try {
    const headers = { Authorization: `Bearer ${token}` };
    const tasks = [
      fetch(apiUrl('/api/join-requests/incoming'), { headers }),
      fetch(apiUrl('/api/invitations'), { headers })
    ];
    if (includeNotifications) {
      tasks.push(fetch(apiUrl('/api/notifications?limit=30'), { headers }));
    }

    const [reqRes, invRes, notifRes] = await Promise.allSettled(tasks);

    if (reqRes.status === 'fulfilled' && reqRes.value.ok) {
      const data = await reqRes.value.json();
      incomingJoinRequests.value = Array.isArray(data) ? data : [];
    }
    if (invRes.status === 'fulfilled' && invRes.value.ok) {
      const data = await invRes.value.json();
      pendingInvitations.value = Array.isArray(data) ? data : [];
    }
    if (notifRes && notifRes.status === 'fulfilled' && notifRes.value.ok) {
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
    await fetch(apiUrl(`/api/notifications/${notificationId}/read`), {
      method: 'PATCH',
      headers: { Authorization: `Bearer ${token}` }
    });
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

export function clearInboxState() {
  incomingJoinRequests.value = [];
  pendingInvitations.value = [];
  notifications.value = [];
}
