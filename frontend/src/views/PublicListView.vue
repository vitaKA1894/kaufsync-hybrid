<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { apiUrl } from '../config/api';
import StoreLogo from '../components/StoreLogo.vue';
import CategoryIcon from '../components/CategoryIcon.vue';
import UiIcon from '../components/UiIcon.vue';
import CostBreakdownSheet from '../components/CostBreakdownSheet.vue';
import {
  CATEGORIES,
  DEFAULT_CATEGORY_ORDER,
  DEFAULT_FALLBACK_CATEGORY,
  normalizeCategory
} from '../utils/categories';
import { isItemUnavailable } from '../utils/itemTransfer';
import { computeListCheckoutSummary } from '../utils/priceEstimator';

const route = useRoute();
const router = useRouter();
const token = route.params.token;

const list = ref(null);
const showCostBreakdown = ref(false);
const isLoading = ref(true);
const isRefreshing = ref(false);
const errorMessage = ref('');
const lastUpdated = ref(null);
const searchQuery = ref('');
const filterMode = ref('active'); // 'active', 'all', 'completed'

const VIEW_MODE_STORAGE_KEY = 'ks_readonly_view_mode';
const loadSavedViewMode = () => {
  try {
    const saved = localStorage.getItem(VIEW_MODE_STORAGE_KEY);
    return saved === 'grid' ? 'grid' : 'list';
  } catch (e) {
    return 'list';
  }
};
const viewMode = ref(loadSavedViewMode()); // 'list' | 'grid'
const setViewMode = (mode) => {
  viewMode.value = mode === 'grid' ? 'grid' : 'list';
  try {
    localStorage.setItem(VIEW_MODE_STORAGE_KEY, viewMode.value);
  } catch (e) {}
};

// Local client-side checked items (for convenience during shopping in store)
const localChecked = ref(new Set());
let pollInterval = null;

const loadLocalChecked = () => {
  try {
    const saved = localStorage.getItem(`ks_readonly_checked_${token}`);
    if (saved) {
      localChecked.value = new Set(JSON.parse(saved));
    }
  } catch (e) {}
};

const saveLocalChecked = () => {
  try {
    localStorage.setItem(
      `ks_readonly_checked_${token}`,
      JSON.stringify(Array.from(localChecked.value))
    );
  } catch (e) {}
};

const toggleLocalCheck = (itemId) => {
  const next = new Set(localChecked.value);
  if (next.has(itemId)) {
    next.delete(itemId);
  } else {
    next.add(itemId);
  }
  localChecked.value = next;
  saveLocalChecked();
};

const clearLocalChecks = () => {
  localChecked.value = new Set();
  saveLocalChecked();
};

const fetchList = async (isBackground = false) => {
  if (!isBackground) {
    if (!list.value) isLoading.value = true;
    else isRefreshing.value = true;
  }
  errorMessage.value = '';

  try {
    const res = await fetch(apiUrl(`/api/public/list/${token}`));
    if (res.status === 404) {
      errorMessage.value = 'Diese Einkaufsliste ist nicht mehr öffentlich freigegeben oder der Link ist ungültig.';
      list.value = null;
      return;
    }
    if (!res.ok) {
      throw new Error(`Fehler beim Laden (${res.status})`);
    }

    const data = await res.json();
    list.value = data;
    lastUpdated.value = new Date();

    // Prune deleted/removed item IDs while keeping unchanged local checks
    const validIds = new Set((data.items || []).map(i => i.id));
    let changed = false;
    const pruned = new Set();
    for (const id of localChecked.value) {
      if (validIds.has(id)) {
        pruned.add(id);
      } else {
        changed = true;
      }
    }
    if (changed) {
      localChecked.value = pruned;
      saveLocalChecked();
    }
  } catch (err) {
    if (!list.value) {
      errorMessage.value = 'Verbindung zum Server fehlgeschlagen. Bitte prüfe deine Internetverbindung.';
    }
  } finally {
    isLoading.value = false;
    isRefreshing.value = false;
  }
};

onMounted(() => {
  loadLocalChecked();
  fetchList();
  pollInterval = setInterval(() => {
    fetchList(true);
  }, 15000);
});

