<script setup>
import { ref, onMounted, onUnmounted, computed, nextTick, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { apiUrl, wsUrl } from '../config/api';
import { fetchWithTimeout, extractErrorDetail } from '../utils/httpClient';
import CategoryIcon from '../components/CategoryIcon.vue';
import StoreLogo from '../components/StoreLogo.vue';
import CulinaryBackdrop from '../components/CulinaryBackdrop.vue';
import AddItemModal from '../components/AddItemModal.vue';
import UiIcon from '../components/UiIcon.vue';
import ConfirmModal from '../components/ConfirmModal.vue';
import { getStoreMonogramMeta } from '../utils/storeMonogram';
import { Capacitor } from '@capacitor/core';
import { computeFloatingMenuPosition } from '../utils/itemModalHelpers';
import RecipeImportModal from '../components/RecipeImportModal.vue';
import TemplatesModal from '../components/TemplatesModal.vue';
import Sortable from 'sortablejs';
import QrcodeVue from 'qrcode.vue';
import LoyaltyCardModal from '../components/LoyaltyCardModal.vue';
import {
  getCardForList,
  getCachedCardForListSync,
  syncCardForList,
  getLinkedPaybackCardForListSync,
  syncPaybackState
} from '../services/loyaltyCardService';
import { reorderCategories } from '../utils/categoryOrder';
import {
  CATEGORIES,
  DEFAULT_CATEGORY_ORDER,
  DEFAULT_FALLBACK_CATEGORY,
  STORE_TEMPLATE_OPTIONS,
  getStorePresetLabel,
  getStorePresetOrder,
  normalizeCategory,
  normalizeCategoryOrder,
  resolveStorePreset
} from '../utils/categories';
import { syncListCategoryOrderCache } from '../utils/marketPassHelpers';
import { isValid15CategoryOrder } from '../utils/clientMigration';
import { useBottomSheetDrag } from '../utils/useBottomSheetDrag';
import SyncStatusBadge from '../components/SyncStatusBadge.vue';
import { App as CapApp } from '@capacitor/app';
import {
  isWakeLockSupported,
  requestScreenWakeLock,
  releaseScreenWakeLock,
  isScreenWakeLockActive
} from '../utils/wakeLockService';
import {
  triggerLightHaptic,
  triggerConfirmationHaptic,
  triggerSuccessHaptic
} from '../utils/hapticsService';
import {
  isOnline,
  syncStatus,
  pendingCount,
  getLocalListItems,
  saveLocalLists,
  queueMutation,
  processSyncQueue,
  triggerSync,
  transferItemsOfflineFirst,
  hasPendingMutationForItem
} from '../services/syncService';
import {
  isItemOpenOnly,
  isItemUnavailable,
  isItemVisibleActive,
  isItemCompleted,
  countActiveItems
} from '../utils/itemTransfer';
import {
  partitionItemsOnCheckout,
  resolvePostCheckoutState
} from '../utils/checkoutCompletion';
import {
  recordPurchase,
  retractPurchase,
  syncPurchases,
  backfillFromChangelog
} from '../services/consumptionService';
import {
  resolveArticleWithUserLayer,
  syncUserMappings
} from '../services/userMappingService';
import {
  buildTemplateItemsFromList,
  buildTemplateItemsFromActivityBatch,
  syncTemplates
} from '../services/templateService';
import { setLastOpenedListId } from '../utils/shortcutRouter';
import {
  scheduleWidgetSnapshotSync,
  syncSnapshotToNativeWidget
} from '../services/widgetBridgeService';
import { findMergeCandidate, buildMergedItemUpdate } from '../utils/itemMerge';
import { findTaxonomyItem } from '../utils/search';
import { db } from '../db/index';
import CostBreakdownSheet from '../components/CostBreakdownSheet.vue';
import MarketAppLauncher from '../components/MarketAppLauncher.vue';
import {
  getCandidatePackageIdsForStore,
  resolveInstalledMarketApps,
  resolveMarketLauncherUiState,
  executeMarketAppLaunch
} from '../utils/marketAppRegistry';
import {
  isNativeAndroidPlatform,
  probeInstalledMarketApps,
  verifySingleMarketAppInstalled,
  launchNativeMarketApp
} from '../services/marketAppLauncherService';
import {
  syncPriceSnapshot,
  isPriceEstimateEnabled,
  setPriceEstimateEnabled,
  setDepositEstimateEnabled,
  getPriceContext,
  priceSnapshotVersion
} from '../services/priceService';
import { computeListCheckoutSummary } from '../utils/priceEstimator';
import { toastSuccess, toastInfo, toastError } from '../utils/toastService';

const route = useRoute();
const router = useRouter();
const listId = route.params.id;

// Synchrone Vor-Initialisierung aus localStorage für 0-ms Render ohne Layout-Shift
const initCachedList = () => {
  try {
    const cachedData = localStorage.getItem('cachedLists');
    if (cachedData) {
      const lists = JSON.parse(cachedData);
      const found = lists.find(l => l.id === listId);
      if (found) return found;
    }
  } catch (e) {}
  return null;
};

const cachedListInitial = initCachedList();
const initCachedAllLists = () => {
  try {
    const cachedData = localStorage.getItem('cachedLists');
    if (cachedData) {
      const parsed = JSON.parse(cachedData);
      if (Array.isArray(parsed)) return parsed;
    }
  } catch (e) {}
  return [];
};
const allUserLists = ref(initCachedAllLists());
const otherAvailableLists = computed(() => {
  return (allUserLists.value || []).filter(l => l && l.id && l.id !== listId);
});
const currentList = ref(cachedListInitial);
const items = ref(cachedListInitial?.items ? [...cachedListInitial.items] : []);
const isInitialLoad = ref(true);

const showTransferSheet = ref(false);
const transferPendingItems = ref([]);
const transferDrag = useBottomSheetDrag(() => { showTransferSheet.value = false; });

// Templates State (3.4)
const showTemplatesModal = ref(false);
const templateModalMode = ref('overview');
const templateInitialDraft = ref(null);

// Optional Estimated Checkout Total & Breakdown State
const showCostBreakdown = ref(false);
const checkoutSummary = computed(() => {
  priceSnapshotVersion.value;
  return computeListCheckoutSummary(items.value, getPriceContext());
});
const showPriceHeaderPill = computed(() => {
  priceSnapshotVersion.value;
  return isPriceEstimateEnabled() && checkoutSummary.value.hasCountableItems;
});

const openTemplatesForList = () => {
  showSettingsSheet.value = false;
  templateModalMode.value = 'overview';
  templateInitialDraft.value = null;
  showTemplatesModal.value = true;
};

const saveCurrentListAsTemplate = () => {
  showSettingsSheet.value = false;
  templateModalMode.value = 'create';
  templateInitialDraft.value = {
    name: currentList.value?.name || 'Einkaufsliste',
    items: buildTemplateItemsFromList(openActiveItems.value)
  };
  showTemplatesModal.value = true;
};

const saveActivitySessionAsTemplate = (dayGroup, actionGroup) => {
  showChangelogSheet.value = false;
  templateModalMode.value = 'create';
  const dayLabel = dayGroup?.day ? ` (${dayGroup.day.split(',')[0]})` : '';
  templateInitialDraft.value = {
    name: `${currentList.value?.name || 'Einkauf'}${dayLabel}`,
    items: buildTemplateItemsFromActivityBatch(actionGroup?.items || [])
  };
  showTemplatesModal.value = true;
};

const handleTemplateApplied = async (info) => {
  await loadItems();
  successMessage.value = `${info.count} Artikel aus „${info.templateName}“ zu ${info.listName} hinzugefügt`;
  setTimeout(() => { successMessage.value = ''; }, 3500);
};

const handleTemplateSaved = (saved) => {
  successMessage.value = `Vorlage „${saved.name}“ gespeichert`;
  setTimeout(() => { successMessage.value = ''; }, 3000);
};

// Synchronisiere Items laufend in cachedLists, damit das Dashboard beim Zurückgehen sofort die exakte Anzahl hat
watch(items, (newItems) => {
  if (!newItems) return;
  try {
    const cachedData = localStorage.getItem('cachedLists');
    if (cachedData) {
      const lists = JSON.parse(cachedData);
      const target = lists.find(l => l.id === listId);
      if (target) {
        target.items = newItems;
        localStorage.setItem('cachedLists', JSON.stringify(lists));
      }
    }
  } catch (e) {}
}, { deep: true });

const newItemName = ref('');
const isAddModalOpen = ref(false);
const startScanner = ref(false);
const isRecipeModalOpen = ref(false);
const recipeInitialUrl = ref('');
const itemToEdit = ref(null);
const errorMessage = ref('');
const showConfirmModal = ref(false);
const confirmMessage = ref('');
const confirmAction = ref(null);
const successMessage = ref('');
const infoToastMessage = ref('');

watch(errorMessage, (msg) => {
  if (msg) {
    toastError(msg);
    errorMessage.value = '';
  }
});
watch(successMessage, (msg) => {
  if (msg) {
    toastSuccess(msg);
    successMessage.value = '';
  }
});
watch(infoToastMessage, (msg) => {
  if (msg) {
    toastInfo(msg);
    infoToastMessage.value = '';
  }
});
const isKeepAwakeSupported = ref(isWakeLockSupported());
const keepAwakeActive = ref(false);

const isUserKeepAwakeSettingEnabled = () => {
  return localStorage.getItem('ks_keep_screen_awake') === 'true' || Boolean(currentUser.value?.keep_screen_awake);
};

// Bonuskarte für die aktuell geöffnete Liste (sofortige 0-ms Initialisierung für Frame 1)
const currentListLoyaltyCard = ref(getCachedCardForListSync(listId));
const linkedPaybackCard = computed(() => getLinkedPaybackCardForListSync(listId));
const hasAnyWalletCard = computed(() => Boolean(currentListLoyaltyCard.value?.code_value || linkedPaybackCard.value?.code_value));
const showLoyaltyModal = ref(false);
const openLoyaltyCardModal = () => {
  showLoyaltyModal.value = true;
  refreshInstalledMarketApps();
};

// Native Android Market App Launcher (Variante A, strictly Android-only)
const installedPackageIds = ref([]);
const launchingMarketPackageId = ref('');
let isProbingMarketApps = false;

const resolvedInstalledMarketApps = computed(() => {
  if (!isNativeAndroidPlatform()) return [];
  return resolveInstalledMarketApps(
    currentList.value?.store_preset ?? null,
    currentList.value?.name ?? null,
    installedPackageIds.value,
    { isNativeAndroid: true }
  );
});

const marketLauncherUiState = computed(() =>
  resolveMarketLauncherUiState({
    isNativeAndroid: isNativeAndroidPlatform(),
    installedApps: resolvedInstalledMarketApps.value,
    isLaunching: Boolean(launchingMarketPackageId.value),
    items: items.value
  })
);

const refreshInstalledMarketApps = async () => {
  if (!isNativeAndroidPlatform() || isProbingMarketApps) {
    if (!isNativeAndroidPlatform()) installedPackageIds.value = [];
    return;
  }
  const preset = currentList.value?.store_preset ?? null;
  const name = currentList.value?.name ?? null;
  if (getCandidatePackageIdsForStore(preset, name).length === 0) {
    installedPackageIds.value = [];
    return;
  }
  isProbingMarketApps = true;
  try {
    installedPackageIds.value = await probeInstalledMarketApps(preset, name);
  } catch {
    // Keep existing list on transient bridge error
  } finally {
    isProbingMarketApps = false;
  }
};

// Live Screen-Reader Ankündigungen
const liveAnnouncement = ref('');
let liveAnnouncementTimer = null;
const announceStatus = (msg) => {
  if (!msg) return;
  liveAnnouncement.value = '';
  requestAnimationFrame(() => {
    liveAnnouncement.value = msg;
  });
  if (liveAnnouncementTimer) clearTimeout(liveAnnouncementTimer);
  liveAnnouncementTimer = setTimeout(() => {
    liveAnnouncement.value = '';
  }, 4000);
};

const isShoppingSessionActive = ref(false);

const activeMetaFilter = ref('all'); // 'all', 'urgent', 'offer', 'optional'
const filterNotice = ref(null);
let filterNoticeTimer = null;

// Ephemeral Smart Undo Snackbar State
const undoSnackbar = ref({
  visible: false,
  itemSnapshot: null,
  timer: null
});
const isUndoing = ref(false);
let touchStartX = 0;
let touchStartY = 0;

// Ephemeral "Complete Shopping" Prompt & Post-Completion Loyalty Card Prompt State
const showCompletionPrompt = ref(false);
const completionPromptDismissed = ref(false);
const isSubmittingCompletion = ref(false);
const showLoyaltyPromptBanner = ref(false);

const isSharedList = computed(() => {
  return (currentList.value?.members?.length || 0) > 1;
});

const showShareSheet = ref(false);
const showSortSheet = ref(false);
const showChangelogSheet = ref(false);
const showSettingsSheet = ref(false);

// Bottom Sheet Drag Handlers
const settingsDrag = useBottomSheetDrag(() => { showSettingsSheet.value = false; });
const shareDrag = useBottomSheetDrag(() => { showShareSheet.value = false; });
const changelogDrag = useBottomSheetDrag(() => { showChangelogSheet.value = false; });
const sortDrag = useBottomSheetDrag(() => { showSortSheet.value = false; });
const sortListRef = ref(null);
let sortableInstance = null;

const searchQuery = ref('');
const searchResults = ref([]);
const isSearching = ref(false);

const changelog = ref([]);
const changelogFilter = ref('all'); // 'all', 'added', 'completed'

let ws = null;
let wsReconnectTimer = null;
let isViewUnmounted = false;

const savedViewMode = localStorage.getItem('ks_view_mode');
const legacyCompact = localStorage.getItem('ks_compact_view') === 'true';
const viewMode = ref(savedViewMode || (legacyCompact ? 'compact' : 'tiles')); // 'tiles' | 'compact' | 'rows'

const isCompactView = computed(() => viewMode.value === 'compact');

const setViewMode = (mode) => {
  viewMode.value = mode;
  localStorage.setItem('ks_view_mode', mode);
  localStorage.setItem('ks_compact_view', String(mode === 'compact'));
};

const cycleViewMode = () => {
  if (viewMode.value === 'tiles') {
    setViewMode('compact');
  } else if (viewMode.value === 'compact') {
    setViewMode('rows');
  } else {
    setViewMode('tiles');
  }
};

const getViewModeLabel = (mode) => {
  switch (mode) {
    case 'compact': return 'Kompakt';
    case 'rows': return 'Zeilen';
    case 'tiles':
    default: return 'Kacheln';
  }
};

const getViewModeDesc = (mode) => {
  switch (mode) {
    case 'compact': return 'Kompakte Liste';
    case 'rows': return 'Zeilenansicht';
    case 'tiles':
    default: return 'Kachelansicht';
  }
};

const formatCategoryName = (name) => {
  if (!name) return '';
  return name;
};

// --- LONG PRESS GESTURE & FLOATING CONTEXT MENU ---
let pressTimer = null;
let longPressTriggered = false;
let pressStartX = 0;
let pressStartY = 0;
let isTransferringFromMenu = false;
let contextBackListener = null;

const contextMenu = ref({
  open: false,
  view: 'main', // 'main' | 'markets'
  item: null,
  top: 0,
  left: 0,
  placement: 'below'
});

const closeContextMenu = () => {
  contextMenu.value = {
    open: false,
    view: 'main',
    item: null,
    top: 0,
    left: 0,
    placement: 'below'
  };
  isTransferringFromMenu = false;
};

const handleContextEscape = (e) => {
  if (!contextMenu.value.open) return;
  if (e.key === 'Escape') {
    if (contextMenu.value.view === 'markets') {
      contextMenu.value.view = 'main';
    } else {
      closeContextMenu();
    }
  }
};

watch(() => contextMenu.value.open, async (isOpen) => {
  if (typeof window !== 'undefined') {
    if (isOpen) {
      window.addEventListener('keydown', handleContextEscape);
    } else {
      window.removeEventListener('keydown', handleContextEscape);
    }
  }
  if (Capacitor.isNativePlatform()) {
    if (isOpen && !contextBackListener) {
      try {
        contextBackListener = await CapApp.addListener('backButton', () => {
          if (contextMenu.value.view === 'markets') {
            contextMenu.value.view = 'main';
          } else {
            closeContextMenu();
          }
        });
      } catch (err) {
        // ignore
      }
    } else if (!isOpen && contextBackListener) {
      try {
        await contextBackListener.remove();
      } catch (err) {
        // ignore
      }
      contextBackListener = null;
    }
  }
});

const startPress = (item, event) => {
  if (event.type === 'mousedown' && event.button !== 0) return; // Only left click
  cancelPress();
  longPressTriggered = false;

  const point = event.touches && event.touches[0] ? event.touches[0] : event;
  pressStartX = point.clientX || 0;
  pressStartY = point.clientY || 0;
  const targetEl = event.currentTarget;

  pressTimer = setTimeout(() => {
    longPressTriggered = true;
    triggerLightHaptic();

    const rect = targetEl && typeof targetEl.getBoundingClientRect === 'function'
      ? targetEl.getBoundingClientRect()
      : { top: pressStartY - 30, bottom: pressStartY + 30, left: pressStartX - 60, right: pressStartX + 60, width: 120 };

    const viewport = {
      width: typeof window !== 'undefined' ? window.innerWidth : 390,
      height: typeof window !== 'undefined' ? window.innerHeight : 844
    };
    const pos = computeFloatingMenuPosition(rect, { width: 244, height: 184 }, viewport, 12);

    contextMenu.value = {
      open: true,
      view: 'main',
      item,
      top: pos.top,
      left: pos.left,
      placement: pos.placement
    };
  }, 450); // 450ms for long press
};

const handlePressMove = (event) => {
  if (!pressTimer) return;
  const point = event.touches && event.touches[0] ? event.touches[0] : event;
  const dx = (point.clientX || 0) - pressStartX;
  const dy = (point.clientY || 0) - pressStartY;
  if (Math.hypot(dx, dy) > 9) {
    cancelPress();
  }
};

const openEditFromContextMenu = () => {
  const target = contextMenu.value.item;
  closeContextMenu();
  if (!target) return;
  triggerLightHaptic();
  itemToEdit.value = target;
  startScanner.value = false;
  isAddModalOpen.value = true;
};

const toggleUnavailableFromContextMenu = async () => {
  const target = contextMenu.value.item;
  closeContextMenu();
  if (!target) return;
  const nextStatus = isItemUnavailable(target) ? 'active' : 'unavailable';
  triggerLightHaptic();
  await handleUpdateItem({ id: target.id, status: nextStatus });
};

const openMarketPickerInContextMenu = () => {
  if (otherAvailableLists.value.length === 0) return;
  triggerLightHaptic();
  contextMenu.value.view = 'markets';
};

const moveItemFromContextMenu = async (targetList) => {
  if (isTransferringFromMenu || !contextMenu.value.item || !targetList) return;
  isTransferringFromMenu = true;
  const targetItem = contextMenu.value.item;
  closeContextMenu();
  triggerLightHaptic();
  await performItemsTransfer([targetItem], targetList);
};

const openAddModal = () => {
    startScanner.value = false;
    isAddModalOpen.value = true;
};

const openScannerModal = () => {
    startScanner.value = true;
    isAddModalOpen.value = true;
};

const openRecipeModal = (url = '') => {
    recipeInitialUrl.value = url;
    isRecipeModalOpen.value = true;
};

const handleRecipeImported = ({ count, title }) => {
    successMessage.value = `${count} Zutaten aus „${title}“ hinzugefügt!`;
    setTimeout(() => { successMessage.value = ''; }, 3500);
    loadItems();
};

const cancelPress = () => {
  if (pressTimer !== null) {
    clearTimeout(pressTimer);
    pressTimer = null;
  }
};

// --- KATEGORIE DEFINITIONEN ---
const predefinedCategories = CATEGORIES.map(c => ({ name: c.name, color: c.color, bg: c.color }));

const getTagStyle = (tag) => {
  const t = tag.toLowerCase();
  if (t === 'bio') return { bg: '#E8F5E9', color: '#2E7D32' };
  if (t === 'vegan') return { bg: '#F1F8E9', color: '#33691E' };
  if (t === 'angebot' || t === 'dringend') return { bg: '#FFEBEE', color: '#C62828' };
  if (t === 'regional') return { bg: '#FFF3E0', color: '#EF6C00' };
  if (t === "wenn's passt") return { bg: '#E3F2FD', color: '#1565C0' };
  return { bg: 'var(--ks-surface-4)', color: 'var(--ks-text-muted)' };
};

const formatQuantity = (item) => {
  if (!item.quantity) return '';
  const q = item.quantity;
  return (q % 1 === 0) ? q.toString() : q.toString();
};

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
  const tags = parseTags(tagsStr);
  return tags.filter(t => !['dringend', 'angebot', "wenn's passt"].includes(t.toLowerCase()));
};

const getUrgencyTags = (tagsStr) => {
  const tags = parseTags(tagsStr);
  return tags.filter(t => ['dringend', 'angebot', "wenn's passt"].includes(t.toLowerCase()));
};

const formatTags = (tagsStr) => {
  const regular = getRegularTags(tagsStr);
  if (regular.length === 0) return '';
  return regular.join(', ');
};

// --- META-TAG FILTER LOGIK ---
const getFilterLabel = (key) => {
  switch (key) {
    case 'urgent': return 'Dringend';
    case 'offer': return 'Angebot';
    case 'optional': return "Wenn's passt";
    default: return 'Alle';
  }
};

const itemUrgencyTags = (item) => {
  return getUrgencyTags(item.tags).map(t => t.toLowerCase());
};

const itemHasMetaTag = (item, filterKey) => {
  if (filterKey === 'all') return true;
  const uTags = itemUrgencyTags(item);
  if (filterKey === 'urgent') return uTags.includes('dringend');
  if (filterKey === 'offer') return uTags.includes('angebot');
  if (filterKey === 'optional') return uTags.includes("wenn's passt");
  return true;
};

const openActiveItems = computed(() => {
  return items.value.filter(i => isItemVisibleActive(i));
});

const openOnlyItems = computed(() => {
  return items.value.filter(i => isItemOpenOnly(i));
});

const unavailableItems = computed(() => {
  return items.value.filter(i => isItemUnavailable(i));
});

const totalOpenCount = computed(() => openActiveItems.value.length);

const metaTagCounts = computed(() => {
  const counts = { urgent: 0, offer: 0, optional: 0 };
  for (const item of openActiveItems.value) {
    const uTags = itemUrgencyTags(item);
    if (uTags.includes('dringend')) counts.urgent++;
    if (uTags.includes('angebot')) counts.offer++;
    if (uTags.includes("wenn's passt")) counts.optional++;
  }
  return counts;
});

const hasAnyMetaTags = computed(() => {
  return metaTagCounts.value.urgent > 0 || metaTagCounts.value.offer > 0 || metaTagCounts.value.optional > 0;
});

const filteredActiveItems = computed(() => {
  const active = openActiveItems.value;
  if (activeMetaFilter.value === 'all') {
    return active;
  }
  return active.filter(item => itemHasMetaTag(item, activeMetaFilter.value));
});

