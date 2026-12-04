<script setup>
import { ref, computed, onMounted, watch } from 'vue';
import { useRouter } from 'vue-router';
import { apiUrl, getPublicAppUrl } from '../config/api';
import { isOnline } from '../services/syncService';
import { syncPriceSnapshot } from '../services/priceService';
import { formatEurExact } from '../utils/priceEstimator';
import { CATEGORY_COLORS } from '../utils/categories';
import { shareLink, copyTextToClipboard } from '../utils/shareService';
import { toastSuccess, toastError } from '../utils/toastService';
import { triggerLightHaptic } from '../utils/hapticsService';
import SyncStatusBadge from '../components/SyncStatusBadge.vue';
import CategoryIcon from '../components/CategoryIcon.vue';
import ConfirmModal from '../components/ConfirmModal.vue';
import UiIcon from '../components/UiIcon.vue';

const router = useRouter();

const activeTab = ref('users'); // 'users' | 'trends' | 'prices'
const isLoadingUsers = ref(false);
const isLoadingTrends = ref(false);
const isLoadingPrices = ref(false);
const isRecalculatingPrices = ref(false);

const currentUserId = computed(() => {
  try {
    const raw = localStorage.getItem('user') || localStorage.getItem('cachedUser');
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed?.id) return String(parsed.id);
    }
    const token = localStorage.getItem('token');
    if (token && token.includes('.')) {
      const b64 = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
      const payload = JSON.parse(atob(b64));
      if (payload?.sub) return String(payload.sub);
    }
  } catch {}
  return null;
});

// --- TAB 1: NUTZER ---
const stats = ref({ lists: 0, users: 0, items: 0 });
const users = ref([]);
const userSearchQuery = ref('');
const userFilter = ref('all'); // 'all' | 'pending' | 'locked' | 'admins'

const resetPasswordTarget = ref(null); // { userName, url }
const showCreateUserModal = ref(false);
const isCreatingUser = ref(false);
const createUserError = ref('');
const newUserForm = ref({
  display_name: '',
  email: '',
  password: '',
  is_admin: false
});

const userToDelete = ref(null);
const isDeletingUser = ref(false);

const adminCount = computed(() => users.value.filter(u => Boolean(u.is_admin)).length);

const filteredUsers = computed(() => {
  const q = userSearchQuery.value.trim().toLowerCase();
  return users.value.filter((u) => {
    if (userFilter.value === 'pending' && u.status !== 'pending') return false;
    if (userFilter.value === 'locked' && u.status !== 'locked') return false;
    if (userFilter.value === 'admins' && !u.is_admin) return false;
    if (q) {
      const nameMatch = (u.display_name || '').toLowerCase().includes(q);
      const emailMatch = (u.email || '').toLowerCase().includes(q);
      if (!nameMatch && !emailMatch) return false;
    }
    return true;
  });
});

const pendingCount = computed(() => users.value.filter(u => u.status === 'pending').length);
const lockedCount = computed(() => users.value.filter(u => u.status === 'locked').length);

const canDeleteOrDemoteUser = (u) => {
  if (!u) return false;
  if (currentUserId.value && String(u.id) === currentUserId.value) return false;
  if (u.is_admin && adminCount.value <= 1) return false;
  return true;
};

const canLockUser = (u) => {
  if (!u) return false;
  if (currentUserId.value && String(u.id) === currentUserId.value) return false;
  return true;
};

const getInitial = (name) => {
  const clean = (name || '').trim();
  return clean ? clean.charAt(0).toUpperCase() : '?';
};

const formatMemberSince = (isoStr) => {
  if (!isoStr) return 'Unbekannt';
  try {
    const d = new Date(isoStr);
    if (Number.isNaN(d.getTime())) return 'Unbekannt';
    return d.toLocaleDateString('de-DE', { month: 'short', year: 'numeric' });
  } catch {
    return 'Unbekannt';
  }
};

const getStatusLabel = (status) => {
  if (status === 'active') return 'Aktiv';
  if (status === 'pending') return 'Wartend';
  if (status === 'locked') return 'Gesperrt';
  return status || 'Unbekannt';
};

const loadAdminData = async () => {
  const token = localStorage.getItem('token');
  if (!token) {
    router.push('/');
    return;
  }
  isLoadingUsers.value = true;
  try {
    const response = await fetch(apiUrl('/api/admin/stats'), {
      headers: { Authorization: `Bearer ${token}` }
    });
    if (response.status === 401 || response.status === 403) {
      router.push('/');
      return;
    }
    if (!response.ok) throw new Error('Fehler beim Laden der Admin-Daten');
    const data = await response.json();
    stats.value = { lists: data.lists || 0, users: data.users || 0, items: data.items || 0 };
    users.value = Array.isArray(data.user_list) ? data.user_list : [];
  } catch (err) {
    toastError(err?.message || 'Admin-Daten konnten nicht geladen werden');
  } finally {
    isLoadingUsers.value = false;
  }
};

const promoteUser = async (user, isAdmin) => {
  if (!isOnline.value) {
    toastError('Offline – Aktion erfordert Internet');
    return;
  }
  try {
    const token = localStorage.getItem('token');
    const response = await fetch(apiUrl(`/api/admin/users/${user.id}/role`), {
      method: 'PATCH',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ is_admin: isAdmin })
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || 'Fehler beim Ändern der Rechte');
    triggerLightHaptic();
    toastSuccess(data.message || 'Rolle aktualisiert');
    await loadAdminData();
  } catch (err) {
    toastError(err?.message || 'Fehler beim Ändern der Rechte');
  }
};

const changeStatus = async (user, status) => {
  if (!isOnline.value) {
    toastError('Offline – Aktion erfordert Internet');
    return;
  }
  try {
    const token = localStorage.getItem('token');
    const response = await fetch(apiUrl(`/api/admin/users/${user.id}/status`), {
      method: 'PATCH',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ status })
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || 'Fehler beim Ändern des Status');
    triggerLightHaptic();
    toastSuccess(data.message || 'Status aktualisiert');
    await loadAdminData();
  } catch (err) {
    toastError(err?.message || 'Fehler beim Ändern des Status');
  }
};

const openCreateUserDialog = () => {
  createUserError.value = '';
  newUserForm.value = { display_name: '', email: '', password: '', is_admin: false };
  showCreateUserModal.value = true;
};