onUnmounted(() => {
  if (pollInterval) clearInterval(pollInterval);
});

const getCategoryDef = (catName) => {
  return CATEGORIES.find(c => c.name === catName) || CATEGORIES[CATEGORIES.length - 1];
};

const effectiveCategoryOrder = computed(() => {
  const raw = list.value?.category_order;
  if (!raw) return DEFAULT_CATEGORY_ORDER;
  try {
    const parsed = typeof raw === 'string' ? JSON.parse(raw) : raw;
    if (Array.isArray(parsed) && parsed.length > 0) {
      const normalized = [];
      const seen = new Set();
      for (const entry of parsed) {
        const mapped = normalizeCategory(entry);
        if (!seen.has(mapped)) {
          seen.add(mapped);
          normalized.push(mapped);
        }
      }
      for (const fallback of DEFAULT_CATEGORY_ORDER) {
        if (!seen.has(fallback)) {
          seen.add(fallback);
          normalized.push(fallback);
        }
      }
      return normalized;
    }
  } catch (e) {}
  return DEFAULT_CATEGORY_ORDER;
});

const parseTags = (tagsStr) => {
  if (!tagsStr) return [];
  try {
    const res = typeof tagsStr === 'string' ? JSON.parse(tagsStr) : tagsStr;
    if (Array.isArray(res)) return res;
    if (typeof tagsStr === 'string') return tagsStr.split(',').map(s => s.trim()).filter(Boolean);
    return [];
  } catch (e) {
    if (typeof tagsStr === 'string') return tagsStr.split(',').map(s => s.trim()).filter(Boolean);
    return [];
  }
};

const getRegularTags = (tagsStr) => {
  return parseTags(tagsStr).filter(t => !['dringend', 'angebot', "wenn's passt"].includes(t.toLowerCase()));
};

const getUrgencyTags = (tagsStr) => {
  return parseTags(tagsStr).filter(t => ['dringend', 'angebot', "wenn's passt"].includes(t.toLowerCase()));
};

const formatItemSubtitle = (item) => {
  const parts = [...getRegularTags(item.tags)];
  const note = String(item.note || '').trim();
  if (note && !parts.some(p => p.toLowerCase() === note.toLowerCase())) {
    parts.push(note);
  }
  return parts.join(', ');
};

const normalizedItems = computed(() => {
  if (!list.value || !list.value.items) return [];

  return list.value.items.map(item => {
    const isCompleted = item.status === 'completed' || localChecked.value.has(item.id);
    const category = normalizeCategory(item.category, item.name);
    const subtitle = formatItemSubtitle(item);
    const urgencyTags = getUrgencyTags(item.tags);
    const qty = Math.max(1, Number(item.quantity) || 1);
    return {
      ...item,
      quantity: qty,
      isCompleted,
      category,
      subtitle,
      urgencyTags
    };
  });
});

const checkoutSummary = computed(() => {
  if (!normalizedItems.value.length) {
    return { hasAnyPriced: false, totalEur: 0, pillLabel: '' };
  }
  return computeListCheckoutSummary(normalizedItems.value, {});
});

const filteredItems = computed(() => {
  let items = normalizedItems.value;

  if (searchQuery.value.trim()) {
    const q = searchQuery.value.toLowerCase().trim();
    items = items.filter(i =>
      i.name.toLowerCase().includes(q) ||
      (i.subtitle && i.subtitle.toLowerCase().includes(q)) ||
      (i.category && i.category.toLowerCase().includes(q))
    );
  }

  if (filterMode.value === 'active') {
    return items.filter(i => !i.isCompleted);
  } else if (filterMode.value === 'completed') {
    return items.filter(i => i.isCompleted);
  }
  return items;
});

const groupedCategories = computed(() => {
  const groups = {};
  for (const item of filteredItems.value) {
    const cat = item.category || DEFAULT_FALLBACK_CATEGORY;
    if (!groups[cat]) groups[cat] = [];
    groups[cat].push(item);
  }

  const order = effectiveCategoryOrder.value;
  return Object.keys(groups)
    .sort((a, b) => {
      const idxA = order.indexOf(a);
      const idxB = order.indexOf(b);
      if (idxA === -1 && idxB === -1) return a.localeCompare(b);
      if (idxA === -1) return 1;
      if (idxB === -1) return -1;
      return idxA - idxB;
    })
    .map(cat => ({
      name: cat,
      def: getCategoryDef(cat),
      items: groups[cat]
    }));
});