const setMetaFilter = (key) => {
  triggerLightHaptic();
  activeMetaFilter.value = key;
};

const toggleMetaFilter = (key) => {
  triggerLightHaptic();
  if (activeMetaFilter.value === key) {
    activeMetaFilter.value = 'all';
  } else {
    activeMetaFilter.value = key;
  }
};

const clearMetaFilter = () => {
  triggerLightHaptic();
  activeMetaFilter.value = 'all';
  filterNotice.value = null;
  if (filterNoticeTimer) {
    clearTimeout(filterNoticeTimer);
    filterNoticeTimer = null;
  }
  if (liveAnnouncementTimer) {
    clearTimeout(liveAnnouncementTimer);
    liveAnnouncementTimer = null;
  }
};

// Automatisches Zurücksetzen der Abschlussaufforderung, sobald wieder echte offene Artikel existieren
watch(() => openOnlyItems.value.length, (newCount) => {
  if (newCount > 0) {
    showCompletionPrompt.value = false;
    showLoyaltyPromptBanner.value = false;
  }
});

// Automatischer Reset, wenn die gefilterten Artikel erledigt werden (Count -> 0)
watch(metaTagCounts, (newCounts) => {
  if (activeMetaFilter.value !== 'all') {
    const count = newCounts[activeMetaFilter.value] || 0;
    if (count === 0) {
      const label = getFilterLabel(activeMetaFilter.value);
      activeMetaFilter.value = 'all';
      successMessage.value = `Alle als „${label}“ markierten Artikel erledigt – alle Artikel werden angezeigt`;
      setTimeout(() => {
        if (successMessage.value && successMessage.value.includes('erledigt')) {
          successMessage.value = '';
        }
      }, 3800);
    }
  }
}, { deep: true });

const selectedCategory = ref(predefinedCategories[predefinedCategories.length - 1]); // Default: Sonstiges & Saison
const categoryOrder = ref([...DEFAULT_CATEGORY_ORDER]);
const selectedStoreTemplate = ref('default');

const currentChainKey = computed(() => {
  if (!currentList.value) return null;
  return resolveStorePreset(currentList.value.store_preset, currentList.value.name);
});

const isCustomOrder = computed(() => {
  if (!categoryOrder.value || categoryOrder.value.length === 0) return false;
  const storeDefault = getStorePresetOrder(currentList.value?.store_preset, currentList.value?.name);
  return JSON.stringify(categoryOrder.value) !== JSON.stringify(storeDefault);
});

const currentMarketAccent = computed(() =>
  getStoreMonogramMeta(currentList.value?.name || '').accent
);

// Lädt Sortierung: Prio 1 = pending Offline-Edit (LocalStorage), Prio 2 = Server-Order, Prio 3 = Markt-Default
const loadCategoryOrder = () => {
  const listDefault = getStorePresetOrder(currentList.value?.store_preset, currentList.value?.name);
  selectedStoreTemplate.value = resolveStorePreset(currentList.value?.store_preset, currentList.value?.name) || 'default';

  const isDirtyLocal = localStorage.getItem(`ks_sort_dirty_${listId}`) === '1';
  const saved = localStorage.getItem(`ks_sort_${listId}`);

  if (isDirtyLocal && saved) {
    try {
      const parsed = JSON.parse(saved);
      if (isValid15CategoryOrder(parsed)) {
        categoryOrder.value = parsed;
        return;
      }
    } catch {}
  }

  if (currentList.value && Array.isArray(currentList.value.category_order) && currentList.value.category_order.length > 0) {
    const normalized = normalizeCategoryOrder(currentList.value.category_order, listDefault);
    categoryOrder.value = normalized;
    localStorage.setItem(`ks_sort_${listId}`, JSON.stringify(normalized));
    return;
  }

  if (saved) {
    try {
      const parsed = JSON.parse(saved);
      if (isValid15CategoryOrder(parsed)) {
        categoryOrder.value = parsed;
        return;
      }
      localStorage.removeItem(`ks_sort_${listId}`);
    } catch (e) {}
  }

  categoryOrder.value = listDefault;
};

// Synchrone Initialisierung direkt beim Laden der Komponente
loadCategoryOrder();

const persistAisleOrderToBackend = async (bodyPayload) => {
  const token = localStorage.getItem('token');
  if (!token || !isOnline.value) {
    localStorage.setItem(`ks_sort_dirty_${listId}`, '1');
    return null;
  }
  try {
    const res = await fetchWithTimeout(apiUrl(`/api/lists/${listId}/aisle-order`), {
      method: 'PUT',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${token}`
      },
      body: JSON.stringify(bodyPayload)
    });
    if (res.ok) {
      const updatedList = await res.json();
      localStorage.removeItem(`ks_sort_dirty_${listId}`);
      currentList.value = { ...(currentList.value || {}), ...updatedList };
      syncListCategoryOrderCache(updatedList);
      try {
        const cached = JSON.parse(localStorage.getItem('cachedLists') || '[]');
        if (Array.isArray(cached)) {
          const nextCached = cached.map(l => (l.id === listId ? { ...l, ...updatedList } : l));
          localStorage.setItem('cachedLists', JSON.stringify(nextCached));
        }
      } catch {}
      return updatedList;
    }
  } catch (err) {
    console.warn('Aisle order sync failed, kept local:', err);
  }
  localStorage.setItem(`ks_sort_dirty_${listId}`, '1');
  return null;
};

const syncLocalAisleState = (orderArr, storePresetOverride = undefined) => {
  const normalized = normalizeCategoryOrder(
    orderArr,
    getStorePresetOrder(storePresetOverride !== undefined ? storePresetOverride : currentList.value?.store_preset, currentList.value?.name)
  );
  categoryOrder.value = normalized;
  localStorage.setItem(`ks_sort_${listId}`, JSON.stringify(normalized));
  if (currentList.value) {
    currentList.value = {
      ...currentList.value,
      category_order: normalized,
      ...(storePresetOverride !== undefined ? { store_preset: storePresetOverride } : {})
    };
  }
  scheduleWidgetSnapshotSync();
  return normalized;
};

const saveCategoryOrder = () => {
  const normalized = syncLocalAisleState(categoryOrder.value);
  persistAisleOrderToBackend({ category_order: normalized });
};

const moveCategory = (index, delta) => {
  const nextOrder = reorderCategories(categoryOrder.value, index, delta);
  const catName = categoryOrder.value[index];
  const targetIdx = index + delta;
  if (targetIdx < 0 || targetIdx >= categoryOrder.value.length) return;
  categoryOrder.value = nextOrder;
  saveCategoryOrder();
  triggerLightHaptic();
  announceStatus(`„${catName}“ auf Position ${targetIdx + 1} von ${nextOrder.length} verschoben`);
};

const applyStoreTemplateFromSelect = async () => {
  const templateKey = selectedStoreTemplate.value || 'default';
  const resolvedPreset = templateKey === 'default' ? null : resolveStorePreset(templateKey);
  const nextOrder = getStorePresetOrder(templateKey, null);
  syncLocalAisleState(nextOrder, resolvedPreset);
  triggerLightHaptic();
  const label = getStorePresetLabel(templateKey);
  successMessage.value = `Vorlage „${label}“ angewendet.`;
  setTimeout(() => {
    if (successMessage.value && successMessage.value.startsWith('Vorlage')) successMessage.value = '';
  }, 3000);
  await persistAisleOrderToBackend({ store_preset: templateKey });
};

const resetCategoryOrder = async () => {
  localStorage.removeItem(`ks_sort_${listId}`);
  localStorage.removeItem(`ks_sort_dirty_${listId}`);
  const resetPreset = resolveStorePreset(currentList.value?.store_preset, currentList.value?.name);
  const defaultOrder = getStorePresetOrder(resetPreset, currentList.value?.name);
  syncLocalAisleState(defaultOrder, resetPreset);
  selectedStoreTemplate.value = resetPreset || 'default';
  await persistAisleOrderToBackend({ reset_to_default: true });
  showSortSheet.value = false;
  successMessage.value = "Sortierung auf Markt-Standard zurückgesetzt.";
  setTimeout(() => successMessage.value = '', 3000);
};

watch(showSortSheet, async (newVal) => {
  if (newVal) {
    await nextTick();
    if (sortListRef.value && !sortableInstance) {
      sortableInstance = new Sortable(sortListRef.value, {
        handle: '.drag-handle',
        animation: 150,
        onEnd: (evt) => {
          const oldIndex = evt.oldIndex;
          const newIndex = evt.newIndex;
          if (oldIndex === newIndex || oldIndex == null || newIndex == null) return;
          const temp = categoryOrder.value[oldIndex];
          categoryOrder.value.splice(oldIndex, 1);
          categoryOrder.value.splice(newIndex, 0, temp);
          saveCategoryOrder();
        }
      });
    }
  } else {
    if (sortableInstance) {
      sortableInstance.destroy();
      sortableInstance = null;
    }
  }
});


const updateOnlineStatus = () => {
  isOnline.value = navigator.onLine;
  if (isOnline.value) {
    processSyncQueue();
    if (!ws || ws.readyState !== WebSocket.OPEN) setupWebSocket();
  }
};

const loadItems = async () => {
  // 1. Instant local-first render from Dexie (0 ms)
  try {
    const local = await getLocalListItems(listId);
    if (local && local.length > 0) {
      items.value = local;
    }
    const cachedData = localStorage.getItem('cachedLists');
    if (cachedData) {
      const lists = JSON.parse(cachedData);
      currentList.value = lists.find(l => l.id === listId) || currentList.value;
    }
    // Lade Bonuskarte aus lokalem Dexie-Store & Cache (0 ms Offline-Verfügbarkeit)
    const dexieCard = await getCardForList(listId);
    if (dexieCard) {
      currentListLoyaltyCard.value = dexieCard;
    }
  } catch (e) {
    console.warn('Local read error:', e);
  }

  // 2. Fetch fresh lists & items from API if online (plus background loyalty card sync)
  try {
    const token = localStorage.getItem('token');
    if (token && isOnline.value) {
      syncCardForList(listId, token).then((syncedCard) => {
        currentListLoyaltyCard.value = syncedCard;
      }).catch(() => {});
      syncPaybackState(token);
    }
    const response = await fetch(apiUrl('/api/lists'), {
      headers: { 'Authorization': `Bearer ${token}` }
    });
    if (response.status === 401) {
      localStorage.removeItem('token');
      localStorage.removeItem('isLoggedIn');
      router.push('/login');
      return;
    }
    if (!response.ok) throw new Error('Fehler beim Laden');
    const lists = await response.json();

    localStorage.setItem('cachedLists', JSON.stringify(lists));
    allUserLists.value = lists;
    lists.forEach(l => syncListCategoryOrderCache(l));
    await saveLocalLists(lists);

    currentList.value = lists.find(l => l.id === listId);
    if (currentList.value) items.value = currentList.value.items;
    if (localStorage.getItem(`ks_sort_dirty_${listId}`) === '1' && isOnline.value) {
      const pendingOrder = localStorage.getItem(`ks_sort_${listId}`);
      if (pendingOrder) {
        try {
          const parsedOrder = JSON.parse(pendingOrder);
          persistAisleOrderToBackend({ category_order: parsedOrder });
        } catch {}
      }
    }
    
    // Also process any pending sync queue items
    processSyncQueue();
  } catch (error) {
    if (!items.value || items.value.length === 0) {
      errorMessage.value = "Offline: Konnte Liste nicht laden.";
    }
  } finally {
    // Wenn Liste geladen ist (egal ob API oder Cache), initialisiere die Sortierung
    loadCategoryOrder();
  }
};

const scheduleWebSocketReconnect = () => {
  if (isViewUnmounted || !isOnline.value || wsReconnectTimer) return;
  wsReconnectTimer = setTimeout(() => {
    wsReconnectTimer = null;
    setupWebSocket();
  }, 3500);
};

const setupWebSocket = () => {
  if (isViewUnmounted || !isOnline.value) return;
  const token = localStorage.getItem('token');
  if (!token) return;
  const tokenQuery = `?token=${encodeURIComponent(token)}`;

  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
    return;
  }

  try {
    ws = new WebSocket(wsUrl(`/ws/${listId}${tokenQuery}`));
    ws.onerror = (error) => console.warn("WebSocket Fehler", error);
    ws.onclose = () => {
      ws = null;
      scheduleWebSocketReconnect();
    };
    ws.onmessage = (event) => {
      const data = JSON.parse(event.data);
      if (data.event === 'ITEM_UPDATED') {
        const incomingItem = data.payload.item;
        const index = items.value.findIndex(i => i.id === incomingItem.id);
        if (index !== -1) {
          if (hasPendingMutationForItem(incomingItem.id)) {
            return;
          }
          // Re-assign the entire object to trigger reactivity reliably
          items.value[index] = { ...items.value[index], ...incomingItem };

          // Kategorie Fallback, falls via WS nicht gesendet
          if (incomingItem.category) items.value[index].category = incomingItem.category;
        } else {
          // If the item starts with "temp-", it's an optimistic addition
          const tempIndex = items.value.findIndex(i => i.id.startsWith('temp-') && i.name === incomingItem.name);
          if (tempIndex !== -1) {
              items.value[tempIndex] = incomingItem;
          } else {
              items.value.push(incomingItem);
          }
        }
      } else if (data.event === 'ITEM_DELETED') {
        items.value = items.value.filter(i => i.id !== data.payload.item_id);
      } else if (data.event === 'LIST_SYNCED') {
        loadItems();
      } else if (data.event === 'CHANGELOG_UPDATED') {
        if (showChangelogSheet.value) {
          loadChangelog();
        }
      } else if (data.event === 'MEMBER_JOINED' || data.event === 'LIST_UPDATED') {
        loadItems();
        if (showShareSheet.value) loadJoinRequests();
      } else if (data.event === 'AISLE_ORDER_UPDATED') {
        const p = data.payload;
        if (p && p.list_id === listId && Array.isArray(p.category_order)) {
          syncLocalAisleState(p.category_order, p.store_preset);
          localStorage.removeItem(`ks_sort_dirty_${listId}`);
          selectedStoreTemplate.value = resolveStorePreset(p.store_preset, currentList.value?.name) || 'default';
        }
      } else if (data.event === 'JOIN_REQUEST_RECEIVED') {
        if (showShareSheet.value) loadJoinRequests();
      } else if (data.event === 'SHOPPING_STARTED') {
        const p = data.payload;
        if (p && p.user_id !== currentUser.value?.id) {
          successMessage.value = `🛒 ${p.user_name || 'Ein Mitglied'} geht jetzt für diese Liste einkaufen!`;
          setTimeout(() => { successMessage.value = ''; }, 4500);
        }
      } else if (data.event === 'SHOPPING_FINISHED') {
        const p = data.payload;
        if (p && p.user_id !== currentUser.value?.id) {
          infoToastMessage.value = `✅ ${p.user_name || 'Ein Mitglied'} hat den Einkauf beendet.`;
          setTimeout(() => { infoToastMessage.value = ''; }, 4500);
        }
      }
    };
  } catch (err) {
    console.warn("Konnte WebSocket nicht aufbauen:", err);
    scheduleWebSocketReconnect();
  }
};

const handleUpdateItem = async (updatedPayload) => {
  const index = items.value.findIndex(i => i.id === updatedPayload.id);
  if (index !== -1) {
    items.value[index] = { ...items.value[index], ...updatedPayload };
  }
  await queueMutation({
    listId,
    itemId: updatedPayload.id,
    action: 'UPDATE_ITEM',
    payload: updatedPayload
  });
};

const handleAddItem = async (itemPayload) => {
  errorMessage.value = '';

  // Smart Duplicate Merging on Open List Items (Quick-Add, Restock, Barcode, Search)
  const mergeCandidate = findMergeCandidate(
    openActiveItems.value,
    itemPayload,
    resolveArticleWithUserLayer
  );

  if (mergeCandidate) {
    const merged = buildMergedItemUpdate(mergeCandidate, itemPayload);
    await handleUpdateItem({ ...merged, touch_added_at: true });
    showCompletionPrompt.value = false;
    triggerLightHaptic();
    infoToastMessage.value = merged.toastMessage;
    setTimeout(() => {
      if (infoToastMessage.value === merged.toastMessage) {
        infoToastMessage.value = '';
      }
    }, 3000);
    return;
  }

  const newId = itemPayload.id || crypto.randomUUID();
  const newItem = {
    id: newId,
    list_id: listId,
    name: itemPayload.name,
    quantity: itemPayload.quantity || 1,
    unit: itemPayload.unit || 'Stk',
    category: normalizeCategory(itemPayload.category, itemPayload.name, itemPayload.taxonomy_id || null),
    tags: itemPayload.tags || '',
    note: itemPayload.note || '',
    status: 'active',
    taxonomy_id: itemPayload.taxonomy_id || null,
    scanned_barcode: itemPayload.scanned_barcode || null
  };
  
  items.value.push(newItem);
  showCompletionPrompt.value = false;
  announceStatus(`„${newItem.name}“ hinzugefügt`);

  // Hinweismeldung, falls Artikel durch einen aktiven Filter ausgeblendet wird
  if (activeMetaFilter.value !== 'all' && !itemHasMetaTag(newItem, activeMetaFilter.value)) {
    if (filterNoticeTimer) clearTimeout(filterNoticeTimer);
    filterNotice.value = {
      text: 'Artikel hinzugefügt – durch aktiven Filter ausgeblendet',
      action: 'Alle anzeigen'
    };
    filterNoticeTimer = setTimeout(() => {
      filterNotice.value = null;
    }, 5500);
  }

  await queueMutation({
    listId,
    itemId: newId,
    action: 'ADD_ITEM',
    payload: newItem
  });
};

const updateItemQuantity = (item, delta) => {
  if (delta === -1 && (item.quantity || 1) <= 1) {
    // Bei Menge 1 führt das Dekrementieren zum Abhaken und triggert die Smart Undo Snackbar
    toggleItemStatus(item);
    return;
  }

  const newQty = Math.max(1, (item.quantity || 1) + delta);
  if (newQty !== item.quantity) {
    item.quantity = newQty;
    handleUpdateItem({ id: item.id, quantity: newQty });
    triggerLightHaptic();
  }
};

const toggleItemStatus = async (item) => {
  if (longPressTriggered) {
    longPressTriggered = false;
    return;
  }
  const previousStatus = item.status || 'active';
  const wasCompleted = isItemCompleted(item);
  const newStatus = wasCompleted ? 'active' : 'completed';

  // Prevent duplicate reactivation
  if (newStatus === 'active') {
    const existingActiveItem = items.value.find(
      i => i.name.toLowerCase() === item.name.toLowerCase() && isItemVisibleActive(i)
    );
    if (existingActiveItem) {
      // Highlight existing item
      const existingEl = document.getElementById(`item-${existingActiveItem.id}`);
      if (existingEl) {
        existingEl.classList.add('flash-highlight');
        setTimeout(() => existingEl.classList.remove('flash-highlight'), 1000);
      }
      return;
    }
  }

  const previousOpenCount = openOnlyItems.value.length;

  // Optimistisches sofortiges Update für 0ms Verzögerung in der UI
  item.status = newStatus;
  const itemIdx = items.value.findIndex(i => i.id === item.id);
  if (itemIdx !== -1) {
    items.value[itemIdx] = { ...items.value[itemIdx], status: newStatus };
  }

  // Queue mutation & background sync
  await queueMutation({
    listId,
    itemId: item.id,
    action: 'TOGGLE_STATUS',
    payload: { status: newStatus }
  });

  if (newStatus === 'completed') {
    // 1. Tactile confirmation feedback
    triggerConfirmationHaptic();

    // 2. Record consumption cycle purchase event
    recordPurchase(listId, item);
    announceStatus(`„${item.name}“ abgehakt. Rückgängig verfügbar.`);

    // 3. Snapshot & Smart Undo Snackbar (aktualisiert bei schnellem Nacheinander, kein Stacking)
    if (undoSnackbar.value.timer) {
      clearTimeout(undoSnackbar.value.timer);
    }
    const snapshot = {
      id: item.id,
      name: item.name,
      previousStatus,
      quantity: item.quantity,
      unit: item.unit,
      category: item.category,
      subtitle: item.subtitle,
      note: item.note,
      meta_tags: item.meta_tags ? [...item.meta_tags] : [],
      tags: item.tags ? [...item.tags] : [],
      position: item.position
    };

    undoSnackbar.value = {
      visible: true,
      type: 'checkoff',
      message: '',
      itemSnapshot: snapshot,
      transferSnapshot: null,
      timer: setTimeout(() => {
        undoSnackbar.value.visible = false;
        undoSnackbar.value.itemSnapshot = null;
        undoSnackbar.value.transferSnapshot = null;
        undoSnackbar.value.timer = null;
      }, 4000)
    };

    // 4. Completion Prompt Check (beim Übergang von >0 auf 0 echte offene Artikel)
    const currentOpenCount = openOnlyItems.value.length;
    if (previousOpenCount > 0 && currentOpenCount === 0 && !completionPromptDismissed.value) {
      showCompletionPrompt.value = true;
      refreshInstalledMarketApps();
    }
  } else {
    // Falls manuell reaktiviert: Abschlussaufforderung verwerfen & Kaufereignis zurückziehen
    showCompletionPrompt.value = false;
    retractPurchase(listId, item.id);
  }
};

const handleUndoTouchStart = (e) => {
  if (e.touches && e.touches[0]) {
    touchStartX = e.touches[0].clientX;
    touchStartY = e.touches[0].clientY;
  }
};

const handleUndoTouchEnd = (e) => {
  if (e.changedTouches && e.changedTouches[0]) {
    const diffX = Math.abs(e.changedTouches[0].clientX - touchStartX);
    const diffY = Math.abs(e.changedTouches[0].clientY - touchStartY);
    if (diffX > 40 || diffY > 40) {
      dismissUndoSnackbar();
    }
  }
};

const dismissUndoSnackbar = () => {
  if (undoSnackbar.value.timer) {
    clearTimeout(undoSnackbar.value.timer);
    undoSnackbar.value.timer = null;
  }
  undoSnackbar.value.visible = false;
};

const openQuickTransferSheet = (itemOrItems) => {
  triggerLightHaptic();
  transferPendingItems.value = Array.isArray(itemOrItems) ? [...itemOrItems] : [itemOrItems];
  showTransferSheet.value = true;
};

const getListOpenCountForPicker = (list) => {
  return countActiveItems(list);
};

const performItemsTransfer = async (itemsToMove, targetList) => {
  if (!targetList || !itemsToMove || itemsToMove.length === 0) return;
  const movedIds = itemsToMove.map(i => i.id);
  const res = await transferItemsOfflineFirst({
    sourceListId: listId,
    targetListId: targetList.id,
    sourceItems: items.value,
    itemIdsToMove: movedIds,
    targetStatus: 'active'
  });

  if (res.movedRecords.length === 0) {
    return;
  }

  items.value = res.updatedSourceItems;
  allUserLists.value = (allUserLists.value || []).map(l => {
    if (l.id === listId) return { ...l, items: res.updatedSourceItems };
    if (l.id === targetList.id) return { ...l, items: res.updatedTargetItems };
    return l;
  });

  triggerConfirmationHaptic();

  if (undoSnackbar.value.timer) {
    clearTimeout(undoSnackbar.value.timer);
  }
  const msg = res.movedRecords.length === 1
    ? `„${res.movedRecords[0].sourceItem.name}“ → ${targetList.name}`
    : `${res.movedRecords.length} Artikel → ${targetList.name}`;

  undoSnackbar.value = {
    visible: true,
    type: 'transfer',
    message: msg,
    itemSnapshot: null,
    transferSnapshot: {
      sourceListId: listId,
      targetListId: targetList.id,
      targetListName: targetList.name,
      movedRecords: res.movedRecords
    },
    timer: setTimeout(() => {
      undoSnackbar.value.visible = false;
      undoSnackbar.value.itemSnapshot = null;
      undoSnackbar.value.transferSnapshot = null;
      undoSnackbar.value.timer = null;
    }, 4000)
  };
};

const executeQuickTransfer = async (targetList) => {
  const listToMove = [...transferPendingItems.value];
  showTransferSheet.value = false;
  transferPendingItems.value = [];
  await performItemsTransfer(listToMove, targetList);
  if (listToMove.length > 1 && openOnlyItems.value.length === 0 && unavailableItems.value.length === 0) {
    // All remaining unavailable items moved out
  }
};

const handleDetailTransfer = async ({ item, targetList }) => {
  await performItemsTransfer([item], targetList);
};

const executeUndo = async () => {
  if (isUndoing.value) return;
  if (!undoSnackbar.value.itemSnapshot && !undoSnackbar.value.transferSnapshot) return;
  isUndoing.value = true;

  if (undoSnackbar.value.timer) {
    clearTimeout(undoSnackbar.value.timer);
    undoSnackbar.value.timer = null;
  }

  if (undoSnackbar.value.type === 'transfer' && undoSnackbar.value.transferSnapshot) {
    const snap = undoSnackbar.value.transferSnapshot;
    for (const rec of snap.movedRecords) {
      const restored = { ...rec.sourceItem, list_id: snap.sourceListId, is_deleted: false };
      items.value.push(restored);
      await queueMutation({
        listId: snap.sourceListId,
        itemId: restored.id,
        action: 'ADD_ITEM',
        payload: restored
      });
      if (rec.createdItemId) {
        await queueMutation({
          listId: snap.targetListId,
          itemId: rec.createdItemId,
          action: 'DELETE_ITEM',
          payload: {}
        });
      } else if (rec.mergedTargetId) {
        await queueMutation({
          listId: snap.targetListId,
          itemId: rec.mergedTargetId,
          action: 'UPDATE_ITEM',
          payload: {
            quantity: rec.mergedPrevQuantity,
            tags: rec.mergedPrevTags,
            note: rec.mergedPrevNote
          }
        });
      }
    }
    triggerConfirmationHaptic();
    undoSnackbar.value.visible = false;
    undoSnackbar.value.transferSnapshot = null;
    isUndoing.value = false;
    return;
  }

  const snapshot = undoSnackbar.value.itemSnapshot;
  const item = items.value.find(i => i.id === snapshot.id);

  if (item) {
    retractPurchase(listId, snapshot.id);
    const restoreStatus = snapshot.previousStatus === 'unavailable' ? 'unavailable' : 'active';
    item.status = restoreStatus;
    item.quantity = snapshot.quantity;
    item.unit = snapshot.unit;
    item.category = snapshot.category;
    item.subtitle = snapshot.subtitle;
    item.note = snapshot.note;
    if (snapshot.meta_tags) item.meta_tags = [...snapshot.meta_tags];
    if (snapshot.tags) item.tags = [...snapshot.tags];
    item.position = snapshot.position;

    const itemIdx = items.value.findIndex(i => i.id === item.id);
    if (itemIdx !== -1) {
      items.value[itemIdx] = { ...item };
    }

    await queueMutation({
      listId,
      itemId: item.id,
      action: 'TOGGLE_STATUS',
      payload: { status: restoreStatus }
    });
  }

  triggerConfirmationHaptic();
  showCompletionPrompt.value = false;
  undoSnackbar.value.visible = false;
  undoSnackbar.value.itemSnapshot = null;
  isUndoing.value = false;
};

const handlePromptCompleteShopping = async () => {
  if (isSubmittingCompletion.value) return;
  isSubmittingCompletion.value = true;
  try {
    // 1. Checked/abgehakte Artikel dauerhaft entfernen, Ausverkauft-Artikel sicher behalten
    const { clearedIds, remainingItems } = partitionItemsOnCheckout(items.value);
    if (clearedIds.length > 0) {
      items.value = remainingItems;
      if (undoSnackbar.value.itemSnapshot && clearedIds.includes(undoSnackbar.value.itemSnapshot.id)) {
        dismissUndoSnackbar();
      }
      await queueMutation({
        listId,
        action: 'CLEAR_COMPLETED',
        payload: {}
      });
    }

    // 2. Gruppenbenachrichtigung bei Online-Verbindung senden (offline nicht blockierend)
    let pushSuccess = true;
    try {
      const token = localStorage.getItem('token');
      if (isOnline.value && token) {
        const resp = await fetch(apiUrl(`/api/lists/${listId}/finish-shopping`), {
          method: 'POST',
          headers: { 'Authorization': `Bearer ${token}` }
        }).catch(() => null);
        if (!resp || !resp.ok) {
          pushSuccess = false;
        }
      }
    } catch {
      pushSuccess = false;
    }

    triggerSuccessHaptic();
    isShoppingSessionActive.value = false;
    showCompletionPrompt.value = false;
    showSettingsSheet.value = false;

    // 3. Bonuskarten-Check (funktioniert 100% offline über Dexie)
    if (!currentListLoyaltyCard.value) {
      try {
        currentListLoyaltyCard.value = await getCardForList(listId);
      } catch {}
    }

    const postState = resolvePostCheckoutState({
      hasLoyaltyCard: Boolean(currentListLoyaltyCard.value),
      isOnline: isOnline.value,
      isSharedList: isSharedList.value,
      pushSuccess
    });

    if (postState.showLoyaltyPrompt) {
      showLoyaltyPromptBanner.value = true;
      if (postState.offlineSharedNotice) {
        infoToastMessage.value = postState.offlineSharedNotice;
        setTimeout(() => {
          if (infoToastMessage.value === postState.offlineSharedNotice) {
            infoToastMessage.value = '';
          }
        }, 4000);
      }
    } else {
      showLoyaltyPromptBanner.value = false;
      successMessage.value = postState.offlineSharedNotice
        ? `${postState.confirmationMessage} (${postState.offlineSharedNotice})`
        : postState.confirmationMessage;
      setTimeout(() => {
        if (successMessage.value && successMessage.value.includes('Einkauf beendet')) {
          successMessage.value = '';
        }
      }, 3800);
    }
  } catch (err) {
    console.error('Error completing shopping:', err);
  } finally {
    isSubmittingCompletion.value = false;
  }
};

const openLoyaltyCardFromPrompt = () => {
  triggerLightHaptic();
  showLoyaltyPromptBanner.value = false;
  openLoyaltyCardModal();
};

const dismissLoyaltyPromptBanner = () => {
  showLoyaltyPromptBanner.value = false;
};

const handleLaunchMarketApp = async (appEntry) => {
  if (!isNativeAndroidPlatform() || !appEntry?.packageId || launchingMarketPackageId.value) {
    return;
  }

  launchingMarketPackageId.value = appEntry.packageId;
  const wasCompletionPromptVisible = showCompletionPrompt.value;
  const wasLoyaltyModalOpen = showLoyaltyModal.value;

  try {
    const outcome = await executeMarketAppLaunch({
      appEntry,
      items: items.value,
      isNativeAndroid: isNativeAndroidPlatform(),
      verifyInstalled: (pkgId) => verifySingleMarketAppInstalled(pkgId),
      completeCheckout: async () => {
        const snapshotItems = items.value.map(it => ({ ...it }));
        const { clearedIds, remainingItems } = partitionItemsOnCheckout(items.value);
        const clearedSnapshots = snapshotItems.filter(it => clearedIds.includes(it.id));

        if (clearedIds.length > 0) {
          items.value = remainingItems;
          if (undoSnackbar.value.itemSnapshot && clearedIds.includes(undoSnackbar.value.itemSnapshot.id)) {
            dismissUndoSnackbar();
          }
          await queueMutation({
            listId,
            action: 'CLEAR_COMPLETED',
            payload: {}
          });
        }

        triggerSuccessHaptic();
        isShoppingSessionActive.value = false;
        showCompletionPrompt.value = false;
        showSettingsSheet.value = false;

        return {
          snapshotItems,
          clearedSnapshots,
          wasCompletionPromptVisible
        };
      },
      launchNativeApp: async (pkgId) => {
        const launched = await launchNativeMarketApp(pkgId);
        return launched;
      },
      rollbackCheckout: async (rollbackToken) => {
        if (!rollbackToken) return;
        items.value = rollbackToken.snapshotItems;
        showCompletionPrompt.value = rollbackToken.wasCompletionPromptVisible;
        showLoyaltyModal.value = wasLoyaltyModalOpen;
        try {
          if (rollbackToken.clearedSnapshots?.length > 0) {
            const removedPending = await db.syncQueue
              .where('list_id')
              .equals(listId)
              .filter(m => m.action === 'CLEAR_COMPLETED')
              .delete();
            await db.items.bulkPut(
              rollbackToken.clearedSnapshots.map(it => ({
                ...it,
                list_id: listId,
                is_deleted: false
              }))
            );
            if (removedPending === 0) {
              for (const snap of rollbackToken.clearedSnapshots) {
                await queueMutation({
                  listId,
                  itemId: snap.id,
                  action: 'ADD_ITEM',
                  payload: { ...snap, list_id: listId, is_deleted: false }
                });
              }
            }
          }
        } catch (rbErr) {
          console.warn('Rollback persistence warning:', rbErr);
        }
      }
    });

    if (!outcome.ok) {
      if (outcome.removedPackageId) {
        installedPackageIds.value = installedPackageIds.value.filter(id => id !== outcome.removedPackageId);
      }
      toastError('App konnte nicht geöffnet werden');
      return;
    }

    showLoyaltyModal.value = false;
    showLoyaltyPromptBanner.value = false;
    if (outcome.completedCheckout) {
      try {
        const token = localStorage.getItem('token');
        if (isOnline.value && token) {
          fetch(apiUrl(`/api/lists/${listId}/finish-shopping`), {
            method: 'POST',
            headers: { 'Authorization': `Bearer ${token}` },
            keepalive: true
          }).catch(() => {});
        }
      } catch {}
    }
  } catch (err) {
    console.warn('Market app launch error:', err);
    toastError('App konnte nicht geöffnet werden');
  } finally {
    launchingMarketPackageId.value = '';
  }
};

const dismissCompletionPrompt = () => {
  completionPromptDismissed.value = true;
  showCompletionPrompt.value = false;
};

const executeConfirmAction = async () => {
  if (confirmAction.value) {
    await confirmAction.value();
  }
  showConfirmModal.value = false;
  confirmAction.value = null;
};

const clearCompleted = async () => {
  const completedIds = completedItems.value.map(item => item.id);
  if (completedIds.length === 0) return;

  confirmMessage.value = `Möchtest du wirklich alle ${completedIds.length} erledigten Artikel löschen?`;
  confirmAction.value = async () => {
    items.value = items.value.filter(i => !isItemCompleted(i));
    await queueMutation({
      listId,
      action: 'CLEAR_COMPLETED',
      payload: {}
    });
  };
  showConfirmModal.value = true;
};

const confirmDeleteItem = (item) => {
  confirmMessage.value = `Möchtest du „${item.name}“ wirklich löschen?`;
  confirmAction.value = async () => {
    await deleteItem(item.id);
  };
  showConfirmModal.value = true;
};

const deleteItem = async (itemId) => {
  // Optimistic delete
  items.value = items.value.filter(i => i.id !== itemId);
  
  await queueMutation({
    listId,
    itemId,
    action: 'DELETE_ITEM',
    payload: {}
  });
};

const loadChangelog = async () => {
  const cached = localStorage.getItem(`cached_changelog_${listId}`);
  if (cached && changelog.value.length === 0) {
    try {
      const parsed = JSON.parse(cached);
      changelog.value = Array.isArray(parsed) ? parsed.filter(l => l.action_type !== 'started' && l.action_type !== 'shopping') : [];
      backfillFromChangelog(listId);
    } catch (e) {}
  }

  if (!isOnline.value) {
    return;
  }

  try {
    const token = localStorage.getItem('token');
    const response = await fetch(apiUrl(`/api/lists/${listId}/changelog`), {
      headers: { 'Authorization': `Bearer ${token}` }
    });
    if (response.ok) {
      const data = await response.json();
      const sanitized = Array.isArray(data) ? data.filter(l => l.action_type !== 'started' && l.action_type !== 'shopping') : [];
      changelog.value = sanitized;
      localStorage.setItem(`cached_changelog_${listId}`, JSON.stringify(sanitized));
      backfillFromChangelog(listId);
    }
  } catch (error) {
    console.error("Fehler beim Laden des Changelogs", error);
  }
};

// --- KEEP SCREEN AWAKE (IN-STORE FOCUS) ---
const handleWakeLockVisibility = async () => {
  if (!isKeepAwakeSupported.value) return;
  if (document.visibilityState === 'visible' && isUserKeepAwakeSettingEnabled()) {
    if (!isScreenWakeLockActive()) {
      const res = await requestScreenWakeLock({
        onRelease: () => {
          keepAwakeActive.value = false;
        }
      });
      if (res.success) {
        keepAwakeActive.value = true;
      }
    }
  } else {
    if (isScreenWakeLockActive()) {
      await releaseScreenWakeLock();
      keepAwakeActive.value = false;
    }
  }
};

const notifyShoppingStarted = async () => {
  if (!isOnline.value) {
    errorMessage.value = 'Du bist offline. Live-Benachrichtigungen an Gruppenmitglieder können derzeit nicht gesendet werden.';
    setTimeout(() => errorMessage.value = '', 4000);
    return;
  }
  try {
    const token = localStorage.getItem('token');
    const response = await fetchWithTimeout(apiUrl(`/api/lists/${listId}/start-shopping`), {
      method: 'POST',
      headers: { 'Authorization': `Bearer ${token}` }
    });
    if (response.ok) {
      isShoppingSessionActive.value = true;
      successMessage.value = 'Gruppenmitglieder benachrichtigt: Du gehst\u00A0einkaufen!';
      setTimeout(() => successMessage.value = '', 3500);
      showSettingsSheet.value = false;
    } else {
      errorMessage.value = await extractErrorDetail(response, 'Fehler beim Senden der Benachrichtigung.');
      setTimeout(() => errorMessage.value = '', 4000);
    }
  } catch (e) {
    errorMessage.value = e?.message || 'Verbindungsfehler beim Senden der Benachrichtigung.';
    setTimeout(() => errorMessage.value = '', 4000);
  }
};

const finishShopping = async () => {
  let pushSuccess = true;
  try {
    const token = localStorage.getItem('token');
    if (isOnline.value && token) {
      const resp = await fetchWithTimeout(apiUrl(`/api/lists/${listId}/finish-shopping`), {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${token}` }
      }).catch(() => null);
      if (!resp || !resp.ok) {
        pushSuccess = false;
      }
    }
  } catch (e) {
    pushSuccess = false;
  }

  triggerSuccessHaptic();
  isShoppingSessionActive.value = false;
  showSettingsSheet.value = false;
  if (!isOnline.value) {
    successMessage.value = 'Einkauf lokal beendet (offline) ✅';
  } else if (!pushSuccess && isSharedList.value) {
    successMessage.value = 'Einkauf beendet – Gruppen-Benachrichtigung konnte nicht gesendet werden.';
  } else {
    successMessage.value = 'Einkauf abgeschlossen! ✅';
  }
  setTimeout(() => {
    if (successMessage.value && (successMessage.value.includes('Einkauf') || successMessage.value.includes('beendet'))) {
      successMessage.value = '';
    }
  }, 3500);
};