const submitCreateUser = async () => {
  if (!isOnline.value) {
    createUserError.value = 'Offline – Nutzer anlegen erfordert Internet.';
    return;
  }
  const cleanName = newUserForm.value.display_name.trim();
  const cleanEmail = newUserForm.value.email.trim().toLowerCase();
  const pwd = newUserForm.value.password;
  if (!cleanName) {
    createUserError.value = 'Bitte einen Anzeigenamen angeben.';
    return;
  }
  if (!cleanEmail.includes('@')) {
    createUserError.value = 'Bitte eine gültige E-Mail-Adresse angeben.';
    return;
  }
  if (!pwd || pwd.length < 6) {
    createUserError.value = 'Das Initialpasswort muss mindestens 6 Zeichen lang sein.';
    return;
  }

  isCreatingUser.value = true;
  createUserError.value = '';
  try {
    const token = localStorage.getItem('token');
    const res = await fetch(apiUrl('/api/admin/users'), {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({
        display_name: cleanName,
        email: cleanEmail,
        password: pwd,
        is_admin: Boolean(newUserForm.value.is_admin)
      })
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      createUserError.value = data.detail || 'Nutzer konnte nicht angelegt werden.';
      return;
    }
    showCreateUserModal.value = false;
    triggerLightHaptic();
    toastSuccess('Nutzer angelegt');
    await loadAdminData();
  } catch {
    createUserError.value = 'Verbindungsfehler beim Anlegen.';
  } finally {
    isCreatingUser.value = false;
  }
};

const generateResetLink = async (user) => {
  if (!isOnline.value) {
    toastError('Offline – Passwort-Reset erfordert Internet');
    return;
  }
  try {
    const token = localStorage.getItem('token');
    const response = await fetch(apiUrl(`/api/admin/users/${user.id}/reset-password`), {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` }
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || 'Fehler beim Generieren des Links');
    const baseUrl = getPublicAppUrl();
    resetPasswordTarget.value = {
      userName: user.display_name,
      url: `${baseUrl}${data.reset_link}`
    };
    triggerLightHaptic();
    toastSuccess('Reset-Link erstellt');
  } catch (err) {
    toastError(err?.message || 'Reset-Link fehlgeschlagen');
  }
};

const shareResetLink = async () => {
  if (!resetPasswordTarget.value?.url) return;
  const res = await shareLink({
    title: `Passwort-Reset für ${resetPasswordTarget.value.userName}`,
    text: `Hier ist dein Kaufpilot Passwort-Reset-Link:`,
    url: resetPasswordTarget.value.url
  });
  if (res.outcome === 'copied') {
    toastSuccess('Reset-Link kopiert');
  } else if (res.outcome === 'shared') {
    toastSuccess('Reset-Link geteilt');
  }
};

const copyResetLink = async () => {
  if (!resetPasswordTarget.value?.url) return;
  const ok = await copyTextToClipboard(resetPasswordTarget.value.url);
  if (ok) toastSuccess('Reset-Link kopiert');
  else toastError('Kopieren fehlgeschlagen');
};

const confirmDeleteUser = (user) => {
  if (!canDeleteOrDemoteUser(user)) return;
  userToDelete.value = user;
};

const executeDeleteUser = async () => {
  const target = userToDelete.value;
  if (!target || isDeletingUser.value) return;
  if (!isOnline.value) {
    toastError('Offline – Löschen erfordert Internet');
    return;
  }
  isDeletingUser.value = true;
  try {
    const token = localStorage.getItem('token');
    const res = await fetch(apiUrl(`/api/admin/users/${target.id}`), {
      method: 'DELETE',
      headers: { Authorization: `Bearer ${token}` }
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || 'Löschen fehlgeschlagen');
    userToDelete.value = null;
    if (resetPasswordTarget.value?.userName === target.display_name) {
      resetPasswordTarget.value = null;
    }
    triggerLightHaptic();
    toastSuccess('Nutzer gelöscht');
    await loadAdminData();
  } catch (err) {
    toastError(err?.message || 'Fehler beim Löschen');
  } finally {
    isDeletingUser.value = false;
  }
};

// --- TAB 2: TRENDS ---
const trendsData = ref({
  missing_items: [],
  category_overrides: [],
  popular_attributes: [],
  top_purchased: [],
  top_unavailable: []
});
const trendsLoaded = ref(false);

const loadTrendsData = async () => {
  const token = localStorage.getItem('token');
  if (!token || !isOnline.value) return;
  isLoadingTrends.value = true;
  try {
    const res = await fetch(apiUrl('/api/admin/trends'), {
      headers: { Authorization: `Bearer ${token}` }
    });
    if (!res.ok) throw new Error('Trends konnten nicht geladen werden');
    const data = await res.json();
    trendsData.value = {
      missing_items: data.missing_items || [],
      category_overrides: data.category_overrides || [],
      popular_attributes: data.popular_attributes || [],
      top_purchased: data.top_purchased || [],
      top_unavailable: data.top_unavailable || []
    };
    trendsLoaded.value = true;
  } catch (err) {
    toastError(err?.message || 'Trends-Abruf fehlgeschlagen');
  } finally {
    isLoadingTrends.value = false;
  }
};

const exportCatalogGaps = async () => {
  const lines = ['# Kaufpilot Katalog-Lücken (Anonymisiert)'];
  lines.push('');
  lines.push('## 1. Kandidaten für neue Icons & Taxonomy');
  if (trendsData.value.missing_items.length === 0) {
    lines.push('- Keine');
  } else {
    for (const m of trendsData.value.missing_items) {
      lines.push(`- ${m.name} (${m.count}×) -> Vorschlag: ${m.suggested_category}`);
    }
  }
  lines.push('');
  lines.push('## 2. Häufige Kategorie-Korrekturen');
  if (trendsData.value.category_overrides.length === 0) {
    lines.push('- Keine');
  } else {
    for (const c of trendsData.value.category_overrides) {
      lines.push(`- ${c.item_name}: ${c.default_category} -> ${c.target_category} (${c.count}×)`);
    }
  }
  lines.push('');
  lines.push('## 3. Beliebte Merkmale & Notizen');
  if (trendsData.value.popular_attributes.length === 0) {
    lines.push('- Keine');
  } else {
    for (const p of trendsData.value.popular_attributes) {
      const attrs = (p.attributes || []).map(a => `${a.label} (${a.count}×)`).join(', ');
      lines.push(`- ${p.item_name}: ${attrs}`);
    }
  }

  const ok = await copyTextToClipboard(lines.join('\n'));
  if (ok) {
    triggerLightHaptic();
    toastSuccess('Katalog-Lücken kopiert');
  } else {
    toastError('Kopieren fehlgeschlagen');
  }
};

// --- TAB 3: PREISE ---
const pricesData = ref({
  global_median_count: 0,
  reference_only_count: 0,
  unpriced_count: 0,
  active_medians: [],
  unpriced_top_items: []
});
const pricesLoaded = ref(false);

const loadPricesData = async () => {
  const token = localStorage.getItem('token');
  if (!token || !isOnline.value) return;
  isLoadingPrices.value = true;
  try {
    const res = await fetch(apiUrl('/api/admin/prices'), {
      headers: { Authorization: `Bearer ${token}` }
    });
    if (!res.ok) throw new Error('Preisdaten konnten nicht geladen werden');
    const data = await res.json();
    pricesData.value = {
      global_median_count: data.global_median_count || 0,
      reference_only_count: data.reference_only_count || 0,
      unpriced_count: data.unpriced_count || 0,
      active_medians: data.active_medians || [],
      unpriced_top_items: data.unpriced_top_items || []
    };
    pricesLoaded.value = true;
  } catch (err) {
    toastError(err?.message || 'Preis-Abruf fehlgeschlagen');
  } finally {
    isLoadingPrices.value = false;
  }
};

const recalculateAllMedians = async () => {
  if (!isOnline.value) {
    toastError('Offline – Neuberechnung erfordert Internet');
    return;
  }
  if (isRecalculatingPrices.value) return;
  isRecalculatingPrices.value = true;
  try {
    const token = localStorage.getItem('token');
    const res = await fetch(apiUrl('/api/admin/prices/recalculate'), {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` }
    });
    if (!res.ok) throw new Error('Neuberechnung fehlgeschlagen');
    const data = await res.json();
    pricesData.value = {
      global_median_count: data.global_median_count || 0,
      reference_only_count: data.reference_only_count || 0,
      unpriced_count: data.unpriced_count || 0,
      active_medians: data.active_medians || [],
      unpriced_top_items: data.unpriced_top_items || []
    };
    pricesLoaded.value = true;
    await syncPriceSnapshot().catch(() => {});
    triggerLightHaptic();
    toastSuccess('Mediane aktualisiert');
  } catch (err) {
    toastError(err?.message || 'Fehler bei der Neuberechnung');
  } finally {
    isRecalculatingPrices.value = false;
  }
};

