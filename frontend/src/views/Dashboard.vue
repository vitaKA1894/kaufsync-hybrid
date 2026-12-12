<script setup>
import { ref, onMounted, onUnmounted, watch, computed, nextTick } from 'vue';
import { useRouter } from 'vue-router';
import { App as CapApp } from '@capacitor/app';
import Sortable from 'sortablejs';
import { apiUrl, getPublicAppUrl } from '../config/api';
import { shareLink, copyTextToClipboard } from '../utils/shareService';
import {
  totalBadgeCount,
  openRequestsCount,
  formattedBadgeCount,
  incomingJoinRequests,
  requestsByListId,
  knownContacts,
  refreshInbox,
  refreshKnownContacts,
  formatRelativeTime,
  removeIncomingJoinRequest,
  removePendingInvitation
} from '../utils/inboxService';
import { fetchWithTimeout, extractErrorDetail } from '../utils/httpClient';

const getShareBaseUrl = () => (
  typeof window !== 'undefined' && window.location?.origin?.startsWith('http')
    ? window.location.origin
    : 'https://einkaufsliste.kotrini.de'
);
import RecipeImportModal from '../components/RecipeImportModal.vue';
import SyncStatusBadge from '../components/SyncStatusBadge.vue';
import StoreLogo from '../components/StoreLogo.vue';
import MarketCardMotifs from '../components/MarketCardMotifs.vue';
import CategoryIcon from '../components/CategoryIcon.vue';
import CulinaryBackdrop from '../components/CulinaryBackdrop.vue';
import UiIcon from '../components/UiIcon.vue';
import ConfirmModal from '../components/ConfirmModal.vue';
import InviteConfirmModal from '../components/InviteConfirmModal.vue';
import { consumePendingInviteCode, extractInviteCodeFromInput } from '../utils/inviteService';
import { useBottomSheetDrag } from '../utils/useBottomSheetDrag';
import { useKeyboardViewport } from '../utils/viewportScroll';
import { getLocalLists, saveLocalLists, upsertLocalList, removeLocalList, isOnline } from '../services/syncService';
import { syncTemplates } from '../services/templateService';
import { syncSnapshotToNativeWidget } from '../services/widgetBridgeService';
import { clearListNoteHistory } from '../utils/articleNoteHistory';
import { clearListConsumptionData } from '../services/consumptionService';
import {
  applyDashboardRealtimeEvent,
  formatActiveShoppersLabel,
  getListDisplayActiveCount
} from '../utils/dashboardRealtime';
import {
  getCardParticipants,
  getCategoryOrderForList,
  getCardOpenPreviewItems,
  computeFittingPreviewItems,
  syncListCategoryOrderCache
} from '../utils/marketPassHelpers';
import { sortShoppingListsByRecency } from '../utils/listSorting';
import { getAllCards, syncPaybackState } from '../services/loyaltyCardService';
import {
  DEFAULT_STORE_PRESETS,
  getStoreMonogramMeta,
  getStoreTheme,
  resolveStoreThemeKey
} from '../utils/storeMonogram';
import { isSharedList } from '../utils/listSharing';
import {
  CATEGORIES,
  DEFAULT_CATEGORY_ORDER,
  STORE_TEMPLATE_OPTIONS,
  getStorePresetLabel,
  getStorePresetOrder,
  normalizeCategory,
  normalizeCategoryOrder,
  resolveStorePreset
} from '../utils/categories';
import { reorderCategories } from '../utils/categoryOrder';
import { computeFloatingMenuPosition } from '../utils/itemModalHelpers';
import { triggerLightHaptic } from '../utils/hapticsService';
import { toastSuccess, toastError, toastInfo } from '../utils/toastService';

const router = useRouter();

// Synchrone Vor-Initialisierung aus localStorage für 0-ms Render ohne Layout-Shift
const initCachedLists = () => {
  try {
    const cached = localStorage.getItem('cachedLists');
    if (cached) {
      const parsed = JSON.parse(cached);
      if (Array.isArray(parsed) && parsed.length > 0) return parsed;
    }
  } catch (e) {}
  return [];
};

const initCachedUser = () => {
  try {
    const cached = localStorage.getItem('cachedUser');
    if (cached) return JSON.parse(cached);
  } catch (e) {}
  return null;
};

const shoppingLists = ref(initCachedLists());
const invitations = ref([]);
const errorMessage = ref('');
const currentUser = ref(initCachedUser());
const successMessage = ref('');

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

const showActionSheet = ref(false);
const activeModal = ref(null);

const showOptionsSheet = ref(false);
const selectedListForOptions = ref(null);

const optionsDrag = useBottomSheetDrag(() => closeActionSheet());
const createModalDrag = useBottomSheetDrag(() => closeModal());
const {
  keyboardBottomInset: dashKeyboardInset,
  visibleViewportHeight: dashVisibleViewportHeight,
  isKeyboardOpen: isDashKeyboardOpen
} = useKeyboardViewport();

const createSheetStyle = computed(() => {
  const s = createModalDrag.sheetStyle.value ? { ...createModalDrag.sheetStyle.value } : {};
  if (isDashKeyboardOpen.value && dashVisibleViewportHeight.value > 0) {
    s.bottom = `${dashKeyboardInset.value}px`;
    s.maxHeight = `${Math.max(240, dashVisibleViewportHeight.value - 16)}px`;
    s.paddingBottom = '16px';
  }
  return s;
});

const newListName = ref('');
const selectedIcon = ref(''); 
const showScanner = ref(false);

const showRecipeModal = ref(false);
const pendingRecipeUrl = ref('');

const checkPendingRecipeImport = () => {
  const pending = localStorage.getItem('pending_recipe_import');
  if (!pending) return;
  try {
    const parsed = JSON.parse(pending);
    if (!parsed.url) return;
    pendingRecipeUrl.value = parsed.url;
    showRecipeModal.value = true;
    localStorage.removeItem('pending_recipe_import');
  } catch (err) {
    localStorage.removeItem('pending_recipe_import');
  }
};

const openRecipeImportModal = () => {
  pendingRecipeUrl.value = '';
  showRecipeModal.value = true;
};

const handleRecipeImported = async (info) => {
  showRecipeModal.value = false;
  pendingRecipeUrl.value = '';
  await loadLists();
  successMessage.value = `${info.count} Zutaten hinzugefügt!`;
  setTimeout(() => { successMessage.value = ''; }, 3500);
  if (info.listId) {
    router.push(`/list/${info.listId}`);
  }
};

const handleNewListCreatedFromRecipe = async () => {
  await loadLists();
};

const handleScanCode = (scannedValue) => {
  showScanner.value = false;
  const urlMatch = scannedValue.match(/code=([^&]+)/);
  const code = urlMatch ? urlMatch[1] : scannedValue.replace(/[^a-zA-Z0-9]/g, '').toUpperCase();
  if (code) handlePendingJoinCode(code);
};

// --- SUPERMARKT PRESETS (Single Source of Truth: 12 Einheitliche Embleme) ---
const predefinedStores = DEFAULT_STORE_PRESETS.map((theme) => ({
  name: theme.displayName,
  storeKey: theme.storeKey,
  accentColor: theme.accentColor
}));

const fallbackCartIcon = 'mdi-cart';

watch(newListName, (newVal) => {
  const resolvedKey = resolveStoreThemeKey(newVal);
  const matchedStore = predefinedStores.find((s) => s.storeKey === resolvedKey);
  if (matchedStore) selectedIcon.value = matchedStore.name;
  else selectedIcon.value = fallbackCartIcon;
});

const selectPreset = (store) => {
  if (isCreatingList.value) return;
  newListName.value = store.name;
  selectedIcon.value = store.name;
};

// Modals
const openActionSheet = () => showActionSheet.value = true;
const closeActionSheet = () => { if (isDeletingList.value) return; showActionSheet.value = false; showOptionsSheet.value = false; };
const openModal = (mode) => { activeModal.value = mode; showActionSheet.value = false; };
const closeModal = () => { if (isCreatingList.value) return; activeModal.value = null; newListName.value = ''; selectedIcon.value = fallbackCartIcon; };

const openOptions = (list, evt = null) => {
  openMarketContextMenu(list, evt);
};

// --- 4-ACTION MARKET LONG-PRESS MENU ---
const marketContextMenu = ref({
  open: false,
  list: null,
  top: 0,
  left: 0
});
const pendingDeleteMarket = ref(null);
const showDeleteMarketConfirm = ref(false);
const showMarketShareSheet = ref(false);
const shareTargetMarket = ref(null);
const isTogglingMarketReadonly = ref(false);
const showMarketSortSheet = ref(false);
const sortTargetMarket = ref(null);
const selectedMarketTemplate = ref('default');
const sortRevision = ref(0);
const marketCategoryOrder = ref([...DEFAULT_CATEGORY_ORDER]);
const marketSortListRef = ref(null);
let marketSortable = null;

const marketShareDrag = useBottomSheetDrag(() => { showMarketShareSheet.value = false; });
const marketSortDrag = useBottomSheetDrag(() => { showMarketSortSheet.value = false; });

let marketPressTimer = null;
let marketPressStartX = 0;
let marketPressStartY = 0;
let suppressNextMarketClick = false;

const startMarketPress = (list, evt) => {
  cancelMarketPress();
  const touch = evt?.touches?.[0];
  marketPressStartX = touch ? touch.clientX : (evt?.clientX || 0);
  marketPressStartY = touch ? touch.clientY : (evt?.clientY || 0);
  const targetEl = evt?.currentTarget || null;
  marketPressTimer = setTimeout(() => {
    marketPressTimer = null;
    suppressNextMarketClick = true;
    triggerLightHaptic();
    openMarketContextMenu(list, { currentTarget: targetEl });
    setTimeout(() => { suppressNextMarketClick = false; }, 350);
  }, 440);
};

const handleMarketPressMove = (evt) => {
  if (!marketPressTimer) return;
  const touch = evt?.touches?.[0];
  const x = touch ? touch.clientX : (evt?.clientX || 0);
  const y = touch ? touch.clientY : (evt?.clientY || 0);
  if (Math.hypot(x - marketPressStartX, y - marketPressStartY) > 9) {
    cancelMarketPress();
  }
};

const cancelMarketPress = () => {
  if (marketPressTimer) {
    clearTimeout(marketPressTimer);
    marketPressTimer = null;
  }
};

const handleMarketCardClick = (list) => {
  if (suppressNextMarketClick || marketContextMenu.value.open) return;
  router.push(`/list/${list.id}`);
};

const openMarketContextMenu = (list, evt = null) => {
  const rect = evt?.currentTarget?.getBoundingClientRect?.() || {
    top: window.innerHeight * 0.35,
    bottom: window.innerHeight * 0.48,
    left: 24,
    right: window.innerWidth - 24,
    width: window.innerWidth - 48
  };
  const pos = computeFloatingMenuPosition(
    rect,
    { width: 256, height: 224 },
    { width: window.innerWidth, height: window.innerHeight },
    14
  );
  marketContextMenu.value = {
    open: true,
    list,
    top: pos.top,
    left: pos.left
  };
};

const closeMarketContextMenu = () => {
  marketContextMenu.value = { open: false, list: null, top: 0, left: 0 };
};