const activeCount = computed(() => normalizedItems.value.filter(i => !i.isCompleted).length);
const completedCount = computed(() => normalizedItems.value.filter(i => i.isCompleted).length);
const totalCount = computed(() => normalizedItems.value.length);

const formattedTime = computed(() => {
  if (!lastUpdated.value) return '';
  return lastUpdated.value.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
});
</script>

<template>
  <div class="public-view-container">
    <!-- SEAMLESS TOP HEADER -->
    <header class="public-header">
      <div class="brand-row">
        <div class="brand-badge">
          <img src="/kaufsync-logo.png" alt="Kaufpilot Logo" class="brand-logo-img" />
          <span class="brand-text">Kaufpilot</span>
        </div>
        <div class="badge-readonly">
          <span class="pulse-dot"></span>
          <span>Nur-Lesen</span>
        </div>
      </div>
    </header>

    <!-- MAIN CONTENT -->
    <main class="public-main">
      <!-- LOADING STATE -->
      <div v-if="isLoading" class="state-card loading-state">
        <div class="spinner"></div>
        <p>Lade Einkaufsliste...</p>
      </div>

      <!-- ERROR STATE -->
      <div v-else-if="errorMessage" class="state-card error-state">
        <div class="state-icon">🔒</div>
        <h2 class="state-title">Link nicht verfügbar</h2>
        <p class="state-desc">{{ errorMessage }}</p>
        <button class="ks-btn-pill-primary" style="margin-top: 16px;" @click="fetchList()">
          Erneut versuchen
        </button>
      </div>

      <!-- LIST CONTENT -->
      <div v-else-if="list" class="list-wrapper">
        <!-- MARKET HERO CARD -->
        <div class="hero-card">
          <div class="hero-header">
            <div class="store-badge">
              <StoreLogo :name="list.name || list.icon_name" :size="44" />
            </div>
            <div class="hero-info">
              <h1 class="list-title">{{ list.name }}</h1>
              <div class="list-meta">
                <span>{{ totalCount }} Artikel</span>
                <span class="meta-dot">·</span>
                <span class="meta-active">{{ activeCount }} offen</span>
                <template v-if="completedCount > 0">
                  <span class="meta-dot">·</span>
                  <span class="meta-done">{{ completedCount }} erledigt</span>
                </template>
                <template v-if="checkoutSummary.hasAnyPriced && checkoutSummary.totalEur > 0">
                  <span class="meta-dot">·</span>
                  <button type="button" class="meta-cost-btn" @click="showCostBreakdown = true">
                    {{ checkoutSummary.pillLabel }}
                  </button>
                </template>
              </div>
            </div>
            <button
              class="refresh-btn"
              :class="{ 'is-spinning': isRefreshing }"
              :title="'Aktualisieren (Zuletzt: ' + formattedTime + ')'"
              @click="fetchList()"
              aria-label="Liste aktualisieren"
            >
              <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">
                <path d="M17.65 6.35C16.2 4.9 14.21 4 12 4c-4.42 0-7.99 3.58-7.99 8s3.57 8 7.99 8c3.73 0 6.84-2.55 7.73-6h-2.08c-.82 2.33-3.04 4-5.65 4-3.31 0-6-2.69-6-6s2.69-6 6-6c1.66 0 3.14.69 4.22 1.78L13 11h7V4l-2.35 2.35z"/>
              </svg>
            </button>
          </div>

          <div class="local-check-tip">
            <span class="tip-text">Tippe auf einen Artikel, um ihn im Laden für dich abzuhaken.</span>
            <button v-if="localChecked.size > 0" class="clear-checks-btn" @click="clearLocalChecks">
              Zurücksetzen
            </button>
          </div>
        </div>

        <!-- SEARCH & FILTER + VIEW TOGGLE -->
        <div class="filter-bar">
          <div class="search-input-wrapper">
            <UiIcon name="ui-suche" :size="17" color="#94a3b8" class="search-icon" />
            <input
              v-model="searchQuery"
              type="text"
              placeholder="Artikel suchen..."
              class="search-input"
            />
            <button
              v-if="searchQuery"
              type="button"
              class="clear-search"
              @click="searchQuery = ''"
              aria-label="Suche löschen"
            >
              <UiIcon name="ui-schliessen" :size="13" color="#cbd5e1" />
            </button>
          </div>

          <div class="filter-controls-row">
            <div class="pill-tabs">
              <button
                type="button"
                class="pill-tab"
                :class="{ active: filterMode === 'active' }"
                @click="filterMode = 'active'"
              >
                Offen ({{ activeCount }})
              </button>
              <button
                type="button"
                class="pill-tab"
                :class="{ active: filterMode === 'all' }"
                @click="filterMode = 'all'"
              >
                Alle ({{ totalCount }})
              </button>
              <button
                v-if="completedCount > 0"
                type="button"
                class="pill-tab"
                :class="{ active: filterMode === 'completed' }"
                @click="filterMode = 'completed'"
              >
                Erledigt ({{ completedCount }})
              </button>
            </div>

            <div class="view-toggle" role="group" aria-label="Ansicht wechseln">
              <button
                type="button"
                class="view-toggle-btn"
                :class="{ active: viewMode === 'list' }"
                @click="setViewMode('list')"
                aria-label="Listenansicht"
                title="Listenansicht"
              >
                <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor">
                  <path d="M4 6h16v2H4V6zm0 5h16v2H4v-2zm0 5h16v2H4v-2z"/>
                </svg>
              </button>
              <button
                type="button"
                class="view-toggle-btn"
                :class="{ active: viewMode === 'grid' }"
                @click="setViewMode('grid')"
                aria-label="3-Spalten-Gridansicht"
                title="3-Spalten-Gridansicht"
              >
                <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor">
                  <path d="M3 3h5v5H3V3zm6.5 0h5v5h-5V3zM16 3h5v5h-5V3zM3 9.5h5v5H3v-5zm6.5 0h5v5h-5v-5zm6.5 0h5v5h-5v-5zM3 16h5v5H3v-5zm6.5 0h5v5h-5v-5zm6.5 0h5v5h-5v-5z"/>
                </svg>
              </button>
            </div>
          </div>
        </div>

        <!-- EMPTY STATE -->
        <div v-if="filteredItems.length === 0" class="empty-state">
          <p v-if="searchQuery">Keine passenden Artikel gefunden</p>
          <p v-else-if="filterMode === 'active'">Alles erledigt! Keine offenen Artikel.</p>
          <p v-else>Diese Liste hat aktuell keine Artikel.</p>
          <button
            v-if="searchQuery"
            type="button"
            class="empty-reset-btn"
            @click="searchQuery = ''"
          >
            Suche zurücksetzen
          </button>
        </div>

        <!-- 15 AISLE CATEGORIES (LIST OR 3-COLUMN GRID) -->
        <div v-else class="categories-list">
          <section
            v-for="group in groupedCategories"
            :key="group.name"
            class="category-section"
          >
            <div
              class="category-accent-bar"
              :style="{ color: group.def.color, backgroundColor: group.def.color }"
            ></div>

            <div class="category-content">
              <h2 class="category-heading" :style="{ color: group.def.color }">
                <span>{{ group.name }}</span>
                <span
                  class="category-count-pill"
                  :style="{
                    backgroundColor: 'color-mix(in srgb, ' + group.def.color + ' 20%, transparent)',
                    color: group.def.color
                  }"
                >
                  {{ group.items.length }}
                </span>
              </h2>

              <!-- READ-ONLY LIST VIEW -->
              <div v-if="viewMode === 'list'" class="ro-items-list">
                <div
                  v-for="item in group.items"
                  :key="item.id"
                  class="ro-list-row"
                  :class="{
                    'is-completed': item.isCompleted,
                    'is-unavailable': isItemUnavailable(item)
                  }"
                  @click="toggleLocalCheck(item.id)"
                >
                  <div
                    class="ro-check"
                    :class="{ checked: item.isCompleted }"
                    :style="item.isCompleted ? { borderColor: group.def.color, backgroundColor: group.def.color } : {}"
                  >
                    <svg v-if="item.isCompleted" viewBox="0 0 24 24" width="13" height="13" fill="currentColor">
                      <path d="M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z"/>
                    </svg>
                  </div>

                  <div
                    class="ro-list-icon"
                    :style="{ color: isItemUnavailable(item) ? '#fbbf24' : group.def.color }"
                  >
                    <CategoryIcon :name="item.name" :category="item.category" size="30" />
                  </div>

                  <div class="ro-list-info">
                    <div class="ro-list-title-row">
                      <span class="ro-list-name">{{ item.name }}</span>
                      <span v-if="isItemUnavailable(item)" class="ro-unavailable-badge">Ausverkauft</span>
                    </div>
                    <span v-if="item.subtitle" class="ro-list-subtitle">{{ item.subtitle }}</span>
                  </div>

                  <div class="ro-list-right">
                    <div v-if="item.urgencyTags.length > 0" class="ro-flag-icons">
                      <UiIcon
                        v-for="tag in item.urgencyTags"
                        :key="tag"
                        :name="tag === 'Dringend' ? 'ui-dringend' : (tag === 'Angebot' ? 'ui-angebot' : 'ui-wenns-passt')"
                        :size="14"
                        :color="group.def.color"
                      />
                    </div>
                    <span
                      class="ro-qty-badge"
                      :style="{
                        color: group.def.color,
                        backgroundColor: 'color-mix(in srgb, ' + group.def.color + ' 16%, transparent)'
                      }"
                    >
                      {{ item.quantity }}×
                    </span>
                  </div>
                </div>
              </div>

              <!-- READ-ONLY 3-COLUMN GRID VIEW -->
              <div v-else class="ro-grid">
                <div
                  v-for="item in group.items"
                  :key="item.id"
                  class="ro-grid-card"
                  :class="{
                    'is-completed': item.isCompleted,
                    'is-unavailable': isItemUnavailable(item)
                  }"
                  @click="toggleLocalCheck(item.id)"
                >
                  <div
                    class="ro-grid-glow"
                    :style="{ backgroundColor: isItemUnavailable(item) ? '#f59e0b' : group.def.color }"
                  ></div>

                  <div v-if="item.urgencyTags.length > 0" class="ro-grid-flags">
                    <UiIcon
                      v-for="tag in item.urgencyTags"
                      :key="tag"
                      :name="tag === 'Dringend' ? 'ui-dringend' : (tag === 'Angebot' ? 'ui-angebot' : 'ui-wenns-passt')"
                      :size="13"
                      :color="group.def.color"
                    />
                  </div>

                  <div
                    v-if="item.isCompleted"
                    class="ro-grid-check"
                    :style="{ backgroundColor: group.def.color }"
                    aria-label="Abgehakt"
                  >
                    <svg viewBox="0 0 24 24" width="12" height="12" fill="currentColor">
                      <path d="M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z"/>
                    </svg>
                  </div>

                  <div v-if="isItemUnavailable(item)" class="ro-grid-unavailable">
                    Ausverkauft
                  </div>

                  <div
                    class="ro-grid-icon"
                    :style="{ color: isItemUnavailable(item) ? '#fbbf24' : group.def.color }"
                  >
                    <CategoryIcon :name="item.name" :category="item.category" size="46" />
                  </div>

                  <div class="ro-grid-name">{{ item.name }}</div>
                  <div v-if="item.subtitle" class="ro-grid-subtitle">{{ item.subtitle }}</div>

                  <div
                    class="ro-grid-qty-pill"
                    :style="{
                      color: group.def.color,
                      backgroundColor: 'color-mix(in srgb, ' + group.def.color + ' 16%, transparent)'
                    }"
                  >
                    {{ item.quantity }}
                  </div>
                </div>
              </div>
            </div>
          </section>
        </div>

        <!-- FOOTER INFO -->
        <footer class="public-footer">
          <div class="footer-sync-info">
            <span class="sync-dot"></span>
            <span>Automatische Aktualisierung aktiv (alle 15s)</span>
          </div>
          <div class="footer-app-banner">
            <p>Gemeinsam smarter einkaufen mit <strong>Kaufpilot</strong></p>
            <button class="ks-btn-pill-secondary ks-btn-pill-sm" @click="router.push('/login')">
              Zum Login / App öffnen
            </button>
          </div>
        </footer>
      </div>
    </main>

    <CostBreakdownSheet
      :is-open="showCostBreakdown"
      :read-only="true"
      :list-name="list?.name || ''"
      :summary="checkoutSummary"
      @close="showCostBreakdown = false"
    />
  </div>