const formatAgeLabel = (isoStr) => {
  if (!isoStr) return 'heute';
  try {
    const ts = Date.parse(isoStr);
    if (!Number.isFinite(ts)) return 'heute';
    const diffDays = Math.floor((Date.now() - ts) / (24 * 60 * 60 * 1000));
    if (diffDays <= 0) return 'heute';
    if (diffDays === 1) return 'gestern';
    return `vor ${diffDays} T.`;
  } catch {
    return 'heute';
  }
};

watch(activeTab, (tab) => {
  if (tab === 'trends' && !trendsLoaded.value) {
    loadTrendsData();
  } else if (tab === 'prices' && !pricesLoaded.value) {
    loadPricesData();
  }
});

onMounted(() => {
  loadAdminData();
});
</script>

<template>
  <div class="page-shell">
    <header class="page-topbar admin-topbar">
      <div class="admin-topbar-left">
        <button class="ks-icon-btn" @click="router.push('/profile')" aria-label="Zurück">
          <UiIcon name="ui-zurueck" :size="20" color="currentColor" />
        </button>
        <h1 class="page-title">Admin Dashboard</h1>
      </div>
      <SyncStatusBadge />
    </header>

    <main class="admin-content">
      <div v-if="!isOnline" class="admin-offline-banner">
        <UiIcon name="ui-hinweis" :size="18" color="#fbbf24" />
        <span>Du bist offline. Admin-Verwaltung erfordert eine aktive Internetverbindung.</span>
      </div>

      <!-- 3-Segment Tab Navigation -->
      <div class="profile-seg-control admin-tabs-bar" role="tablist" aria-label="Admin Bereiche">
        <button
          type="button"
          role="tab"
          class="profile-seg-btn"
          :class="{ active: activeTab === 'users' }"
          :aria-selected="activeTab === 'users'"
          @click="activeTab = 'users'"
        >
          Nutzer
        </button>
        <button
          type="button"
          role="tab"
          class="profile-seg-btn"
          :class="{ active: activeTab === 'trends' }"
          :aria-selected="activeTab === 'trends'"
          @click="activeTab = 'trends'"
        >
          Trends
        </button>
        <button
          type="button"
          role="tab"
          class="profile-seg-btn"
          :class="{ active: activeTab === 'prices' }"
          :aria-selected="activeTab === 'prices'"
          @click="activeTab = 'prices'"
        >
          Preise
        </button>
      </div>

      <!-- TAB 1: NUTZER -->
      <div v-if="activeTab === 'users'" class="admin-tab-panel">
        <section class="admin-kpi-grid">
          <div class="admin-kpi-card">
            <span class="admin-kpi-value">{{ stats.users }}</span>
            <span class="admin-kpi-label">Nutzer</span>
          </div>
          <div class="admin-kpi-card">
            <span class="admin-kpi-value">{{ stats.lists }}</span>
            <span class="admin-kpi-label">Listen</span>
          </div>
          <div class="admin-kpi-card">
            <span class="admin-kpi-value">{{ stats.items }}</span>
            <span class="admin-kpi-label">Artikel</span>
          </div>
        </section>

        <!-- Search + Create Button -->
        <section class="admin-toolbar">
          <div class="admin-search-box">
            <UiIcon name="ui-suche" :size="16" color="#94a3b8" />
            <input
              v-model="userSearchQuery"
              type="text"
              class="admin-search-input"
              placeholder="Name oder E-Mail suchen..."
            />
          </div>
          <button
            type="button"
            class="admin-create-btn"
            :disabled="!isOnline"
            @click="openCreateUserDialog"
          >
            <UiIcon name="ui-plus" :size="16" color="#ffffff" />
            <span>Nutzer anlegen</span>
          </button>
        </section>

        <!-- Status Filter Pills -->
        <div class="admin-filter-pills">
          <button type="button" class="admin-filter-pill" :class="{ active: userFilter === 'all' }" @click="userFilter = 'all'">
            Alle ({{ users.length }})
          </button>
          <button type="button" class="admin-filter-pill" :class="{ active: userFilter === 'pending' }" @click="userFilter = 'pending'">
            Wartend ({{ pendingCount }})
          </button>
          <button type="button" class="admin-filter-pill" :class="{ active: userFilter === 'locked' }" @click="userFilter = 'locked'">
            Gesperrt ({{ lockedCount }})
          </button>
          <button type="button" class="admin-filter-pill" :class="{ active: userFilter === 'admins' }" @click="userFilter = 'admins'">
            Admins ({{ adminCount }})
          </button>
        </div>

        <!-- Generated Password Reset Link Banner -->
        <div v-if="resetPasswordTarget" class="admin-reset-banner">
          <div class="admin-reset-head">
            <div class="admin-reset-title">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="#38bdf8">
                <path d="M12.65 10A5.99 5.99 0 0 0 7 6c-3.31 0-6 2.69-6 6s2.69 6 6 6a5.99 5.99 0 0 0 5.65-4H17v4h4v-4h2v-4H12.65zM7 14c-1.1 0-2-.9-2-2s.9-2 2-2 2 .9 2 2-.9 2-2 2z"/>
              </svg>
              <span>Reset-Link für {{ resetPasswordTarget.userName }}</span>
            </div>
            <button type="button" class="admin-reset-close" @click="resetPasswordTarget = null" aria-label="Schließen">
              <UiIcon name="ui-schliessen" :size="15" color="#94a3b8" />
            </button>
          </div>
          <div class="admin-reset-url">{{ resetPasswordTarget.url }}</div>
          <div class="admin-reset-actions">
            <button type="button" class="admin-chip-btn admin-chip-btn--primary" @click="shareResetLink">
              <UiIcon name="ui-teilen" :size="14" color="currentColor" />
              <span>Link teilen</span>
            </button>
            <button type="button" class="admin-chip-btn" @click="copyResetLink">
              <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor">
                <path d="M16 1H4c-1.1 0-2 .9-2 2v14h2V3h12V1zm3 4H8c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h11c1.1 0 2-.9 2-2V7c0-1.1-.9-2-2-2zm0 16H8V7h11v14z"/>
              </svg>
              <span>Link kopieren</span>
            </button>
          </div>
        </div>

        <!-- User List Cards -->
        <div v-if="filteredUsers.length === 0" class="admin-empty-card">
          Keine passenden Nutzer gefunden
        </div>
        <div v-else class="admin-user-list">
          <article v-for="u in filteredUsers" :key="u.id" class="admin-user-card">
            <div class="admin-user-head">
              <div class="admin-user-avatar" :class="{ 'is-admin': u.is_admin }">
                {{ getInitial(u.display_name) }}
              </div>
              <div class="admin-user-identity">
                <div class="admin-user-name-row">
                  <span class="admin-user-name">{{ u.display_name }}</span>
                  <span class="admin-badge" :class="`admin-badge--${u.status}`">{{ getStatusLabel(u.status) }}</span>
                  <span class="admin-badge" :class="u.is_admin ? 'admin-badge--role-admin' : 'admin-badge--role-member'">
                    {{ u.is_admin ? 'Admin' : 'Mitglied' }}
                  </span>
                </div>
                <div class="admin-user-email">{{ u.email }}</div>
                <div class="admin-user-meta">
                  <span>{{ u.list_count || 0 }} {{ u.list_count === 1 ? 'Liste' : 'Listen' }}</span>
                  <span>·</span>
                  <span>{{ u.has_push ? 'Push aktiv' : 'Kein Push' }}</span>
                  <span>·</span>
                  <span>Seit {{ formatMemberSince(u.created_at) }}</span>
                </div>
              </div>
            </div>

            <div class="admin-user-actions">
              <button
                v-if="u.status === 'pending'"
                type="button"
                class="admin-chip-btn admin-chip-btn--success"
                :disabled="!isOnline"
                @click="changeStatus(u, 'active')"
              >
                <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor"><path d="M9 16.17 4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z"/></svg>
                <span>Aktivieren</span>
              </button>
              <button
                v-if="u.status === 'active'"
                type="button"
                class="admin-chip-btn admin-chip-btn--warn"
                :disabled="!isOnline || !canLockUser(u)"
                @click="changeStatus(u, 'locked')"
              >
                <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor"><path d="M18 8h-1V6c0-2.76-2.24-5-5-5S7 3.24 7 6v2H6c-1.1 0-2 .9-2 2v10c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V10c0-1.1-.9-2-2-2zm-6 9c-1.1 0-2-.9-2-2s.9-2 2-2 2 .9 2 2-.9 2-2 2zm3.1-9H8.9V6c0-1.71 1.39-3.1 3.1-3.1s3.1 1.39 3.1 3.1v2z"/></svg>
                <span>Sperren</span>
              </button>
              <button
                v-if="u.status === 'locked'"
                type="button"
                class="admin-chip-btn admin-chip-btn--success"
                :disabled="!isOnline"
                @click="changeStatus(u, 'active')"
              >
                <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor"><path d="M12 17c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zm6-9h-1V6c0-2.76-2.24-5-5-5S7 3.24 7 6h1.9c0-1.71 1.39-3.1 3.1-3.1 1.71 0 3.1 1.39 3.1 3.1v2H6c-1.1 0-2 .9-2 2v10c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V10c0-1.1-.9-2-2-2zm0 12H6V10h12v10z"/></svg>
                <span>Entsperren</span>
              </button>

              <button
                v-if="u.is_admin"
                type="button"
                class="admin-chip-btn"
                :disabled="!isOnline || !canDeleteOrDemoteUser(u)"
                @click="promoteUser(u, false)"
              >
                <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor"><path d="M12 1L3 5v6c0 5.55 3.84 10.74 9 12 5.16-1.26 9-6.45 9-12V5l-9-4zm0 10.99h7c-.53 4.12-3.28 7.79-7 8.94V12H5V6.3l7-3.11v8.8z"/></svg>
                <span>Admin entziehen</span>
              </button>
              <button
                v-else
                type="button"
                class="admin-chip-btn admin-chip-btn--primary"
                :disabled="!isOnline"
                @click="promoteUser(u, true)"
              >
                <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor"><path d="M12 1L3 5v6c0 5.55 3.84 10.74 9 12 5.16-1.26 9-6.45 9-12V5l-9-4z"/></svg>
                <span>Zum Admin machen</span>
              </button>

              <button
                type="button"
                class="admin-chip-btn"
                :disabled="!isOnline"
                @click="generateResetLink(u)"
              >
                <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor"><path d="M12.65 10A5.99 5.99 0 0 0 7 6c-3.31 0-6 2.69-6 6s2.69 6 6 6a5.99 5.99 0 0 0 5.65-4H17v4h4v-4h2v-4H12.65zM7 14c-1.1 0-2-.9-2-2s.9-2 2-2 2 .9 2 2-.9 2-2 2z"/></svg>
                <span>Passwort-Reset</span>
              </button>

              <button
                type="button"
                class="admin-chip-btn admin-chip-btn--danger"
                :disabled="!isOnline || !canDeleteOrDemoteUser(u)"
                @click="confirmDeleteUser(u)"
              >
                <UiIcon name="ui-loeschen" :size="14" color="currentColor" />
                <span>Nutzer löschen</span>
              </button>
            </div>
          </article>
        </div>
      </div>

      <!-- TAB 2: TRENDS (Anonymisiert & Global) -->
      <div v-else-if="activeTab === 'trends'" class="admin-tab-panel">
        <div class="admin-trends-header">
          <p class="admin-subtle-note">
            Rein globale, anonymisierte Auswertungen ohne Nutzer- oder Marktzuordnung.
          </p>
          <button
            type="button"
            class="admin-primary-action-btn"
            @click="exportCatalogGaps"
          >
            <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor">
              <path d="M16 1H4c-1.1 0-2 .9-2 2v14h2V3h12V1zm3 4H8c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h11c1.1 0 2-.9 2-2V7c0-1.1-.9-2-2-2zm0 16H8V7h11v14z"/>
            </svg>
            <span>Katalog-Lücken kopieren</span>
          </button>
        </div>

        <div v-if="isLoadingTrends" class="admin-empty-card">Trends werden geladen...</div>
        <template v-else>
          <!-- 1. Kandidaten für neue Icons & Taxonomy -->
          <section class="admin-card">
            <div class="admin-card-title-row">
              <span class="admin-card-kicker">1. KATALOG-ERWEITERUNG</span>
              <h2 class="admin-card-title">Kandidaten für neue Icons &amp; Taxonomy</h2>
            </div>
            <div v-if="trendsData.missing_items.length === 0" class="admin-card-empty">
              Noch keine ausreichenden Daten vorhanden
            </div>
            <div v-else class="admin-row-list">
              <div v-for="(item, idx) in trendsData.missing_items" :key="item.name" class="admin-data-row" :class="{ 'has-border-top': idx > 0 }">
                <div class="admin-row-main">
                  <span class="admin-row-title">{{ item.name }}</span>
                  <div class="admin-row-sub">
                    <span class="admin-cat-dot" :style="{ backgroundColor: CATEGORY_COLORS[item.suggested_category] || '#94A3B8' }"></span>
                    <span>Vorschlag: {{ item.suggested_category }}</span>
                  </div>
                </div>
                <span class="admin-count-pill">{{ item.count }}×</span>
              </div>
            </div>
          </section>

          <!-- 2. Häufige Kategorie-Korrekturen -->
          <section class="admin-card">
            <div class="admin-card-title-row">
              <span class="admin-card-kicker">2. SORTIERUNG</span>
              <h2 class="admin-card-title">Häufige Kategorie-Korrekturen</h2>
            </div>
            <div v-if="trendsData.category_overrides.length === 0" class="admin-card-empty">
              Noch keine ausreichenden Daten vorhanden
            </div>
            <div v-else class="admin-row-list">
              <div v-for="(ov, idx) in trendsData.category_overrides" :key="`${ov.item_name}-${ov.target_category}`" class="admin-data-row" :class="{ 'has-border-top': idx > 0 }">
                <div class="admin-row-main">
                  <span class="admin-row-title">{{ ov.item_name }}</span>
                  <span class="admin-row-sub">{{ ov.default_category }} → {{ ov.target_category }}</span>
                </div>
                <span class="admin-count-pill">{{ ov.count }}×</span>
              </div>
            </div>
          </section>

          <!-- 3. Beliebte Merkmale & Notizen -->
          <section class="admin-card">
            <div class="admin-card-title-row">
              <span class="admin-card-kicker">3. AUSPRÄGUNGEN</span>
              <h2 class="admin-card-title">Beliebte Merkmale &amp; Notizen</h2>
            </div>
            <div v-if="trendsData.popular_attributes.length === 0" class="admin-card-empty">
              Noch keine ausreichenden Daten vorhanden
            </div>
            <div v-else class="admin-row-list">
              <div v-for="(entry, idx) in trendsData.popular_attributes" :key="entry.item_name" class="admin-attr-group-row" :class="{ 'has-border-top': idx > 0 }">
                <div class="admin-attr-item-head">
                  <CategoryIcon :name="entry.item_name" :category="entry.category" :size="20" />
                  <span class="admin-row-title">{{ entry.item_name }}</span>
                </div>
                <div class="admin-attr-chips">
                  <span v-for="attr in entry.attributes" :key="attr.label" class="admin-attr-chip">
                    {{ attr.label }} ({{ attr.count }}×)
                  </span>
                </div>
              </div>
            </div>
          </section>

          <!-- 4. Top-Artikel & Ausverkauft-Hotspots -->
          <section class="admin-card">
            <div class="admin-card-title-row">
              <span class="admin-card-kicker">4. AKTIVITÄT</span>
              <h2 class="admin-card-title">Top-Artikel &amp; Ausverkauft-Hotspots</h2>
            </div>
            <div class="admin-hotspots-grid">
              <div class="admin-hotspot-col">
                <div class="admin-hotspot-heading">Meistgekauft</div>
                <div v-if="trendsData.top_purchased.length === 0" class="admin-card-empty">
                  Noch keine ausreichenden Daten vorhanden
                </div>
                <div v-else class="admin-row-list">
                  <div v-for="(item, idx) in trendsData.top_purchased" :key="item.name" class="admin-data-row compact" :class="{ 'has-border-top': idx > 0 }">
                    <div class="admin-row-main">
                      <span class="admin-row-title">{{ item.name }}</span>
                    </div>
                    <span class="admin-count-pill">{{ item.count }}×</span>
                  </div>
                </div>
              </div>

              <div class="admin-hotspot-col">
                <div class="admin-hotspot-heading">Oft ausverkauft</div>
                <div v-if="trendsData.top_unavailable.length === 0" class="admin-card-empty">
                  Noch keine ausreichenden Daten vorhanden
                </div>
                <div v-else class="admin-row-list">
                  <div v-for="(item, idx) in trendsData.top_unavailable" :key="item.name" class="admin-data-row compact" :class="{ 'has-border-top': idx > 0 }">
                    <div class="admin-row-main">
                      <span class="admin-row-title">{{ item.name }}</span>
                    </div>
                    <span class="admin-count-pill admin-count-pill--warn">{{ item.count }}×</span>
                  </div>
                </div>
              </div>
            </div>
          </section>
        </template>
      </div>

      <!-- TAB 3: PREISE -->
      <div v-else class="admin-tab-panel">
        <section class="admin-kpi-grid">
          <div class="admin-kpi-card">
            <span class="admin-kpi-value">{{ pricesData.global_median_count }}</span>
            <span class="admin-kpi-label">Global-Median</span>
          </div>
          <div class="admin-kpi-card">
            <span class="admin-kpi-value">{{ pricesData.reference_only_count }}</span>
            <span class="admin-kpi-label">Richtpreis</span>
          </div>
          <div class="admin-kpi-card">
            <span class="admin-kpi-value">{{ pricesData.unpriced_count }}</span>
            <span class="admin-kpi-label">Ohne Preis</span>
          </div>
        </section>

        <button
          type="button"
          class="admin-primary-action-btn full-width"
          :disabled="!isOnline || isRecalculatingPrices"
          @click="recalculateAllMedians"
        >
          <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor">
            <path d="M17.65 6.35A7.958 7.958 0 0 0 12 4c-4.42 0-7.99 3.58-7.99 8s3.57 8 7.99 8c3.73 0 6.84-2.55 7.73-6h-2.08A5.99 5.99 0 0 1 12 18c-3.31 0-6-2.69-6-6s2.69-6 6-6c1.66 0 3.14.69 4.22 1.78L13 11h7V4l-2.35 2.35z"/>
          </svg>
          <span>{{ isRecalculatingPrices ? 'Berechne...' : 'Mediane jetzt neu berechnen' }}</span>
        </button>

        <div v-if="isLoadingPrices" class="admin-empty-card">Preisdaten werden geladen...</div>
        <template v-else>
          <section class="admin-card">
            <div class="admin-card-title-row">
              <span class="admin-card-kicker">ROLLIERENDES 120-TAGE-FENSTER</span>
              <h2 class="admin-card-title">Aktive globale Mediane ({{ pricesData.active_medians.length }})</h2>
            </div>
            <div v-if="pricesData.active_medians.length === 0" class="admin-card-empty">
              Noch keine aktiven globalen Preismediane vorhanden
            </div>
            <div v-else class="admin-row-list">
              <div
                v-for="(row, idx) in pricesData.active_medians"
                :key="`${row.price_key_type}-${row.price_key}-${row.pack_count || 1}`"
                class="admin-data-row"
                :class="{ 'has-border-top': idx > 0 }"
              >
                <div class="admin-row-main">
                  <div class="admin-price-name-row">
                    <span class="admin-row-title">{{ row.display_name }}</span>
                    <span
                      class="admin-price-source-pill"
                      :class="row.source === 'crowd' ? 'is-crowd' : 'is-external'"
                    >
                      {{ row.source === 'crowd' ? 'Global-Median' : 'Open Prices' }}
                    </span>
                  </div>
                  <div class="admin-row-sub">
                    <span v-if="row.source === 'crowd'">{{ row.contributor_count }} {{ row.contributor_count === 1 ? 'Nutzer' : 'Nutzer' }}</span>
                    <span v-else>Open Prices</span>
                    <span>·</span>
                    <span>{{ formatAgeLabel(row.updated_at) }}</span>
                    <span v-if="row.price_key_type === 'barcode'">· EAN {{ row.price_key }}</span>
                  </div>
                </div>
                <span class="admin-price-val">{{ formatEurExact(row.median_price_eur) }}</span>
              </div>
            </div>
          </section>

          <section class="admin-card">
            <div class="admin-card-title-row">
              <span class="admin-card-kicker">FEHLENDE SCHÄTZWERTE</span>
              <h2 class="admin-card-title">Top-Artikel ohne Preis</h2>
            </div>
            <div v-if="pricesData.unpriced_top_items.length === 0" class="admin-card-empty">
              Alle häufigen Artikel sind aktuell abgedeckt
            </div>
            <div v-else class="admin-row-list">
              <div v-for="(item, idx) in pricesData.unpriced_top_items" :key="item.name" class="admin-data-row" :class="{ 'has-border-top': idx > 0 }">
                <div class="admin-row-main">
                  <span class="admin-row-title">{{ item.name }}</span>
                  <div class="admin-row-sub">
                    <span class="admin-cat-dot" :style="{ backgroundColor: CATEGORY_COLORS[item.category] || '#94A3B8' }"></span>
                    <span>{{ item.category }}</span>
                  </div>
                </div>
                <span class="admin-count-pill">{{ item.usage_count }}×</span>
              </div>
            </div>
          </section>
        </template>
      </div>
    </main>

    <!-- CREATE USER DIALOG -->
    <teleport to="body">
      <div v-if="showCreateUserModal" class="ks-dialog-backdrop" @click.self="showCreateUserModal = false">
        <div class="ks-dialog admin-create-dialog" role="dialog" aria-modal="true" aria-labelledby="create-user-title">
          <div class="admin-dialog-head">
            <h3 id="create-user-title" class="admin-dialog-title">Neuen Nutzer anlegen</h3>
            <button type="button" class="admin-reset-close" @click="showCreateUserModal = false" aria-label="Schließen">
              <UiIcon name="ui-schliessen" :size="16" color="#94a3b8" />
            </button>
          </div>
          <p class="admin-dialog-sub">
            Das Konto wird direkt im Status „Aktiv“ erstellt und kann sich sofort anmelden.
          </p>

          <div v-if="createUserError" class="admin-dialog-error">{{ createUserError }}</div>

          <div class="admin-form-group">
            <label class="admin-form-label" for="new-user-name">Anzeigename</label>
            <input
              id="new-user-name"
              v-model="newUserForm.display_name"
              type="text"
              class="admin-form-input"
              placeholder="z. B. Max"
            />
          </div>
          <div class="admin-form-group">
            <label class="admin-form-label" for="new-user-email">E-Mail-Adresse</label>
            <input
              id="new-user-email"
              v-model="newUserForm.email"
              type="email"
              class="admin-form-input"
              placeholder="max@beispiel.de"
            />
          </div>
          <div class="admin-form-group">
            <label class="admin-form-label" for="new-user-password">Initialpasswort (min. 6 Zeichen)</label>
            <input
              id="new-user-password"
              v-model="newUserForm.password"
              type="password"
              class="admin-form-input"
              placeholder="••••••"
            />
          </div>
          <div class="admin-form-group">
            <span class="admin-form-label">Rolle</span>
            <div class="profile-seg-control" role="group" aria-label="Rolle wählen">
              <button
                type="button"
                class="profile-seg-btn"
                :class="{ active: !newUserForm.is_admin }"
                @click="newUserForm.is_admin = false"
              >
                Mitglied
              </button>
              <button
                type="button"
                class="profile-seg-btn"
                :class="{ active: newUserForm.is_admin }"
                @click="newUserForm.is_admin = true"
              >
                Admin
              </button>
            </div>
          </div>

          <div class="admin-dialog-actions">
            <button type="button" class="admin-dialog-cancel" @click="showCreateUserModal = false">Abbrechen</button>
            <button type="button" class="admin-dialog-submit" :disabled="isCreatingUser" @click="submitCreateUser">
              {{ isCreatingUser ? 'Wird angelegt...' : 'Nutzer anlegen' }}
            </button>
          </div>
        </div>
      </div>
    </teleport>

    <!-- DELETE USER CONFIRMATION -->
    <ConfirmModal
      :is-open="Boolean(userToDelete)"
      :title="`„${userToDelete?.display_name || ''}“ wirklich löschen?`"
      message="Alle privaten Daten, Bonuskarten, gelernten Zuordnungen und persönlichen Preise dieses Kontos werden unwiderruflich entfernt. Geteilte Einkaufslisten bleiben für verbleibende Mitglieder erhalten."
      confirm-text="Dauerhaft löschen"
      cancel-text="Abbrechen"
      :is-danger="true"
      @confirm="executeDeleteUser"
      @cancel="userToDelete = null"
    />
  </div>