const notifyShoppingStartedForMarket = async (list) => {
  closeMarketContextMenu();
  if (!list) return;
  if (!isSharedList(list, currentUser.value?.id)) {
    toastInfo('Liste ist nicht geteilt');
    return;
  }
  if (!isOnline.value) {
    toastError('Offline – Push nicht gesendet');
    return;
  }
  try {
    const token = localStorage.getItem('token');
    const response = await fetchWithTimeout(apiUrl(`/api/lists/${list.id}/start-shopping`), {
      method: 'POST',
      headers: { 'Authorization': `Bearer ${token}` }
    });
    if (!response.ok) throw new Error(await extractErrorDetail(response, 'Push nicht gesendet'));
    toastSuccess('Push an Gruppe gesendet');
  } catch (err) {
    toastError(err?.message || 'Push nicht gesendet');
  }
};

const openMarketShareSheet = (list) => {
  closeMarketContextMenu();
  if (!list) return;
  shareTargetMarket.value = list;
  showMarketShareSheet.value = true;
  refreshInbox({ includeNotifications: false });
  refreshKnownContacts();
};

const processingShareActions = ref({});
const isShareActionBusy = (id) => Boolean(processingShareActions.value[id]);
const getShareActionLabel = (id, action, defaultLabel) => {
  const active = processingShareActions.value[id];
  if (!active) return defaultLabel;
  if (active === action) {
    if (action === 'approve' || action === 'grant') return 'Wird freigegeben…';
    if (action === 'reject') return 'Wird abgelehnt…';
  }
  return defaultLabel;
};
const isSharingMarketLink = ref(false);
const isSharingReadonlyLink = ref(false);

const setShareActionBusy = (id, action) => {
  processingShareActions.value = { ...processingShareActions.value, [id]: action };
};

const clearShareActionBusy = (id) => {
  const next = { ...processingShareActions.value };
  delete next[id];
  processingShareActions.value = next;
};

const isShareTargetOwner = computed(() => {
  const list = shareTargetMarket.value;
  if (!list || !currentUser.value) return false;
  return list.created_by === currentUser.value.id || Boolean(currentUser.value.is_admin);
});

const isContactMemberOfShareTarget = (userId) => {
  const list = shareTargetMarket.value;
  if (!list || !userId) return false;
  if (list.created_by === userId) return true;
  return Array.isArray(list.members) && list.members.some(m => m.id === userId);
};

const handleShareJoinRequest = async (req, action) => {
  if (!req || isShareActionBusy(req.id)) return;
  if (!isOnline.value) {
    toastError('Offline – Aktion nicht möglich');
    return;
  }
  setShareActionBusy(req.id, action);
  try {
    const token = localStorage.getItem('token');
    const res = await fetchWithTimeout(apiUrl(`/api/lists/${req.list_id}/join-requests/${req.id}/${action}`), {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` }
    });
    if (res.status === 400 || res.status === 404) {
      removeIncomingJoinRequest(req.id);
      toastInfo('Anfrage bereits bearbeitet');
      refreshInbox({ includeNotifications: false }).catch(() => {});
      return;
    }
    if (!res.ok) throw new Error(await extractErrorDetail(res, 'Aktion fehlgeschlagen'));
    removeIncomingJoinRequest(req.id);
    if (action === 'approve') {
      if (shareTargetMarket.value && shareTargetMarket.value.id === req.list_id) {
        const members = Array.isArray(shareTargetMarket.value.members) ? [...shareTargetMarket.value.members] : [];
        if (!members.some(m => m.id === req.user_id)) {
          members.push({ id: req.user_id, display_name: req.display_name });
          shareTargetMarket.value.members = members;
        }
      }
      try { localStorage.setItem('cachedLists', JSON.stringify(shoppingLists.value)); } catch {}
      toastSuccess(`${req.display_name} freigegeben`);
    } else {
      toastInfo('Anfrage abgelehnt');
    }
    refreshInbox({ includeNotifications: false }).catch(() => {});
  } catch (err) {
    toastError(err?.message || 'Aktion fehlgeschlagen');
  } finally {
    clearShareActionBusy(req.id);
  }
};

const grantKnownContact = async (contact) => {
  const list = shareTargetMarket.value;
  if (!list || !contact || isShareActionBusy(contact.id)) return;
  if (!isOnline.value) {
    toastError('Offline – Aktion nicht möglich');
    return;
  }
  setShareActionBusy(contact.id, 'grant');
  try {
    const token = localStorage.getItem('token');
    const res = await fetchWithTimeout(apiUrl(`/api/lists/${list.id}/members/direct`), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`
      },
      body: JSON.stringify({ user_id: contact.id })
    });
    if (!res.ok) throw new Error(await extractErrorDetail(res, 'Freigabe fehlgeschlagen'));
    const data = await res.json();
    const members = Array.isArray(list.members) ? [...list.members] : [];
    if (!members.some(m => m.id === contact.id)) {
      members.push({ id: contact.id, display_name: contact.display_name });
      list.members = members;
    }
    try { localStorage.setItem('cachedLists', JSON.stringify(shoppingLists.value)); } catch {}
    toastSuccess(data.already_member ? `${contact.display_name} ist bereits Mitglied` : `${contact.display_name} freigegeben`);
    refreshInbox({ includeNotifications: false }).catch(() => {});
  } catch (err) {
    toastError(err?.message || 'Freigabe fehlgeschlagen');
  } finally {
    clearShareActionBusy(contact.id);
  }
};

const shareMarketJoinLink = async () => {
  const list = shareTargetMarket.value;
  if (!list || isSharingMarketLink.value) return;
  if (!isOnline.value) {
    toastError('Offline – Teilen nicht möglich');
    return;
  }
  isSharingMarketLink.value = true;
  try {
    const joinLink = `${getPublicAppUrl()}/join?code=${list.share_code}`;
    const res = await shareLink({
      title: `Kaufpilot - ${list.name}`,
      text: `Tritt meiner Einkaufsliste „${list.name}“ auf Kaufpilot bei!`,
      url: joinLink
    });
    if (res.outcome === 'copied') {
      toastSuccess('Einladungs-Link kopiert');
    } else if (res.outcome === 'error') {
      toastError('Teilen fehlgeschlagen');
    }
  } finally {
    isSharingMarketLink.value = false;
  }
};

const copyMarketJoinLinkOnly = async () => {
  const list = shareTargetMarket.value;
  if (!list) return;
  const joinLink = `${getPublicAppUrl()}/join?code=${list.share_code}`;
  const ok = await copyTextToClipboard(joinLink);
  if (ok) toastSuccess('Einladungs-Link kopiert');
  else toastError('Kopieren fehlgeschlagen');
};

const toggleMarketReadonly = async (event) => {
  const list = shareTargetMarket.value;
  if (!list || isTogglingMarketReadonly.value) return;
  if (!isOnline.value) {
    if (event?.target) event.target.checked = !!list.readonly_enabled;
    toastError('Offline – Änderung nicht möglich');
    return;
  }
  isTogglingMarketReadonly.value = true;
  const prev = !!list.readonly_enabled;
  try {
    const token = localStorage.getItem('token');
    const res = await fetchWithTimeout(apiUrl(`/api/lists/${list.id}/readonly-link`), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${token}`
      },
      body: JSON.stringify({ enabled: !prev })
    });
    if (!res.ok) throw new Error(await extractErrorDetail(res, 'Nur-Lesen Link fehlgeschlagen'));
    const data = await res.json();
    list.readonly_enabled = data.readonly_enabled;
    list.readonly_token = data.readonly_token;
    try { localStorage.setItem('cachedLists', JSON.stringify(shoppingLists.value)); } catch {}
    toastSuccess(data.readonly_enabled ? 'Nur-Lesen Link aktiv' : 'Nur-Lesen Link deaktiviert');
  } catch (err) {
    if (event?.target) event.target.checked = prev;
    toastError(err?.message || 'Nur-Lesen Link fehlgeschlagen');
  } finally {
    isTogglingMarketReadonly.value = false;
  }
};

const shareMarketReadonlyLink = async () => {
  const list = shareTargetMarket.value;
  if (!list?.readonly_token) return;
  const url = `${getPublicAppUrl()}/s/${list.readonly_token}`;
  const res = await shareLink({
    title: `Kaufpilot - ${list.name} (Nur-Lesen)`,
    text: `Hier ist die Einkaufsliste „${list.name}“ (Nur-Lesen):`,
    url
  });
  if (res.outcome === 'copied') {
    toastSuccess('Link kopiert');
  } else if (res.outcome === 'error') {
    toastError('Teilen fehlgeschlagen');
  }
};

const copyMarketReadonlyLinkOnly = async () => {
  const list = shareTargetMarket.value;
  if (!list?.readonly_token) return;
  const url = `${getPublicAppUrl()}/s/${list.readonly_token}`;
  const ok = await copyTextToClipboard(url);
  if (ok) toastSuccess('Link kopiert');
  else toastError('Kopieren fehlgeschlagen');
};

const pendingRequestsForShareMarket = computed(() => {
  const listId = shareTargetMarket.value?.id;
  if (!listId) return [];
  return incomingJoinRequests.value.filter(r => r.list_id === listId);
});

const openMessageCenterFromShare = () => {
  showMarketShareSheet.value = false;
  router.push('/profile?tab=notifications');
};

const getMarketCategoryDef = (catName) => {
  return CATEGORIES.find(c => c.name === catName) || CATEGORIES[CATEGORIES.length - 1];
};

const openMarketSortSheet = (list) => {
  closeMarketContextMenu();
  if (!list) return;
  sortTargetMarket.value = list;
  selectedMarketTemplate.value = resolveStorePreset(list.store_preset, list.name) || 'default';
  marketCategoryOrder.value = getCategoryOrderForList(list.id, localStorage, list);
  showMarketSortSheet.value = true;
};

const persistMarketAisleOrder = async (targetList, payloadBody) => {
  if (!targetList?.id) return;
  const token = localStorage.getItem('token');
  if (!token || !navigator.onLine) {
    localStorage.setItem(`ks_sort_dirty_${targetList.id}`, '1');
    return;
  }
  try {
    const res = await fetchWithTimeout(apiUrl(`/api/lists/${targetList.id}/aisle-order`), {
      method: 'PUT',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${token}`
      },
      body: JSON.stringify(payloadBody)
    });
    if (res.ok) {
      const updated = await res.json();
      localStorage.removeItem(`ks_sort_dirty_${targetList.id}`);
      syncListCategoryOrderCache(updated);
      const next = shoppingLists.value.map(l => (l.id === updated.id ? { ...l, ...updated } : l));
      shoppingLists.value = next;
      sortTargetMarket.value = { ...targetList, ...updated };
      persistListsCache(next);
    }
  } catch (err) {
    console.warn('Market aisle order sync failed:', err);
  }
};

const syncLocalMarketOrder = (targetList, nextOrder, storePresetOverride = undefined) => {
  if (!targetList?.id) return nextOrder;
  const normalized = normalizeCategoryOrder(
    nextOrder,
    getStorePresetOrder(storePresetOverride !== undefined ? storePresetOverride : targetList.store_preset, targetList.name)
  );
  localStorage.setItem(`ks_sort_${targetList.id}`, JSON.stringify(normalized));
  const updatedLocal = {
    ...targetList,
    category_order: normalized,
    ...(storePresetOverride !== undefined ? { store_preset: storePresetOverride } : {})
  };
  sortTargetMarket.value = updatedLocal;
  const next = shoppingLists.value.map(l => (l.id === updatedLocal.id ? updatedLocal : l));
  shoppingLists.value = next;
  persistListsCache(next);
  sortRevision.value++;
  return normalized;
};

const saveMarketCategoryOrder = () => {
  if (!sortTargetMarket.value) return;
  const target = sortTargetMarket.value;
  const normalized = syncLocalMarketOrder(target, marketCategoryOrder.value);
  persistMarketAisleOrder(target, { category_order: normalized });
};