</template>

<style scoped>
.public-view-container {
  min-height: 100vh;
  background: #0a0f1a;
  color: #f8fafc;
  display: flex;
  flex-direction: column;
  padding-top: calc(max(14px, env(safe-area-inset-top)) + 80px);
  padding-bottom: max(40px, env(safe-area-inset-bottom));
}

.public-header {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  z-index: 40;
  padding: max(14px, env(safe-area-inset-top)) 16px 10px;
  background: linear-gradient(180deg, rgba(10, 15, 26, 0.96) 0%, rgba(10, 15, 26, 0.88) 100%);
  -webkit-backdrop-filter: blur(18px) saturate(150%);
  backdrop-filter: blur(18px) saturate(150%);
}

.public-header::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: -22px;
  height: 22px;
  background: linear-gradient(180deg, rgba(10, 15, 26, 0.92) 0%, rgba(10, 15, 26, 0.45) 55%, rgba(10, 15, 26, 0) 100%);
  pointer-events: none;
}

.brand-row {
  max-width: 720px;
  margin: 0 auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.brand-badge {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #f8fafc;
  font-weight: 700;
  font-size: 16px;
  letter-spacing: -0.3px;
}

.brand-logo-img {
  width: 24px;
  height: 24px;
  object-fit: contain;
}

.badge-readonly {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  background: rgba(56, 189, 248, 0.12);
  color: #38bdf8;
  border: 1px solid rgba(56, 189, 248, 0.28);
  padding: 4px 10px;
  border-radius: 9999px;
  font-size: 12px;
  font-weight: 600;
}

.pulse-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #38bdf8;
}