</template>

<style scoped>
.admin-topbar {
  justify-content: space-between;
}

.admin-topbar-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.page-title {
  margin: 0;
  font-size: 19px;
  font-weight: 700;
  color: #f8fafc;
}

.admin-content {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.admin-offline-banner {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  border-radius: 14px;
  background: rgba(245, 158, 11, 0.14);
  border: 1px solid rgba(245, 158, 11, 0.35);
  color: #fde68a;
  font-size: 13px;
  line-height: 1.35;
}

.admin-tabs-bar {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 4px;
  padding: 4px;
  border-radius: 14px;
  background: rgba(15, 23, 42, 0.78);
  border: 1px solid rgba(148, 163, 184, 0.16);
}

.profile-seg-btn {
  min-height: 40px;
  border: none;
  border-radius: 10px;
  background: transparent;
  color: #94a3b8;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.profile-seg-btn.active {
  background: rgba(56, 189, 248, 0.18);
  color: #e0f2fe;
}

.admin-tab-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.admin-kpi-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.admin-kpi-card {
  background: rgba(15, 23, 42, 0.78);
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 16px;
  padding: 12px 10px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
}

.admin-kpi-value {
  font-size: 22px;
  font-weight: 800;
  color: #38bdf8;
  font-variant-numeric: tabular-nums;
}

.admin-kpi-label {
  font-size: 11px;
  font-weight: 600;
  color: #94a3b8;
  text-align: center;
}

.admin-toolbar {
  display: flex;
  gap: 8px;
  align-items: stretch;
  flex-wrap: wrap;
}

.admin-search-box {
  flex: 1 1 180px;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 12px;
  min-height: 42px;
  border-radius: 12px;
  background: rgba(15, 23, 42, 0.8);
  border: 1px solid rgba(148, 163, 184, 0.18);
}

.admin-search-input {
  flex: 1;
  min-width: 0;
  background: transparent;
  border: none;
  outline: none;
  color: #f8fafc;
  font-size: 14px;
}

.admin-search-input::placeholder {
  color: #64748b;
}

.admin-create-btn,
.admin-primary-action-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 42px;
  padding: 0 14px;
  border-radius: 12px;
  border: none;
  background: linear-gradient(135deg, #0ea5e9 0%, #2563eb 100%);
  color: #ffffff;
  font-size: 13px;
  font-weight: 700;
  cursor: pointer;
  flex-shrink: 0;
}

.admin-primary-action-btn.full-width {
  width: 100%;
}

.admin-create-btn:disabled,
.admin-primary-action-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.admin-filter-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.admin-filter-pill {
  min-height: 32px;
  padding: 4px 11px;
  border-radius: 999px;
  border: 1px solid rgba(148, 163, 184, 0.18);
  background: rgba(15, 23, 42, 0.72);
  color: #94a3b8;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.admin-filter-pill.active {
  background: rgba(56, 189, 248, 0.18);
  border-color: rgba(56, 189, 248, 0.45);
  color: #bae6fd;
}

.admin-reset-banner {
  background: rgba(15, 23, 42, 0.88);
  border: 1px solid rgba(56, 189, 248, 0.38);
  border-radius: 16px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.admin-reset-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.admin-reset-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 700;
  color: #e0f2fe;
}

.admin-reset-close {
  width: 28px;
  height: 28px;
  border-radius: 8px;
  border: none;
  background: rgba(30, 41, 59, 0.8);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}

.admin-reset-url {
  font-size: 12px;
  color: #94a3b8;
  word-break: break-all;
  background: rgba(10, 15, 26, 0.65);
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 10px;
  padding: 8px 10px;
}

.admin-reset-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.admin-user-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.admin-user-card {
  background: rgba(15, 23, 42, 0.78);
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 16px;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.admin-user-head {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}

.admin-user-avatar {
  width: 40px;
  height: 40px;
  border-radius: 999px;
  background: rgba(30, 41, 59, 0.9);
  border: 1px solid rgba(148, 163, 184, 0.25);
  color: #e2e8f0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  font-weight: 800;
  flex-shrink: 0;
}

.admin-user-avatar.is-admin {
  background: rgba(56, 189, 248, 0.18);
  border-color: rgba(56, 189, 248, 0.45);
  color: #7dd3fc;
}

.admin-user-identity {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.admin-user-name-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.admin-user-name {
  font-size: 15px;
  font-weight: 700;
  color: #f8fafc;
}

.admin-user-email {
  font-size: 13px;
  color: #94a3b8;
  word-break: break-all;
}

.admin-user-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 12px;
  color: #64748b;
  margin-top: 2px;
}

.admin-badge {
  font-size: 11px;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 6px;
}

.admin-badge--active {
  background: rgba(34, 197, 94, 0.16);
  color: #86efac;
}

.admin-badge--pending {
  background: rgba(245, 158, 11, 0.18);
  color: #fde68a;
}

.admin-badge--locked {
  background: rgba(239, 68, 68, 0.16);
  color: #fca5a5;
}

.admin-badge--role-admin {
  background: rgba(56, 189, 248, 0.18);
  color: #7dd3fc;
}

.admin-badge--role-member {
  background: rgba(148, 163, 184, 0.14);
  color: #94a3b8;
}

.admin-user-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
}

.admin-chip-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 34px;
  padding: 5px 10px;
  border-radius: 999px;
  border: 1px solid rgba(148, 163, 184, 0.2);
  background: rgba(30, 41, 59, 0.72);
  color: #cbd5e1;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.admin-chip-btn--primary {
  background: rgba(56, 189, 248, 0.18);
  border-color: rgba(56, 189, 248, 0.4);
  color: #bae6fd;
}