const moveMarketCategory = (index, delta) => {
  const targetIdx = index + delta;
  if (targetIdx < 0 || targetIdx >= marketCategoryOrder.value.length) return;
  marketCategoryOrder.value = reorderCategories(marketCategoryOrder.value, index, delta);
  saveMarketCategoryOrder();
  triggerLightHaptic();
};

const applyMarketStoreTemplate = async () => {
  const target = sortTargetMarket.value;
  if (!target) return;
  const templateKey = selectedMarketTemplate.value || 'default';
  const resolvedPreset = templateKey === 'default' ? null : resolveStorePreset(templateKey);
  const nextOrder = getStorePresetOrder(templateKey, null);
  marketCategoryOrder.value = nextOrder;
  syncLocalMarketOrder(target, nextOrder, resolvedPreset);
  triggerLightHaptic();
  toastSuccess(`Vorlage „${getStorePresetLabel(templateKey)}“ angewendet.`);
  await persistMarketAisleOrder(target, { store_preset: templateKey });
};

const resetMarketCategoryOrder = async () => {
  const target = sortTargetMarket.value;
  if (!target) return;
  localStorage.removeItem(`ks_sort_${target.id}`);
  localStorage.removeItem(`ks_sort_dirty_${target.id}`);
  const resetPreset = resolveStorePreset(target.store_preset, target.name);
  const defaultOrder = getStorePresetOrder(resetPreset, target.name);
  marketCategoryOrder.value = defaultOrder;
  selectedMarketTemplate.value = resetPreset || 'default';
  syncLocalMarketOrder(target, defaultOrder, resetPreset);
  await persistMarketAisleOrder(target, { reset_to_default: true });
  showMarketSortSheet.value = false;
  toastSuccess('Auf Markt-Standard zurückgesetzt.');
};

watch(showMarketSortSheet, async (isOpen) => {
  if (isOpen) {
    await nextTick();
    if (marketSortListRef.value && !marketSortable) {
      marketSortable = new Sortable(marketSortListRef.value, {
        handle: '.drag-handle',
        animation: 150,
        onEnd: (evt) => {
          const arr = [...marketCategoryOrder.value];
          const [moved] = arr.splice(evt.oldIndex, 1);
          arr.splice(evt.newIndex, 0, moved);
          marketCategoryOrder.value = arr;
          saveMarketCategoryOrder();
          triggerLightHaptic();
        }
      });
    }
  } else if (marketSortable) {
    marketSortable.destroy();
    marketSortable = null;
  }
});

const isCreatingList = ref(false);
const isDeletingList = ref(false);

const requestDeleteMarket = (list) => {
  closeMarketContextMenu();
  if (!list || isDeletingList.value) return;
  pendingDeleteMarket.value = list;
  showDeleteMarketConfirm.value = true;
};

const confirmDeleteMarket = async () => {
  if (!pendingDeleteMarket.value || isDeletingList.value) return;
  selectedListForOptions.value = pendingDeleteMarket.value;
  const deleted = await deleteList();
  if (deleted) {
    showDeleteMarketConfirm.value = false;
    pendingDeleteMarket.value = null;
  }
};

const goToProfile = () => {
  if (totalBadgeCount.value > 0) {
    router.push('/profile?tab=notifications');
  } else {
    router.push('/profile');
  }
};

let isUnmounted = false;
let fullReconcileTimer = null;
const singleListFetchTimers = new Map();
let appStateListenerHandle = null;

const persistListsCache = (lists) => {
  if (Array.isArray(lists)) {
    lists.forEach((l) => {
      if (l?.id && localStorage.getItem(`ks_sort_dirty_${l.id}`) !== '1') {
        syncListCategoryOrderCache(l);
      }
    });
  }
  try {
    localStorage.setItem('cachedLists', JSON.stringify(lists));
  } catch (e) {}
  saveLocalLists(lists).catch(() => {});
  syncSnapshotToNativeWidget();
};

const fetchSingleListSnapshot = async (listId) => {
  if (isUnmounted || !listId || !navigator.onLine) return;
  const token = localStorage.getItem('token');
  if (!token) return;
  try {
    const response = await fetchWithTimeout(apiUrl(`/api/lists/${listId}`), {
      headers: { Authorization: `Bearer ${token}` }
    }, 9000);
    if (response.status === 404 || response.status === 403) {
      shoppingLists.value = shoppingLists.value.filter(l => l.id !== listId);
      persistListsCache(shoppingLists.value);
      return;
    }
    if (!response.ok) return;
    const freshList = await response.json();
    const idx = shoppingLists.value.findIndex(l => l.id === freshList.id);
    if (idx !== -1) {
      const next = [...shoppingLists.value];
      next[idx] = freshList;
      shoppingLists.value = next;
    } else {
      shoppingLists.value = [...shoppingLists.value, freshList];
    }
    persistListsCache(shoppingLists.value);
    upsertLocalList(freshList).catch(() => {});
  } catch (err) {
    console.warn(`Error refreshing list ${listId}:`, err);
  }
};

const scheduleSingleListRefresh = (listId, delayMs = 150) => {
  if (isUnmounted || !listId) return;
  if (singleListFetchTimers.has(listId)) {
    clearTimeout(singleListFetchTimers.get(listId));
  }
  const timer = setTimeout(() => {
    singleListFetchTimers.delete(listId);
    fetchSingleListSnapshot(listId);
  }, delayMs);
  singleListFetchTimers.set(listId, timer);
};

const scheduleFullReconcile = (delayMs = 150) => {
  if (isUnmounted || !navigator.onLine) return;
  if (fullReconcileTimer) clearTimeout(fullReconcileTimer);
  fullReconcileTimer = setTimeout(() => {
    fullReconcileTimer = null;
    loadLists();
    loadInvitations();
    refreshInbox();
  }, delayMs);
};

const handleRealtimeEvent = (evt) => {
  if (isUnmounted) return;
  const msg = evt?.detail;
  if (!msg) return;
  const res = applyDashboardRealtimeEvent(shoppingLists.value, msg);
  if (res.changed) {
    shoppingLists.value = res.lists;
    persistListsCache(res.lists);
  }
  if (res.reloadAll) {
    scheduleFullReconcile(120);
  } else if (res.reloadListId) {
    scheduleSingleListRefresh(res.reloadListId, 150);
  }
};

const handleVisibilityRestore = () => {
  if (document.visibilityState === 'visible') {
    scheduleFullReconcile(80);
  }
};

const cleanupRealtimeListeners = () => {
  isUnmounted = true;
  if (fullReconcileTimer) {
    clearTimeout(fullReconcileTimer);
    fullReconcileTimer = null;
  }
  singleListFetchTimers.forEach((timer) => clearTimeout(timer));
  singleListFetchTimers.clear();
  if (appStateListenerHandle && typeof appStateListenerHandle.remove === 'function') {
    appStateListenerHandle.remove().catch(() => {});
    appStateListenerHandle = null;
  }
};

const updateOnlineStatus = () => {
  if (navigator.onLine) {
    scheduleFullReconcile(100);
  }
};

const loadLists = async () => {
  let apiListsResolved = false;
  // 1. Instant local-first render (0 ms)
  try {
    const local = await getLocalLists();
    if (!apiListsResolved && local && local.length > 0) {
      if (shoppingLists.value.length === 0 || !navigator.onLine) {
        shoppingLists.value = local;
      }
    }
  } catch (e) {
    console.warn('Local lists read error:', e);
  }

  // 2. Fetch fresh lists from API if online
  try {
    const token = localStorage.getItem('token');
    const response = await fetchWithTimeout(apiUrl('/api/lists'), { headers: { 'Authorization': `Bearer ${token}` } }, 11000);
    if (response.status === 401) {
      localStorage.removeItem('token');
      localStorage.removeItem('isLoggedIn');
      router.push('/login');
      return;
    }
    if (!response.ok) throw new Error('Fehler beim Laden');
    const data = await response.json();
    apiListsResolved = true;
    shoppingLists.value = data;
    persistListsCache(data);
    if (isOnline.value && token) {
      getAllCards(token).catch(() => {});
    }
    syncSnapshotToNativeWidget();
    checkPendingRecipeImport();
  } catch (error) {
    if (error?.message?.includes('eingeloggt')) router.push('/login');
  }
};

const loadInvitations = async () => {
  try {
    const token = localStorage.getItem('token');
    const response = await fetchWithTimeout(apiUrl('/api/invitations'), { headers: { 'Authorization': `Bearer ${token}` } }, 9000);
    if (!response.ok) throw new Error('Fehler beim Laden von Einladungen');
    const data = await response.json();
    invitations.value = data;
  } catch (error) {
    console.error(error);
  }
};

const respondToInvitation = async (inviteId, action) => {
  try {
    const token = localStorage.getItem('token');
    const response = await fetchWithTimeout(apiUrl(`/api/invitations/${inviteId}/respond?action=${action}`), {
      method: 'POST',
      headers: { 'Authorization': `Bearer ${token}` }
    });

    if (!response.ok) throw new Error(await extractErrorDetail(response, 'Fehler beim Antworten auf die Einladung'));

    removePendingInvitation(inviteId);
    invitations.value = invitations.value.filter(i => i.id !== inviteId);
    successMessage.value = action === 'accept' ? 'Einladung angenommen' : 'Einladung abgelehnt';
    setTimeout(() => successMessage.value = '', 3000);

    loadInvitations();
    if (action === 'accept') {
      await loadLists();
    }
  } catch (error) {
    errorMessage.value = error?.message || 'Fehler beim Antworten auf die Einladung';
    setTimeout(() => errorMessage.value = '', 3000);
  }
};

const createNewList = async () => {
  if (isCreatingList.value) return;
  if (!isOnline.value) {
    errorMessage.value = "Du bist offline. Das Erstellen neuer Listen erfordert eine Internetverbindung.";
    return;
  }
  const trimmedName = newListName.value.trim();
  if (!trimmedName) {
    errorMessage.value = "Bitte gib einen Listennamen ein.";
    return;
  }
  isCreatingList.value = true;
  errorMessage.value = '';
  try {
    const token = localStorage.getItem('token');
    if (!token) {
      router.push('/login');
      return;
    }
    const finalIcon = selectedIcon.value || fallbackCartIcon;
    const resolvedPreset = resolveStorePreset(
      finalIcon !== fallbackCartIcon ? finalIcon : null,
      trimmedName
    );

    const response = await fetchWithTimeout(apiUrl('/api/lists'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
      body: JSON.stringify({
        name: trimmedName,
        icon_name: finalIcon,
        store_preset: resolvedPreset
      })
    });
    if (!response.ok) {
      throw new Error(await extractErrorDetail(response, 'Liste konnte nicht erstellt werden.'));
    }
    const created = await response.json();
    syncListCategoryOrderCache(created);
    const existingIdx = shoppingLists.value.findIndex(l => l.id === created.id);
    if (existingIdx >= 0) {
      shoppingLists.value[existingIdx] = created;
    } else {
      shoppingLists.value.push(created);
    }
    try { localStorage.setItem('cachedLists', JSON.stringify(shoppingLists.value)); } catch {}
    upsertLocalList(created).catch(() => {});
    syncSnapshotToNativeWidget();
    successMessage.value = 'Liste erstellt.';
    isCreatingList.value = false;
    closeModal();
  } catch (err) {
    errorMessage.value = err?.message || 'Liste konnte nicht erstellt werden.';
  } finally {
    isCreatingList.value = false;
  }
};

const showInviteConfirmModal = ref(false);
const pendingInviteCode = ref('');