.public-main {
  flex: 1;
  width: 100%;
  max-width: 720px;
  margin: 0 auto;
  padding: 12px 14px 20px;
}

.state-card {
  background: rgba(30, 41, 59, 0.72);
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 20px;
  padding: 40px 24px;
  text-align: center;
  margin-top: 24px;
}

.spinner {
  width: 32px;
  height: 32px;
  border: 3px solid rgba(255, 255, 255, 0.1);
  border-top-color: #38bdf8;
  border-radius: 50%;
  margin: 0 auto 14px;
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.state-icon {
  font-size: 36px;
  margin-bottom: 12px;
}

.state-title {
  margin: 0 0 8px;
  font-size: 19px;
  font-weight: 700;
}

.state-desc {
  margin: 0;
  color: #94a3b8;
  font-size: 14px;
}

/* HERO CARD */
.hero-card {
  background: rgba(20, 27, 41, 0.92);
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 18px;
  padding: 14px;
  margin-bottom: 14px;
}

.hero-header {
  display: flex;
  align-items: center;
  gap: 12px;
}

.store-badge {
  width: 48px;
  height: 48px;
  border-radius: 12px;
  overflow: hidden;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(15, 23, 42, 0.85);
}

.hero-info {
  flex: 1;
  min-width: 0;
}

.list-title {
  margin: 0 0 3px;
  font-size: 19px;
  font-weight: 700;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.list-meta {
  font-size: 12px;
  color: #94a3b8;
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
  font-variant-numeric: tabular-nums;
}

.meta-active {
  color: #38bdf8;
  font-weight: 600;
}

.meta-done {
  color: #4ade80;
  font-weight: 600;
}

.meta-cost-btn {
  background: transparent;
  border: none;
  padding: 0;
  color: #38bdf8;
  font: inherit;
  font-weight: 700;
  cursor: pointer;
}

.refresh-btn {
  width: 38px;
  height: 38px;
  border-radius: 11px;
  background: rgba(255, 255, 255, 0.05);
  border: 1px solid rgba(148, 163, 184, 0.14);
  color: #cbd5e1;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
}

.refresh-btn.is-spinning svg {
  animation: spin 0.8s linear infinite;
}

.local-check-tip {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid rgba(148, 163, 184, 0.1);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  color: #94a3b8;
}

.clear-checks-btn {
  background: rgba(56, 189, 248, 0.14);
  border: 1px solid rgba(56, 189, 248, 0.3);
  color: #bae6fd;
  font-size: 11px;
  font-weight: 600;
  padding: 4px 10px;
  border-radius: 9999px;
  cursor: pointer;
  flex-shrink: 0;
}

/* SEARCH & FILTER BAR */
.filter-bar {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 18px;
}

.search-input-wrapper {
  position: relative;
  display: flex;
  align-items: center;
  background: rgba(30, 41, 59, 0.9);
  border: 1px solid rgba(148, 163, 184, 0.22);
  border-radius: 14px;
  padding: 0 12px;
}

.search-icon {
  flex-shrink: 0;
  margin-right: 8px;
}

.search-input {
  flex: 1;
  min-width: 0;
  background: transparent;
  border: none;
  padding: 11px 0;
  color: #f8fafc;
  font-size: 15px;
  outline: none;
}

.search-input::placeholder {
  color: #64748b;
}

.clear-search {
  width: 26px;
  height: 26px;
  border-radius: 9999px;
  background: rgba(71, 85, 105, 0.5);
  border: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
}

.filter-controls-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.pill-tabs {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.pill-tab {
  background: rgba(30, 41, 59, 0.75);
  border: 1px solid rgba(148, 163, 184, 0.16);
  color: #94a3b8;
  padding: 6px 12px;
  border-radius: 9999px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.pill-tab.active {
  background: rgba(56, 189, 248, 0.18);
  color: #f8fafc;
  border-color: rgba(56, 189, 248, 0.45);
}

.view-toggle {
  display: inline-flex;
  align-items: center;
  background: rgba(30, 41, 59, 0.85);
  border: 1px solid rgba(148, 163, 184, 0.18);
  border-radius: 10px;
  padding: 2px;
  flex-shrink: 0;
}

.view-toggle-btn {
  width: 34px;
  height: 28px;
  border-radius: 8px;
  border: none;
  background: transparent;
  color: #94a3b8;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease;
}

.view-toggle-btn.active {
  background: rgba(56, 189, 248, 0.22);
  color: #38bdf8;
}

/* EMPTY STATE */
.empty-state {
  text-align: center;
  padding: 36px 20px;
  color: #94a3b8;
  font-size: 14px;
}

.empty-reset-btn {
  margin-top: 10px;
  padding: 7px 14px;
  border-radius: 9999px;
  background: rgba(56, 189, 248, 0.16);
  border: 1px solid rgba(56, 189, 248, 0.35);
  color: #bae6fd;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

/* CATEGORIES & ACCENT BARS */
.categories-list {
  display: flex;
  flex-direction: column;
  gap: 22px;
}

.category-section {
  display: flex;
  gap: 12px;
}

.category-accent-bar {
  width: 4px;
  border-radius: 9999px;
  flex-shrink: 0;
  box-shadow: 0 0 10px currentColor;
  opacity: 0.82;
}

.category-content {
  flex: 1;
  min-width: 0;
}

.category-heading {
  margin: 0 0 8px;
  font-size: 12px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  display: flex;
  align-items: center;
  gap: 8px;
}

.category-count-pill {
  padding: 2px 8px;
  border-radius: 9999px;
  font-size: 11px;
  font-weight: 700;
}

/* READ-ONLY LIST VIEW */
.ro-items-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.ro-list-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 14px;
  background: rgba(20, 27, 41, 0.88);
  border: 1px solid rgba(148, 163, 184, 0.12);
  cursor: pointer;
  transition: opacity 0.15s ease, transform 0.1s ease;
  user-select: none;
  -webkit-tap-highlight-color: transparent;
}

.ro-list-row:active {
  transform: scale(0.99);
}

.ro-list-row.is-completed {
  opacity: 0.48;
}

.ro-list-row.is-unavailable {
  border-color: rgba(245, 158, 11, 0.3);
}

.ro-check {
  width: 20px;
  height: 20px;
  border-radius: 6px;
  border: 1.5px solid rgba(148, 163, 184, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  color: #0a0f1a;
}

.ro-list-icon {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: rgba(15, 23, 42, 0.85);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.ro-list-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.ro-list-title-row {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.ro-list-name {
  font-size: 14px;
  font-weight: 600;
  color: #f8fafc;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ro-list-row.is-completed .ro-list-name {
  text-decoration: line-through;
  color: #94a3b8;
}

.ro-unavailable-badge {
  font-size: 10px;
  font-weight: 700;
  color: #fbbf24;
  background: rgba(245, 158, 11, 0.15);
  padding: 1px 6px;
  border-radius: 9999px;
  flex-shrink: 0;
}

.ro-list-subtitle {
  font-size: 12px;
  color: #94a3b8;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ro-list-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.ro-flag-icons {
  display: inline-flex;
  align-items: center;
  gap: 3px;
}

.ro-qty-badge {
  padding: 3px 8px;
  border-radius: 9999px;
  font-size: 12px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

/* READ-ONLY 3-COLUMN GRID VIEW */
.ro-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

@media (min-width: 640px) {
  .ro-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

.ro-grid-card {
  position: relative;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: space-between;
  padding: 12px 8px 10px;
  min-height: 126px;
  border-radius: 16px;
  background: rgba(20, 27, 41, 0.92);
  border: 1px solid rgba(148, 163, 184, 0.12);
  cursor: pointer;
  text-align: center;
  user-select: none;
  -webkit-tap-highlight-color: transparent;
  transition: opacity 0.15s ease, transform 0.1s ease;
}

.ro-grid-card:active {
  transform: scale(0.97);
}

.ro-grid-card.is-completed {
  opacity: 0.45;
}

.ro-grid-card.is-unavailable {
  border-color: rgba(245, 158, 11, 0.35);
}

.ro-grid-glow {
  position: absolute;
  top: -14px;
  right: -14px;
  width: 68px;
  height: 68px;
  border-radius: 9999px;
  filter: blur(20px);
  opacity: 0.16;
  pointer-events: none;
}

.ro-grid-flags {
  position: absolute;
  top: 7px;
  left: 7px;
  display: flex;
  gap: 3px;
  z-index: 2;
}

.ro-grid-check {
  position: absolute;
  top: 7px;
  right: 7px;
  width: 20px;
  height: 20px;
  border-radius: 9999px;
  color: #0a0f1a;
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 2;
}

.ro-grid-unavailable {
  font-size: 9px;
  font-weight: 700;
  color: #fbbf24;
  background: rgba(245, 158, 11, 0.16);
  padding: 1px 6px;
  border-radius: 9999px;
  margin-bottom: 2px;
}

.ro-grid-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  margin: 4px 0;
}

.ro-grid-name {
  width: 100%;
  font-size: 12px;
  font-weight: 600;
  color: #f8fafc;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ro-grid-card.is-completed .ro-grid-name {
  text-decoration: line-through;
  color: #94a3b8;
}

.ro-grid-subtitle {
  width: 100%;
  font-size: 10px;
  color: #94a3b8;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  margin-top: 1px;
}

.ro-grid-qty-pill {
  margin-top: 6px;
  padding: 2px 10px;
  border-radius: 9999px;
  font-size: 11px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

/* FOOTER */
.public-footer {
  margin-top: 32px;
  padding-top: 20px;
  border-top: 1px solid rgba(148, 163, 184, 0.12);
  text-align: center;
}

.footer-sync-info {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: #94a3b8;
  margin-bottom: 14px;
}

.sync-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #22c55e;
}

.footer-app-banner p {
  margin: 0 0 10px;
  font-size: 13px;
  color: #94a3b8;
}
</style>