.admin-chip-btn--success {
  background: rgba(34, 197, 94, 0.16);
  border-color: rgba(34, 197, 94, 0.35);
  color: #86efac;
}

.admin-chip-btn--warn {
  background: rgba(245, 158, 11, 0.15);
  border-color: rgba(245, 158, 11, 0.35);
  color: #fde68a;
}

.admin-chip-btn--danger {
  background: rgba(239, 68, 68, 0.15);
  border-color: rgba(239, 68, 68, 0.35);
  color: #fca5a5;
}

.admin-chip-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.admin-trends-header {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.admin-subtle-note {
  margin: 0;
  font-size: 12.5px;
  color: #94a3b8;
  line-height: 1.4;
}

.admin-card {
  background: rgba(15, 23, 42, 0.78);
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 16px;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.admin-card-title-row {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.admin-card-kicker {
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.06em;
  color: #64748b;
}

.admin-card-title {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  color: #f8fafc;
}

.admin-card-empty,
.admin-empty-card {
  padding: 14px;
  text-align: center;
  font-size: 13px;
  color: #64748b;
}

.admin-empty-card {
  background: rgba(15, 23, 42, 0.72);
  border: 1px solid rgba(148, 163, 184, 0.12);
  border-radius: 16px;
}

.admin-row-list {
  display: flex;
  flex-direction: column;
}

.admin-data-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 9px 0;
}

.admin-data-row.compact {
  padding: 7px 0;
}

.admin-data-row.has-border-top,
.admin-attr-group-row.has-border-top {
  border-top: 1px solid rgba(148, 163, 184, 0.12);
}

.admin-row-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.admin-row-title {
  font-size: 13.5px;
  font-weight: 600;
  color: #e2e8f0;
  word-break: break-word;
}

.admin-row-sub {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 12px;
  color: #94a3b8;
}

.admin-cat-dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  flex-shrink: 0;
}

.admin-count-pill {
  font-size: 12px;
  font-weight: 700;
  color: #7dd3fc;
  background: rgba(56, 189, 248, 0.14);
  padding: 3px 9px;
  border-radius: 999px;
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}

.admin-count-pill--warn {
  color: #fca5a5;
  background: rgba(239, 68, 68, 0.16);
}

.admin-attr-group-row {
  padding: 10px 0;
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.admin-attr-item-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.admin-attr-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.admin-attr-chip {
  font-size: 11.5px;
  font-weight: 600;
  color: #cbd5e1;
  background: rgba(30, 41, 59, 0.8);
  border: 1px solid rgba(148, 163, 184, 0.18);
  padding: 3px 9px;
  border-radius: 999px;
}

.admin-hotspots-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 12px;
}

.admin-hotspot-col {
  background: rgba(10, 15, 26, 0.55);
  border: 1px solid rgba(148, 163, 184, 0.12);
  border-radius: 12px;
  padding: 10px 12px;
}

.admin-hotspot-heading {
  font-size: 12px;
  font-weight: 700;
  color: #38bdf8;
  margin-bottom: 4px;
}

.admin-price-name-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.admin-price-source-pill {
  font-size: 10.5px;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 999px;
}

.admin-price-source-pill.is-crowd {
  background: rgba(34, 197, 94, 0.16);
  color: #86efac;
}

.admin-price-source-pill.is-external {
  background: rgba(56, 189, 248, 0.16);
  color: #7dd3fc;
}

.admin-price-val {
  font-size: 14px;
  font-weight: 800;
  color: #f8fafc;
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}

/* Create User Dialog */
.ks-dialog-backdrop {
  position: fixed;
  inset: 0;
  z-index: 9995;
  background: rgba(6, 10, 19, 0.68);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}

.admin-create-dialog {
  width: 100%;
  max-width: 420px;
  border-radius: 20px;
  padding: 18px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.admin-dialog-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.admin-dialog-title {
  margin: 0;
  font-size: 17px;
  font-weight: 700;
  color: #f8fafc;
}

.admin-dialog-sub {
  margin: 0;
  font-size: 12.5px;
  color: #94a3b8;
  line-height: 1.4;
}

.admin-dialog-error {
  padding: 9px 12px;
  border-radius: 10px;
  background: rgba(239, 68, 68, 0.16);
  border: 1px solid rgba(239, 68, 68, 0.38);
  color: #fca5a5;
  font-size: 12.5px;
}

.admin-form-group {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.admin-form-label {
  font-size: 12px;
  font-weight: 600;
  color: #cbd5e1;
}

.admin-form-input {
  min-height: 42px;
  padding: 8px 12px;
  border-radius: 12px;
  border: 1px solid rgba(148, 163, 184, 0.22);
  background: rgba(10, 15, 26, 0.72);
  color: #f8fafc;
  font-size: 14px;
  outline: none;
}

.admin-form-input:focus {
  border-color: #38bdf8;
}

.admin-dialog-actions {
  display: flex;
  gap: 8px;
  margin-top: 4px;
}

.admin-dialog-cancel,
.admin-dialog-submit {
  flex: 1;
  min-height: 42px;
  border-radius: 12px;
  border: none;
  font-size: 14px;
  font-weight: 700;
  cursor: pointer;
}

.admin-dialog-cancel {
  background: rgba(30, 41, 59, 0.85);
  color: #cbd5e1;
}

.admin-dialog-submit {
  background: linear-gradient(135deg, #0ea5e9 0%, #2563eb 100%);
  color: #ffffff;
}

.admin-dialog-submit:disabled {
  opacity: 0.5;
  cursor: wait;
}
</style>