const handlePendingJoinCode = () => {
  const queryCode = router.currentRoute.value.query.code
    ? String(router.currentRoute.value.query.code).trim().toUpperCase()
    : extractInviteCodeFromInput(router.currentRoute.value.fullPath);
  const storedCode = consumePendingInviteCode();
  const code = queryCode || storedCode;
  if (!code) return;
  pendingInviteCode.value = code;
  showInviteConfirmModal.value = true;
  if (router.currentRoute.value.query.code) {
    router.replace({ path: '/' });
  }
};

const closeInviteModal = () => {
  showInviteConfirmModal.value = false;
  pendingInviteCode.value = '';
};

const openInvitedList = (listId) => {
  closeInviteModal();
  if (listId) {
    router.push(`/list/${listId}`);
  }
};

const getInitial = (name) => {
  if (!name) return '?';
  return name.charAt(0).toUpperCase();
};

const deleteList = async () => {
  const targetList = selectedListForOptions.value || pendingDeleteMarket.value;
  if (!targetList || isDeletingList.value) return false;
  if (!isOnline.value) {
    errorMessage.value = "Du bist offline. Das Löschen von Listen erfordert eine Internetverbindung.";
    return false;
  }
  isDeletingList.value = true;
  try {
    const token = localStorage.getItem('token');
    if (!token) {
      router.push('/login');
      return false;
    }
    const response = await fetchWithTimeout(apiUrl(`/api/lists/${targetList.id}`), {
      method: 'DELETE',
      headers: { 'Authorization': `Bearer ${token}` }
    });
    if (!response.ok) {
      throw new Error(await extractErrorDetail(response, 'Liste konnte nicht gelöscht werden.'));
    }

    const deletedListId = targetList.id;
    shoppingLists.value = shoppingLists.value.filter(l => l.id !== deletedListId);
    try { localStorage.setItem('cachedLists', JSON.stringify(shoppingLists.value)); } catch {}
    removeLocalList(deletedListId).catch(() => {});
    syncSnapshotToNativeWidget();
    clearListNoteHistory(deletedListId);
    clearListConsumptionData(deletedListId);
    selectedListForOptions.value = null;
    isDeletingList.value = false;
    closeActionSheet();
    successMessage.value = "Liste entfernt.";
    return true;
  } catch (err) {
    errorMessage.value = err?.message || "Fehler beim Löschen.";
    return false;
  } finally {
    isDeletingList.value = false;
  }
};

const sortedShoppingLists = computed(() => {
  return sortShoppingListsByRecency(shoppingLists.value);
});

const getActiveCount = (list) => {
  return getListDisplayActiveCount(list);
};

const listStackRef = ref(null);
const getInitialPreviewWidth = () => {
  if (typeof window === 'undefined') return 330;
  const vw = window.innerWidth || 390;
  const outerPad = vw <= 640 ? 12 : 28;
  const shellWidth = Math.min(1320, vw) - outerPad;
  return Math.max(220, shellWidth - 28);
};
const previewContainerWidth = ref(getInitialPreviewWidth());

let previewMeasureCtx = null;
const measurePreviewLabelWidth = (text) => {
  if (typeof document === 'undefined') return 0;
  if (!previewMeasureCtx) {
    try {
      const canvas = document.createElement('canvas');
      previewMeasureCtx = canvas.getContext('2d');
      if (previewMeasureCtx) {
        previewMeasureCtx.font = '600 11.5px Inter, Roboto, "Segoe UI", system-ui, sans-serif';
      }
    } catch {
      return 0;
    }
  }
  return previewMeasureCtx ? previewMeasureCtx.measureText(String(text || '')).width : 0;
};

let listStackResizeObserver = null;
const updatePreviewContainerWidth = () => {
  const el = listStackRef.value;
  if (el && typeof el.getBoundingClientRect === 'function') {
    const w = el.getBoundingClientRect().width;
    if (w > 120) {
      previewContainerWidth.value = Math.max(200, Math.round(w - 30));
      return;
    }
  }
  previewContainerWidth.value = getInitialPreviewWidth();
};

const cardMetaByListId = computed(() => {
  void sortRevision.value;
  const user = currentUser.value;
  const availWidth = previewContainerWidth.value;
  const maxChipW = availWidth >= 600 ? 184 : 146;
  const map = Object.create(null);
  for (const list of shoppingLists.value) {
    if (!list) continue;
    const categoryOrder = getCategoryOrderForList(list.id, localStorage, list);
    const theme = getStoreTheme(list.name, list.store_preset);
    const rawPreview = getCardOpenPreviewItems(list, categoryOrder, 6);
    const fittedPreview = computeFittingPreviewItems(rawPreview.items, rawPreview.totalOpen, availWidth, {
      maxItems: 6,
      maxRows: 2,
      gapPx: 6,
      maxChipWidth: maxChipW,
      measureTextWidthFn: measurePreviewLabelWidth
    });
    map[list.id] = {
      theme,
      monogram: getStoreMonogramMeta(list.name, list.store_preset),
      participants: getCardParticipants(list, user, 3),
      preview: fittedPreview
    };
  }
  return map;
});

const loadUserProfile = async () => {
  try {
    const token = localStorage.getItem('token');
    const response = await fetch(apiUrl('/api/users/me'), { headers: { 'Authorization': `Bearer ${token}` } });
    if (!response.ok) throw new Error('Fehler beim Laden des Profils');
    const user = await response.json();
    currentUser.value = user;
    try {
      localStorage.setItem('user', JSON.stringify(user));
      localStorage.setItem('cachedUser', JSON.stringify(user));
    } catch (e) {}
    window.dispatchEvent(new CustomEvent('ks-auth-changed'));
    refreshInbox();
    syncPaybackState(token);
  } catch (error) {
    console.error(error);
  }
};

const handleDashboardShortcutQuery = () => {
  const q = router.currentRoute.value.query || {};
  if (q.shortcut === 'recipe') {
    openRecipeImportModal();
    router.replace({ path: '/' });
  } else if (q.shortcutNotice) {
    infoToastMessageSafe(String(q.shortcutNotice));
    router.replace({ path: '/' });
  }
};

const infoToastMessageSafe = (msg) => {
  successMessage.value = msg;
  setTimeout(() => {
    if (successMessage.value === msg) successMessage.value = '';
  }, 4000);
};

onMounted(() => {
  loadLists();
  loadInvitations();
  loadUserProfile();
  syncTemplates();
  handlePendingJoinCode();
  handleDashboardShortcutQuery();
  watch(() => router.currentRoute.value.query, () => {
    handlePendingJoinCode();
    handleDashboardShortcutQuery();
  });
  window.addEventListener('ks-pending-invite', handlePendingJoinCode);
  window.addEventListener('ks-pending-recipe-import', checkPendingRecipeImport);
  window.addEventListener('ks-realtime-event', handleRealtimeEvent);
  window.addEventListener('ks-realtime-reconnected', scheduleFullReconcile);
  window.addEventListener('online', updateOnlineStatus);
  window.addEventListener('offline', updateOnlineStatus);
  window.addEventListener('resize', updatePreviewContainerWidth);
  document.addEventListener('visibilitychange', handleVisibilityRestore);
  nextTick(() => {
    updatePreviewContainerWidth();
    if (typeof ResizeObserver !== 'undefined' && listStackRef.value) {
      listStackResizeObserver = new ResizeObserver(() => updatePreviewContainerWidth());
      listStackResizeObserver.observe(listStackRef.value);
    }
  });
  try {
    appStateListenerHandle = CapApp.addListener('appStateChange', ({ isActive }) => {
      if (isActive) {
        scheduleFullReconcile(80);
      }
    });
  } catch {}
});

onUnmounted(() => {
  cleanupRealtimeListeners();
  window.removeEventListener('ks-pending-invite', handlePendingJoinCode);
  window.removeEventListener('ks-pending-recipe-import', checkPendingRecipeImport);
  window.removeEventListener('ks-realtime-event', handleRealtimeEvent);
  window.removeEventListener('ks-realtime-reconnected', scheduleFullReconcile);
  window.removeEventListener('online', updateOnlineStatus);
  window.removeEventListener('offline', updateOnlineStatus);
  window.removeEventListener('resize', updatePreviewContainerWidth);
  document.removeEventListener('visibilitychange', handleVisibilityRestore);
  if (listStackResizeObserver) {
    listStackResizeObserver.disconnect();
    listStackResizeObserver = null;
  }
});
</script>