const openChangelog = () => {
  showChangelogSheet.value = true;
  loadChangelog();
};

const filteredChangelog = computed(() => {
  let logs = changelog.value || [];
  // Einkaufsstart-Ereignisse und Nicht-Artikel-Aktivitäten aus der Historie filtern
  logs = logs.filter(log => log.action_type !== 'started' && log.action_type !== 'shopping');

  if (changelogFilter.value === 'added') logs = logs.filter(log => log.action_type === 'added');
  if (changelogFilter.value === 'completed') logs = logs.filter(log => log.action_type === 'completed');

  const grouped = [];

  logs.forEach(log => {
      let dateStr = log.created_at;
      if (typeof dateStr === 'string' && !dateStr.endsWith('Z') && !dateStr.includes('+')) {
          dateStr += 'Z';
      }
      const d = new Date(dateStr);
      const today = new Date();
      const yesterday = new Date(today);
      yesterday.setDate(yesterday.getDate() - 1);

      let dayKey = '';
      if (!isNaN(d.getTime())) {
          if (d.toDateString() === today.toDateString()) {
              dayKey = `Heute, ${d.toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: '2-digit' })}`;
          } else if (d.toDateString() === yesterday.toDateString()) {
              dayKey = `Gestern, ${d.toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: '2-digit' })}`;
          } else {
              dayKey = d.toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: '2-digit' });
          }
      } else {
          dayKey = 'Kürzlich';
      }

      let dayGroup = grouped.find(g => g.day === dayKey);
      if (!dayGroup) {
          dayGroup = { day: dayKey, actions: [] };
          grouped.push(dayGroup);
      }

      const userName = log.user_name || 'Unbekannt';
      const actionType = log.action_type;
      const timeStr = isNaN(d.getTime()) ? '' : d.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });

      // Konsekutive Aktionen desselben Nutzers mit demselben Aktionstyp zusammenfassen
      const lastAction = dayGroup.actions[dayGroup.actions.length - 1];
      let actionGroup = null;
      if (lastAction && lastAction.userName === userName && lastAction.actionType === actionType) {
          actionGroup = lastAction;
      } else {
          actionGroup = { userName, actionType, time: timeStr, items: [] };
          dayGroup.actions.push(actionGroup);
      }

      actionGroup.items.push(log.item_name);
  });

  return grouped;
});

const getUserAvatarStyle = (name) => {
  const gradients = [
    { bg: 'linear-gradient(135deg, #0284c7 0%, #38bdf8 100%)', shadow: 'rgba(56, 189, 248, 0.4)' },
    { bg: 'linear-gradient(135deg, #7c3aed 0%, #a855f7 100%)', shadow: 'rgba(168, 85, 247, 0.4)' },
    { bg: 'linear-gradient(135deg, #059669 0%, #34d399 100%)', shadow: 'rgba(52, 211, 153, 0.4)' },
    { bg: 'linear-gradient(135deg, #ea580c 0%, #fb923c 100%)', shadow: 'rgba(251, 146, 60, 0.4)' },
    { bg: 'linear-gradient(135deg, #e11d48 0%, #f43f5e 100%)', shadow: 'rgba(244, 63, 94, 0.4)' },
    { bg: 'linear-gradient(135deg, #0d9488 0%, #2dd4bf 100%)', shadow: 'rgba(45, 212, 191, 0.4)' }
  ];
  let hash = 0;
  const str = name || 'U';
  for (let i = 0; i < str.length; i++) {
    hash = str.charCodeAt(i) + ((hash << 5) - hash);
  }
  const index = Math.abs(hash) % gradients.length;
  const g = gradients[index];
  return {
    background: g.bg,
    boxShadow: `0 0 10px ${g.shadow}`,
    border: '1.5px solid rgba(255, 255, 255, 0.25)'
  };
};

const getActionBadgeInfo = (actionType, count) => {
  switch (actionType) {
    case 'added':
      return {
        label: `${count} hinzugefügt`,
        cssClass: 'ks-badge-added'
      };
    case 'completed':
      return {
        label: `${count} abgehakt`,
        cssClass: 'ks-badge-completed'
      };
    case 'reactivated':
      return {
        label: `${count} wiederhergestellt`,
        cssClass: 'ks-badge-reactivated'
      };
    case 'deleted':
      return {
        label: `${count} entfernt`,
        cssClass: 'ks-badge-deleted'
      };
    default:
      return {
        label: `${count} bearbeitet`,
        cssClass: 'ks-badge-default'
      };
  }
};

const getInitial = (name) => {
  if (!name) return '?';
  return name.charAt(0).toUpperCase();
};

const currentUser = ref(null);
const joinRequests = ref([]);
const isLoadingRequests = ref(false);

const isListOwner = computed(() => {
  if (!currentList.value || !currentUser.value) return false;
  return currentList.value.created_by === currentUser.value.id || currentUser.value.is_admin;
});

const loadCurrentUser = async () => {
  try {
    const token = localStorage.getItem('token');
    if (!token) return;
    const res = await fetch(apiUrl('/api/users/me'), {
      headers: { 'Authorization': `Bearer ${token}` }
    });
    if (res.ok) {
      currentUser.value = await res.json();
      if (currentUser.value?.show_price_estimate !== undefined) {
        setPriceEstimateEnabled(currentUser.value.show_price_estimate);
      }
      if (currentUser.value?.include_deposit_in_estimate !== undefined) {
        setDepositEstimateEnabled(currentUser.value.include_deposit_in_estimate);
      }
      if (currentUser.value?.keep_screen_awake !== undefined) {
        localStorage.setItem('ks_keep_screen_awake', String(currentUser.value.keep_screen_awake));
        if (currentUser.value.keep_screen_awake && isKeepAwakeSupported.value && !isScreenWakeLockActive()) {
          const wRes = await requestScreenWakeLock({
            onRelease: () => { keepAwakeActive.value = false; }
          });
          if (wRes.success) keepAwakeActive.value = true;
        }
      }
    }
  } catch (err) {
    console.error('Fehler beim Laden des Benutzers', err);
  }
};

const loadJoinRequests = async () => {
  if (!currentList.value) return;
  isLoadingRequests.value = true;
  try {
    const token = localStorage.getItem('token');
    const res = await fetch(apiUrl(`/api/lists/${listId}/join-requests`), {
      headers: { 'Authorization': `Bearer ${token}` }
    });
    if (res.ok) {
      joinRequests.value = await res.json();
    }
  } catch (err) {
    console.error('Fehler beim Laden der Beitrittsanfragen', err);
  } finally {
    isLoadingRequests.value = false;
  }
};

const processingJoinRequestIds = ref(new Set());

const approveJoinRequest = async (requestId) => {
  if (!requestId || processingJoinRequestIds.value.has(requestId)) return;
  if (!isOnline.value) {
    errorMessage.value = 'Du bist offline. Beitrittsanfragen können derzeit nicht bearbeitet werden.';
    setTimeout(() => errorMessage.value = '', 3500);
    return;
  }
  processingJoinRequestIds.value = new Set(processingJoinRequestIds.value).add(requestId);
  try {
    const token = localStorage.getItem('token');
    const res = await fetchWithTimeout(apiUrl(`/api/lists/${listId}/join-requests/${requestId}/approve`), {
      method: 'POST',
      headers: { 'Authorization': `Bearer ${token}` }
    });
    if (res.ok) {
      successMessage.value = "Benutzer freigeschaltet!";
      joinRequests.value = joinRequests.value.filter(r => r.id !== requestId);
      loadItems();
      setTimeout(() => successMessage.value = '', 3000);
    } else {
      errorMessage.value = await extractErrorDetail(res, 'Fehler beim Freischalten.');
      setTimeout(() => errorMessage.value = '', 4000);
    }
  } catch (err) {
    errorMessage.value = err?.message || "Fehler beim Freischalten.";
    setTimeout(() => errorMessage.value = '', 4000);
  } finally {
    const next = new Set(processingJoinRequestIds.value);
    next.delete(requestId);
    processingJoinRequestIds.value = next;
  }
};