<template>
  <div class="page-shell dashboard-pass-page" @click="closeActionSheet">
    <CulinaryBackdrop variant="dashboard" accent="#38bdf8" secondary-accent="#f59e0b" />

    <header class="page-topbar" style="justify-content: space-between;">
      <div style="display: flex; align-items: center; gap: 8px;">
        <img src="/kaufsync-logo.png" alt="Kaufpilot Logo" style="height: 48px; object-fit: contain;" />
        <h1 style="margin: 0; font-size: 22px;">Meine Listen</h1>
      </div>
      <div style="display: flex; align-items: center; gap: 8px;">
        <SyncStatusBadge />
        <button class="ks-icon-btn profile-btn" @click.stop="goToProfile" aria-label="Profil">
          <div v-if="currentUser" class="member-avatar creator" style="width: 32px; height: 32px; font-size: 14px;">
            {{ getInitial(currentUser.display_name) }}
          </div>
          <svg v-else viewBox="0 0 24 24"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm0 4c1.93 0 3.5 1.57 3.5 3.5S13.93 13 12 13s-3.5-1.57-3.5-3.5S10.07 6 12 6zm0 14c-2.03 0-4.43-.82-6.14-2.88C7.55 15.8 9.68 15 12 15s4.45.8 6.14 2.12C16.43 19.18 14.03 20 12 20z"/></svg>
          <span v-if="totalBadgeCount > 0" class="profile-avatar-badge" aria-label="Ungelesene Mitteilungen">
            {{ formattedBadgeCount }}
          </span>
        </button>
      </div>
    </header>

    <!-- Einladungen anzeigen -->
    <div v-if="invitations.length > 0" class="invitations-section">
      <h3 class="section-title">Einladungen</h3>
      <div class="list-stack">
        <div v-for="invite in invitations" :key="invite.id" class="page-panel list-card invite-card">
          <div class="card-leading">
            <div class="card-icon-circle secondary-icon">
              <svg viewBox="0 0 24 24"><path d="M22 6c0-1.1-.9-2-2-2H4c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V6zm-2 0l-8 5-8-5h16zm0 12H4V8l8 5 8-5v10z"/></svg>
            </div>
            <div class="invite-info">
              <span class="card-title">{{ invite.list_name }}</span>
              <span class="invite-sender">von {{ invite.inviter_name }}</span>
            </div>
          </div>
          <div class="invite-actions">
            <button class="ks-icon-btn action-btn accept" @click.stop="respondToInvitation(invite.id, 'accept')" aria-label="Annehmen">
              <svg viewBox="0 0 24 24"><path d="M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z"/></svg>
            </button>
            <button class="ks-icon-btn action-btn decline" @click.stop="respondToInvitation(invite.id, 'decline')" aria-label="Ablehnen">
              <svg viewBox="0 0 24 24"><path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></svg>
            </button>
          </div>
        </div>
      </div>
    </div>

    <h3 v-if="invitations.length > 0 && shoppingLists.length > 0" class="section-title mt-4">Meine Listen</h3>

    <div ref="listStackRef" class="list-stack">
      <button
        type="button"
        v-for="list in sortedShoppingLists" :key="list.id"
        class="market-card-m market-pass-card"
        :class="{ 'is-context-elevated': marketContextMenu.open && marketContextMenu.list?.id === list.id }"
        :style="{
          '--card-accent': (cardMetaByListId[list.id]?.theme || getStoreTheme(list.name, list.store_preset)).accentColor,
          '--card-secondary': (cardMetaByListId[list.id]?.theme || getStoreTheme(list.name, list.store_preset)).secondaryAccentColor,
          '--card-tint': (cardMetaByListId[list.id]?.theme || getStoreTheme(list.name, list.store_preset)).surfaceTint
        }"
        @click="handleMarketCardClick(list)"
        @mousedown="startMarketPress(list, $event)"
        @touchstart="startMarketPress(list, $event)"
        @mouseup="cancelMarketPress"
        @mouseleave="cancelMarketPress"
        @touchend="cancelMarketPress"
        @touchmove="handleMarketPressMove($event)"
        @contextmenu.prevent="openOptions(list, $event)"
      >
        <MarketCardMotifs :name="list.name" :store-key="list.store_preset || ''" />

        <div class="market-pass-top">
          <StoreLogo :name="list.name" :store-key="list.store_preset || ''" :size="46" />

          <div class="market-card-main">
            <div class="market-card-title-row">
              <span class="market-card-title">{{ list.name }}</span>
            </div>
            <div class="market-card-sub-row">
              <span class="market-item-count">{{ getActiveCount(list) }} Artikel</span>
              <span v-if="list.active_shoppers?.length" class="market-shopper-pill">
                <span class="market-shopper-dot" aria-hidden="true"></span>
                <span>{{ formatActiveShoppersLabel(list.active_shoppers) }}</span>
              </span>
            </div>
          </div>

          <div class="market-card-right">
            <span
              v-if="(requestsByListId[list.id]?.length || 0) > 0"
              class="banner-request-badge"
              role="button"
              tabindex="0"
              @click.stop="openMarketShareSheet(list)"
              @mousedown.stop
              @touchstart.stop
            >
              <span class="banner-request-dot"></span>
              <span>{{ requestsByListId[list.id].length }} {{ requestsByListId[list.id].length === 1 ? 'Anfrage' : 'Anfragen' }}</span>
            </span>

            <div
              class="pass-avatar-stack"
              v-if="cardMetaByListId[list.id]?.participants?.totalCount > 0"
            >
              <span
                v-for="person in cardMetaByListId[list.id].participants.visible"
                :key="person.key"
                :class="['pass-avatar', { 'is-creator': person.isCreator }]"
                :title="person.displayName"
              >
                {{ person.initial }}
              </span>
              <span
                v-if="cardMetaByListId[list.id].participants.overflowCount > 0"
                class="pass-avatar pass-avatar--overflow"
                :title="`${cardMetaByListId[list.id].participants.totalCount} Mitglieder`"
              >
                +{{ cardMetaByListId[list.id].participants.overflowCount }}
              </span>
            </div>

            <div
              class="options-trigger market-options-btn"
              role="button"
              tabindex="0"
              aria-label="Listenoptionen öffnen"
              @click.stop="openOptions(list, $event)"
            >
              <svg viewBox="0 0 24 24" width="20" height="20" fill="#cbd5e1"><path d="M12 8c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zm0 2c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2zm0 6c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2z"/></svg>
            </div>
          </div>
        </div>

        <div class="market-pass-divider" aria-hidden="true"></div>

        <div class="market-pass-preview">
          <template v-if="cardMetaByListId[list.id]?.preview?.totalOpen > 0">
            <span
              v-for="item in cardMetaByListId[list.id].preview.items"
              :key="item.id || item.name"
              :class="['pass-preview-chip', { 'is-unavailable': item.isUnavailable }]"
            >
              <CategoryIcon :name="item.name" :category="item.category" :size="15" />
              <span class="pass-preview-chip-name">{{ item.name }}</span>
            </span>
            <span
              v-if="cardMetaByListId[list.id].preview.overflowCount > 0"
              class="pass-preview-more"
            >
              +{{ cardMetaByListId[list.id].preview.overflowCount }}
            </span>
          </template>
          <span v-else class="pass-preview-empty">
            <svg viewBox="0 0 24 24" width="15" height="15" fill="currentColor" aria-hidden="true">
              <path d="M9.55 17.3 4.8 12.55l1.4-1.4 3.35 3.35 7.25-7.25 1.4 1.4-8.65 8.65Z"/>
            </svg>
            <span>Alles erledigt</span>
          </span>
        </div>
      </button>
    </div>

    <div v-if="shoppingLists.length === 0" class="empty-state">
      <p>Noch keine Listen vorhanden</p>
    </div>

    <div class="ks-fab-bar">
      <div class="fab-cluster">
        <button class="ks-fab" @click="openModal('create')">
          <svg viewBox="0 0 24 24"><path d="M11 19v-6H5v-2h6V5h2v6h6v2h-6v6Z"/></svg>
          <span>Neue Liste</span>
        </button>
        <button class="ks-fab ks-fab-recipe" @click="openRecipeImportModal" title="Artikel aus Rezept importieren">
          <svg viewBox="0 0 24 24" fill="currentColor">
            <path d="M12 3a5.5 5.5 0 0 0-4.7 2.65A4.5 4.5 0 0 0 3 10c0 2.16 1.5 3.96 3.5 4.38V18a2 2 0 0 0 2 2h7a2 2 0 0 0 2-2v-3.62c2-.42 3.5-2.22 3.5-4.38a4.5 4.5 0 0 0-4.3-4.35A5.5 5.5 0 0 0 12 3zm0 2c1.9 0 3.5 1.28 4 3a1 1 0 0 0 .9.73 2.5 2.5 0 0 1 2.1 2.27c0 1.38-1.12 2.5-2.5 2.5a1 1 0 0 0-1 1v4.5a.5.5 0 0 1-.5.5h-6a.5.5 0 0 1-.5-.5V14.5a1 1 0 0 0-1-1C6.12 13.5 5 12.38 5 11a2.5 2.5 0 0 1 2.1-2.27 1 1 0 0 0 .9-.73 3.5 3.5 0 0 1 4-3zM8.5 20v1a1 1 0 0 0 1 1h5a1 1 0 0 0 1-1v-1h-7z"/>
          </svg>
          <span>Rezept importieren</span>
        </button>
      </div>
    </div>

    <transition name="scrim-fade">
      <div v-if="showOptionsSheet || activeModal === 'create'" class="ks-sheet-scrim" @click="if (!isCreatingList && !isDeletingList) { closeActionSheet(); closeModal(); }"></div>
    </transition>

    <!-- LIST OPTIONS SHEET -->
    <transition name="sheet-slide">
      <div v-if="showOptionsSheet" class="ks-sheet" :style="optionsDrag.sheetStyle" @click.stop>
        <div class="ks-sheet__handle" @touchstart="optionsDrag.onTouchStart" @touchmove="optionsDrag.onTouchMove" @touchend="optionsDrag.onTouchEnd"></div>
        <div class="modal-top-header" style="padding: 0 4px 16px;">
          <div style="width: 44px; flex-shrink: 0;"></div>
          <div class="modal-top-title-wrap" style="text-align: center;">
            <h3 style="margin: 0; font-size: 19px; font-weight: 700; color: var(--ks-text);">{{ selectedListForOptions?.name }}</h3>
            <p style="margin: 4px 0 0; font-size: 13px; color: #cbd5e1;">Wähle eine Aktion für diese Liste</p>
          </div>
          <button class="modal-close-icon-btn" @click="closeActionSheet" aria-label="Schließen">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">
              <path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/>
            </svg>
          </button>
        </div>

        <div v-if="!isOnline" class="ks-offline-notice">
          <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-2h2v2zm0-4h-2V7h2v6z"/></svg>
          <span>Du bist offline. Das Löschen von Listen erfordert eine aktive Internetverbindung.</span>
        </div>

        <div style="display: flex; flex-direction: column; gap: 12px; margin-top: 8px;">
          <button class="ks-btn-pill-danger full-width" :disabled="!isOnline || isDeletingList" style="width: 100%; display: flex; align-items: center; justify-content: center; gap: 8px;" @click="requestDeleteMarket(selectedListForOptions); closeActionSheet();">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="M6 19c0 1.1.9 2 2 2h8c1.1 0 2-.9 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z"/></svg>
            Liste löschen / verlassen
          </button>
          <button class="ks-btn-pill-secondary full-width" style="width: 100%;" @click="closeActionSheet">Abbrechen</button>
        </div>
      </div>
    </transition>

    <!-- CREATE LIST BOTTOM SHEET -->
    <transition name="sheet-slide">
      <div v-if="activeModal === 'create'" class="ks-sheet ks-sheet--create" :style="createSheetStyle" @click.stop>
        <div class="ks-sheet__handle" @touchstart="createModalDrag.onTouchStart" @touchmove="createModalDrag.onTouchMove" @touchend="createModalDrag.onTouchEnd"></div>
        
        <div class="modal-top-header" style="padding: 0 4px 16px;">
          <div class="modal-badge-icon">
            <svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor">
              <path d="M19 13h-6v6h-2v-6H5v-2h6V5h2v6h6v2z"/>
            </svg>
          </div>
          <div class="modal-top-title-wrap">
            <h2 class="modern-modal-title">Neue Einkaufsliste</h2>
            <p class="modern-modal-subtitle">Wähle deinen Markt oder gib einen Namen ein</p>
          </div>
          <button class="modal-close-icon-btn" :disabled="isCreatingList" @click="closeModal" aria-label="Schließen">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">
              <path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/>
            </svg>
          </button>
        </div>

        <div v-if="!isOnline" class="ks-offline-notice">
          <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-2h2v2zm0-4h-2V7h2v6z"/></svg>
          <span>Du bist offline. Das Erstellen neuer Listen erfordert eine aktive Internetverbindung.</span>
        </div>
        
        <div class="preset-grid" style="margin-bottom: 20px;">
          <button
            v-for="store in predefinedStores"
            :key="store.storeKey"
            class="preset-btn"
            :class="{ 'active': resolveStoreThemeKey(newListName) === store.storeKey }"
            :style="{ '--preset-accent': store.accentColor }"
            :disabled="!isOnline || isCreatingList"
            @click="selectPreset(store)"
          >
            <div class="store-svg-container">
              <StoreLogo :name="store.name" :store-key="store.storeKey" :size="40" />
            </div>
            <span>{{ store.name }}</span>
          </button>
        </div>

        <div class="ks-field" style="margin-bottom: 24px;">
          <input v-model="newListName" type="text" placeholder=" " :disabled="!isOnline || isCreatingList" @keyup.enter="createNewList" />
          <label>Name der Einkaufsliste</label>
        </div>
        <div style="display: flex; gap: 12px; margin-top: auto; padding-top: 8px;">
          <button class="ks-btn-pill-secondary" style="flex: 1;" :disabled="isCreatingList" @click="closeModal">Abbrechen</button>
          <button class="ks-btn-pill-primary" style="flex: 1;" :disabled="!newListName.trim() || !isOnline || isCreatingList" @click="createNewList">{{ isCreatingList ? 'Wird erstellt…' : 'Liste erstellen' }}</button>
        </div>
      </div>
    </transition>

    <!-- MODAL FÜR REZEPT IMPORT (ERST ARTIKEL, DANN ZIEL-LISTE WÄHLEN) -->
    <RecipeImportModal
      :is-open="showRecipeModal"
      :initial-url="pendingRecipeUrl"
      :shopping-lists="shoppingLists"
      @close="showRecipeModal = false; pendingRecipeUrl = '';"
      @imported="handleRecipeImported"
      @list-created="handleNewListCreatedFromRecipe"
    />

    <!-- 4-ACTION FLOATING MARKET CONTEXT MENU -->
    <transition name="scrim-fade">
      <div
        v-if="marketContextMenu.open"
        class="floating-context-scrim"
        @click="closeMarketContextMenu"
      ></div>
    </transition>

    <transition name="menu-pop">
      <div
        v-if="marketContextMenu.open && marketContextMenu.list"
        class="market-floating-menu"
        :style="{ top: marketContextMenu.top + 'px', left: marketContextMenu.left + 'px' }"
        @click.stop
      >
        <div class="market-menu-header">
          <StoreLogo :name="marketContextMenu.list.name" :store-key="marketContextMenu.list.store_preset || ''" :size="24" />
          <span class="market-menu-title">{{ marketContextMenu.list.name }}</span>
        </div>

        <button
          v-if="isSharedList(marketContextMenu.list, currentUser?.id)"
          type="button"
          class="market-menu-item"
          @click="notifyShoppingStartedForMarket(marketContextMenu.list)"
        >
          <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
            <path d="M12 22c1.1 0 2-.9 2-2h-4c0 1.1.9 2 2 2zm6-6v-5c0-3.07-1.63-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.64 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2z"/>
          </svg>
          <span>„Ich gehe einkaufen!“</span>
        </button>

        <button type="button" class="market-menu-item" @click="openMarketShareSheet(marketContextMenu.list)">
          <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
            <path d="M18 16.08c-.76 0-1.44.3-1.96.77L8.91 12.7c.05-.23.09-.46.09-.7s-.04-.47-.09-.7l7.05-4.11c.54.5 1.25.81 2.04.81 1.66 0 3-1.34 3-3s-1.34-3-3-3-3 1.34-3 3c0 .24.04.47.09.7L8.04 9.81C7.5 9.31 6.79 9 6 9c-1.66 0-3 1.34-3 3s1.34 3 3 3c.79 0 1.5-.31 2.04-.81l7.12 4.16c-.05.21-.08.43-.08.65 0 1.61 1.31 2.92 2.92 2.92 1.61 0 2.92-1.31 2.92-2.92s-1.31-2.92-2.92-2.92z"/>
          </svg>
          <span>Liste teilen</span>
        </button>

        <button type="button" class="market-menu-item" @click="openMarketSortSheet(marketContextMenu.list)">
          <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
            <path d="M3 18h6v-2H3v2zM3 6v2h18V6H3zm0 7h12v-2H3v2z"/>
          </svg>
          <span>Marktsortierung ändern</span>
        </button>

        <div class="market-menu-divider"></div>

        <button type="button" class="market-menu-item market-menu-item--danger" @click="requestDeleteMarket(marketContextMenu.list)">
          <UiIcon name="ui-loeschen" :size="18" color="#f87171" />
          <span>Liste löschen</span>
        </button>
      </div>
    </transition>

    <!-- INVITATION CONFIRMATION MODAL -->
    <InviteConfirmModal
      :is-open="showInviteConfirmModal"
      :invite-code="pendingInviteCode"
      @close="closeInviteModal"
      @open-list="openInvitedList"
    />

    <!-- MANDATORY DELETE CONFIRMATION DIALOG -->
    <ConfirmModal
      :show="showDeleteMarketConfirm"
      :is-open="showDeleteMarketConfirm"
      :title="isDeletingList ? `Lösche „${pendingDeleteMarket?.name || ''}“…` : `„${pendingDeleteMarket?.name || ''}“ wirklich löschen?`"
      message="Die Liste und alle darin enthaltenen offenen Artikel werden unwiderruflich entfernt."
      :confirm-text="isDeletingList ? 'Wird gelöscht…' : 'Endgültig löschen'"
      cancel-text="Abbrechen"
      :is-destructive="true"
      @confirm="confirmDeleteMarket"
      @cancel="if (!isDeletingList) { showDeleteMarketConfirm = false; pendingDeleteMarket = null; }"
    />

    <!-- MARKET SHARE SHEET -->
    <transition name="scrim-fade">
      <div v-if="showMarketShareSheet || showMarketSortSheet" class="ks-sheet-scrim" @click="showMarketShareSheet = false; showMarketSortSheet = false;"></div>
    </transition>

    <transition name="sheet-slide">
      <div v-if="showMarketShareSheet && shareTargetMarket" class="ks-sheet" :style="marketShareDrag.sheetStyle" @click.stop>
        <div class="ks-sheet-drag-header" @touchstart="marketShareDrag.onTouchStart" @touchmove="marketShareDrag.onTouchMove" @touchend="marketShareDrag.onTouchEnd" style="touch-action: none; cursor: grab;">
          <div class="ks-sheet__handle"></div>
          <div class="ks-sheet-header-row">
            <div class="ks-sheet-header-titles">
              <h3 class="ks-sheet-title">Liste teilen</h3>
              <p class="ks-sheet-subtitle">{{ shareTargetMarket.name }}</p>
            </div>
            <button type="button" class="ks-sheet-close-btn" @click="showMarketShareSheet = false" aria-label="Schließen">
              <UiIcon name="ui-schliessen" :size="18" color="#cbd5e1" />
            </button>
          </div>
        </div>

        <div class="market-share-body">
          <!-- 1. OFFENE ANFRAGEN (In-Context Concept C) -->
          <div v-if="isShareTargetOwner && pendingRequestsForShareMarket.length > 0" class="share-requests-box">
            <div class="share-section-kicker">OFFENE ANFRAGEN</div>
            <div
              v-for="req in pendingRequestsForShareMarket"
              :key="req.id"
              class="share-request-row"
            >
              <div class="share-contact-left">
                <span class="share-contact-avatar">{{ getInitial(req.display_name) }}</span>
                <div class="share-contact-meta">
                  <span class="share-contact-name">{{ req.display_name }}</span>
                  <span v-if="req.created_at" class="share-contact-sub">{{ formatRelativeTime(req.created_at) }}</span>
                </div>
              </div>
              <div class="share-request-btns">
                <button
                  type="button"
                  class="share-btn-approve"
                  :disabled="!isOnline || isShareActionBusy(req.id)"
                  @click="handleShareJoinRequest(req, 'approve')"
                >
                  {{ getShareActionLabel(req.id, 'approve', 'Freigeben') }}
                </button>
                <button
                  type="button"
                  class="share-btn-reject"
                  :disabled="!isOnline || isShareActionBusy(req.id)"
                  @click="handleShareJoinRequest(req, 'reject')"
                >
                  {{ getShareActionLabel(req.id, 'reject', 'Ablehnen') }}
                </button>
              </div>
            </div>
          </div>

          <!-- 2. BEKANNTE KONTAKTE (1-Tap Household Sharing) -->
          <div v-if="isShareTargetOwner && knownContacts.length > 0" class="share-contacts-box">
            <div class="share-section-kicker">BEKANNTE KONTAKTE</div>
            <div
              v-for="contact in knownContacts"
              :key="contact.id"
              class="share-contact-row"
            >
              <div class="share-contact-left">
                <span class="share-contact-avatar">{{ getInitial(contact.display_name) }}</span>
                <span class="share-contact-name">{{ contact.display_name }}</span>
              </div>
              <span v-if="isContactMemberOfShareTarget(contact.id)" class="share-member-done-badge">
                Mitglied ✓
              </span>
              <button
                v-else
                type="button"
                class="share-btn-grant"
                :disabled="!isOnline || isShareActionBusy(contact.id)"
                @click="grantKnownContact(contact)"
              >
                {{ getShareActionLabel(contact.id, 'grant', '+ Freigeben') }}
              </button>
            </div>
          </div>

          <!-- 3. LINK-SHARING CONTROLS -->
          <div class="market-share-row">
            <button type="button" class="ks-btn-pill-primary market-share-main-btn" :disabled="!isOnline || isSharingMarketLink" @click="shareMarketJoinLink">
              {{ isSharingMarketLink ? 'Wird geteilt…' : 'Einladungs-Link teilen' }}
            </button>
            <button type="button" class="market-copy-icon-btn" @click="copyMarketJoinLinkOnly" aria-label="Einladungs-Link kopieren" title="Link kopieren">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M16 1H4c-1.1 0-2 .9-2 2v14h2V3h12V1zm3 4H8c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h11c1.1 0 2-.9 2-2V7c0-1.1-.9-2-2-2zm0 16H8V7h11v14z"/></svg>
            </button>
          </div>

          <div v-if="isShareTargetOwner" class="market-readonly-card">
            <div class="market-readonly-row">
              <div>
                <div class="market-readonly-title">Nur-Lesen Link</div>
                <div class="market-readonly-sub">Ohne Login im Browser abhaken</div>
              </div>
              <label class="ks-switch">
                <input
                  type="checkbox"
                  :checked="!!shareTargetMarket.readonly_enabled"
                  :disabled="isTogglingMarketReadonly || !isOnline"
                  @change="toggleMarketReadonly"
                />
                <span class="ks-switch-slider"></span>
              </label>
            </div>
            <div v-if="shareTargetMarket.readonly_enabled && shareTargetMarket.readonly_token" class="market-share-row" style="margin-top: 10px;">
              <button type="button" class="ks-btn-pill-secondary market-share-main-btn" @click="shareMarketReadonlyLink">
                Nur-Lesen Link teilen
              </button>
              <button type="button" class="market-copy-icon-btn" @click="copyMarketReadonlyLinkOnly" aria-label="Nur-Lesen Link kopieren" title="Link kopieren">
                <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M16 1H4c-1.1 0-2 .9-2 2v14h2V3h12V1zm3 4H8c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h11c1.1 0 2-.9 2-2V7c0-1.1-.9-2-2-2zm0 16H8V7h11v14z"/></svg>
              </button>
            </div>
          </div>

          <!-- 4. MITGLIEDER -->
          <div v-if="shareTargetMarket.creator || (shareTargetMarket.members && shareTargetMarket.members.length > 0)" class="market-members-card">
            <div class="market-members-title">MITGLIEDER</div>
            <div class="market-members-chips">
              <span v-if="shareTargetMarket.creator" class="market-member-chip is-owner">
                {{ shareTargetMarket.creator.display_name }} (Besitzer)
              </span>
              <span v-for="m in (shareTargetMarket.members || [])" :key="m.id" class="market-member-chip">
                {{ m.display_name }}
              </span>
            </div>
          </div>
        </div>
      </div>
    </transition>

    <!-- MARKET AISLE-ORDER SORT SHEET -->
    <transition name="sheet-slide">
      <div v-if="showMarketSortSheet && sortTargetMarket" class="ks-sheet ks-sheet--sort" :style="marketSortDrag.sheetStyle" @click.stop>
        <div class="ks-sheet-drag-header ks-sheet--sort-header" @touchstart="marketSortDrag.onTouchStart" @touchmove="marketSortDrag.onTouchMove" @touchend="marketSortDrag.onTouchEnd" style="touch-action: none; cursor: grab;">
          <div class="ks-sheet__handle"></div>
          <div class="ks-sheet-header-row">
            <div class="ks-sheet-header-titles">
              <h3 class="ks-sheet-title">Markt-Laufweg</h3>
              <p class="ks-sheet-subtitle">{{ sortTargetMarket.name }}</p>
            </div>
            <button type="button" class="ks-sheet-close-btn" @click="showMarketSortSheet = false" aria-label="Schließen">
              <UiIcon name="ui-schliessen" :size="18" color="#cbd5e1" />
            </button>
          </div>
        </div>

        <div class="market-template-bar">
          <label for="dashboard-store-template-select" class="market-template-label">Markt-Vorlage anwenden</label>
          <select
            id="dashboard-store-template-select"
            v-model="selectedMarketTemplate"
            class="market-template-select"
            @change="applyMarketStoreTemplate"
          >
            <option v-for="opt in STORE_TEMPLATE_OPTIONS" :key="opt.id" :value="opt.id">
              {{ opt.label }}
            </option>
          </select>
        </div>

        <div ref="marketSortListRef" class="market-sort-list">
          <div v-for="(catName, idx) in marketCategoryOrder" :key="catName" class="market-sort-item">
            <div class="market-sort-left">
              <span class="market-sort-dot" :style="{ backgroundColor: getMarketCategoryDef(catName).color }"></span>
              <span class="market-sort-name">{{ catName }}</span>
            </div>
            <div class="market-sort-right">
              <button type="button" class="market-sort-arrow" :disabled="idx === 0" @click="moveMarketCategory(idx, -1)" aria-label="Nach oben">▲</button>
              <button type="button" class="market-sort-arrow" :disabled="idx === marketCategoryOrder.length - 1" @click="moveMarketCategory(idx, 1)" aria-label="Nach unten">▼</button>
              <span class="drag-handle" aria-hidden="true">⋮⋮</span>
            </div>
          </div>
        </div>

        <div class="market-sort-footer">
          <button type="button" class="ks-btn-pill-primary full-width" @click="showMarketSortSheet = false">Fertig</button>
          <button type="button" class="ks-btn-pill-secondary full-width" style="margin-top: 8px; color: #fca5a5;" @click="resetMarketCategoryOrder">
            Auf Markt-Standard zurücksetzen
          </button>
        </div>
      </div>
    </transition>

  </div>