const rejectJoinRequest = async (requestId) => {
  if (!requestId || processingJoinRequestIds.value.has(requestId)) return;
  if (!isOnline.value) {
    errorMessage.value = 'Du bist offline. Beitrittsanfragen können derzeit nicht bearbeitet werden.';
    setTimeout(() => errorMessage.value = '', 3500);
    return;
  }
  processingJoinRequestIds.value = new Set(processingJoinRequestIds.value).add(requestId);
  try {
    const token = localStorage.getItem('token');
    const res = await fetchWithTimeout(apiUrl(`/api/lists/${listId}/join-requests/${requestId}/reject`), {
      method: 'POST',
      headers: { 'Authorization': `Bearer ${token}` }
    });
    if (res.ok) {
      successMessage.value = "Anfrage abgelehnt.";
      joinRequests.value = joinRequests.value.filter(r => r.id !== requestId);
      setTimeout(() => successMessage.value = '', 2000);
    } else {
      errorMessage.value = await extractErrorDetail(res, 'Fehler beim Ablehnen der Anfrage.');
      setTimeout(() => errorMessage.value = '', 4000);
    }
  } catch (err) {
    errorMessage.value = err?.message || "Fehler beim Ablehnen.";
    setTimeout(() => errorMessage.value = '', 4000);
  } finally {
    const next = new Set(processingJoinRequestIds.value);
    next.delete(requestId);
    processingJoinRequestIds.value = next;
  }
};

const getShareBaseUrl = () => {
  let base = window.location.origin;
  if (!base || base.includes('localhost') || base.includes('capacitor://') || base.includes('ionic://')) {
    return 'https://einkaufsliste.kotrini.de';
  }
  return base;
};

const shareOrCopyLink = async () => {
  if (!currentList.value) return;
  if (!isOnline.value) {
    errorMessage.value = 'Du bist offline. Das Teilen von Listen erfordert eine Internetverbindung.';
    setTimeout(() => errorMessage.value = '', 3500);
    return;
  }
  const joinLink = `${getShareBaseUrl()}/join?code=${currentList.value.share_code}`;
  if (navigator.share) {
    try {
      await navigator.share({
        title: `Kaufpilot - ${currentList.value.name}`,
        text: `Tritt meiner Einkaufsliste „${currentList.value.name}“ auf Kaufpilot bei!`,
        url: joinLink
      });
      return;
    } catch (e) {
      // User cancelled or clipboard fallback
    }
  }
  try {
    await navigator.clipboard.writeText(joinLink);
    successMessage.value = "Einladungs-Link kopiert!";
    setTimeout(() => successMessage.value = '', 2000);
  } catch (err) {
    console.error('Kopieren fehlgeschlagen', err);
  }
};

const isTogglingReadonly = ref(false);

const toggleReadonlyLink = async (event) => {
  if (!currentList.value || isTogglingReadonly.value) return;
  if (!isOnline.value) {
    if (event && event.target) {
      event.target.checked = !!currentList.value.readonly_enabled;
    }
    errorMessage.value = 'Du bist offline. Änderungen am Nur-Lesen Link erfordern eine Internetverbindung.';
    setTimeout(() => errorMessage.value = '', 3500);
    return;
  }
  isTogglingReadonly.value = true;
  const previousState = !!currentList.value.readonly_enabled;
  try {
    const token = localStorage.getItem('token');
    const newStatus = !previousState;
    const res = await fetch(apiUrl(`/api/lists/${currentList.value.id}/readonly-link`), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${token}`
      },
      body: JSON.stringify({ enabled: newStatus })
    });
    if (!res.ok) throw new Error('Fehler beim Aktualisieren des Nur-Lesen Links');
    const data = await res.json();
    currentList.value.readonly_token = data.readonly_token;
    currentList.value.readonly_enabled = data.readonly_enabled;

    // Cache aktualisieren
    const cachedData = localStorage.getItem('cachedLists');
    if (cachedData) {
      try {
        const lists = JSON.parse(cachedData);
        const idx = lists.findIndex(l => l.id === currentList.value.id);
        if (idx !== -1) {
          lists[idx].readonly_token = data.readonly_token;
          lists[idx].readonly_enabled = data.readonly_enabled;
          localStorage.setItem('cachedLists', JSON.stringify(lists));
        }
      } catch (e) {}
    }

    if (data.readonly_enabled) {
      successMessage.value = "Nur-Lesen Link aktiv";
    } else {
      successMessage.value = "Nur-Lesen Link deaktiviert";
    }
    setTimeout(() => successMessage.value = '', 2500);
  } catch (err) {
    if (event && event.target) {
      event.target.checked = previousState;
    }
    errorMessage.value = "Fehler beim Umschalten des Nur-Lesen Links.";
    setTimeout(() => errorMessage.value = '', 3000);
  } finally {
    isTogglingReadonly.value = false;
  }
};

const shareOrCopyReadonlyLink = async () => {
  if (!currentList.value || !currentList.value.readonly_token) return;
  if (!isOnline.value) {
    errorMessage.value = 'Du bist offline. Das Teilen des Links erfordert eine Internetverbindung.';
    setTimeout(() => errorMessage.value = '', 3500);
    return;
  }
  const publicLink = `${getShareBaseUrl()}/s/${currentList.value.readonly_token}`;

  if (navigator.share) {
    try {
      await navigator.share({
        title: `Einkaufsliste: ${currentList.value.name}`,
        text: `Hier ist die Einkaufsliste „${currentList.value.name}“ (Nur-Lesen):`,
        url: publicLink
      });
      return;
    } catch (e) {
      // User cancelled
    }
  }
  try {
    await navigator.clipboard.writeText(publicLink);
    successMessage.value = "Link kopiert";
    setTimeout(() => successMessage.value = '', 2000);
  } catch (err) {
    console.error('Kopieren fehlgeschlagen', err);
  }
};

watch(showShareSheet, (newVal) => {
  if (newVal) {
    loadJoinRequests();
  }
});

const getInitials = (name) => {
  return name.substring(0, 2).toUpperCase();
};

const getCategoryDef = (catName) => {
  return predefinedCategories.find(c => c.name === catName) || predefinedCategories[predefinedCategories.length - 1];
};

// Sortiert die Auswahl-Chips für die Eingabezeile nach demselben Laufweg wie die Liste
const sortedCategoryChips = computed(() => {
  return [...predefinedCategories].sort((a, b) => {
    let indexA = categoryOrder.value.indexOf(a.name);
    let indexB = categoryOrder.value.indexOf(b.name);
    if (indexA === -1) indexA = 999;
    if (indexB === -1) indexB = 999;
    return indexA - indexB;
  });
});

const mapLegacyCategory = (catName, itemName = '') => {
  return normalizeCategory(catName, itemName);
};

// Berechnete Eigenschaften für Gruppierung der Listenansicht
const groupedActiveItems = computed(() => {
  const activeItems = filteredActiveItems.value;
  const groups = {};
  
  activeItems.forEach(item => {
    const catName = mapLegacyCategory(item.category || DEFAULT_FALLBACK_CATEGORY, item.name);

    if (!groups[catName]) {
      groups[catName] = { 
        name: catName, 
        def: getCategoryDef(catName), 
        items: [] 
      };
    }
    groups[catName].items.push(item);
  });

  // Sortiere die Gruppen basierend auf dem aktiven Markt-Default oder User-Override
  const sortedGroups = Object.values(groups).sort((a, b) => {
    let indexA = categoryOrder.value.indexOf(a.name);
    let indexB = categoryOrder.value.indexOf(b.name);
    if (indexA === -1) indexA = 999;
    if (indexB === -1) indexB = 999;
    return indexA - indexB;
  });

  // Sortiere innerhalb jeder Kategorie nach Lagerung (Kühlregal vor Tiefkühltruhe) und Unterkategorie, dann stabil nach Erstellungszeit
  const storageOrder = { ambient: 0, chilled: 1, frozen: 2 };
  sortedGroups.forEach(group => {
    group.items.sort((a, b) => {
      const taxA = findTaxonomyItem(a.name);
      const taxB = findTaxonomyItem(b.name);
      const storA = storageOrder[taxA?.storage] ?? 0;
      const storB = storageOrder[taxB?.storage] ?? 0;
      if (storA !== storB) return storA - storB;

      const subA = taxA?.subcategory || '';
      const subB = taxB?.subcategory || '';
      if (subA && subB && subA !== subB) {
        return subA.localeCompare(subB, 'de');
      }

      const timeA = a.created_at ? new Date(a.created_at).getTime() : 0;
      const timeB = b.created_at ? new Date(b.created_at).getTime() : 0;
      if (timeA !== timeB) return timeA - timeB;
      return (a.name || '').localeCompare(b.name || '');
    });
  });

  return sortedGroups;
});

const sortedActiveItems = computed(() => {
  return groupedActiveItems.value.reduce((acc, group) => {
    // Add the group def to each item so it can be easily accessed in the flat list
    const itemsWithDef = group.items.map(item => ({...item, _groupDef: group.def}));
    return acc.concat(itemsWithDef);
  }, []);
});

const completedItems = computed(() => {
  const list = items.value.filter(i => isItemCompleted(i)).map(item => {
    const catName = item.category || DEFAULT_FALLBACK_CATEGORY;
    return { ...item, category: mapLegacyCategory(catName, item.name) };
  });
  return list.sort((a, b) => a.name.localeCompare(b.name, 'de', { sensitivity: 'base' }));
});

const vMarquee = {
  mounted(el) {
    const checkOverflow = () => {
      const textEl = el.firstElementChild;
      if (!textEl) return;
      if (el.classList.contains('invisible') || !textEl.textContent.trim()) {
        el.classList.remove('has-marquee');
        el.style.removeProperty('--marquee-dist');
        return;
      }
      const containerWidth = el.clientWidth;
      const contentWidth = textEl.scrollWidth;
      if (contentWidth > containerWidth + 2) {
        const overflowDist = contentWidth - containerWidth + 8;
        el.style.setProperty('--marquee-dist', `${overflowDist}px`);
        el.classList.add('has-marquee');
      } else {
        el.classList.remove('has-marquee');
        el.style.removeProperty('--marquee-dist');
      }
    };

    const ro = new ResizeObserver(() => {
      requestAnimationFrame(checkOverflow);
    });
    ro.observe(el);
    el._marqueeRo = ro;
    el._checkMarquee = checkOverflow;
    requestAnimationFrame(checkOverflow);
  },
  updated(el) {
    if (el._checkMarquee) {
      requestAnimationFrame(el._checkMarquee);
    }
  },
  unmounted(el) {
    if (el._marqueeRo) {
      el._marqueeRo.disconnect();
      delete el._marqueeRo;
      delete el._checkMarquee;
    }
  }
};


const handleListShortcutQuery = (q) => {
  const query = q || route.query || {};
  if (!query.shortcut) return;
  const sc = String(query.shortcut);
  if (sc === 'add') {
    openAddModal();
    router.replace({ path: route.path });
  } else if (sc === 'scan') {
    openScannerModal();
    router.replace({ path: route.path });
  } else if (sc === 'recipe') {
    openRecipeModal();
    router.replace({ path: route.path });
  }
};

watch(() => route.query.shortcut, () => {
  handleListShortcutQuery(route.query);
});

watch(
  () => [listId, currentList.value?.store_preset, currentList.value?.name],
  () => {
    refreshInstalledMarketApps();
  },
  { immediate: true }
);

watch(showCompletionPrompt, (isOpen) => {
  if (isOpen) refreshInstalledMarketApps();
});

watch(showLoyaltyModal, (isOpen) => {
  if (isOpen) refreshInstalledMarketApps();
});

const handlePendingRecipeImportEvent = () => {
  const pendingRecipe = localStorage.getItem('pending_recipe_import');
  if (!pendingRecipe) return false;
  try {
    const parsed = JSON.parse(pendingRecipe);
    if (parsed?.url) {
      openRecipeModal(parsed.url);
    }
  } catch {}
  localStorage.removeItem('pending_recipe_import');
  return true;
};

onMounted(() => {
  setLastOpenedListId(listId);
  activeMetaFilter.value = 'all';
  loadItems(); // loadItems ruft am Ende loadCategoryOrder() auf
  loadCurrentUser();
  refreshInstalledMarketApps();
  setupWebSocket();
  processSyncQueue();
  syncPurchases(listId);
  syncUserMappings();
  syncTemplates();
  syncPriceSnapshot();
  backfillFromChangelog(listId);
  syncSnapshotToNativeWidget();
  handleListShortcutQuery(route.query);
  window.addEventListener('online', updateOnlineStatus);
  window.addEventListener('offline', updateOnlineStatus);
  document.addEventListener('visibilitychange', handleWakeLockVisibility);
  try {
    CapApp.addListener('appStateChange', ({ isActive }) => {
      if (isActive) {
        handleWakeLockVisibility();
        refreshInstalledMarketApps();
      }
    });
  } catch (e) {}

  // Auto-acquire wake lock on list open IF user explicitly enabled it in settings
  if (isUserKeepAwakeSettingEnabled() && isKeepAwakeSupported.value && !isScreenWakeLockActive()) {
    requestScreenWakeLock({
      onRelease: () => { keepAwakeActive.value = false; }
    }).then(res => {
      if (res.success) keepAwakeActive.value = true;
    });
  }

  setTimeout(() => {
    isInitialLoad.value = false;
  }, 400);

  const hadPendingRecipe = handlePendingRecipeImportEvent();
  if (!hadPendingRecipe && route.query.importRecipe && route.query.url) {
    openRecipeModal(route.query.url);
  } else if (!hadPendingRecipe && (route.query.openRecipeImport || route.query.importRecipe)) {
    openRecipeModal();
  }
  window.addEventListener('ks-pending-recipe-import', handlePendingRecipeImportEvent);
});

onUnmounted(() => {
  window.removeEventListener('ks-pending-recipe-import', handlePendingRecipeImportEvent);
  isViewUnmounted = true;
  document.removeEventListener('visibilitychange', handleWakeLockVisibility);
  releaseScreenWakeLock();
  keepAwakeActive.value = false;
  if (filterNoticeTimer) {
    clearTimeout(filterNoticeTimer);
    filterNoticeTimer = null;
  }
  if (liveAnnouncementTimer) {
    clearTimeout(liveAnnouncementTimer);
    liveAnnouncementTimer = null;
  }
  if (undoSnackbar.value.timer) {
    clearTimeout(undoSnackbar.value.timer);
    undoSnackbar.value.timer = null;
  }
  undoSnackbar.value.visible = false;
  undoSnackbar.value.itemSnapshot = null;
  showCompletionPrompt.value = false;
  if (wsReconnectTimer) {
    clearTimeout(wsReconnectTimer);
    wsReconnectTimer = null;
  }
  if (ws) {
    ws.close();
    ws = null;
  }
  window.removeEventListener('online', updateOnlineStatus);
  window.removeEventListener('offline', updateOnlineStatus);
});
</script>

<template>
  <div class="page-shell list-view-layout" :class="{ 'modal-open': isAddModalOpen, 'has-meta-filters': hasAnyMetaTags }" @click="showSortSheet = false; showChangelogSheet = false;">
    <CulinaryBackdrop variant="list" :accent="currentMarketAccent" />
    <div class="sr-only" aria-live="polite" role="status">{{ liveAnnouncement }}</div>

    <header class="page-topbar list-topbar">
      <div class="list-topbar-left">
        <img src="/kaufsync-logo.png" alt="Kaufpilot Logo" class="list-topbar-logo">
        <button class="ks-icon-btn" @click.stop="router.push('/')" aria-label="Zurück">
          <svg viewBox="0 0 24 24"><path d="M11.175 19 4 12l7.175-7 1.425 1.4L7.85 11H20v2H7.85l4.75 4.6Z"/></svg>
        </button>
        <h1 class="list-title">{{ currentList ? currentList.name : 'Laden...' }}</h1>
      </div>
      <div class="list-topbar-right">
        <SyncStatusBadge />
        <button class="ks-icon-btn" @click.stop="openChangelog()" aria-label="Historie & Aktivitäten">
          <UiIcon name="ui-historie" :size="22" color="#ffffff" />
        </button>
      </div>
    </header>

    <!-- SHEET SCRIM -->
    <transition name="scrim-fade">
      <div v-if="showSortSheet || showChangelogSheet" class="ks-sheet-scrim" @click="showSortSheet = false; showChangelogSheet = false;"></div>
    </transition>

    <!-- CHANGELOG SHEET -->
    <transition name="sheet-slide">
      <div v-if="showChangelogSheet" class="ks-sheet" :style="changelogDrag.sheetStyle" @click.stop>
        <div class="ks-sheet-drag-header" @touchstart="changelogDrag.onTouchStart" @touchmove="changelogDrag.onTouchMove" @touchend="changelogDrag.onTouchEnd" style="touch-action: none; cursor: grab; padding-bottom: 4px;">
          <div class="ks-sheet__handle"></div>
          <div class="ks-sheet-header-row">
            <div class="ks-sheet-header-titles">
              <h3 class="ks-sheet-title">Historie &amp; Aktivitäten</h3>
            </div>
            <button type="button" class="ks-sheet-close-btn" @click="showChangelogSheet = false" aria-label="Schließen">
              <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></svg>
            </button>
          </div>
        </div>

        <div v-if="!isOnline" class="ks-offline-notice" style="margin-bottom: 12px;">
          <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-2h2v2zm0-4h-2V7h2v6z"/></svg>
          <span>Offline – Stand möglicherweise nicht aktuell</span>
        </div>

        <div class="ks-activity-filter-bar" style="margin-bottom: 16px;">
            <button class="ks-activity-chip" :class="{ active: changelogFilter === 'all' }" @click="changelogFilter = 'all'">Alle</button>
            <button class="ks-activity-chip" :class="{ active: changelogFilter === 'added' }" @click="changelogFilter = 'added'">Hinzugefügt</button>
            <button class="ks-activity-chip" :class="{ active: changelogFilter === 'completed' }" @click="changelogFilter = 'completed'">Abgehakt</button>
        </div>

        <div class="changelog-list" style="max-height: 52vh; overflow-y: auto; padding-right: 4px;">
            <div v-for="dayGroup in filteredChangelog" :key="dayGroup.day" class="ks-activity-day-section">
                <div class="ks-activity-date-pill">
                  <span>{{ dayGroup.day }}</span>
                </div>

                <div v-for="(actionGroup, index) in dayGroup.actions" :key="index" class="ks-activity-card">
                    <div class="ks-activity-card-header">
                        <div class="ks-activity-user-info">
                            <div class="ks-activity-avatar" :style="getUserAvatarStyle(actionGroup.userName)">
                              {{ getInitial(actionGroup.userName) }}
                            </div>
                            <div class="ks-activity-user-text">
                              <span class="ks-activity-username">{{ actionGroup.userName }}</span>
                              <span v-if="actionGroup.time" class="ks-activity-time">{{ actionGroup.time }} Uhr</span>
                            </div>
                        </div>

                        <span class="ks-activity-badge" :class="getActionBadgeInfo(actionGroup.actionType, actionGroup.items.length).cssClass">
                          <svg v-if="actionGroup.actionType === 'added'" class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="currentColor"><path d="M19 13h-6v6h-2v-6H5v-2h6V5h2v6h6v2z"/></svg>
                          <svg v-else-if="actionGroup.actionType === 'completed'" class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="currentColor"><path d="M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z"/></svg>
                          <svg v-else-if="actionGroup.actionType === 'reactivated'" class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="currentColor"><path d="M12.5 8c-2.65 0-5.05.99-6.9 2.6L2 7v9h9l-3.62-3.62c1.39-1.16 3.16-1.88 5.12-1.88 3.54 0 6.55 2.31 7.6 5.5l2.37-.78C21.08 11.03 17.15 8 12.5 8z"/></svg>
                          <svg v-else class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="currentColor"><path d="M6 19c0 1.1.9 2 2 2h8c1.1 0 2-.9 2-2V7H6v12z"/></svg>
                          {{ getActionBadgeInfo(actionGroup.actionType, actionGroup.items.length).label }}
                        </span>
                    </div>

                    <div class="ks-activity-items-grid">
                        <div v-for="(itemName, idx) in actionGroup.items" :key="idx" class="ks-activity-item-chip">
                            <CategoryIcon class="ks-activity-item-icon" :name="itemName" size="24" />
                            <span class="ks-activity-item-name">{{ itemName }}</span>
                        </div>
                    </div>

                    <div v-if="actionGroup.actionType === 'completed' && actionGroup.items?.length" class="ks-activity-card-footer">
                        <button
                          type="button"
                          class="ks-activity-save-template-btn"
                          @click.stop="saveActivitySessionAsTemplate(dayGroup, actionGroup)"
                        >
                          <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor">
                            <path d="M17 3H5c-1.11 0-2 .9-2 2v14c0 1.1.89 2 2 2h14c1.1 0 2-.9 2-2V7l-4-4zm-5 16c-1.66 0-3-1.34-3-3s1.34-3 3-3 3 1.34 3 3-1.34 3-3 3zm3-10H5V5h10v4z"/>
                          </svg>
                          <span>Als Vorlage speichern</span>
                        </button>
                    </div>
                </div>
            </div>

            <div v-if="filteredChangelog.length === 0" class="ks-activity-empty">
                <div class="ks-activity-empty-icon">📝</div>
                <p class="ks-activity-empty-text">
                  {{ !isOnline ? 'Offline: Keine gespeicherten Aktivitäten für diese Liste verfügbar.' : 'Noch keine Aktivitäten in dieser Liste.' }}
                </p>
            </div>
        </div>
      </div>
    </transition>

    <!-- SORTIER SHEET -->
    <transition name="sheet-slide">
      <div v-if="showSortSheet" class="ks-sheet ks-sheet--sort" :style="sortDrag.sheetStyle" @click.stop>
        <div class="ks-sheet-drag-header ks-sheet--sort-header" @touchstart="sortDrag.onTouchStart" @touchmove="sortDrag.onTouchMove" @touchend="sortDrag.onTouchEnd" style="touch-action: none; cursor: grab;">
          <div class="ks-sheet__handle"></div>
          <div class="ks-sheet-header-row">
            <div class="ks-sheet-header-titles">
              <h3 class="ks-sheet-title">Laufweg anpassen</h3>
              <p class="ks-sheet-subtitle">{{ currentList?.name || 'Sortiere die Kategorien für deinen Weg durch den Markt' }}</p>
            </div>
            <button type="button" class="ks-sheet-close-btn" @click="showSortSheet = false" aria-label="Schließen">
              <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></svg>
            </button>
          </div>
        </div>

        <div class="sort-template-bar">
          <label for="list-store-template-select" class="sort-template-label">Markt-Vorlage anwenden</label>
          <select
            id="list-store-template-select"
            v-model="selectedStoreTemplate"
            class="sort-template-select"
            @change="applyStoreTemplateFromSelect"
          >
            <option v-for="opt in STORE_TEMPLATE_OPTIONS" :key="opt.id" :value="opt.id">
              {{ opt.label }}
            </option>
          </select>
        </div>

        <div class="sort-list sort-list--scrollable" ref="sortListRef">
          <div
            v-for="(catName, index) in categoryOrder"
            :key="catName"
            class="sort-item"
            :data-id="catName"
          >
            <div class="sort-info flex items-center gap-3">
               <div
                 class="sort-category-glow-bar"
                 :style="{
                   backgroundColor: getCategoryDef(catName).color,
                   boxShadow: '0 0 10px ' + getCategoryDef(catName).color
                 }"
               ></div>
               <span class="sort-category-name text-slate-100 font-medium text-sm">{{ formatCategoryName(catName) }}</span>
            </div>
            <div class="sort-actions">
              <button
                type="button"
                class="sort-move-btn"
                :disabled="index === 0"
                @click.stop="moveCategory(index, -1)"
                :aria-label="`${formatCategoryName(catName)} – Kategorie nach oben verschieben`"
                title="Nach oben verschieben"
              >
                ↑
              </button>
              <button
                type="button"
                class="sort-move-btn"
                :disabled="index === categoryOrder.length - 1"
                @click.stop="moveCategory(index, 1)"
                :aria-label="`${formatCategoryName(catName)} – Kategorie nach unten verschieben`"
                title="Nach unten verschieben"
              >
                ↓
              </button>
              <span class="drag-handle" :style="{ color: getCategoryDef(catName).color }" aria-hidden="true">
                 <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="M3 15v-2h18v2H3Zm0-4V9h18v2H3Z"/></svg>
              </span>
            </div>
          </div>
        </div>

        <div class="sort-sheet-footer">
          <button class="ks-btn-pill-primary full-width" style="width: 100%;" @click="showSortSheet = false">Fertig</button>
          <button v-if="isCustomOrder" class="ks-btn-pill-secondary full-width" style="width: 100%; margin-top: 10px; color: #fca5a5;" @click="resetCategoryOrder">
            Auf Markt-Standard zurücksetzen
          </button>
        </div>
      </div>
    </transition>

    <div v-if="filterNotice" class="ks-snackbar-stack">
      <div class="ks-snackbar ks-snackbar--filter">
        <span>{{ filterNotice.message }}</span>
        <button v-if="filterNotice.action" class="ks-filter-notice-btn" @click.stop="filterNotice.action">
          {{ filterNotice.actionLabel || 'Alle anzeigen' }}
        </button>
      </div>
    </div>

    <!-- GRUPPIERTE AKTIVE ARTIKEL -->
    <div class="list-scroll-area">
      <div v-if="totalOpenCount > 0" class="list-scroll-summary-row">
        <span class="list-summary-count">{{ totalOpenCount }} Artikel offen</span>
        <button
          v-if="isPriceEstimateEnabled() && checkoutSummary.hasAnyPriced && checkoutSummary.totalEur > 0"
          type="button"
          class="list-summary-cost-btn"
          @click.stop="showCostBreakdown = true"
          aria-label="Geschätzten Warenwert und Aufschlüsselung öffnen"
        >
          <UiIcon name="ui-kassenbon" :size="15" color="#94a3b8" />
          <span>{{ checkoutSummary.pillLabel }}</span>
        </button>
      </div>
      <template v-if="groupedActiveItems.length > 0">
        <!-- 1. KACHELANSICHT -->
        <template v-if="viewMode === 'tiles'">
          <section v-for="group in groupedActiveItems" :key="group.name" class="flex gap-3 mb-6" style="display: flex; gap: 12px; margin-bottom: 24px;">
            <div class="category-indicator" :style="{ color: group.def.color, backgroundColor: group.def.color }" style="width: 4px; border-radius: 9999px; flex-shrink: 0; box-shadow: 0 0 10px currentColor; opacity: 0.8;"></div>
            <div style="flex: 1;">
              <h2 :style="{ color: group.def.color }" style="font-weight: bold; font-size: 12px; text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 8px; display: flex; align-items: center; gap: 8px;">
                  {{ formatCategoryName(group.name) }} <span :style="{ backgroundColor: 'color-mix(in srgb, ' + group.def.color + ' 20%, transparent)', color: group.def.color }" style="padding: 2px 8px; border-radius: 9999px;">{{ group.items.length }}</span>
              </h2>

            <transition-group name="list" tag="div" :class="['ks-grid items-grid grid grid-cols-3 sm:grid-cols-4 md:grid-cols-5 lg:grid-cols-6 xl:grid-cols-8 gap-2.5 w-full', { 'is-hydrating': isInitialLoad }]">
              <div v-for="item in group.items" :key="item.id" :class="['grid-card active', { 'is-unavailable': isItemUnavailable(item), 'is-context-elevated': contextMenu.open && contextMenu.item?.id === item.id }]" :id="'item-' + item.id"
                   @click="toggleItemStatus(item)"
                   @mousedown="startPress(item, $event)"
                   @touchstart="startPress(item, $event)"
                   @mouseup="cancelPress"
                   @mouseleave="cancelPress"
                   @touchend="cancelPress"
                   @touchmove="handlePressMove($event)"
                   @contextmenu.prevent>
              <div class="absolute -top-4 -right-4 w-24 h-24 rounded-full blur-xl opacity-15 pointer-events-none" :style="{ backgroundColor: isItemUnavailable(item) ? '#f59e0b' : group.def.color }"></div>
              <div v-if="isItemUnavailable(item)" class="unavailable-badge-slot">
                <span class="unavailable-badge">Ausverkauft</span>
              </div>
              <div class="item-icon-container flex items-center justify-center mb-1 select-none" :style="{ color: isItemUnavailable(item) ? '#fbbf24' : group.def.color }">
                <CategoryIcon class="icon-svg" :name="item.name" :category="item.category" size="66" />
              </div>
              <div v-if="getUrgencyTags(item.tags).length > 0" class="item-tags" style="position: absolute; top: 8px; left: 8px; display: flex; gap: 4px; z-index: 2;">
                <span
                  v-for="tag in getUrgencyTags(item.tags)"
                  :key="tag"
                  :style="{ color: group.def.color }"
                >
                  <svg v-if="tag === 'Dringend'" width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><path d="M13.5 5.5c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zM9.8 8.9L7 23h2.1l1.8-8 2.1 2v6h2v-7.5l-2.1-2 .6-3C14.8 12 16.8 13 19 13v-2c-1.9 0-3.5-1-4.3-2.4l-1-1.6c-.4-.6-1-1-1.7-1-.3 0-.5.1-.8.1L6 8.3V13h2V9.6l1.8-.7"/></svg>
                  <svg v-else-if="tag === 'Angebot'" width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><path d="M21.41 11.58l-9-9C12.05 2.22 11.55 2 11 2H4c-1.1 0-2 .9-2 2v7c0 .55.22 1.05.59 1.42l9 9c.36.36.86.58 1.41.58.55 0 1.05-.22 1.41-.59l7-7c.37-.36.59-.86.59-1.41 0-.55-.23-1.06-.59-1.42zM5.5 7C4.67 7 4 6.33 4 5.5S4.67 4 5.5 4 7 4.67 7 5.5 6.33 7 5.5 7z"/></svg>
                  <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><path d="M19 3H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm-7 9h-2V7h-2v5H6v2h2v5h2v-5h2v-2zm4 5h-2v-2h2v2zm0-4h-2V7h2v6z"/></svg>
                </span>
              </div>
              <div class="card-text-area mb-2">
                <span v-marquee class="item-name">
                  <span class="item-name-text">{{ item.name }}</span>
                </span>
                <span v-marquee class="item-regular-tags" :class="{ 'invisible': isItemUnavailable(item) || !getRegularTags(item.tags).length }">
                  <span class="item-regular-tags-text">{{ !isItemUnavailable(item) && getRegularTags(item.tags).length > 0 ? formatTags(item.tags) : '&nbsp;' }}</span>
                </span>
              </div>
              <button
                v-if="isItemUnavailable(item)"
                type="button"
                class="quick-transfer-pill quick-transfer-pill--tile-slot"
                aria-label="In anderen Markt verschieben"
                @mousedown.stop
                @touchstart.stop
                @click.stop="openQuickTransferSheet(item)"
              >
                → Markt
              </button>
              <div v-else class="grid-unified-pill" @click.stop @mousedown.stop @touchstart.stop>
                <button type="button" @click.stop="updateItemQuantity(item, -1)" class="grid-pill-btn grid-pill-btn--minus" aria-label="Menge verringern">
                  <UiIcon name="ui-minus" :size="13" color="#e2e8f0" />
                </button>
                <span class="grid-pill-qty">{{ formatQuantity(item) }}</span>
                <button type="button" @click.stop="updateItemQuantity(item, 1)" class="grid-pill-btn grid-pill-btn--plus" :style="{ backgroundColor: group.def.color }" aria-label="Menge erhöhen">
                  <UiIcon name="ui-plus" :size="13" color="#0f172a" />
                </button>
              </div>
              </div>
            </transition-group>
            </div>
          </section>
        </template>
        <!-- 2. KOMPAKTE LISTE -->
        <template v-else-if="viewMode === 'compact'">
          <transition-group name="list" tag="div" :class="['ks-grid items-grid grid grid-cols-3 sm:grid-cols-4 md:grid-cols-5 lg:grid-cols-6 xl:grid-cols-8 gap-2.5 w-full', { 'is-hydrating': isInitialLoad }]" style="padding-top: 0;">
            <div v-for="item in sortedActiveItems" :key="item.id" :class="['grid-card active', { 'is-unavailable': isItemUnavailable(item), 'is-context-elevated': contextMenu.open && contextMenu.item?.id === item.id }]" :id="'item-' + item.id"
                   @click="toggleItemStatus(item)"
                   @mousedown="startPress(item, $event)"
                   @touchstart="startPress(item, $event)"
                   @mouseup="cancelPress"
                   @mouseleave="cancelPress"
                   @touchend="cancelPress"
                   @touchmove="handlePressMove($event)"
                   @contextmenu.prevent>
              <div class="absolute -top-4 -right-4 w-24 h-24 rounded-full blur-xl opacity-15 pointer-events-none" :style="{ backgroundColor: isItemUnavailable(item) ? '#f59e0b' : item._groupDef.color }"></div>
              <div v-if="isItemUnavailable(item)" class="unavailable-badge-slot">
                <span class="unavailable-badge">Ausverkauft</span>
              </div>
              <div class="item-icon-container flex items-center justify-center mb-1 select-none" :style="{ color: isItemUnavailable(item) ? '#fbbf24' : item._groupDef.color }">
                <CategoryIcon class="icon-svg" :name="item.name" :category="item.category" size="66" />
              </div>
              <div v-if="getUrgencyTags(item.tags).length > 0" class="item-tags" style="position: absolute; top: 8px; left: 8px; display: flex; gap: 4px; z-index: 2;">
                <span
                  v-for="tag in getUrgencyTags(item.tags)"
                  :key="tag"
                  :style="{ color: item._groupDef.color }"
                >
                  <svg v-if="tag === 'Dringend'" width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><path d="M13.5 5.5c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zM9.8 8.9L7 23h2.1l1.8-8 2.1 2v6h2v-7.5l-2.1-2 .6-3C14.8 12 16.8 13 19 13v-2c-1.9 0-3.5-1-4.3-2.4l-1-1.6c-.4-.6-1-1-1.7-1-.3 0-.5.1-.8.1L6 8.3V13h2V9.6l1.8-.7"/></svg>
                  <svg v-else-if="tag === 'Angebot'" width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><path d="M21.41 11.58l-9-9C12.05 2.22 11.55 2 11 2H4c-1.1 0-2 .9-2 2v7c0 .55.22 1.05.59 1.42l9 9c.36.36.86.58 1.41.58.55 0 1.05-.22 1.41-.59l7-7c.37-.36.59-.86.59-1.41 0-.55-.23-1.06-.59-1.42zM5.5 7C4.67 7 4 6.33 4 5.5S4.67 4 5.5 4 7 4.67 7 5.5 6.33 7 5.5 7z"/></svg>
                  <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><path d="M19 3H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm-7 9h-2V7h-2v5H6v2h2v5h2v-5h2v-2zm4 5h-2v-2h2v2zm0-4h-2V7h2v6z"/></svg>
                </span>
              </div>
              <div class="card-text-area mb-2">
                <span v-marquee class="item-name">
                  <span class="item-name-text">{{ item.name }}</span>
                </span>
                <span v-marquee class="item-regular-tags" :class="{ 'invisible': isItemUnavailable(item) || !getRegularTags(item.tags).length }">
                  <span class="item-regular-tags-text">{{ !isItemUnavailable(item) && getRegularTags(item.tags).length > 0 ? formatTags(item.tags) : '&nbsp;' }}</span>
                </span>
              </div>
              <button
                v-if="isItemUnavailable(item)"
                type="button"
                class="quick-transfer-pill quick-transfer-pill--tile-slot"
                aria-label="In anderen Markt verschieben"
                @mousedown.stop
                @touchstart.stop
                @click.stop="openQuickTransferSheet(item)"
              >
                → Markt
              </button>
              <div v-else class="grid-unified-pill" @click.stop @mousedown.stop @touchstart.stop>
                <button type="button" @click.stop="updateItemQuantity(item, -1)" class="grid-pill-btn grid-pill-btn--minus" aria-label="Menge verringern">
                  <UiIcon name="ui-minus" :size="13" color="#e2e8f0" />
                </button>
                <span class="grid-pill-qty">{{ formatQuantity(item) }}</span>
                <button type="button" @click.stop="updateItemQuantity(item, 1)" class="grid-pill-btn grid-pill-btn--plus" :style="{ backgroundColor: item._groupDef.color }" aria-label="Menge erhöhen">
                  <UiIcon name="ui-plus" :size="13" color="#0f172a" />
                </button>
              </div>
            </div>
          </transition-group>
        </template>

        <!-- 3. ZEILENANSICHT (GROUPED GLASS CARDS PER DEPARTMENT) -->
        <template v-else-if="viewMode === 'rows'">
          <div class="row-view-container">
            <section v-for="group in groupedActiveItems" :key="group.name" class="grouped-dept-card">
              <div
                class="grouped-dept-header"
                :style="{ '--dept-color': group.def.color }"
              >
                <div class="row-category-indicator" :style="{ backgroundColor: group.def.color, boxShadow: '0 0 10px ' + group.def.color }"></div>
                <h2 class="row-category-title" :style="{ color: group.def.color }">
                  <span>{{ formatCategoryName(group.name) }}</span>
                  <span class="row-category-count" :style="{ backgroundColor: 'color-mix(in srgb, ' + group.def.color + ' 18%, transparent)', color: group.def.color }">{{ group.items.length }}</span>
                </h2>
              </div>

              <div class="grouped-items-list">
                <div
                  v-for="item in group.items"
                  :key="item.id"
                  :class="['row-item-card', 'grouped-item-row', { 'is-unavailable': isItemUnavailable(item), 'is-context-elevated': contextMenu.open && contextMenu.item?.id === item.id }]"
                  :id="'item-' + item.id"
                  @click="toggleItemStatus(item)"
                  @mousedown="startPress(item, $event)"
                  @touchstart="startPress(item, $event)"
                  @mouseup="cancelPress"
                  @mouseleave="cancelPress"
                  @touchend="cancelPress"
                  @touchmove="handlePressMove($event)"
                  @contextmenu.prevent
                >
                  <!-- Left: Category Icon Halo (36-40px) -->
                  <div class="row-item-icon-box" :style="{ color: isItemUnavailable(item) ? '#fbbf24' : group.def.color, borderColor: isItemUnavailable(item) ? 'rgba(245,158,11,0.45)' : 'color-mix(in srgb, ' + group.def.color + ' 30%, transparent)', background: isItemUnavailable(item) ? 'rgba(245,158,11,0.12)' : 'color-mix(in srgb, ' + group.def.color + ' 13%, rgba(15, 23, 42, 0.72))' }">
                    <CategoryIcon class="row-icon-svg" :name="item.name" :category="item.category" size="36" />
                  </div>

                  <!-- Center: Details (untruncated name, subtitle/notes, meta pills) -->
                  <div class="row-item-content">
                    <div class="row-item-title-wrap">
                      <span class="row-item-name">{{ item.name }}</span>
                      <span v-if="isItemUnavailable(item)" class="unavailable-badge unavailable-badge--inline">Ausverkauft</span>
                    </div>

                    <!-- Subtitle / Notes / Regular tags (hidden on unavailable rows for compact consistency) -->
                    <div v-if="!isItemUnavailable(item) && getRegularTags(item.tags).length > 0" class="row-item-subtext">
                      {{ formatTags(item.tags) }}
                    </div>

                    <!-- Meta-tag pills (Dringend, Angebot, Wenn's passt) -->
                    <div v-if="!isItemUnavailable(item) && getUrgencyTags(item.tags).length > 0" class="row-meta-tags">
                      <span
                        v-for="tag in getUrgencyTags(item.tags)"
                        :key="tag"
                        class="row-meta-pill"
                        :class="{
                          'meta-pill-urgent': tag === 'Dringend',
                          'meta-pill-offer': tag === 'Angebot',
                          'meta-pill-optional': tag === 'Wenn\'s passt'
                        }"
                      >
                        <svg v-if="tag === 'Dringend'" width="12" height="12" viewBox="0 0 24 24" fill="currentColor"><path d="M13.5 5.5c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zM9.8 8.9L7 23h2.1l1.8-8 2.1 2v6h2v-7.5l-2.1-2 .6-3C14.8 12 16.8 13 19 13v-2c-1.9 0-3.5-1-4.3-2.4l-1-1.6c-.4-.6-1-1-1.7-1-.3 0-.5.1-.8.1L6 8.3V13h2V9.6l1.8-.7"/></svg>
                        <svg v-else-if="tag === 'Angebot'" width="12" height="12" viewBox="0 0 24 24" fill="currentColor"><path d="M21.41 11.58l-9-9C12.05 2.22 11.55 2 11 2H4c-1.1 0-2 .9-2 2v7c0 .55.22 1.05.59 1.42l9 9c.36.36.86.58 1.41.58.55 0 1.05-.22 1.41-.59l7-7c.37-.36.59-.86.59-1.41 0-.55-.23-1.06-.59-1.42zM5.5 7C4.67 7 4 6.33 4 5.5S4.67 4 5.5 4 7 4.67 7 5.5 6.33 7 5.5 6.33 7 5.5 7z"/></svg>
                        <svg v-else width="12" height="12" viewBox="0 0 24 24" fill="currentColor"><path d="M19 3H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm-7 9h-2V7h-2v5H6v2h2v5h2v-5h2v-2zm4 5h-2v-2h2v2zm0-4h-2V7h2v6z"/></svg>
                        <span>{{ tag }}</span>
                      </span>
                    </div>
                  </div>

                  <!-- Right: Quick transfer pill or Quantity Controls (same slot height) -->
                  <div class="row-right-controls" @click.stop>
                    <button
                      v-if="isItemUnavailable(item)"
                      type="button"
                      class="quick-transfer-pill quick-transfer-pill--row-slot"
                      aria-label="In anderen Markt verschieben"
                      @mousedown.stop
                      @touchstart.stop
                      @click.stop="openQuickTransferSheet(item)"
                    >
                      → Markt
                    </button>
                    <div v-else class="row-quantity-controls">
                      <button @click.stop="updateItemQuantity(item, -1)" class="row-qty-btn row-qty-btn-minus" aria-label="Menge verringern">-</button>
                      <span class="row-qty-val" :style="{ color: group.def.color }">{{ formatQuantity(item) }}</span>
                      <button @click.stop="updateItemQuantity(item, 1)" class="row-qty-btn row-qty-btn-plus" :style="{ backgroundColor: group.def.color }" aria-label="Menge erhöhen">+</button>
                    </div>
                  </div>
                </div>
              </div>
            </section>
          </div>
        </template>
      </template>

      <!-- Empty state when active items exist in list, but current meta-filter yields 0 items -->
      <div v-if="groupedActiveItems.length === 0 && openActiveItems.length > 0" class="empty-filter-state">
        <div class="empty-filter-icon">🔍</div>
        <p class="empty-filter-title">Keine Artikel mit „{{ getFilterLabel(activeMetaFilter) }}“</p>
        <p class="empty-filter-desc">In dieser Liste gibt es keine offenen Artikel mit diesem Tag.</p>
        <button class="ks-btn-pill-secondary" @click="clearMetaFilter">Alle Artikel anzeigen ({{ totalOpenCount }})</button>
      </div>

      <div v-if="groupedActiveItems.length === 0 && completedItems.length === 0" class="empty-state">
        <svg viewBox="0 0 24 24"><path d="M9 16.2 4.8 12l-1.4 1.4L9 19 21 7l-1.4-1.4Z"/></svg>
        <p>Deine Liste ist leer!</p>
      </div>

      <!-- Completion Prompt Card & Post-Completion Loyalty Card Prompt -->
      <transition name="prompt-fade">
        <div v-if="showCompletionPrompt" class="ks-completion-prompt-card">
          <div class="prompt-card-icon-wrap">
            <span class="prompt-card-icon">🛒</span>
            <span class="prompt-card-sparkle">✨</span>
          </div>
          <div class="prompt-card-content">
            <h3 class="prompt-card-title">
              {{ unavailableItems.length > 0 ? 'Offene Artikel erledigt!' : 'Alles im Einkaufswagen!' }}
            </h3>
            <p class="prompt-card-desc">
              <template v-if="unavailableItems.length > 0">
                Alle verfügbaren Artikel sind abgehakt – erledigte Artikel werden entfernt. {{ unavailableItems.length }} als „Ausverkauft“ markierte{{ unavailableItems.length === 1 ? 'r Artikel bleibt' : ' Artikel bleiben' }} erhalten.
              </template>
              <template v-else>
                {{ isSharedList
                  ? 'Alle Artikel sind abgehakt. Beim Beenden werden erledigte Artikel entfernt und die Gruppe benachrichtigt.'
                  : 'Alle Artikel dieser Liste sind abgehakt. Beim Beenden werden alle abgehakten Artikel aus der Liste entfernt.' }}
              </template>
            </p>
            <p v-if="!isOnline && isSharedList" class="prompt-offline-notice">
              ℹ️ Du bist offline – Gruppen-Benachrichtigungen können aktuell nicht gesendet werden.
            </p>
          </div>
          <div class="prompt-card-actions" :class="{ 'prompt-card-actions--col': unavailableItems.length > 0 }">
            <button
              v-if="unavailableItems.length > 0 && otherAvailableLists.length > 0"
              class="prompt-btn-transfer"
              @click="openQuickTransferSheet(unavailableItems)"
            >
              <span>Ausverkauftes verschieben ({{ unavailableItems.length }})</span>
            </button>
            <div class="prompt-card-actions">
              <button
                class="prompt-btn-primary"
                :disabled="isSubmittingCompletion"
                @click="handlePromptCompleteShopping"
              >
                <span v-if="isSubmittingCompletion" class="prompt-spinner"></span>
                <span>{{ isSubmittingCompletion ? 'Wird beendet...' : 'Einkauf beenden & Artikel entfernen' }}</span>
              </button>
              <button
                class="prompt-btn-secondary"
                @click="dismissCompletionPrompt"
              >
                Später
              </button>
            </div>
          </div>
          <div v-if="marketLauncherUiState.visible" class="prompt-launcher-divider">
            <MarketAppLauncher
              :visible="marketLauncherUiState.visible"
              :apps="marketLauncherUiState.apps"
              :subtitle="marketLauncherUiState.subtitle"
              :launching-package-id="launchingMarketPackageId"
              @launch="handleLaunchMarketApp"
            />
          </div>
        </div>
        <div v-else-if="showLoyaltyPromptBanner && currentListLoyaltyCard" class="ks-loyalty-post-prompt-card">
          <div class="prompt-card-icon-wrap prompt-card-icon-wrap--loyalty">
            <span class="prompt-card-icon">💳</span>
          </div>
          <div class="prompt-card-content">
            <h3 class="prompt-card-title">Einkauf abgeschlossen!</h3>
            <p class="prompt-card-desc">
              Alle erledigten Artikel wurden entfernt. An der Kasse <strong>{{ currentListLoyaltyCard.provider || 'Bonuskarte' }}</strong> vorzeigen?
            </p>
          </div>
          <div class="prompt-card-actions">
            <button type="button" class="prompt-btn-primary prompt-btn-loyalty" @click="openLoyaltyCardFromPrompt">
              Bonuskarte öffnen
            </button>
            <button type="button" class="prompt-btn-secondary" @click="dismissLoyaltyPromptBanner">
              Schließen
            </button>
          </div>
        </div>
        <div v-else-if="groupedActiveItems.length === 0 && completedItems.length > 0" class="all-done-banner text-center bg-green-100 text-green-700 p-4 rounded-xl mb-4 flex items-center justify-center gap-3" style="background-color: #d1fae5; color: #15803d; padding: 16px; border-radius: 12px; margin-bottom: 24px; display: flex; align-items: center; justify-content: center; gap: 12px;">
          <svg class="modern-check-icon w-8 h-8" style="width: 45px; height: 45px;" viewBox="0 0 24 24" fill="currentColor"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm-2 15-5-5 1.41-1.41L10 14.17l7.59-7.59L19 8l-9 9z"/></svg>
          <span class="font-bold text-lg" style="font-weight: 700; font-size: 18px;">Alles erledigt!</span>
        </div>
      </transition>

      <!-- ERLEDIGTE ARTIKEL -->
      <section v-if="completedItems.length > 0 && viewMode === 'rows'" class="grouped-dept-card grouped-dept-card--completed completed-section">
        <div class="grouped-dept-header grouped-dept-header--completed">
          <div class="grouped-dept-header-left">
            <div class="row-category-indicator grouped-completed-indicator"></div>
            <h2 class="row-category-title grouped-completed-title">
              <span>Erledigt</span>
              <span class="row-category-count grouped-completed-count">{{ completedItems.length }}</span>
            </h2>
          </div>
          <button class="clear-completed-btn-vertical" @click="clearCompleted" aria-label="Alle erledigten löschen" style="background: transparent; border: none; color: var(--ks-error); cursor: pointer; padding: 4px;">
            <svg viewBox="0 0 24 24" style="width: 20px; height: 20px; fill: currentColor;"><path d="M7 21q-.825 0-1.412-.587Q5 19.825 5 19V6H4V4h5V3h6v1h5v2h-1v13q0 .825-.587 1.413Q17.825 21 17 21Zm2-4h2V8H9Zm4 0h2V8h-2Z"/></svg>
          </button>
        </div>

        <transition-group name="list" tag="div" :class="['grouped-items-list', { 'is-hydrating': isInitialLoad }]">
          <div
            v-for="item in completedItems"
            :key="item.id"
            class="grouped-item-row grouped-item-row--completed"
            @click="toggleItemStatus(item)"
          >
            <span class="grouped-completed-check" aria-hidden="true">✓</span>
            <div class="row-item-content">
              <div class="grouped-completed-name">{{ item.name }}</div>
              <div v-if="formatQuantity(item)" class="grouped-completed-qty">{{ formatQuantity(item) }} {{ item.unit || '' }}</div>
            </div>
            <button
              class="completed-delete-btn flex items-center justify-center text-slate-300 hover:text-rose-300 hover:bg-slate-700/60 flex-shrink-0 transition-colors"
              @click.stop="confirmDeleteItem(item)"
              :aria-label="`${item.name} löschen`"
              title="Artikel löschen"
            >
              <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M19 6.41 17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></svg>
            </button>
          </div>
        </transition-group>
      </section>

      <section v-else-if="completedItems.length > 0" class="flex gap-3 mb-6 completed-section"
               style="display: flex; gap: 12px; margin-bottom: 24px; margin-top: 32px;">

            <div class="category-indicator" style="background-color: var(--ks-surface-3); width: 4px; border-radius: 9999px; flex-shrink: 0; box-shadow: 0 0 10px rgba(0,0,0,0.5); opacity: 0.8;"></div>
            <div style="flex: 1;">
              <h2 style="color: var(--ks-text-muted); font-weight: bold; font-size: 12px; text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 8px; display: flex; align-items: center; gap: 8px; justify-content: space-between;">
                  <div style="display: flex; align-items: center; gap: 8px;">
                      Erledigt <span style="background-color: var(--ks-surface-3); color: var(--ks-text-muted); padding: 2px 8px; border-radius: 9999px;">{{ completedItems.length }}</span>
                  </div>
                  <button class="clear-completed-btn-vertical" @click="clearCompleted" aria-label="Alle erledigten löschen" style="background: transparent; border: none; color: var(--ks-error); cursor: pointer; padding: 4px;">
                    <svg viewBox="0 0 24 24" style="width: 20px; height: 20px; fill: currentColor;"><path d="M7 21q-.825 0-1.412-.587Q5 19.825 5 19V6H4V4h5V3h6v1h5v2h-1v13q0 .825-.587 1.413Q17.825 21 17 21Zm2-4h2V8H9Zm4 0h2V8h-2Z"/></svg>
                  </button>
              </h2>
        
        <transition-group name="list" tag="div" :class="['grid grid-cols-2 gap-2 w-full pt-1', { 'is-hydrating': isInitialLoad }]">
          <div
            v-for="item in completedItems"
            :key="item.id"
            class="completed-item-card flex items-center justify-between p-2.5 rounded-xl bg-slate-800/80 border border-slate-700/60 hover:border-slate-500 text-slate-300 shadow-sm cursor-pointer active:scale-95 transition-all select-none"
            @click="toggleItemStatus(item)"
          >
            <div class="flex items-center gap-2 min-w-0 flex-1 mr-1">
              <span class="w-5 h-5 rounded-full bg-emerald-500/20 text-emerald-400 flex items-center justify-center text-xs font-bold flex-shrink-0">✓</span>
              <div class="min-w-0 flex-1">
                <div class="text-xs line-through text-slate-200 font-semibold truncate">{{ item.name }}</div>
                <div v-if="formatQuantity(item)" class="text-[11px] text-slate-300 truncate">{{ formatQuantity(item) }} {{ item.unit || '' }}</div>
              </div>
            </div>
            <button
              class="completed-delete-btn flex items-center justify-center text-slate-300 hover:text-rose-300 hover:bg-slate-700/60 flex-shrink-0 transition-colors"
              @click.stop="confirmDeleteItem(item)"
              :aria-label="`${item.name} löschen`"
              title="Artikel löschen"
            >
              <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M19 6.41 17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></svg>
            </button>
          </div>
        </transition-group>
            </div>
      </section>
    </div>

    <!-- Add Item Trigger & Thumb-Zone Meta-Tag Filter Bar -->
    <div class="input-container">
      <div class="bottom-action-inner">
        <!-- Smart Undo Snackbar (floating above thumb bar) -->
        <transition name="undo-snack-slide">
          <div
            v-if="undoSnackbar.visible && (undoSnackbar.itemSnapshot || undoSnackbar.transferSnapshot)"
            class="ks-undo-snackbar"
            @touchstart.passive="handleUndoTouchStart"
            @touchend.passive="handleUndoTouchEnd"
          >
            <div class="undo-snack-info">
              <span class="undo-snack-check">{{ undoSnackbar.type === 'transfer' ? '→' : '✓' }}</span>
              <span class="undo-snack-text" v-if="undoSnackbar.type === 'transfer'">
                {{ undoSnackbar.message }}
              </span>
              <span class="undo-snack-text" v-else-if="undoSnackbar.itemSnapshot">
                <strong class="undo-item-name">„{{ undoSnackbar.itemSnapshot.name }}“</strong> abgehakt
              </span>
            </div>
            <button
              class="undo-snack-btn"
              :disabled="isUndoing"
              @click.stop="executeUndo"
            >
              Rückgängig
            </button>
          </div>
        </transition>

        <!-- Thumb-Zone Meta-Tag Filter Bar -->
        <transition name="filter-slide">
          <div v-if="hasAnyMetaTags" class="ks-thumb-filter-bar">
            <div class="ks-thumb-filter-scroll">
              <!-- Alle Pill -->
              <button
                class="ks-thumb-filter-pill"
                :class="{ active: activeMetaFilter === 'all' }"
                @click="setMetaFilter('all')"
              >
                <span class="pill-label">Alle</span>
                <span class="pill-count">{{ totalOpenCount }}</span>
              </button>

              <!-- Dringend Pill (only if > 0) -->
              <button
                v-if="metaTagCounts.urgent > 0"
                class="ks-thumb-filter-pill pill-urgent"
                :class="{ active: activeMetaFilter === 'urgent' }"
                @click="toggleMetaFilter('urgent')"
              >
                <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor">
                  <path d="M13.5 5.5c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zM9.8 8.9L7 23h2.1l1.8-8 2.1 2v6h2v-7.5l-2.1-2 .6-3C14.8 12 16.8 13 19 13v-2c-1.9 0-3.5-1-4.3-2.4l-1-1.6c-.4-.6-1-1-1.7-1-.3 0-.5.1-.8.1L6 8.3V13h2V9.6l1.8-.7"/>
                </svg>
                <span class="pill-label">Dringend</span>
                <span class="pill-count">{{ metaTagCounts.urgent }}</span>
              </button>

              <!-- Angebot Pill (only if > 0) -->
              <button
                v-if="metaTagCounts.offer > 0"
                class="ks-thumb-filter-pill pill-offer"
                :class="{ active: activeMetaFilter === 'offer' }"
                @click="toggleMetaFilter('offer')"
              >
                <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor">
                  <path d="M21.41 11.58l-9-9C12.05 2.22 11.55 2 11 2H4c-1.1 0-2 .9-2 2v7c0 .55.22 1.05.59 1.42l9 9c.36.36.86.58 1.41.58.55 0 1.05-.22 1.41-.59l7-7c.37-.36.59-.86.59-1.41 0-.55-.23-1.06-.59-1.42zM5.5 7C4.67 7 4 6.33 4 5.5S4.67 4 5.5 4 7 4.67 7 5.5 6.33 7 5.5 7z"/>
                </svg>
                <span class="pill-label">Angebot</span>
                <span class="pill-count">{{ metaTagCounts.offer }}</span>
              </button>

              <!-- Wenn's passt Pill (only if > 0) -->
              <button
                v-if="metaTagCounts.optional > 0"
                class="ks-thumb-filter-pill pill-optional"
                :class="{ active: activeMetaFilter === 'optional' }"
                @click="toggleMetaFilter('optional')"
              >
                <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor">
                  <path d="M19 3H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm-7 9h-2V7h-2v5H6v2h2v5h2v-5h2v-2zm4 5h-2v-2h2v2zm0-4h-2V7h2v6z"/>
                </svg>
                <span class="pill-label">Wenn's passt</span>
                <span class="pill-count">{{ metaTagCounts.optional }}</span>
              </button>
            </div>
          </div>
        </transition>

        <div class="bottom-action-buttons-cluster" :class="{ 'has-loyalty-card': hasAnyWalletCard }">
            <button class="add-trigger-btn add-item-main-btn" @click="openAddModal" aria-label="Artikel hinzufügen">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M11 19v-6H5v-2h6V5h2v6h6v2h-6v6Z"/></svg>
                <span class="btn-main-label">Artikel</span>
            </button>
            <button class="add-trigger-btn barcode-trigger-btn" @click="openScannerModal" aria-label="Barcode scannen" title="Barcode scannen">
                <svg viewBox="0 0 24 24" fill="currentColor" class="barcode-icon" aria-hidden="true">
                  <path d="M3 4h4v2H5v2H3V4zm2 16H3v-4h2v2h2v2zm16-4h-2v2h-2v2h4v-4zm-2-12h-2V2h4v4h-2V4zM7 6h2v12H7V6zm3 0h1v12h-1V6zm2 0h3v12h-3V6zm4 0h1v12h-1V6zm2 0h1v12h-1V6z"/>
                </svg>
                <span class="btn-compact-label">Barcode</span>
            </button>
            <button
              v-if="hasAnyWalletCard"
              class="add-trigger-btn loyalty-trigger-btn"
              @click="openLoyaltyCardModal"
              aria-label="Bonuskarte öffnen"
              title="Bonuskarte öffnen"
            >
              <svg viewBox="0 0 24 24" fill="currentColor" class="loyalty-icon" aria-hidden="true">
                <path d="M20 4H4c-1.11 0-1.99.89-1.99 2L2 18c0 1.11.89 2 2 2h16c1.11 0 2-.89 2-2V6c0-1.11-.89-2-2-2zm0 14H4v-6h16v6zm0-10H4V6h16v2z"/>
              </svg>
              <span class="btn-compact-label">Bonuskarte</span>
            </button>
        </div>
      </div>
    </div>

    <!-- Confirm Modal -->
    <ConfirmModal
      :show="showConfirmModal"
      title="Artikel löschen"
      :message="confirmMessage"
      confirmText="Löschen"
      @confirm="executeConfirmAction"
      @cancel="showConfirmModal = false"
    />

    <!-- Quick Transfer Target-List Sheet -->
    <transition name="scrim-fade">
      <div v-if="showTransferSheet" class="ks-sheet-scrim" @click="showTransferSheet = false"></div>
    </transition>
    <transition name="sheet-slide">
      <div v-if="showTransferSheet" class="ks-sheet" :style="transferDrag.sheetStyle" @click.stop>
        <div class="ks-sheet-drag-header" @touchstart="transferDrag.onTouchStart" @touchmove="transferDrag.onTouchMove" @touchend="transferDrag.onTouchEnd" style="touch-action: none; cursor: grab;">
          <div class="ks-sheet__handle"></div>
          <div class="ks-sheet-header-row">
            <div class="ks-sheet-header-titles">
              <h3 class="ks-sheet-title">
                {{ transferPendingItems.length > 1
                  ? `${transferPendingItems.length} Artikel in anderen Markt verschieben`
                  : `„${transferPendingItems[0]?.name || 'Artikel'}“ verschieben` }}
              </h3>
              <p class="ks-sheet-subtitle">Wähle die Ziel-Einkaufsliste. Bereits vorhandene Artikel werden zusammengeführt.</p>
            </div>
            <button type="button" class="ks-sheet-close-btn" @click="showTransferSheet = false" aria-label="Schließen">
              <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></svg>
            </button>
          </div>
        </div>
        <div v-if="otherAvailableLists.length === 0" class="transfer-empty-state">
          Noch keine weitere Einkaufsliste vorhanden. Erstelle zuerst eine zweite Liste im Dashboard.
        </div>
        <div v-else class="transfer-target-list">
          <button
            v-for="tList in otherAvailableLists"
            :key="'picker-' + tList.id"
            type="button"
            class="transfer-target-btn"
            @click="executeQuickTransfer(tList)"
          >
            <div class="transfer-target-left">
              <StoreLogo :name="tList.name" :store-key="tList.store_preset || ''" :size="28" />
              <span class="transfer-target-name">{{ tList.name }}</span>
            </div>
            <span class="transfer-target-count">{{ getListOpenCountForPicker(tList) }} offen ›</span>
          </button>
        </div>
        <button class="ks-btn-pill-secondary full-width mt-3" @click="showTransferSheet = false">Abbrechen</button>
      </div>
    </transition>

    <!-- Floating Long-Press Context Menu -->
    <transition name="scrim-fade">
      <div
        v-if="contextMenu.open"
        class="context-menu-backdrop"
        @click="closeContextMenu"
        @touchstart.stop
      >
        <div
          class="floating-context-menu"
          :class="{ 'is-above': contextMenu.placement === 'above' }"
          :style="{ top: contextMenu.top + 'px', left: contextMenu.left + 'px' }"
          role="menu"
          @click.stop
        >
          <!-- Main 3-Action View -->
          <template v-if="contextMenu.view === 'main'">
            <button
              type="button"
              class="floating-menu-row"
              role="menuitem"
              @click="openEditFromContextMenu"
            >
              <UiIcon name="ui-bearbeiten" :size="19" color="#ffffff" />
              <span class="floating-menu-label">Bearbeiten</span>
            </button>

            <button
              type="button"
              class="floating-menu-row"
              role="menuitem"
              @click="toggleUnavailableFromContextMenu"
            >
              <UiIcon
                :name="isItemUnavailable(contextMenu.item) ? 'ui-verfuegbar' : 'ui-ausverkauft'"
                :size="19"
                color="#ffffff"
              />
              <span class="floating-menu-label">
                {{ isItemUnavailable(contextMenu.item) ? 'Wieder verfügbar' : 'Ausverkauft' }}
              </span>
            </button>

            <button
              type="button"
              class="floating-menu-row"
              :class="{ 'is-disabled': otherAvailableLists.length === 0 }"
              :disabled="otherAvailableLists.length === 0"
              role="menuitem"
              @click="openMarketPickerInContextMenu"
            >
              <UiIcon name="ui-verschieben" :size="19" color="#ffffff" />
              <span class="floating-menu-label">
                {{ otherAvailableLists.length === 0 ? 'Kein anderer Markt vorhanden' : 'Verschieben' }}
              </span>
              <span v-if="otherAvailableLists.length > 0" class="floating-menu-arrow">›</span>
            </button>
          </template>

          <!-- Market Picker Sub-View -->
          <template v-else>
            <button
              type="button"
              class="floating-menu-back-row"
              @click="contextMenu.view = 'main'"
            >
              <span class="floating-menu-back-arrow">‹</span>
              <span class="floating-menu-back-title">Verschieben nach…</span>
            </button>

            <div class="floating-market-list">
              <button
                v-for="tList in otherAvailableLists"
                :key="'ctx-mkt-' + tList.id"
                type="button"
                class="floating-menu-row"
                @click="moveItemFromContextMenu(tList)"
              >
                <span class="floating-market-logo-wrap">
                  <StoreLogo :name="tList.name" :store-key="tList.store_preset || ''" :size="24" />
                </span>
                <span class="floating-menu-label">{{ tList.name }}</span>
                <span class="floating-menu-count">{{ getListOpenCountForPicker(tList) }}</span>
              </button>
            </div>
          </template>
        </div>
      </div>
    </transition>

    <!-- Modal -->
    <AddItemModal
        :is-open="isAddModalOpen"
        :start-with-scanner="startScanner"
        :edit-item="itemToEdit"
        :active-items="openActiveItems"
        :list-id="listId"
        :available-lists="allUserLists"
        @close="isAddModalOpen = false; itemToEdit = null; startScanner = false"
        @add="handleAddItem"
        @update="handleUpdateItem"
        @delete="deleteItem"
        @transfer-item="handleDetailTransfer"
    />

    <!-- Optional Checkout Cost Breakdown Sheet -->
    <CostBreakdownSheet
        :is-open="showCostBreakdown"
        :list-name="currentList?.name || ''"
        :summary="checkoutSummary"
        @close="showCostBreakdown = false"
    />

    <!-- Recipe Import Modal -->
    <RecipeImportModal
        :is-open="isRecipeModalOpen"
        :list-id="listId"
        :initial-url="recipeInitialUrl"
        @close="isRecipeModalOpen = false; recipeInitialUrl = ''"
        @imported="handleRecipeImported"
    />

    <!-- Shopping Templates Modal -->
    <TemplatesModal
        :is-open="showTemplatesModal"
        :available-lists="allUserLists"
        :default-list-id="listId"
        :current-list-name="currentList?.name || 'Einkaufsliste'"
        :current-list-open-items="openActiveItems"
        :initial-mode="templateModalMode"
        :initial-draft="templateInitialDraft"
        @close="showTemplatesModal = false"
        @applied="handleTemplateApplied"
        @saved="handleTemplateSaved"
    />

    <!-- Loyalty Card Modal -->
    <LoyaltyCardModal
      :is-open="showLoyaltyModal"
      :card="currentListLoyaltyCard"
      :payback-card="linkedPaybackCard"
      :list-name="currentList?.name"
      :launcher-visible="marketLauncherUiState.visible"
      :launcher-apps="marketLauncherUiState.apps"
      :launcher-subtitle="marketLauncherUiState.subtitle"
      :launching-package-id="launchingMarketPackageId"
      @close="showLoyaltyModal = false"
      @launch-app="handleLaunchMarketApp"
    />

  </div>
</template>

<style scoped>
/* Um Platz für die doppelte Input-Bar (Chips + Input) zu machen */
.list-view-layout {
  padding-bottom: max(136px, calc(128px + env(safe-area-inset-bottom, 0px)));
}

.list-scroll-area {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  width: 100%;
  min-width: 0;
  min-height: 0;
}

.list-topbar {
  justify-content: space-between;
  gap: 8px;
  border-bottom: none;
  box-shadow: none;
}

.list-scroll-summary-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 2px 2px 14px;
  font-size: 13px;
  color: #94a3b8;
  font-variant-numeric: tabular-nums;
}

.list-summary-count {
  font-weight: 500;
  color: #94a3b8;
}

.list-summary-cost-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  background: transparent;
  border: none;
  padding: 2px 0;
  color: #cbd5e1;
  font-size: 13px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  cursor: pointer;
}

.list-summary-cost-btn:active {
  color: #38bdf8;
}

.list-topbar-left {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: 1 1 0;
  min-width: 0;
}

.list-topbar-logo {
  width: 24px;
  height: 24px;
  object-fit: contain;
  flex-shrink: 0;
}

.list-topbar-right {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.list-title {
  margin: 0;
  font-size: clamp(16px, 4.5vw, 20px);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

.ks-sheet-header-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.ks-sheet-header-titles {
  flex: 1;
  min-width: 0;
}

.ks-sheet-title {
  margin: 0;
  font-size: 19px;
  font-weight: 800;
  color: #f8fafc;
  line-height: 1.25;
}

.ks-sheet-subtitle {
  margin: 3px 0 0;
  font-size: 13px;
  color: #cbd5e1;
  line-height: 1.35;
}

.ks-sheet-close-btn {
  width: 44px;
  height: 44px;
  min-width: 44px;
  min-height: 44px;
  border-radius: 50%;
  border: 1px solid rgba(255, 255, 255, 0.12);
  background: rgba(30, 41, 59, 0.85);
  color: #e2e8f0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: background 0.15s ease, color 0.15s ease;
}

.ks-sheet-close-btn:hover {
  background: rgba(51, 65, 85, 0.95);
  color: #ffffff;
}

.items-section { margin-bottom: 32px; }

.category-group {
  display: flex;
  position: relative;
  margin-bottom: 8px;
  border-radius: 12px;
  overflow: hidden;
  align-items: stretch;
}


.category-lane {
  width: 24px;
  min-width: 24px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 8px 0;
  border-radius: 0 4px 4px 0;
  writing-mode: vertical-rl;
  text-orientation: mixed;
  transform: rotate(180deg);
  background: transparent !important;
  color: var(--ks-text-muted) !important;
  position: relative;
  overflow: visible;
}

.category-lane::before {
  content: '';
  position: absolute;
  right: 0;
  top: 8px;
  bottom: 8px;
  width: 4px;
  border-radius: 2px;
  background: currentColor;
  box-shadow: 0 0 10px currentColor;
}

.category-name {
  font-size: 10px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.1em;
  color: currentColor;
  white-space: nowrap;
}

.category-count {
  font-size: 10px;
  font-weight: 600;
  color: currentColor;
  margin-bottom: 8px;
  background: rgba(0,0,0,0.2);
  padding: 2px 6px;
  border-radius: 10px;
}


.completed-badge {
  background: var(--ks-surface-3); color: var(--ks-text-muted);
}
.clear-completed-btn {
  background: transparent;
  border: 1px solid var(--ks-border);
  color: var(--ks-error);
  padding: 4px 10px;
  border-radius: var(--ks-radius-xs);
  font-size: 12px;
  display: flex;
  align-items: center;
  gap: 4px;
  cursor: pointer;
}
.clear-completed-btn svg { width: 14px; height: 14px; fill: currentColor; }


.ks-grid {
  display: grid;
  gap: 8px;
  align-items: stretch;
  grid-auto-rows: 1fr;
}

.grid-card {
  display: flex; flex-direction: column;
  border-radius: 1.1rem;
  padding: 10px 8px;
  cursor: pointer; text-align: center;
  position: relative;
  background: #1e293b !important;
  border: 1px solid rgba(255, 255, 255, 0.07);
  min-height: 172px;
  height: 100%;
  overflow: hidden;
  justify-content: space-between;
  align-items: center;
  color: white !important;
  touch-action: manipulation;
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.25);
  transition: transform 0.12s cubic-bezier(0.4, 0, 0.2, 1), box-shadow 0.15s ease, border-color 0.2s ease;
}

.grid-card:hover {
  border-color: rgba(255, 255, 255, 0.14);
}

.grid-card:active {
  transform: scale(0.97);
}

.grid-card-glow {
  position: absolute;
  top: -16px;
  right: -16px;
  width: 6rem;
  height: 6rem;
  border-radius: 50%;
  filter: blur(24px);
  opacity: 0.15;
  pointer-events: none;
}

.card-icon-area {
  display: flex; justify-content: center; align-items: center;
  width: 100%;
  position: relative;
  z-index: 1;
}

.icon-svg-container {
  width: 64px;
  height: 64px;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 8px;
}

.card-text-area {
  display: flex; flex-direction: column;
  justify-content: center;
  align-items: center;
  min-height: 38px;
  width: 100%;
  margin: 4px 0 6px;
  position: relative;
  z-index: 1;
  overflow: hidden;
}

.item-name {
  font-size: 13px; font-weight: 600; line-height: 1.25;
  white-space: nowrap; overflow: hidden;
  width: 100%;
  padding: 0 4px;
  color: #f8fafc;
  display: block;
  text-align: center;
}

.item-name-text {
  display: inline-block;
  white-space: nowrap;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* Marquee Ping-Pong bei langen Namen */
.item-name.has-marquee {
  display: block;
  text-align: left;
  mask-image: linear-gradient(90deg, transparent 0%, black 8px, black calc(100% - 8px), transparent 100%);
  -webkit-mask-image: linear-gradient(90deg, transparent 0%, black 8px, black calc(100% - 8px), transparent 100%);
}

.item-name.has-marquee .item-name-text {
  max-width: none !important;
  overflow: visible;
  text-overflow: clip;
  padding-left: 4px;
  animation: marquee-pingpong 6s ease-in-out infinite alternate;
}

@keyframes marquee-pingpong {
  0%, 25% { transform: translateX(0); }
  75%, 100% { transform: translateX(calc(-1 * var(--marquee-dist, calc(100% - 75px)))); }
}

.item-icon-container {
  width: 100%;
  height: 68px;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 2px;
}

.completed-item-card {
  min-height: 48px;
  touch-action: manipulation;
}

.completed-delete-btn {
  width: 44px;
  height: 44px;
  min-width: 44px;
  min-height: 44px;
  border-radius: 10px;
  margin: -6px -6px -6px 4px;
  background: transparent;
  border: none;
  cursor: pointer;
}

.list-view-layout.modal-open {
  overflow: hidden !important;
}

.item-regular-tags {
  font-size: 11px;
  color: #cbd5e1;
  line-height: 1.25;
  width: 100%;
  padding: 0 4px;
  min-height: 14px;
  display: block;
  text-align: center;
}

/* Unified Pill Grid Stepper (Variant 1) */
.grid-unified-pill {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  margin-top: auto;
  padding: 3px;
  border-radius: 9999px;
  background: rgba(15, 23, 42, 0.92);
  border: 1px solid rgba(148, 163, 184, 0.22);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.04);
}

.grid-pill-btn {
  width: 30px;
  height: 30px;
  min-width: 30px;
  min-height: 30px;
  border-radius: 9999px;
  border: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: transform 0.12s ease, opacity 0.12s ease;
}

.grid-pill-btn:active {
  transform: scale(0.9);
}

.grid-pill-btn--minus {
  background: rgba(30, 41, 59, 0.95);
}

.grid-pill-btn--plus {
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.28);
}

.grid-pill-qty {
  flex: 1;
  min-width: 0;
  text-align: center;
  font-size: 13px;
  font-weight: 700;
  color: #f8fafc;
  font-variant-numeric: tabular-nums;
  line-height: 1;
  padding: 0 2px;
}

.tile-qty-btn {
  width: 34px;
  height: 34px;
  min-width: 34px;
  min-height: 34px;
  border-radius: 8px;
  border: none;
  cursor: pointer;
}

.item-regular-tags-text {
  display: inline-block;
  white-space: nowrap;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* Marquee Ping-Pong bei langen Tags/Constellations */
.item-regular-tags.has-marquee {
  text-align: left;
  mask-image: linear-gradient(90deg, transparent 0%, black 6px, black calc(100% - 6px), transparent 100%);
  -webkit-mask-image: linear-gradient(90deg, transparent 0%, black 6px, black calc(100% - 6px), transparent 100%);
}

.item-regular-tags.has-marquee .item-regular-tags-text {
  max-width: none !important;
  overflow: visible;
  text-overflow: clip;
  padding-left: 2px;
  animation: marquee-pingpong-tags 7s ease-in-out infinite alternate;
}

@keyframes marquee-pingpong-tags {
  0%, 25% { transform: translateX(0); }
  75%, 100% { transform: translateX(calc(-1 * var(--marquee-dist, calc(100% - 75px)))); }
}

.quantity-controls {
  display: flex; align-items: center; justify-content: center; gap: 6px;
  margin-top: auto;
  position: relative;
  z-index: 1;
}
.qty-btn {
  width: 2rem; height: 2rem;
  border-radius: 999px;
  border: none;
  background: #334155;
  color: white;
  display: flex; align-items: center; justify-content: center;
  font-size: 16px; font-weight: bold; cursor: pointer;
}
.qty-val {
  font-size: 12px; font-weight: 600; min-width: 24px; text-align: center;
}


.delete-btn {
  position: absolute; top: -8px; right: -8px;
  width: 44px; height: 44px; border: none; border-radius: 50%;
  background: var(--ks-surface-4); color: var(--ks-error);
  display: flex; align-items: center; justify-content: center;
  box-shadow: 0 2px 4px rgba(0,0,0,0.3); cursor: pointer;
  z-index: 2; /* ensure it's on top of the card */
}
.delete-btn svg { width: 22px; height: 22px; fill: currentColor; }

.empty-state {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 28px 16px;
  color: var(--ks-text-muted);
}
.empty-state svg { width: 40px; height: 40px; opacity: 0.5; margin-bottom: 8px; fill: currentColor; margin-inline: auto; }

.input-container {
  position: fixed;
  bottom: 0; left: 0; right: 0;
  background: linear-gradient(0deg, var(--ks-bg) 70%, transparent);
  padding: 8px 16px max(16px, calc(10px + env(safe-area-inset-bottom, 0px)));
  display: flex; justify-content: center;
  z-index: 40; pointer-events: none;
}
.input-container > * { pointer-events: auto; }

.bottom-action-buttons-cluster {
  display: flex;
  align-items: stretch;
  gap: 8px;
  width: 100%;
}
.bottom-action-buttons-cluster .add-item-main-btn {
  flex: 1.45;
  min-width: 0;
}
.bottom-action-buttons-cluster .barcode-trigger-btn {
  flex: 1;
  min-width: 0;
  background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
  color: #e2e8f0;
  border: 1px solid rgba(56, 189, 248, 0.45);
  box-shadow: 0 8px 20px -4px rgba(0, 0, 0, 0.5), 0 0 12px rgba(56, 189, 248, 0.16);
}
.bottom-action-buttons-cluster .barcode-trigger-btn svg {
  color: #38bdf8;
}
.bottom-action-buttons-cluster .loyalty-trigger-btn {
  flex: 0 0 clamp(68px, 19vw, 86px);
  min-width: 68px;
  background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
  border: 1px solid rgba(245, 158, 11, 0.5);
  box-shadow: 0 8px 20px -4px rgba(0, 0, 0, 0.55), 0 0 14px rgba(245, 158, 11, 0.2);
  color: #f8fafc;
}
.bottom-action-buttons-cluster .loyalty-trigger-btn svg {
  color: #fbbf24;
}
.bottom-action-buttons-cluster .loyalty-trigger-btn:hover {
  border-color: #fbbf24;
  box-shadow: 0 10px 25px -4px rgba(0, 0, 0, 0.7), 0 0 18px rgba(245, 158, 11, 0.35);
}

/* Option A: When loyalty card is present, primary button ~55-60%, right has two equal compact buttons */
.bottom-action-buttons-cluster.has-loyalty-card .add-item-main-btn {
  flex: 1 1 0;
  min-width: 0;
  padding: 10px 14px;
  font-size: 16px;
}
.bottom-action-buttons-cluster.has-loyalty-card .barcode-trigger-btn,
.bottom-action-buttons-cluster.has-loyalty-card .loyalty-trigger-btn {
  flex: 0 0 clamp(70px, 20vw, 88px);
  min-width: 68px;
  flex-direction: column;
  gap: 3px;
  padding: 6px 4px;
}
.bottom-action-buttons-cluster.has-loyalty-card .btn-compact-label {
  font-size: 10px;
  font-weight: 700;
  line-height: 1.1;
  letter-spacing: 0.01em;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.add-trigger-btn {
  display: flex; align-items: center; justify-content: center; gap: 8px;
  min-height: 56px;
  background: linear-gradient(135deg, #38bdf8 0%, #2563eb 100%);
  color: #ffffff;
  border: none; border-radius: 18px;
  padding: 12px 16px; font-size: 15px; font-weight: 700;
  cursor: pointer;
  box-shadow: 0 10px 25px -4px rgba(56, 189, 248, 0.4), 0 4px 12px rgba(0, 0, 0, 0.35);
  transition: transform 0.15s ease, filter 0.15s ease, box-shadow 0.2s ease;
}
.add-trigger-btn:hover {
  filter: brightness(1.08);
  transform: translateY(-1px);
}
.add-trigger-btn:active {
  transform: scale(0.98);
}
.add-trigger-btn svg { width: 22px; height: 22px; fill: currentColor; flex-shrink: 0; }

/* --- SINGLE-COLUMN ROW VIEW (GROUPED GLASS CARDS PER DEPARTMENT) --- */
.row-view-container {
  display: flex;
  flex-direction: column;
  gap: 16px;
  width: 100%;
}

.grouped-dept-card {
  position: relative;
  display: flex;
  flex-direction: column;
  width: 100%;
  border-radius: 19px;
  background: rgba(15, 23, 42, 0.94);
  border: 1px solid rgba(148, 163, 184, 0.16);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.08), 0 10px 26px rgba(2, 6, 23, 0.36);
}

.grouped-dept-card:has(.is-context-elevated) {
  z-index: 95;
}

.grouped-dept-card--completed {
  margin-top: 28px;
  opacity: 0.92;
  border-color: rgba(148, 163, 184, 0.12);
}

.grouped-dept-header {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 11px 14px;
  border-radius: 18px 18px 0 0;
  border-bottom: 1px solid rgba(148, 163, 184, 0.12);
  background: linear-gradient(
    90deg,
    color-mix(in srgb, var(--dept-color, #94a3b8) 12%, rgba(30, 41, 59, 0.55)) 0%,
    rgba(15, 23, 42, 0.18) 100%
  );
}

.grouped-dept-header--completed {
  justify-content: space-between;
  background: rgba(30, 41, 59, 0.42);
}

.grouped-dept-header-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.grouped-completed-indicator {
  background-color: #64748b;
  box-shadow: 0 0 8px rgba(100, 116, 139, 0.4);
  opacity: 0.75;
}

.grouped-completed-title {
  color: #94a3b8;
}

.grouped-completed-count {
  background-color: rgba(148, 163, 184, 0.16);
  color: #cbd5e1;
}

.row-category-indicator {
  width: 4px;
  height: 16px;
  border-radius: 9999px;
  flex-shrink: 0;
}

.row-category-title {
  font-weight: 700;
  font-size: 12px;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  margin: 0;
  display: flex;
  align-items: center;
  gap: 8px;
}

.row-category-count {
  padding: 2px 8px;
  border-radius: 9999px;
  font-size: 11px;
  font-weight: 700;
}

.grouped-items-list {
  display: flex;
  flex-direction: column;
  width: 100%;
}

.row-item-card {
  position: relative;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 11px 14px;
  background: transparent;
  border: none;
  border-radius: 0;
  box-shadow: none;
  cursor: pointer;
  user-select: none;
  transition: transform 0.14s ease, background 0.15s ease;
  min-width: 0;
}

.grouped-item-row:last-child {
  border-bottom-left-radius: 18px;
  border-bottom-right-radius: 18px;
}

.grouped-item-row + .grouped-item-row::before {
  content: '';
  position: absolute;
  top: 0;
  left: 14px;
  right: 14px;
  height: 1px;
  background: rgba(148, 163, 184, 0.11);
  pointer-events: none;
}

.row-item-card:hover {
  background: rgba(255, 255, 255, 0.04);
}

.row-item-card:active {
  transform: scale(0.992);
  background: rgba(255, 255, 255, 0.06);
}

.grouped-item-row.is-context-elevated {
  border-radius: 14px;
  background: rgba(30, 41, 59, 0.96);
}

.grouped-item-row--completed {
  position: relative;
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 10px 14px;
  cursor: pointer;
  user-select: none;
  min-width: 0;
  transition: background 0.15s ease;
}

.grouped-item-row--completed:last-child {
  border-bottom-left-radius: 18px;
  border-bottom-right-radius: 18px;
}

.grouped-item-row--completed:hover {
  background: rgba(255, 255, 255, 0.035);
}

.grouped-completed-check {
  width: 24px;
  height: 24px;
  border-radius: 9999px;
  background: rgba(16, 185, 129, 0.16);
  color: #34d399;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 800;
  flex-shrink: 0;
}

.grouped-completed-name {
  font-size: 13.5px;
  font-weight: 600;
  color: #cbd5e1;
  text-decoration: line-through;
  line-height: 1.3;
  word-break: break-word;
}

.grouped-completed-qty {
  font-size: 11.5px;
  color: #94a3b8;
}

.row-item-icon-box {
  width: 40px;
  height: 40px;
  border-radius: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  border: 1px solid transparent;
}

.row-icon-svg {
  width: 36px;
  height: 36px;
}

.row-item-content {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.row-item-title-wrap {
  min-width: 0;
}

.row-item-name {
  font-size: 15px;
  font-weight: 600;
  color: #f8fafc;
  line-height: 1.3;
  word-break: break-word;
}

.row-item-subtext {
  font-size: 12px;
  color: #94a3b8;
  line-height: 1.3;
  word-break: break-word;
}

.row-meta-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 2px;
}

.row-meta-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 6px;
  line-height: 1;
}

.meta-pill-urgent {
  background: rgba(239, 68, 68, 0.18);
  color: #f87171;
  border: 1px solid rgba(239, 68, 68, 0.35);
}

.meta-pill-offer {
  background: rgba(245, 158, 11, 0.18);
  color: #fbbf24;
  border: 1px solid rgba(245, 158, 11, 0.35);
}

.meta-pill-optional {
  background: rgba(148, 163, 184, 0.18);
  color: #cbd5e1;
  border: 1px solid rgba(148, 163, 184, 0.35);
}

.row-quantity-controls {
  display: flex;
  align-items: center;
  gap: 6px;
  background: rgba(15, 23, 42, 0.85);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 10px;
  padding: 3px;
  flex-shrink: 0;
}

.row-qty-btn {
  width: 38px;
  height: 38px;
  min-width: 38px;
  min-height: 38px;
  border-radius: 9px;
  font-weight: 700;
  font-size: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  border: none;
  cursor: pointer;
  transition: transform 0.1s ease;
}

.row-qty-btn:active {
  transform: scale(0.9);
}

.row-qty-btn-minus {
  background: #1e293b;
  color: #cbd5e1;
}

.row-qty-btn-plus {
  color: #0f172a;
}

.row-qty-val {
  font-weight: 700;
  font-size: 13px;
  min-width: 20px;
  text-align: center;
  padding: 0 2px;
}

/* Modal & Sheets */
.sheet-heading { font-size: 20px; font-weight: 500; margin: 0 0 8px; color: var(--ks-text); }
.sheet-support { font-size: 14px; color: var(--ks-text-muted); margin: 0 0 20px; line-height: 1.4; }

.code-box {
  width: 100%; background: var(--ks-surface-3); border: none;
  border-radius: var(--ks-radius-xs);
  padding: 16px; display: flex; align-items: center; justify-content: center; gap: 16px;
  cursor: pointer; color: var(--ks-text);
}
.code-box .code { font-size: 24px; font-family: monospace; font-weight: 700; letter-spacing: 4px; }
.code-box svg { width: 24px; height: 24px; fill: currentColor; opacity: 0.6; }

/* Modern KaufSync Activities (Changelog) */
.ks-activity-filter-bar {
  display: flex;
  gap: 8px;
}
.ks-activity-chip {
  padding: 6px 14px;
  border-radius: 9999px;
  background: rgba(30, 41, 59, 0.6);
  border: 1px solid rgba(255, 255, 255, 0.08);
  color: var(--ks-text-muted);
  cursor: pointer;
  font-size: 13px;
  font-weight: 500;
  transition: all 0.2s ease;
}
.ks-activity-chip:hover {
  color: var(--ks-text);
  border-color: rgba(255, 255, 255, 0.16);
}
.ks-activity-chip.active {
  background: var(--ks-primary);
  color: #ffffff;
  border-color: var(--ks-primary);
  box-shadow: 0 0 10px rgba(56, 189, 248, 0.4);
}

.changelog-list {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding-bottom: 20px;
}
.ks-activity-day-section {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.ks-activity-date-pill {
  display: flex;
  align-items: center;
  justify-content: center;
  margin: 4px 0 2px;
}
.ks-activity-date-pill span {
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--ks-text-muted);
  background: rgba(255, 255, 255, 0.05);
  padding: 3px 12px;
  border-radius: 9999px;
  border: 1px solid rgba(255, 255, 255, 0.06);
}

.ks-activity-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  background: rgba(30, 41, 59, 0.7);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 14px;
  padding: 12px 14px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.2);
}
.ks-activity-card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.ks-activity-user-info {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.ks-activity-avatar {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  color: white;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  font-size: 15px;
  flex-shrink: 0;
}
.ks-activity-user-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.ks-activity-username {
  font-size: 14px;
  font-weight: 600;
  color: var(--ks-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.ks-activity-time {
  font-size: 11px;
  color: var(--ks-text-muted);
}

.ks-activity-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  font-weight: 600;
  padding: 4px 10px;
  border-radius: 9999px;
  white-space: nowrap;
  flex-shrink: 0;
}
.ks-badge-added {
  background: rgba(16, 185, 129, 0.15);
  color: #34d399;
  border: 1px solid rgba(16, 185, 129, 0.3);
}
.ks-badge-completed {
  background: rgba(56, 189, 248, 0.15);
  color: #38bdf8;
  border: 1px solid rgba(56, 189, 248, 0.3);
}
.ks-badge-reactivated {
  background: rgba(251, 146, 60, 0.15);
  color: #fb923c;
  border: 1px solid rgba(251, 146, 60, 0.3);
}
.ks-badge-deleted {
  background: rgba(244, 63, 94, 0.15);
  color: #f43f5e;
  border: 1px solid rgba(244, 63, 94, 0.3);
}
.ks-badge-default {
  background: rgba(148, 163, 184, 0.15);
  color: #cbd5e1;
  border: 1px solid rgba(148, 163, 184, 0.3);
}

.ks-activity-items-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding-top: 2px;
}
.ks-activity-item-chip {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  background: rgba(15, 23, 42, 0.6);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 10px;
  padding: 5px 10px 5px 6px;
  transition: transform 0.15s ease, border-color 0.15s ease;
}
.ks-activity-item-chip:hover {
  border-color: rgba(255, 255, 255, 0.18);
  transform: translateY(-1px);
}
.ks-activity-item-icon {
  width: 22px;
  height: 22px;
  flex-shrink: 0;
}
.ks-activity-item-name {
  font-size: 13px;
  font-weight: 500;
  color: #e2e8f0;
}

.ks-activity-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 36px 16px;
  text-align: center;
  color: var(--ks-text-muted);
}
.ks-activity-empty-icon {
  font-size: 32px;
  margin-bottom: 8px;
  opacity: 0.8;
}
.ks-activity-empty-text {
  font-size: 14px;
  margin: 0;
  max-width: 280px;
  line-height: 1.4;
}

/* Tags/Chips (reused from AddItemModal) */
.tag-group { display: flex; flex-wrap: wrap; gap: 8px; }
.tag-chip { padding: 8px 16px; border-radius: 20px; background: var(--ks-surface-2); border: 1px solid transparent; color: var(--ks-text); cursor: pointer; font-size: 14px; font-weight: 500; }
.tag-chip.active { background: var(--ks-primary-container); color: var(--ks-primary); border-color: var(--ks-primary); }
.tag-pill-icon { display: inline-flex; align-items: center; justify-content: center; width: 24px; height: 24px; border-radius: 50%; box-shadow: 0 2px 4px rgba(0,0,0,0.2); margin-right: 4px; }

/* Sort List */
.ks-sheet--sort {
  display: flex;
  flex-direction: column;
  max-height: calc(100dvh - env(safe-area-inset-top, 16px) - 16px) !important;
  padding-top: max(12px, env(safe-area-inset-top, 0px)) !important;
  padding-bottom: max(16px, env(safe-area-inset-bottom, 0px)) !important;
  overflow: hidden !important;
}
.ks-sheet--sort-header {
  flex-shrink: 0;
  padding-bottom: 8px;
}
.sort-list {
  display: flex; flex-direction: column; gap: 8px;
}
.sort-list--scrollable {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
  overscroll-behavior: contain;
  padding-right: 2px;
}
.sort-sheet-footer {
  flex-shrink: 0;
  padding-top: 12px;
  border-top: 1px solid rgba(148, 163, 184, 0.14);
}
.sort-template-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 0 12px;
  flex-shrink: 0;
}
.sort-template-label {
  font-size: 13px;
  font-weight: 600;
  color: #cbd5e1;
  white-space: nowrap;
}
.sort-template-select {
  min-height: 44px;
  max-width: 170px;
  flex: 1 1 auto;
  padding: 0 12px;
  border-radius: 12px;
  background: #131b2e;
  color: #f8fafc;
  border: 1px solid rgba(148, 163, 184, 0.25);
  font-size: 14px;
  font-weight: 600;
}
.sort-item {
  display: flex; align-items: center; justify-content: space-between;
  padding: 12px 14px;
  background: rgba(30, 41, 59, 0.75);
  border-radius: 14px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  user-select: none;
  touch-action: pan-y;
  transition: border-color 0.2s ease, transform 0.15s ease;
}
.sort-category-name {
  display: block;
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sort-item:active {
  cursor: grabbing;
  transform: scale(0.99);
  border-color: rgba(56, 189, 248, 0.4);
}
.sort-category-glow-bar {
  width: 4px;
  height: 22px;
  border-radius: 999px;
  flex-shrink: 0;
}
.sort-info { display: flex; align-items: center; gap: 12px; font-weight: 500; flex: 1; min-width: 0; }
.sort-actions { display: flex; align-items: center; gap: 6px; flex-shrink: 0; }
.sort-move-btn {
  width: 44px;
  height: 44px;
  min-width: 44px;
  min-height: 44px;
  border-radius: 10px;
  border: 1px solid rgba(148, 163, 184, 0.28);
  background: rgba(15, 23, 42, 0.85);
  color: #f8fafc;
  font-size: 16px;
  font-weight: 800;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: background 0.15s ease, border-color 0.15s ease, opacity 0.15s ease;
}
.sort-move-btn:hover:not(:disabled) {
  background: rgba(56, 189, 248, 0.2);
  border-color: #38bdf8;
}
.sort-move-btn:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}
.drag-handle {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  cursor: grab;
  touch-action: none;
}
.small-btn { width: 36px; height: 36px; }
.small-btn:disabled { opacity: 0.2; pointer-events: none; }
.full-width { width: 100%; }

.share-section { margin-top: 16px; }
.section-label { font-size: 14px; font-weight: 500; color: var(--ks-text-muted); margin-bottom: 8px; }
.mt-4 { margin-top: 24px; }
.search-box { background: var(--ks-surface-2); border-radius: 12px; padding: 4px 12px; display: flex; align-items: center; }
.search-input { width: 100%; background: transparent; border: none; padding: 12px 0; font-size: 16px; color: var(--ks-text); outline: none; }
.search-input::placeholder { color: var(--ks-text-muted); }
.search-results { margin-top: 12px; display: flex; flex-direction: column; gap: 8px; max-height: 200px; overflow-y: auto; }
.user-result-item { display: flex; align-items: center; justify-content: space-between; padding: 12px; background: var(--ks-surface-3); border-radius: 12px; }
.user-info { display: flex; flex-direction: column; flex: 1; min-width: 0; padding-right: 12px; }
.user-name { font-weight: 500; color: var(--ks-text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.user-email { font-size: 12px; color: var(--ks-text-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.no-results { color: var(--ks-text-muted); font-size: 14px; margin-top: 12px; text-align: center; }

.ks-grid {
  position: relative;
}

.list-move,
.list-enter-active,
.list-leave-active {
  transition: all 0.18s cubic-bezier(0.2, 0, 0, 1);
}

.is-hydrating.list-move,
.is-hydrating .list-move,
.is-hydrating .list-enter-active,
.is-hydrating .list-leave-active {
  transition: none !important;
}

.list-enter-from,
.list-leave-to {
  opacity: 0;
  transform: scale(0.85);
}

.list-leave-active {
  position: absolute;
  pointer-events: none;
}

/* SETTINGS MENU SHEET */
.settings-menu-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-bottom: 12px;
}
.settings-menu-item {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 13px 14px;
  border-radius: 16px;
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.08);
  color: #f8fafc;
  text-align: left;
  cursor: pointer;
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
  width: 100%;
}
.settings-menu-item:hover, .settings-menu-item:active {
  background: rgba(255, 255, 255, 0.08);
  border-color: rgba(56, 189, 248, 0.35);
  transform: translateX(3px);
}
.settings-menu-icon {
  width: 42px;
  height: 42px;
  border-radius: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.share-icon-bg { background: rgba(56, 189, 248, 0.15); color: #38bdf8; }
.history-icon-bg { background: rgba(168, 85, 247, 0.15); color: #c084fc; }
.view-icon-bg { background: rgba(34, 197, 94, 0.15); color: #4ade80; }
.sort-icon-bg { background: rgba(251, 146, 60, 0.15); color: #fb923c; }

.settings-menu-content {
  flex: 1;
  min-width: 0;
}
.settings-menu-title {
  font-size: 15px;
  font-weight: 600;
  color: #f1f5f9;
  margin-bottom: 2px;
}
.settings-menu-desc {
  font-size: 12px;
  color: #cbd5e1;
  line-height: 1.35;
  white-space: normal;
}
.settings-menu-arrow {
  font-size: 22px;
  color: #64748b;
  font-weight: 300;
  margin-left: 6px;
}
.settings-menu-badge {
  font-size: 11px;
  padding: 4px 10px;
  border-radius: 999px;
  background: rgba(56, 189, 248, 0.15);
  color: #38bdf8;
  font-weight: 600;
  border: 1px solid rgba(56, 189, 248, 0.3);
}

/* THUMB-ZONE META-TAG FILTER BAR */
.list-view-layout.has-meta-filters {
  padding-bottom: max(188px, calc(176px + env(safe-area-inset-bottom, 0px)));
}

.bottom-action-inner {
  display: flex;
  flex-direction: column;
  gap: 10px;
  width: 100%;
  max-width: var(--ks-page-width);
}

.ks-thumb-filter-bar {
  width: 100%;
  display: flex;
  align-items: center;
  overflow: hidden;
}

.ks-thumb-filter-scroll {
  display: flex;
  align-items: center;
  gap: 8px;
  overflow-x: auto;
  padding: 4px 2px;
  scrollbar-width: none;
  -ms-overflow-style: none;
  width: 100%;
}
.ks-thumb-filter-scroll::-webkit-scrollbar {
  display: none;
}

.ks-thumb-filter-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 34px;
  padding: 0 12px;
  border-radius: 9999px;
  background: rgba(30, 41, 59, 0.85);
  backdrop-filter: blur(8px);
  border: 1px solid rgba(255, 255, 255, 0.1);
  color: var(--ks-text-muted);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
  user-select: none;
}

.ks-thumb-filter-pill:active {
  transform: scale(0.95);
}

.ks-thumb-filter-pill.active {
  background: var(--ks-primary);
  color: #ffffff;
  border-color: var(--ks-primary);
  box-shadow: 0 0 12px rgba(56, 189, 248, 0.4);
}

.ks-thumb-filter-pill.pill-urgent.active {
  background: #f43f5e;
  border-color: #f43f5e;
  color: #ffffff;
  box-shadow: 0 0 12px rgba(244, 63, 94, 0.45);
}

.ks-thumb-filter-pill.pill-offer.active {
  background: #f59e0b;
  border-color: #f59e0b;
  color: #ffffff;
  box-shadow: 0 0 12px rgba(245, 158, 11, 0.45);
}

.ks-thumb-filter-pill.pill-optional.active {
  background: #10b981;
  border-color: #10b981;
  color: #ffffff;
  box-shadow: 0 0 12px rgba(16, 185, 129, 0.45);
}

.pill-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  font-weight: 700;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 9999px;
  background: rgba(255, 255, 255, 0.15);
  color: inherit;
}

.ks-thumb-filter-pill.active .pill-count {
  background: rgba(255, 255, 255, 0.25);
}

.filter-slide-enter-active,
.filter-slide-leave-active {
  transition: all 0.25s ease;
}
.filter-slide-enter-from,
.filter-slide-leave-to {
  opacity: 0;
  transform: translateY(10px);
}

/* EMPTY FILTER STATE */
.empty-filter-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 48px 16px;
  text-align: center;
}
.empty-filter-icon {
  font-size: 36px;
  margin-bottom: 12px;
}
.empty-filter-title {
  font-size: 16px;
  font-weight: 700;
  color: var(--ks-text);
  margin: 0 0 4px;
}
.empty-filter-desc {
  font-size: 13px;
  color: var(--ks-text-muted);
  margin: 0 0 20px;
}

/* SNACKBAR VARIANTS */
.ks-snackbar--info {
  background: rgba(30, 41, 59, 0.95);
  border: 1px solid rgba(245, 158, 11, 0.35);
  color: #fbbf24;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.4);
}
.ks-snackbar--filter {
  background: rgba(15, 23, 42, 0.96);
  border: 1px solid rgba(56, 189, 248, 0.35);
  color: #f1f5f9;
  display: flex;
  align-items: center;
  gap: 12px;
  justify-content: space-between;
  padding: 10px 14px;
}
.ks-filter-notice-btn {
  background: var(--ks-primary);
  color: #ffffff;
  border: none;
  border-radius: 9999px;
  padding: 4px 12px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
}

/* SMART UNDO SNACKBAR */
.ks-undo-snackbar {
  width: 100%;
  max-width: 500px;
  background: #1e2430;
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 14px;
  padding: 9px 14px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  box-shadow: 0 10px 25px -4px rgba(0, 0, 0, 0.6);
  pointer-events: auto;
  user-select: none;
  animation: snackbarSlideUp 0.22s cubic-bezier(0.16, 1, 0.3, 1);
}

.undo-snack-info {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex: 1;
}

.undo-snack-check {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: rgba(52, 211, 153, 0.2);
  color: #34d399;
  font-size: 11px;
  font-weight: 800;
  flex-shrink: 0;
}

.undo-snack-text {
  font-size: 13px;
  color: #e2e8f0;
  line-height: 1.3;
  white-space: normal;
  word-break: break-word;
}

.undo-item-name {
  color: #f8fafc;
  font-weight: 600;
}

.undo-snack-btn {
  background: rgba(56, 189, 248, 0.15);
  border: 1px solid rgba(56, 189, 248, 0.35);
  color: #38bdf8;
  font-size: 13px;
  font-weight: 700;
  padding: 6px 14px;
  border-radius: 8px;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
  transition: background 0.15s, transform 0.1s;
}

.undo-snack-btn:active {
  transform: scale(0.95);
  background: rgba(56, 189, 248, 0.25);
}

.undo-snack-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.undo-snack-enter-active,
.undo-snack-leave-active {
  transition: all 0.2s cubic-bezier(0.16, 1, 0.3, 1);
}

.undo-snack-enter-from,
.undo-snack-leave-to {
  opacity: 0;
  transform: translateY(12px) scale(0.97);
}

@keyframes snackbarSlideUp {
  from {
    opacity: 0;
    transform: translateY(12px) scale(0.97);
  }
  to {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}

/* COMPLETION PROMPT CARD */
.ks-completion-prompt-card {
  background: linear-gradient(135deg, rgba(30, 41, 59, 0.95), rgba(15, 23, 42, 0.95));
  border: 1px solid rgba(56, 189, 248, 0.25);
  border-radius: 18px;
  padding: 20px;
  margin-bottom: 24px;
  box-shadow: 0 12px 30px rgba(0, 0, 0, 0.4);
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}

.prompt-card-icon-wrap {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.prompt-card-icon {
  font-size: 40px;
  line-height: 1;
}

.prompt-card-sparkle {
  position: absolute;
  top: -6px;
  right: -10px;
  font-size: 20px;
}

.prompt-card-content {
  max-width: 440px;
}

.prompt-card-title {
  font-size: 18px;
  font-weight: 800;
  color: #f8fafc;
  margin: 0 0 6px;
}

.prompt-card-desc {
  font-size: 13px;
  line-height: 1.5;
  color: #94a3b8;
  margin: 0;
}

.prompt-offline-notice {
  font-size: 12px;
  color: #fbbf24;
  margin: 6px 0 0;
  background: rgba(245, 158, 11, 0.1);
  border: 1px solid rgba(245, 158, 11, 0.2);
  padding: 4px 8px;
  border-radius: 6px;
  display: inline-block;
}

.prompt-card-actions {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  width: 100%;
  max-width: 360px;
  margin-top: 4px;
}

.prompt-launcher-divider {
  width: 100%;
  max-width: 360px;
  padding-top: 10px;
  margin-top: 2px;
  border-top: 1px solid rgba(148, 163, 184, 0.14);
}

.prompt-btn-primary {
  flex: 1;
  background: linear-gradient(135deg, #10b981, #059669);
  color: #ffffff;
  border: none;
  border-radius: 12px;
  padding: 11px 16px;
  font-size: 14px;
  font-weight: 700;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  box-shadow: 0 4px 14px rgba(16, 185, 129, 0.35);
  transition: opacity 0.15s, transform 0.1s;
}

.prompt-btn-primary:active {
  transform: scale(0.97);
}

.prompt-btn-primary:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.prompt-btn-secondary {
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid rgba(255, 255, 255, 0.12);
  color: #94a3b8;
  border-radius: 12px;
  padding: 11px 18px;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s, color 0.15s;
}

.prompt-btn-secondary:hover {
  background: rgba(255, 255, 255, 0.1);
  color: #e2e8f0;
}

.prompt-btn-secondary:active {
  transform: scale(0.97);
}

.prompt-spinner {
  width: 14px;
  height: 14px;
  border: 2px solid rgba(255, 255, 255, 0.3);
  border-top-color: #fff;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
  display: inline-block;
}

.prompt-fade-enter-active,
.prompt-fade-leave-active {
  transition: opacity 0.25s ease, transform 0.25s ease;
}

.prompt-fade-enter-from,
.prompt-fade-leave-to {
  opacity: 0;
  transform: translateY(-8px);
}

/* OUT-OF-STOCK & 1-TAP TRANSFER STYLES (4.1 & Uniform Height) */
.grid-card.is-unavailable {
  border-color: rgba(245, 158, 11, 0.55) !important;
  background: linear-gradient(160deg, rgba(45, 34, 16, 0.92), rgba(30, 41, 59, 0.96)) !important;
  box-shadow: 0 4px 16px rgba(245, 158, 11, 0.14);
}

.unavailable-badge-slot {
  width: 100%;
  display: flex;
  justify-content: flex-end;
  min-height: 20px;
  margin-bottom: 4px;
  position: relative;
  z-index: 3;
}

.grid-card.is-unavailable .item-icon-container {
  height: 44px;
  margin-bottom: 2px;
}

.grid-card.is-unavailable .icon-svg :deep(svg),
.grid-card.is-unavailable .icon-svg :deep(img) {
  width: 42px !important;
  height: 42px !important;
}

.row-item-card.is-unavailable {
  border: none !important;
  box-shadow: inset 3px 0 0 rgba(245, 158, 11, 0.72) !important;
  background: linear-gradient(90deg, rgba(245, 158, 11, 0.14), rgba(30, 41, 59, 0.34)) !important;
}

.unavailable-badge {
  font-size: 9px;
  font-weight: 800;
  line-height: 1.15;
  letter-spacing: 0.03em;
  text-transform: uppercase;
  padding: 2px 6px;
  border-radius: 9999px;
  background: rgba(245, 158, 11, 0.24);
  border: 1px solid rgba(251, 191, 36, 0.55);
  color: #fde68a;
  pointer-events: none;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.unavailable-badge--inline {
  position: static;
  margin-left: 6px;
  vertical-align: middle;
}

.quick-transfer-pill {
  width: 100%;
  margin-bottom: 5px;
  padding: 4px 8px;
  border-radius: 8px;
  border: 1px solid rgba(251, 191, 36, 0.45);
  background: rgba(245, 158, 11, 0.18);
  color: #fde68a;
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
  transition: transform 0.12s ease, background 0.15s ease;
}

.quick-transfer-pill:active {
  transform: scale(0.95);
  background: rgba(245, 158, 11, 0.3);
}

.quick-transfer-pill--tile-slot {
  height: 40px;
  min-height: 40px;
  margin-top: auto;
  margin-bottom: 0;
  padding: 0 8px;
  border-radius: 0.5rem;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  letter-spacing: 0.01em;
}

.quick-transfer-pill--row-slot {
  width: auto;
  height: 36px;
  min-height: 36px;
  margin-bottom: 0;
  padding: 0 12px;
  border-radius: 10px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  white-space: nowrap;
}

.ks-loyalty-post-prompt-card {
  margin-top: 16px;
  margin-bottom: 20px;
  background: linear-gradient(145deg, rgba(15, 23, 42, 0.94), rgba(14, 116, 144, 0.25));
  border: 1px solid rgba(56, 189, 248, 0.42);
  border-radius: 20px;
  padding: 18px;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.35), 0 0 24px rgba(56, 189, 248, 0.12);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.prompt-card-icon-wrap--loyalty {
  background: rgba(56, 189, 248, 0.18);
  border-color: rgba(56, 189, 248, 0.4);
}

.prompt-btn-loyalty {
  background: linear-gradient(135deg, #0284c7, #0ea5e9) !important;
  color: #ffffff !important;
}

.row-right-controls {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.prompt-card-actions--col {
  flex-direction: column;
}

.prompt-btn-transfer {
  width: 100%;
  background: rgba(245, 158, 11, 0.16);
  border: 1px solid rgba(245, 158, 11, 0.48);
  color: #fbbf24;
  border-radius: 12px;
  padding: 10px 14px;
  font-size: 13px;
  font-weight: 700;
  cursor: pointer;
}

.transfer-target-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 45vh;
  overflow-y: auto;
  margin-top: 8px;
}

.transfer-target-btn {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 12px 14px;
  border-radius: 14px;
  background: rgba(30, 41, 59, 0.8);
  border: 1px solid rgba(148, 163, 184, 0.22);
  color: #f8fafc;
  cursor: pointer;
}

.transfer-target-btn:active {
  transform: scale(0.98);
  border-color: rgba(56, 189, 248, 0.5);
}

.transfer-target-left {
  display: flex;
  align-items: center;
  gap: 10px;
}

.transfer-target-name {
  font-size: 15px;
  font-weight: 700;
}

.transfer-target-count {
  font-size: 12px;
  color: #7dd3fc;
  font-weight: 600;
}

.transfer-empty-state {
  padding: 16px;
  text-align: center;
  color: #94a3b8;
  font-size: 13px;
}

.ks-activity-card-footer {
  display: flex;
  justify-content: flex-end;
  margin-top: 8px;
  padding-top: 6px;
  border-top: 1px solid rgba(255, 255, 255, 0.06);
}

.ks-activity-save-template-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 10px;
  border-radius: 9999px;
  border: 1px solid rgba(56, 189, 248, 0.35);
  background: rgba(56, 189, 248, 0.12);
  color: #7dd3fc;
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
}

.ks-activity-save-template-btn:active {
  transform: scale(0.96);
}

.ks-price-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  padding: 6px 12px;
  border-radius: 9999px;
  background: rgba(30, 41, 59, 0.78);
  border: 1px solid rgba(148, 163, 184, 0.25);
  color: #e2e8f0;
  font-size: 12px;
  font-weight: 700;
  letter-spacing: -0.01em;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
  cursor: pointer;
  transition: background 0.15s ease, transform 0.1s ease;
  -webkit-tap-highlight-color: transparent;
}

.ks-price-pill:active {
  transform: scale(0.95);
  background: rgba(51, 65, 85, 0.85);
}

/* =========================================================
   FLOATING LONG-PRESS CONTEXT MENU & TILE ELEVATION
   ========================================================= */
.grid-card,
.row-item-card {
  -webkit-touch-callout: none;
  -webkit-user-select: none;
  user-select: none;
}

.grid-card.is-context-elevated,
.row-item-card.is-context-elevated {
  position: relative;
  z-index: 95;
  transform: scale(1.03);
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.55), 0 0 0 1.5px rgba(56, 189, 248, 0.5);
  transition: transform 0.16s ease, box-shadow 0.16s ease;
}

.context-menu-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(2, 6, 23, 0.54);
  z-index: 96;
}

.floating-context-menu {
  position: fixed;
  width: 244px;
  background: rgba(15, 23, 42, 0.96);
  -webkit-backdrop-filter: blur(18px);
  backdrop-filter: blur(18px);
  border: 1px solid rgba(148, 163, 184, 0.24);
  border-radius: 16px;
  box-shadow: 0 18px 40px rgba(0, 0, 0, 0.55);
  padding: 6px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  z-index: 98;
  animation: ctxPopIn 0.14s cubic-bezier(0.2, 0.8, 0.2, 1);
}

@keyframes ctxPopIn {
  from {
    opacity: 0;
    transform: scale(0.94);
  }
  to {
    opacity: 1;
    transform: scale(1);
  }
}

.floating-menu-row {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-height: 46px;
  padding: 10px 12px;
  border: none;
  border-radius: 11px;
  background: transparent;
  color: #f8fafc;
  font-size: 15px;
  font-weight: 600;
  text-align: left;
  cursor: pointer;
  transition: background 0.12s ease;
}

.floating-menu-row:active:not(:disabled) {
  background: rgba(51, 65, 85, 0.72);
}

.floating-menu-row.is-disabled,
.floating-menu-row:disabled {
  opacity: 0.45;
  cursor: default;
}

.floating-menu-label {
  flex: 1;
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.floating-menu-arrow {
  color: #94a3b8;
  font-size: 18px;
  line-height: 1;
}

.floating-menu-count {
  font-size: 12px;
  font-weight: 700;
  color: #94a3b8;
  background: rgba(30, 41, 59, 0.9);
  padding: 2px 7px;
  border-radius: 9999px;
}

.floating-menu-back-row {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  min-height: 40px;
  padding: 6px 10px;
  border: none;
  border-bottom: 1px solid rgba(148, 163, 184, 0.16);
  background: transparent;
  color: #38bdf8;
  font-size: 13px;
  font-weight: 700;
  text-align: left;
  cursor: pointer;
  margin-bottom: 2px;
}

.floating-menu-back-arrow {
  font-size: 18px;
  line-height: 1;
}

.floating-market-logo-wrap {
  width: 24px;
  height: 24px;
  border-radius: 6px;
  overflow: hidden;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.floating-market-list {
  max-height: min(46vh, 280px);
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
  overscroll-behavior: contain;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
</style>