</template>

<style scoped>
.dashboard-pass-page {
  --ks-page-width: 1320px;
  padding-inline: 14px;
}

@media (max-width: 640px) {
  .dashboard-pass-page {
    padding-inline: 6px;
  }

  .dashboard-pass-page .page-topbar {
    padding-inline: 10px;
  }

  .dashboard-pass-page .ks-fab-bar {
    left: 6px;
    right: 6px;
  }
}

.list-stack {
  display: flex;
  flex-direction: column;
  gap: 13px;
  width: 100%;
}

.list-card {
  padding: 16px; display: flex; align-items: center; justify-content: space-between;
  cursor: pointer; text-align: left; transition: filter 0.15s; border-radius: 16px; position: relative;
}
.list-card:hover { filter: brightness(1.1); }

/* Variant 6 Opaque Store-Themed Market Overview Cards */
.market-card-m {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 11px;
  min-height: 112px;
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
  overflow: hidden;
  padding: 14px 14px 13px 15px;
  border-radius: 20px;
  background:
    linear-gradient(
      135deg,
      color-mix(in srgb, var(--card-accent, #38bdf8) 12%, #111a2c) 0%,
      #0f172a 54%,
      color-mix(in srgb, var(--card-secondary, #f59e0b) 7%, #101829) 100%
    );
  border: 1.5px solid color-mix(in srgb, var(--card-accent, #38bdf8) 68%, #334155);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.09),
    0 0 0 1px color-mix(in srgb, var(--card-accent, #38bdf8) 14%, transparent),
    0 10px 26px rgba(2, 6, 23, 0.54);
  color: #f8fafc;
  text-align: left;
  cursor: pointer;
  user-select: none;
  -webkit-user-select: none;
  -webkit-touch-callout: none;
  transition: transform 0.12s ease, border-color 0.15s ease, box-shadow 0.15s ease;
}

.market-card-m:hover {
  border-color: var(--card-accent, #38bdf8);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.12),
    0 0 0 1px color-mix(in srgb, var(--card-accent, #38bdf8) 26%, transparent),
    0 12px 30px rgba(2, 6, 23, 0.62);
}

.market-card-m:active {
  transform: scale(0.992);
}

.market-card-m.is-context-elevated {
  position: relative;
  z-index: 65;
  transform: scale(1.012);
  box-shadow: 0 14px 36px rgba(0, 0, 0, 0.7);
}

.market-pass-top {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: flex-start;
  gap: 12px;
  width: 100%;
  min-width: 0;
}

.market-card-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding-top: 2px;
}

.market-card-title-row {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
}

.market-card-title {
  font-size: 17px;
  font-weight: 700;
  letter-spacing: -0.01em;
  color: #f8fafc;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.market-card-sub-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.market-item-count {
  font-size: 13px;
  font-weight: 600;
  color: #94a3b8;
}

.market-shopper-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  color: #7dd3fc;
  background: rgba(14, 165, 233, 0.14);
  border: 1px solid rgba(56, 189, 248, 0.3);
}

.market-shopper-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  background: #38bdf8;
}

.market-card-right {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
  margin-left: auto;
}

.pass-avatar-stack {
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
}

.pass-avatar {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: rgba(51, 65, 85, 0.95);
  color: #e2e8f0;
  font-size: 10.5px;
  font-weight: 800;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1.5px solid rgba(15, 23, 42, 0.95);
  margin-left: -5px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.35);
}

.pass-avatar:first-child {
  margin-left: 0;
}

.pass-avatar.is-creator {
  background: var(--ks-primary, #38bdf8);
  color: var(--ks-on-primary, #042f49);
}

.pass-avatar--overflow {
  width: auto;
  min-width: 22px;
  padding: 0 5px;
  border-radius: 9999px;
  background: rgba(30, 41, 59, 0.95);
  color: #cbd5e1;
  font-size: 10px;
}

.market-options-btn {
  width: 44px;
  height: 44px;
  margin: -7px -8px -7px 0;
  border-radius: 12px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.market-pass-divider {
  position: relative;
  z-index: 1;
  height: 1px;
  width: 100%;
  background: linear-gradient(
    90deg,
    color-mix(in srgb, var(--card-accent, #38bdf8) 28%, rgba(148, 163, 184, 0.14)) 0%,
    rgba(148, 163, 184, 0.08) 100%
  );
}

.market-pass-preview {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  min-height: 26px;
  width: 100%;
}

.pass-preview-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  max-width: min(148px, 46%);
  min-width: 0;
  padding: 4px 9px 4px 6px;
  border-radius: 9999px;
  background: #1a2539;
  border: 1px solid rgba(148, 163, 184, 0.22);
  color: #e2e8f0;
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.2;
}

@media (min-width: 641px) {
  .pass-preview-chip {
    max-width: 184px;
  }
}

.pass-preview-chip.is-unavailable {
  border-color: rgba(245, 158, 11, 0.45);
  background: #272017;
  color: #fde68a;
}

.pass-preview-chip-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pass-preview-more {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 4px 9px;
  border-radius: 9999px;
  background: color-mix(in srgb, var(--card-accent, #38bdf8) 22%, #192438);
  border: 1px solid color-mix(in srgb, var(--card-accent, #38bdf8) 45%, #334155);
  color: #f8fafc;
  font-size: 11.5px;
  font-weight: 700;
  flex-shrink: 0;
}

.pass-preview-empty {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: #94a3b8;
  font-size: 12.5px;
  font-weight: 600;
}

.item-count-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: rgba(0, 0, 0, 0.6);
  color: #fff;
  border-radius: 20px;
  padding: 4px 12px;
  font-size: 13px;
  font-weight: 500;
  backdrop-filter: blur(4px);
  width: max-content;
  min-width: 68px;
  font-variant-numeric: tabular-nums;
  border: 1px solid rgba(255, 255, 255, 0.2);
}

.banner-options {
  align-self: flex-start;
  background: rgba(0,0,0,0.3);
  backdrop-filter: blur(4px);
  margin: 0;
}
.banner-options:hover { background: rgba(0,0,0,0.5); }


.card-leading { display: flex; align-items: center; gap: 16px; min-width: 0; }

.card-icon-circle {
  width: 42px; height: 42px; border-radius: 50%;
  background: var(--ks-surface-3); color: var(--ks-primary);
  display: flex; align-items: center; justify-content: center; flex-shrink: 0;
  overflow: hidden;
}
.card-icon-circle.has-image { background: #ffffff; border: 1px solid var(--ks-border); }
.card-icon-circle svg { width: 22px; height: 22px; }
.store-logo-img { width: 100%; height: 100%; object-fit: contain; padding: 4px; }

.card-title { font-size: 17px; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.ks-badge {
    position: absolute;
    top: 4px;
    right: 4px;
    background: var(--ks-error, #F44336);
    color: white;
    font-size: 10px;
    font-weight: 700;
    min-width: 16px;
    height: 16px;
    border-radius: 8px;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 0 4px;
}

.profile-btn { padding: 4px; display: flex; align-items: center; justify-content: center; }
.member-indicators { display: flex; align-items: center; min-height: 20px; }
.member-avatar { width: 20px; height: 20px; border-radius: 50%; background: var(--ks-surface-4); color: var(--ks-text); display: flex; align-items: center; justify-content: center; font-size: 10px; font-weight: bold; border: 1.5px solid var(--ks-surface-1); margin-left: -6px; }
.member-avatar:first-child { margin-left: 0; }
.member-avatar.creator { background: var(--ks-primary); color: var(--ks-on-primary); }

.options-trigger {
  padding: 8px; margin: -8px; border-radius: 50%; display: flex; align-items: center; justify-content: center;
}
.options-trigger:hover { background: rgba(255,255,255,0.05); }

/* --- MODAL TOP HEADER --- */
.modal-top-header {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 20px;
}
.modal-badge-icon {
  width: 42px;
  height: 42px;
  border-radius: 12px;
  background: rgba(56, 189, 248, 0.15);
  color: #38bdf8;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.modal-top-title-wrap {
  flex: 1;
  min-width: 0;
}
.modern-modal-title {
  margin: 0;
  font-size: 19px;
  font-weight: 700;
  color: #f8fafc;
}
.modern-modal-subtitle {
  margin: 2px 0 0;
  font-size: 13px;
  color: #cbd5e1;
}
.modal-close-icon-btn {
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid rgba(255, 255, 255, 0.1);
  color: #e2e8f0;
  cursor: pointer;
  width: 44px;
  height: 44px;
  padding: 0;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  transition: all 0.15s ease;
}
.modal-close-icon-btn:hover {
  background: rgba(255, 255, 255, 0.08);
  color: #f8fafc;
}

/* --- SUPERMARKT AUSWAHL MODAL (MODERN 4-SPALTEN GRID) --- */
.preset-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px 8px;
  margin-bottom: 24px;
  overflow: visible; 
  padding: 4px;
}
.preset-grid::-webkit-scrollbar { display: none; }

.preset-btn {
  display: flex; flex-direction: column; align-items: center; gap: 7px;
  background: #131b2c;
  border: 1.5px solid rgba(148, 163, 184, 0.18);
  border-radius: 15px;
  padding: 9px 4px; cursor: pointer; width: 100%;
  transition: transform 0.18s cubic-bezier(0.4, 0, 0.2, 1), border-color 0.18s ease, background-color 0.18s ease, box-shadow 0.18s ease;
}
.preset-btn:hover {
  background: #182238;
  border-color: color-mix(in srgb, var(--preset-accent, #38bdf8) 45%, #334155);
  transform: translateY(-2px);
}
.preset-btn:active {
  transform: scale(0.97);
}
.preset-btn.active {
  background: color-mix(in srgb, var(--preset-accent, #38bdf8) 16%, #131c2e);
  border-color: var(--preset-accent, #38bdf8);
  box-shadow: 0 0 16px color-mix(in srgb, var(--preset-accent, #38bdf8) 32%, transparent);
  transform: scale(1.02);
}

.store-svg-container {
  width: 42px; height: 42px; background: transparent; border-radius: 12px;
  display: flex; align-items: center; justify-content: center;
  transition: transform 0.2s ease;
}
.preset-btn.active .store-svg-container {
  transform: scale(1.07);
}
.store-svg-container img { width: 100%; height: 100%; object-fit: contain; }

.preset-btn span {
  font-size: 11.5px;
  font-weight: 600;
  color: #cbd5e1;
  text-align: center;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 100%;
  padding: 0 2px;
  line-height: 1.2;
}
.preset-btn.active span {
  color: #f8fafc;
  font-weight: 700;
}
/* --------------------------------------- */

.empty-state {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  margin-top: 0;
  padding: 28px 16px;
  color: var(--ks-text-muted);
}

.ks-sheet--create {
  max-height: 88vh;
  max-height: 88dvh;
  display: flex;
  flex-direction: column;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
  overscroll-behavior: contain;
}

.sheet-item {
  width: 100%; background: transparent; border: none; padding: 16px 12px;
  display: flex; align-items: center; gap: 16px; text-align: left;
  color: var(--ks-text); border-radius: 12px; cursor: pointer;
}
.sheet-item:hover { background: rgba(255,255,255,0.06); }

.sheet-icon {
  width: 44px; height: 44px; border-radius: 50%;
  display: flex; align-items: center; justify-content: center; flex-shrink: 0;
}
.sheet-icon svg { width: 24px; height: 24px; fill: currentColor; }
.sheet-icon.primary { background: var(--ks-primary); color: var(--ks-on-primary); }
.sheet-icon.secondary { background: var(--ks-secondary); color: var(--ks-on-secondary); }

.sheet-text { display: flex; flex-direction: column; }
.sheet-title { font-size: 16px; font-weight: 500; }
.code-input { text-transform: uppercase; letter-spacing: 3px; font-weight: 600; }

.section-title { font-size: 18px; font-weight: 600; margin: 16px 0 8px; color: var(--ks-text); }
.mt-4 { margin-top: 16px; }

.invite-card { cursor: default; }
.invite-card:hover { filter: none; }
.secondary-icon { background: var(--ks-secondary-container); color: var(--ks-secondary); }
.invite-info { display: flex; flex-direction: column; }
.invite-sender { font-size: 13px; color: var(--ks-text-muted); }

.invite-actions { display: flex; gap: 8px; }
.action-btn { width: 36px; height: 36px; border-radius: 50%; display: flex; align-items: center; justify-content: center; }
.action-btn.accept { background: var(--ks-primary-container); color: var(--ks-primary); }
.action-btn.decline { background: var(--ks-error-bg); color: var(--ks-error); }
.action-btn:hover { filter: brightness(0.9); }

/* --- FAB CLUSTER & REZEPT IMPORT BUTTON --- */
.fab-cluster {
  display: flex;
  gap: 10px;
  width: min(100%, calc(var(--ks-page-width) - 32px));
  margin: 0 auto;
}

.fab-cluster .ks-fab {
  flex: 1;
  width: auto;
  margin: 0;
  padding: 0 14px;
  font-size: 14px;
  white-space: nowrap;
}

.fab-cluster .ks-fab-recipe {
  background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
  border: 1px solid rgba(245, 158, 11, 0.45);
  box-shadow: 0 10px 25px -4px rgba(0, 0, 0, 0.6), 0 0 14px rgba(245, 158, 11, 0.15);
  color: #f8fafc;
}

.fab-cluster .ks-fab-recipe svg {
  color: #f59e0b;
}

.fab-cluster .ks-fab-recipe:hover {
  border-color: #f59e0b;
  background: linear-gradient(135deg, #334155 0%, #1e293b 100%);
}

.recipe-list-pick-btn {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 12px 14px;
  border-radius: 16px;
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid var(--ks-border);
  cursor: pointer;
  transition: all 0.15s ease;
  text-align: left;
}

.recipe-list-pick-btn:hover,
.recipe-list-pick-btn:active {
  background: rgba(56, 189, 248, 0.08);
  border-color: rgba(56, 189, 248, 0.4);
  transform: translateY(-1px);
}
.floating-context-scrim {
  position: fixed;
  inset: 0;
  background: rgba(6, 10, 19, 0.56);
  z-index: 60;
}

.market-floating-menu {
  position: fixed;
  z-index: 70;
  width: 256px;
  background: #0f172a;
  border: 1px solid rgba(148, 163, 184, 0.22);
  border-radius: 18px;
  padding: 6px;
  box-shadow: 0 18px 44px rgba(0, 0, 0, 0.65);
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.market-menu-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px 6px;
  border-bottom: 1px solid rgba(148, 163, 184, 0.12);
  margin-bottom: 4px;
}

.market-menu-title {
  font-size: 13px;
  font-weight: 700;
  color: #f8fafc;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.market-menu-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 11px 12px;
  border-radius: 12px;
  border: none;
  background: transparent;
  color: #e2e8f0;
  font-size: 14px;
  font-weight: 500;
  text-align: left;
  cursor: pointer;
}

.market-menu-item:active {
  background: rgba(56, 189, 248, 0.14);
}

.market-menu-item--danger {
  color: #f87171;
}

.market-menu-divider {
  height: 1px;
  background: rgba(148, 163, 184, 0.14);
  margin: 4px 6px;
}

.market-share-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.market-readonly-card {
  padding: 14px;
  border-radius: 14px;
  background: rgba(30, 41, 59, 0.72);
  border: 1px solid rgba(148, 163, 184, 0.16);
}

.market-readonly-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.market-readonly-title {
  font-size: 14px;
  font-weight: 600;
  color: #f8fafc;
}

.market-readonly-sub {
  font-size: 12px;
  color: #94a3b8;
}

.ks-sheet--sort {
  max-height: calc(100dvh - max(16px, env(safe-area-inset-top)) - 12px);
  display: flex;
  flex-direction: column;
}

.ks-sheet--sort-header {
  flex-shrink: 0;
}

.market-template-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 6px 0 10px;
  flex-shrink: 0;
}
.market-template-label {
  font-size: 13px;
  font-weight: 600;
  color: #cbd5e1;
  white-space: nowrap;
}
.market-template-select {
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

.market-sort-list {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  -webkit-overflow-scrolling: touch;
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 4px 0 8px;
}

.market-sort-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 12px;
  background: rgba(30, 41, 59, 0.72);
  border: 1px solid rgba(148, 163, 184, 0.12);
  touch-action: pan-y;
}

.market-sort-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex: 1;
}

.market-sort-dot {
  width: 10px;
  height: 10px;
  border-radius: 9999px;
  flex-shrink: 0;
}

.market-sort-name {
  font-size: 14px;
  font-weight: 500;
  color: #f8fafc;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.market-sort-right {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.market-sort-arrow {
  width: 28px;
  height: 28px;
  border-radius: 8px;
  border: 1px solid rgba(148, 163, 184, 0.18);
  background: rgba(15, 23, 42, 0.6);
  color: #cbd5e1;
  font-size: 11px;
  cursor: pointer;
}

.market-sort-arrow:disabled {
  opacity: 0.3;
}

.drag-handle {
  padding: 4px 6px;
  color: #94a3b8;
  cursor: grab;
  touch-action: none;
}

.market-sort-footer {
  flex-shrink: 0;
  padding-top: 8px;
}
.profile-btn {
  position: relative;
}

.profile-avatar-badge {
  position: absolute;
  top: 2px;
  right: 2px;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 9999px;
  background: #ef4444;
  color: #ffffff;
  font-size: 10px;
  font-weight: 800;
  line-height: 18px;
  text-align: center;
  border: 2px solid #0a0f1a;
  box-shadow: 0 2px 6px rgba(239, 68, 68, 0.5);
  font-variant-numeric: tabular-nums;
}

.market-share-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.market-share-main-btn {
  flex: 1;
  min-width: 0;
}

.market-copy-icon-btn {
  width: 44px;
  height: 44px;
  border-radius: 14px;
  border: 1px solid rgba(148, 163, 184, 0.22);
  background: rgba(30, 41, 59, 0.8);
  color: #cbd5e1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
}

.market-members-card {
  padding: 12px 14px;
  border-radius: 14px;
  background: rgba(30, 41, 59, 0.55);
  border: 1px solid rgba(148, 163, 184, 0.12);
}

.market-members-title {
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: #94a3b8;
  margin-bottom: 8px;
}

.market-members-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.market-member-chip {
  font-size: 12px;
  font-weight: 500;
  color: #e2e8f0;
  background: rgba(15, 23, 42, 0.75);
  border: 1px solid rgba(148, 163, 184, 0.16);
  padding: 4px 10px;
  border-radius: 9999px;
}

.market-member-chip.is-owner {
  border-color: rgba(56, 189, 248, 0.35);
  color: #bae6fd;
}

.ks-sheet-header-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.ks-sheet-header-titles {
  min-width: 0;
  flex: 1;
}

.ks-sheet-title {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  color: #f8fafc;
}

.ks-sheet-subtitle {
  margin: 2px 0 0;
  font-size: 13px;
  color: #94a3b8;
}

.ks-sheet-close-btn {
  width: 34px;
  height: 34px;
  border-radius: 9999px;
  border: 1px solid rgba(148, 163, 184, 0.18);
  background: rgba(30, 41, 59, 0.8);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
}

.banner-request-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 28px;
  padding: 0 9px;
  border-radius: 9999px;
  background: rgba(239, 68, 68, 0.22);
  border: 1px solid rgba(239, 68, 68, 0.55);
  color: #fecaca;
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
}

.banner-request-dot {
  width: 6px;
  height: 6px;
  border-radius: 9999px;
  background: #ef4444;
  box-shadow: 0 0 6px rgba(239, 68, 68, 0.8);
}

.share-section-kicker {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #94a3b8;
  margin-bottom: 8px;
}

.share-requests-box {
  padding: 12px;
  border-radius: 14px;
  background: rgba(239, 68, 68, 0.08);
  border: 1px solid rgba(239, 68, 68, 0.28);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.share-request-row,
.share-contact-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.share-contacts-box {
  padding: 12px;
  border-radius: 14px;
  background: rgba(30, 41, 59, 0.65);
  border: 1px solid rgba(148, 163, 184, 0.14);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.share-contact-left {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
  flex: 1;
}

.share-contact-avatar {
  width: 28px;
  height: 28px;
  border-radius: 9999px;
  background: rgba(56, 189, 248, 0.2);
  color: #38bdf8;
  font-size: 12px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.share-contact-meta {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.share-contact-name {
  font-size: 13px;
  font-weight: 600;
  color: #f8fafc;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.share-contact-sub {
  font-size: 11px;
  color: #94a3b8;
}

.share-request-btns {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.share-btn-approve,
.share-btn-grant {
  padding: 6px 11px;
  border-radius: 9px;
  border: none;
  background: #22c55e;
  color: #052e16;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
}

.share-btn-grant {
  background: rgba(56, 189, 248, 0.2);
  color: #bae6fd;
  border: 1px solid rgba(56, 189, 248, 0.4);
}

.share-btn-reject {
  padding: 6px 10px;
  border-radius: 9px;
  border: 1px solid rgba(148, 163, 184, 0.22);
  background: rgba(15, 23, 42, 0.7);
  color: #cbd5e1;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.share-member-done-badge {
  font-size: 12px;
  font-weight: 600;
  color: #4ade80;
  flex-shrink: 0;
}

.market-pending-req-pill {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 10px 14px;
  border-radius: 12px;
  border: 1px solid rgba(239, 68, 68, 0.35);
  background: rgba(239, 68, 68, 0.12);
  color: #fca5a5;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
</style>