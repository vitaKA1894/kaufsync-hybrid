<script setup>
import { ref, computed, onMounted, watch } from 'vue';
import { useRouter, useRoute } from 'vue-router';
import { Capacitor } from '@capacitor/core';
import { apiUrl } from '../config/api';
import { clearAllLocalData, db } from '../db/index';
import { isOnline } from '../services/syncService';
import {
  getNotificationPermissionStatus,
  isWebPushSupported,
  requestNotificationPermission,
  requestNotificationPermissionDetailed,
  syncNativePushRegistration,
  triggerTestNotification,
  unregisterPushOnLogout,
  unsubscribeWebPush
} from '../utils/notificationService';
import { isWakeLockSupported } from '../utils/wakeLockService';
import { isHapticFeedbackEnabled, setHapticFeedbackEnabled, triggerLightHaptic } from '../utils/hapticsService';
import { isRestockSuggestionsEnabled, setRestockSuggestionsEnabled } from '../services/consumptionService';
import StoreLogo from '../components/StoreLogo.vue';
import CategoryIcon from '../components/CategoryIcon.vue';
import UiIcon from '../components/UiIcon.vue';
import LoyaltyCardEditModal from '../components/LoyaltyCardEditModal.vue';
import LearnedMappingsModal from '../components/LearnedMappingsModal.vue';
import TemplatesModal from '../components/TemplatesModal.vue';
import {
  getAllCards,
  deleteCard,
  maskCardCode,
  paybackState,
  syncPaybackState,
  deletePaybackCard,
  toggleListPaybackLink,
  isListPaybackLinked,
  clearLocalPaybackState
} from '../services/loyaltyCardService';
import {
  mappingsCount,
  syncUserMappings,
  clearLocalUserMappings
} from '../services/userMappingService';
import { clearLocalTemplates, getLocalTemplates, syncTemplates } from '../services/templateService';
import { clearNativeWidgetOnLogout } from '../services/widgetBridgeService';
import {
  isPriceEstimateEnabled,
  setPriceEstimateEnabled,
  isDepositEstimateEnabled,
  setDepositEstimateEnabled,
  clearLocalPrices
} from '../services/priceService';
import { currentDesignStyle, setDesignStyle } from '../utils/designStyle';
import { toastSuccess, toastError, toastInfo } from '../utils/toastService';
import { useBottomSheetDrag } from '../utils/useBottomSheetDrag';
import {
  incomingJoinRequests,
  pendingInvitations,
  notifications,
  pendingRouteOptimizations,
  optimizationsById,
  totalBadgeCount,
  formattedBadgeCount,
  refreshInbox,
  clearAllNotifications,
  applyRouteOptimization,
  dismissRouteOptimization,
  formatRelativeTime,
  removeIncomingJoinRequest,
  removePendingInvitation
} from '../utils/inboxService';
import { CATEGORY_COLORS } from '../utils/categories';
import { fetchWithTimeout, extractErrorDetail } from '../utils/httpClient';
import { scrollAppToTop } from '../utils/viewportScroll';

const router = useRouter();
const route = useRoute();

const activeTab = ref(route.query.tab === 'notifications' ? 'notifications' : 'profile'); // 'profile' | 'notifications' | 'security'

const scrollToTop = () => {
  scrollAppToTop();
};

watch(
  () => [route.query.tab, route.query.optimization],
  async ([tab, optId]) => {
    if (tab === 'notifications' || tab === 'security' || tab === 'profile') {
      activeTab.value = tab;
      if (tab === 'notifications') {
        scrollToTop();
        await refreshInbox();
        if (optId) {
          openRouteSuggestionModal(String(optId));
        }
      }
    } else if (optId) {
      activeTab.value = 'notifications';
      await refreshInbox();
      openRouteSuggestionModal(String(optId));
    }
  }
);

watch(activeTab, (tab) => {
  if (tab === 'notifications') {
    scrollToTop();
  }
});

const processingRequestActions = ref({});
const isProcessingReq = (id) => Boolean(processingRequestActions.value[id]);
const getReqActionLabel = (id, action, defaultLabel) => {
  const active = processingRequestActions.value[id];
  if (active !== action) return defaultLabel;
  if (action === 'approve') return 'Wird freigegeben…';
  if (action === 'accept') return 'Wird angenommen…';
  if (action === 'reject' || action === 'decline') return 'Wird abgelehnt…';
  return defaultLabel;
};

const setReqActionBusy = (id, action) => {
  processingRequestActions.value = { ...processingRequestActions.value, [id]: action };
};

const clearReqActionBusy = (id) => {
  const next = { ...processingRequestActions.value };
  delete next[id];
  processingRequestActions.value = next;
};

const handleJoinRequestAction = async (req, action) => {
  if (!req || isProcessingReq(req.id)) return;
  if (!isOnline.value) {
    toastError('Offline – Aktion nicht möglich');
    return;
  }
  setReqActionBusy(req.id, action);
  try {
    const token = localStorage.getItem('token');
    const res = await fetchWithTimeout(apiUrl(`/api/lists/${req.list_id}/join-requests/${req.id}/${action}`), {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` }
    });
    if (res.status === 400 || res.status === 404) {
      removeIncomingJoinRequest(req.id);
      toastInfo('Anfrage bereits bearbeitet');
      refreshInbox().catch(() => {});
      return;
    }
    if (!res.ok) throw new Error(await extractErrorDetail(res, 'Aktion fehlgeschlagen'));
    removeIncomingJoinRequest(req.id);
    if (action === 'approve') {
      toastSuccess(`${req.display_name} freigegeben`);
    } else {
      toastInfo('Anfrage abgelehnt');
    }
    refreshInbox().catch(() => {});
  } catch (err) {
    toastError(err?.message || 'Aktion fehlgeschlagen');
  } finally {
    clearReqActionBusy(req.id);
  }
};

const handleInvitationAction = async (inv, action) => {
  if (!inv || isProcessingReq(inv.id)) return;
  if (!isOnline.value) {
    toastError('Offline – Aktion nicht möglich');
    return;
  }
  setReqActionBusy(inv.id, action);
  try {
    const token = localStorage.getItem('token');
    const res = await fetchWithTimeout(apiUrl(`/api/invitations/${inv.id}/respond?action=${action}`), {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` }
    });
    if (res.status === 400 || res.status === 404) {
      removePendingInvitation(inv.id);
      toastInfo('Einladung bereits bearbeitet');
      refreshInbox().catch(() => {});
      return;
    }
    if (!res.ok) throw new Error(await extractErrorDetail(res, 'Aktion fehlgeschlagen'));
    removePendingInvitation(inv.id);
    if (action === 'accept') {
      toastSuccess('Einladung angenommen');
    } else {
      toastInfo('Einladung abgelehnt');
    }
    refreshInbox().catch(() => {});
    loadShoppingListsAndCards().catch(() => {});
  } catch (err) {
    toastError(err?.message || 'Aktion fehlgeschlagen');
  } finally {
    clearReqActionBusy(inv.id);
  }
};

const showRouteReviewModal = ref(false);
const activeRouteSuggestion = ref(null);
const isResolvingOptimization = ref(false);

const displayedNotifications = computed(() => {
  const result = [];
  const coveredSugIds = new Set();
  const pendingMap = optimizationsById.value;
  let regularCount = 0;

  for (const n of notifications.value) {
    if (!n) continue;
    if (n.event_type === 'route_optimization') {
      if (n.suggestion_id && pendingMap[n.suggestion_id]) {
        result.push(n);
        coveredSugIds.add(String(n.suggestion_id));
      }
    } else if (regularCount < 5) {
      result.push(n);
      regularCount++;
    }
  }

  for (const sug of pendingRouteOptimizations.value) {
    if (!sug?.id || coveredSugIds.has(String(sug.id))) continue;
    result.unshift({
      id: `opt-${sug.id}`,
      title: `Laufweg-Optimierung für „${sug.list_name}“`,
      body: 'Basierend auf deinen letzten Einkäufen wurde eine kürzere Kategorie-Reihenfolge erkannt.',
      event_type: 'route_optimization',
      list_id: sug.list_id,
      suggestion_id: sug.id,
      created_at: sug.created_at,
      is_read: false
    });
  }
  return result;
});

const hasClearableNotifications = computed(() =>
  notifications.value.some(n => n?.event_type !== 'route_optimization')
);

const routeComparisonRows = computed(() => {
  const sug = activeRouteSuggestion.value;
  if (!sug || !Array.isArray(sug.proposed_order)) return [];
  const currentArr = Array.isArray(sug.current_order_snapshot) ? sug.current_order_snapshot : [];
  const currentPosMap = new Map();
  currentArr.forEach((cat, idx) => currentPosMap.set(cat, idx));

  return sug.proposed_order.map((cat, newIdx) => {
    const oldIdx = currentPosMap.has(cat) ? currentPosMap.get(cat) : newIdx;
    const shift = oldIdx - newIdx; // >0 moved earlier (up), <0 moved later (down)
    return {
      name: cat,
      color: CATEGORY_COLORS[cat] || '#94A3B8',
      newPos: newIdx + 1,
      oldPos: oldIdx + 1,
      shift,
      moved: oldIdx !== newIdx
    };
  });
});

const movedCategoriesCount = computed(() =>
  routeComparisonRows.value.filter(r => r.moved).length
);

const openRouteSuggestionModal = (suggestionOrId) => {
  const sug = typeof suggestionOrId === 'object' && suggestionOrId !== null
    ? suggestionOrId
    : pendingRouteOptimizations.value.find(
        s => String(s.id) === String(suggestionOrId) || String(s.list_id) === String(suggestionOrId)
      );
  if (!sug) return;
  activeRouteSuggestion.value = sug;
  showRouteReviewModal.value = true;
};

const closeRouteSuggestionModal = () => {
  if (isResolvingOptimization.value) return;
  showRouteReviewModal.value = false;
  activeRouteSuggestion.value = null;
};

const handleApplyRouteOptimization = async () => {
  const sug = activeRouteSuggestion.value;
  if (!sug || isResolvingOptimization.value) return;
  isResolvingOptimization.value = true;
  try {
    await applyRouteOptimization(sug.id);
    showRouteReviewModal.value = false;
    activeRouteSuggestion.value = null;
    toastSuccess(`Neuer Laufweg für „${sug.list_name}“ übernommen.`);
    loadShoppingListsAndCards().catch(() => {});
  } catch (err) {
    toastError(err?.message || 'Laufweg konnte nicht übernommen werden.');
  } finally {
    isResolvingOptimization.value = false;
  }
};

const handleDismissRouteOptimization = async () => {
  const sug = activeRouteSuggestion.value;
  if (!sug || isResolvingOptimization.value) return;
  isResolvingOptimization.value = true;
  try {
    await dismissRouteOptimization(sug.id);
    showRouteReviewModal.value = false;
    activeRouteSuggestion.value = null;
    toastInfo('Vorschlag verworfen.');
  } catch (err) {
    toastError(err?.message || 'Vorschlag konnte nicht verworfen werden.');
  } finally {
    isResolvingOptimization.value = false;
  }
};

const openNotificationItem = async (notif) => {
  if (!notif) return;
  if (notif.event_type === 'route_optimization') {
    openRouteSuggestionModal(notif.suggestion_id || notif.list_id);
    return;
  }
  const target = notif.action_url;
  if (target && !target.startsWith('/profile')) {
    router.push(target);
  }
};

const readCachedUserSync = () => {
  try {
    const raw = localStorage.getItem('user') || localStorage.getItem('cachedUser');
    if (raw) return JSON.parse(raw);
  } catch {}
  return {};
};
const _cachedUserInit = readCachedUserSync();

const user = ref({
  email: _cachedUserInit.email || '',
  display_name: _cachedUserInit.display_name || '',
  is_admin: Boolean(_cachedUserInit.is_admin),
  keep_screen_awake: localStorage.getItem('ks_keep_screen_awake') === 'true',
  haptic_feedback_enabled: isHapticFeedbackEnabled(),
  show_restock_suggestions: isRestockSuggestionsEnabled(),
  show_price_estimate: isPriceEstimateEnabled(),
  include_deposit_in_estimate: isDepositEstimateEnabled(),
  route_learning_enabled: Boolean(_cachedUserInit.route_learning_enabled ?? false),
  settings_push_async_events: true, // Master Switch
  settings_push_new_items: true,
  settings_push_completed_items: true,
  settings_push_cleared_items: true,
  settings_push_shopping_started: true,
  settings_push_shopping_done: false,
  settings_push_members: true
});

const userInitial = computed(() => {
  const name = user.value.display_name || user.value.email || '?';
  return name.charAt(0).toUpperCase();
});

const passwordData = ref({
  oldPassword: '',
  newPassword: '',
  confirmPassword: ''
});

const permissionStatus = ref('prompt'); // 'granted' | 'denied' | 'prompt'
const isTestingNotification = ref(false);
const isPermissionLoading = ref(false);
const successMessage = ref('');
const errorMessage = ref('');
const isLoading = ref(false);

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

// Concept A: Inline Display Name Edit, Global View Mode, Design Style, Templates & Bonuskarten Sheet
const isEditingDisplayName = ref(false);
const displayNameDraft = ref('');
const startEditDisplayName = () => {
  displayNameDraft.value = user.value.display_name || '';
  isEditingDisplayName.value = true;
};
const cancelEditDisplayName = () => {
  isEditingDisplayName.value = false;
  displayNameDraft.value = '';
};
const saveDisplayName = async () => {
  const trimmed = displayNameDraft.value.trim();
  if (!trimmed) return;
  user.value.display_name = trimmed;
  isEditingDisplayName.value = false;
  await updateProfile(false);
};

const globalViewMode = ref(localStorage.getItem('ks_view_mode') || 'tiles');
const viewPreviewCaption = computed(() => {
  if (globalViewMode.value === 'compact') return 'Flaches 3-Spalten-Raster ohne Abteilungs-Überschriften';
  if (globalViewMode.value === 'rows') return 'Vollbreite Zeilen mit vollen Namen & Notizen';
  return '3-Spalten-Kacheln nach Abteilungen gruppiert';
});
const selectGlobalViewMode = (mode) => {
  globalViewMode.value = mode;
  localStorage.setItem('ks_view_mode', mode);
  triggerLightHaptic();
  toastSuccess('Ansicht gespeichert');
};

const selectDesignStyle = (style) => {
  setDesignStyle(style);
  triggerLightHaptic();
  toastSuccess(style === 'glass' ? 'Design: Glass' : 'Design: Klassisch');
};

const showTemplatesModal = ref(false);
const templatesCount = ref(getLocalTemplates().length);
const handleTemplateApplied = (info) => {
  toastSuccess(`${info.count} Artikel zu ${info.listName} hinzugefügt`);
};
const handleTemplateSaved = (saved) => {
  templatesCount.value = getLocalTemplates().length;
  toastSuccess(`Vorlage „${saved.name}“ gespeichert`);
};

const showBonusCardsSheet = ref(false);
const bonusCardsDrag = useBottomSheetDrag(() => { showBonusCardsSheet.value = false; });
const bonusCardsCount = computed(() => Object.keys(loyaltyCardsMap.value).length);

const checkPermissions = async () => {
  permissionStatus.value = await getNotificationPermissionStatus();
};

const loadUserProfile = async () => {
  try {
    const token = localStorage.getItem('token');
    const response = await fetch(apiUrl('/api/users/me'), {
      headers: { Authorization: `Bearer ${token}` }
    });

    if (response.status === 401) {
      localStorage.removeItem('token');
      localStorage.removeItem('isLoggedIn');
      router.push('/login');
      return;
    }

    if (!response.ok) throw new Error('Profil konnte nicht geladen werden');

    const data = await response.json();
    user.value.email = data.email;
    user.value.display_name = data.display_name;
    user.value.is_admin = data.is_admin || false;
    try {
      localStorage.setItem('user', JSON.stringify(data));
      localStorage.setItem('cachedUser', JSON.stringify(data));
    } catch {}
    user.value.settings_push_async_events = data.settings_push_async_events ?? true;
    user.value.settings_push_new_items = data.settings_push_new_items ?? true;
    user.value.settings_push_completed_items = data.settings_push_completed_items ?? true;
    user.value.settings_push_cleared_items = data.settings_push_cleared_items ?? true;
    user.value.settings_push_shopping_started = data.settings_push_shopping_started ?? true;
    user.value.settings_push_shopping_done = data.settings_push_shopping_done ?? false;
    user.value.settings_push_members = data.settings_push_members ?? true;
    user.value.keep_screen_awake = data.keep_screen_awake ?? (localStorage.getItem('ks_keep_screen_awake') === 'true');
    localStorage.setItem('ks_keep_screen_awake', String(user.value.keep_screen_awake));
    user.value.haptic_feedback_enabled = data.haptic_feedback_enabled ?? isHapticFeedbackEnabled();
    setHapticFeedbackEnabled(user.value.haptic_feedback_enabled);
    user.value.show_restock_suggestions = data.show_restock_suggestions ?? isRestockSuggestionsEnabled();
    setRestockSuggestionsEnabled(user.value.show_restock_suggestions);
    user.value.show_price_estimate = data.show_price_estimate ?? isPriceEstimateEnabled();
    setPriceEstimateEnabled(user.value.show_price_estimate);
    user.value.include_deposit_in_estimate = data.include_deposit_in_estimate ?? isDepositEstimateEnabled();
    setDepositEstimateEnabled(user.value.include_deposit_in_estimate);
    user.value.route_learning_enabled = Boolean(data.route_learning_enabled ?? false);
    await checkPermissions();
  } catch (error) {
    console.error(error);
  }
};

const updateProfile = async (silent = false) => {
  if (!isOnline.value) {
    if (!silent) {
      errorMessage.value = 'Du bist offline. Profiländerungen können derzeit nicht gespeichert werden.';
    }
    return;
  }
  if (!silent) {
    errorMessage.value = '';
    successMessage.value = '';
  }
  isLoading.value = true;

  try {
    const token = localStorage.getItem('token');
    const response = await fetch(apiUrl('/api/users/me'), {
      method: 'PUT',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`
      },
      body: JSON.stringify({
        display_name: user.value.display_name,
        settings_push_async_events: user.value.settings_push_async_events,
        settings_push_new_items: user.value.settings_push_new_items,
        settings_push_completed_items: user.value.settings_push_completed_items,
        settings_push_cleared_items: user.value.settings_push_cleared_items,
        settings_push_shopping_started: user.value.settings_push_shopping_started,
        settings_push_shopping_done: user.value.settings_push_shopping_done,
        settings_push_members: user.value.settings_push_members,
        keep_screen_awake: user.value.keep_screen_awake,
        haptic_feedback_enabled: user.value.haptic_feedback_enabled,
        show_restock_suggestions: user.value.show_restock_suggestions,
        show_price_estimate: user.value.show_price_estimate,
        include_deposit_in_estimate: user.value.include_deposit_in_estimate,
        route_learning_enabled: Boolean(user.value.route_learning_enabled)
      })
    });

    if (!response.ok) throw new Error('Fehler beim Speichern der Einstellungen');
    try {
      const updatedUser = await response.json();
      localStorage.setItem('user', JSON.stringify(updatedUser));
      localStorage.setItem('cachedUser', JSON.stringify(updatedUser));
    } catch {}

    if (!silent) {
      successMessage.value = 'Einstellungen erfolgreich gespeichert!';
      setTimeout(() => (successMessage.value = ''), 2500);
    }
  } catch (error) {
    errorMessage.value = error.message;
  } finally {
    isLoading.value = false;
  }
};

const enableNotifications = async () => {
  if (!isOnline.value) {
    errorMessage.value = 'Du bist offline. Benachrichtigungen erfordern eine aktive Verbindung.';
    return;
  }
  isPermissionLoading.value = true;
  errorMessage.value = '';
  successMessage.value = '';

  try {
    const details = await requestNotificationPermissionDetailed();
    await checkPermissions();

    if (!details.supported) {
      user.value.settings_push_async_events = false;
      errorMessage.value = 'Push-Mitteilungen werden in diesem Browser nicht unterstützt (unter iOS bitte zuerst zum Home-Bildschirm hinzufügen).';
      return;
    }

    if (details.granted || permissionStatus.value === 'granted') {
      if (!Capacitor.isNativePlatform() && !details.subscribed) {
        errorMessage.value = 'Browser-Berechtigung erteilt, aber die Push-Registrierung ist fehlgeschlagen. Bitte später erneut versuchen.';
        return;
      }
      successMessage.value = 'Benachrichtigungen wurden erfolgreich aktiviert!';
      await updateProfile(true);
    } else if (permissionStatus.value === 'denied') {
      errorMessage.value = Capacitor.isNativePlatform()
        ? 'Benachrichtigungen sind im Android-System deaktiviert. Bitte in den App-Einstellungen aktivieren.'
        : 'Benachrichtigungen sind im Browser blockiert. Bitte in den Website-Einstellungen erlauben.';
    } else {
      errorMessage.value = 'Benachrichtigungen wurden noch nicht freigegeben.';
    }
    setTimeout(() => {
      successMessage.value = '';
    }, 3500);
  } catch (err) {
    errorMessage.value = err.message || 'Fehler beim Aktivieren';
  } finally {
    isPermissionLoading.value = false;
  }
};

const sendTest = async () => {
  if (!isOnline.value) {
    errorMessage.value = 'Du bist offline. Test-Benachrichtigungen können nicht gesendet werden.';
    return;
  }
  isTestingNotification.value = true;
  errorMessage.value = '';
  try {
    const result = await triggerTestNotification({
      title: 'Kaufpilot Test',
      body: 'Benachrichtigungen funktionieren einwandfrei!'
    });
    await checkPermissions();
    if (result?.unsupported) {
      errorMessage.value = 'Push-Mitteilungen werden in diesem Browser nicht unterstützt (unter iOS bitte zum Home-Bildschirm hinzufügen).';
      return;
    }
    if (Capacitor.isNativePlatform()) {
      if (result.permissionStatus !== 'granted') {
        errorMessage.value = 'Bitte erlaube Benachrichtigungen für Kaufpilot in den Geräte-Einstellungen.';
        return;
      }
      if (!result?.triggered) {
        errorMessage.value = 'Test-Benachrichtigung konnte nicht gesendet werden.';
        return;
      }
      if (!result.fcmTokensCount) {
        errorMessage.value = 'Kein aktives FCM-Gerätetoken vorhanden. Bitte prüfe die Google-Services-Konfiguration.';
        return;
      }
    } else {
      if (result.permissionStatus !== 'granted') {
        errorMessage.value = 'Bitte erlaube Benachrichtigungen zunächst in deinem Browser.';
        return;
      }
      if (result.subscribeError || !result.subscriptionsCount) {
        errorMessage.value = 'Keine aktive Web-Push-Registrierung für diesen Browser vorhanden. Bitte Benachrichtigungen neu aktivieren.';
        return;
      }
      if (!result?.triggered) {
        errorMessage.value = 'Test-Benachrichtigung konnte nicht gesendet werden.';
        return;
      }
      if (result.webPushSent === 0 && result.webPushFailed > 0) {
        errorMessage.value = 'Web-Push-Zustellung vom Push-Dienst abgelehnt. Bitte Benachrichtigungen aus- und wieder einschalten.';
        return;
      }
    }
    successMessage.value = 'Test-Benachrichtigung gesendet!';
    setTimeout(() => (successMessage.value = ''), 3000);
  } catch (err) {
    errorMessage.value = 'Test-Benachrichtigung konnte nicht gesendet werden.';
  } finally {
    isTestingNotification.value = false;
  }
};

const changePassword = async () => {
  if (!isOnline.value) {
    errorMessage.value = 'Du bist offline. Passwortänderungen erfordern eine aktive Internetverbindung.';
    return;
  }
  errorMessage.value = '';
  successMessage.value = '';

  if (passwordData.value.newPassword !== passwordData.value.confirmPassword) {
    errorMessage.value = 'Die neuen Passwörter stimmen nicht überein.';
    return;
  }
  if (passwordData.value.newPassword.length < 6) {
    errorMessage.value = 'Das neue Passwort muss mindestens 6 Zeichen lang sein.';
    return;
  }

  isLoading.value = true;
  try {
    const token = localStorage.getItem('token');
    const response = await fetch(apiUrl('/api/users/me/password'), {
      method: 'PUT',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`
      },
      body: JSON.stringify({
        old_password: passwordData.value.oldPassword,
        new_password: passwordData.value.newPassword
      })
    });

    if (!response.ok) {
      const errData = await response.json();
      throw new Error(errData.detail || 'Fehler beim Ändern des Passworts');
    }

    successMessage.value = 'Passwort erfolgreich geändert!';
    passwordData.value = { oldPassword: '', newPassword: '', confirmPassword: '' };
    setTimeout(() => (successMessage.value = ''), 3000);
  } catch (error) {
    errorMessage.value = error.message;
  } finally {
    isLoading.value = false;
  }
};

const showDeleteAccountModal = ref(false);
const deleteAccountPassword = ref('');
const deleteAccountError = ref('');
const isDeletingAccount = ref(false);

const openDeleteAccountModal = () => {
  if (!isOnline.value) return;
  deleteAccountPassword.value = '';
  deleteAccountError.value = '';
  showDeleteAccountModal.value = true;
};

const closeDeleteAccountModal = () => {
  if (isDeletingAccount.value) return;
  showDeleteAccountModal.value = false;
  deleteAccountPassword.value = '';
  deleteAccountError.value = '';
};

const confirmDeleteAccount = async () => {
  if (!deleteAccountPassword.value || isDeletingAccount.value) return;
  if (!isOnline.value) {
    deleteAccountError.value = 'Du bist offline. Das Löschen des Kontos erfordert eine aktive Internetverbindung.';
    return;
  }
  isDeletingAccount.value = true;
  deleteAccountError.value = '';
  try {
    const token = localStorage.getItem('token');
    const response = await fetch(apiUrl('/api/users/me'), {
      method: 'DELETE',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`
      },
      body: JSON.stringify({ current_password: deleteAccountPassword.value })
    });
    const resData = await response.json().catch(() => ({}));
    if (!response.ok) {
      deleteAccountError.value = resData.detail || 'Fehler beim Löschen des Kontos.';
      return;
    }
    showDeleteAccountModal.value = false;
    await unregisterPushOnLogout({ skipServerDelete: true });
    clearLocalUserMappings();
    clearLocalTemplates();
    clearLocalPrices();
    await clearNativeWidgetOnLogout();
    await clearAllLocalData();
    router.push('/login?deleted=1');
  } catch (err) {
    deleteAccountError.value = 'Verbindungsfehler. Bitte überprüfe deine Internetverbindung und versuche es erneut.';
  } finally {
    isDeletingAccount.value = false;
  }
};

const logout = async () => {
  await unregisterPushOnLogout();
  clearLocalUserMappings();
  clearLocalTemplates();
  clearLocalPrices();
  clearLocalPaybackState();
  await clearNativeWidgetOnLogout();
  await clearAllLocalData();
  router.push('/login');
};

const goBack = () => router.push('/');

// Keep Screen Awake
const isWakeLockAvail = ref(isWakeLockSupported());

const handleTogglePushAsync = async () => {
  errorMessage.value = '';
  if (user.value.settings_push_async_events) {
    if (!Capacitor.isNativePlatform()) {
      if (!isWebPushSupported()) {
        user.value.settings_push_async_events = false;
        errorMessage.value = 'Push-Mitteilungen werden in diesem Browser nicht unterstützt (unter iOS bitte zuerst zum Home-Bildschirm hinzufügen).';
        return;
      }
      const details = await requestNotificationPermissionDetailed();
      await checkPermissions();
      if (!details.granted) {
        user.value.settings_push_async_events = false;
        errorMessage.value = details.status === 'denied'
          ? 'Benachrichtigungen sind im Browser blockiert. Bitte in den Website-Einstellungen erlauben.'
          : 'Push-Berechtigung wurde nicht erteilt.';
      } else if (!details.subscribed) {
        user.value.settings_push_async_events = false;
        errorMessage.value = 'Web-Push konnte nicht registriert werden. Bitte versuche es gleich noch einmal.';
      }
    } else if (permissionStatus.value !== 'granted') {
      await requestNotificationPermission();
    }
  }

  await checkPermissions();
  await updateProfile(true);
  try {
    const cached = JSON.parse(localStorage.getItem('user') || localStorage.getItem('cachedUser') || '{}');
    cached.settings_push_async_events = Boolean(user.value.settings_push_async_events);
    localStorage.setItem('user', JSON.stringify(cached));
    localStorage.setItem('cachedUser', JSON.stringify(cached));
  } catch {}

  if (Capacitor.isNativePlatform()) {
    await syncNativePushRegistration({ enabled: Boolean(user.value.settings_push_async_events) });
  } else if (!user.value.settings_push_async_events) {
    await unsubscribeWebPush();
  }
};

const handleToggleKeepScreenAwake = async () => {
  localStorage.setItem('ks_keep_screen_awake', String(user.value.keep_screen_awake));
  await updateProfile(true);
};

const handleToggleHapticFeedback = async () => {
  setHapticFeedbackEnabled(user.value.haptic_feedback_enabled);
  await updateProfile(true);
};

const handleToggleRestockSuggestions = async () => {
  setRestockSuggestionsEnabled(user.value.show_restock_suggestions);
  await updateProfile(true);
};

const handleTogglePriceEstimate = async () => {
  setPriceEstimateEnabled(user.value.show_price_estimate);
  await updateProfile(true);
};

const handleToggleDepositEstimate = async () => {
  setDepositEstimateEnabled(user.value.include_deposit_in_estimate);
  await updateProfile(true);
};

const handleToggleRouteLearning = async () => {
  await updateProfile(true);
  if (!user.value.route_learning_enabled) {
    await refreshInbox();
  }
};

// Loyalty Cards & Lists
const shoppingLists = ref([]);
const loyaltyCardsMap = ref({});
const isLoadingListsAndCards = ref(false);

const showCardEditModal = ref(false);
const selectedCardList = ref(null);
const showDeleteCardConfirm = ref(false);
const cardToDeleteList = ref(null);
const showLearnedMappingsModal = ref(false);

const loadShoppingListsAndCards = async () => {
  isLoadingListsAndCards.value = true;
  try {
    const token = localStorage.getItem('token');
    // 1. Read lists from Dexie first (instant local)
    try {
      const localLists = await db.lists.toArray();
      if (localLists && localLists.length > 0) {
        shoppingLists.value = localLists;
      }
    } catch (e) {}

    // 2. Fetch fresh lists from server if online
    if (isOnline.value && token) {
      try {
        const res = await fetch(apiUrl('/api/lists'), {
          headers: { Authorization: `Bearer ${token}` }
        });
        if (res.ok) {
          const remoteLists = await res.json();
          shoppingLists.value = remoteLists;
        }
      } catch (e) {}
    }

    // 3. Load loyalty cards
    const cards = await getAllCards(token);
    const map = {};
    for (const c of cards) {
      map[c.list_id] = c;
    }
    loyaltyCardsMap.value = map;
  } finally {
    isLoadingListsAndCards.value = false;
  }
};

const isEditingPaybackCard = ref(false);
const showDeletePaybackConfirm = ref(false);

const openCardModal = (list) => {
  isEditingPaybackCard.value = false;
  selectedCardList.value = list;
  showCardEditModal.value = true;
};

const openPaybackModal = () => {
  isEditingPaybackCard.value = true;
  selectedCardList.value = null;
  showCardEditModal.value = true;
};

const handleCardSaved = (savedCard) => {
  if (isEditingPaybackCard.value) {
    toastSuccess('PAYBACK-Karte gespeichert');
  } else if (selectedCardList.value && savedCard) {
    loyaltyCardsMap.value[selectedCardList.value.id] = savedCard;
    successMessage.value = `Bonuskarte für „${selectedCardList.value.name}“ gespeichert`;
  }
  showCardEditModal.value = false;
  isEditingPaybackCard.value = false;
};

const togglingPaybackListIds = ref(new Set());

const handleToggleMarketPayback = async (list) => {
  if (!list) return;
  if (!paybackState.value.card) {
    toastError('Zuerst globale PAYBACK-Karte hinterlegen');
    return;
  }
  if (togglingPaybackListIds.value.has(list.id)) return;
  togglingPaybackListIds.value.add(list.id);
  const nextVal = !isListPaybackLinked(list.id);
  try {
    const token = localStorage.getItem('token');
    await toggleListPaybackLink(list.id, nextVal, token);
    triggerLightHaptic();
    toastSuccess(nextVal ? `PAYBACK für ${list.name} aktiv` : `PAYBACK für ${list.name} entfernt`);
  } catch (err) {
    toastError(err?.message || 'Verknüpfung fehlgeschlagen');
  } finally {
    togglingPaybackListIds.value.delete(list.id);
  }
};

const executeDeletePayback = async () => {
  try {
    const token = localStorage.getItem('token');
    await deletePaybackCard(token);
    showDeletePaybackConfirm.value = false;
    toastSuccess('PAYBACK-Karte entfernt');
  } catch (err) {
    toastError(err?.message || 'Fehler beim Löschen');
  }
};

const confirmDeleteCard = (list) => {
  cardToDeleteList.value = list;
  showDeleteCardConfirm.value = true;
};

const executeDeleteCard = async () => {
  if (!cardToDeleteList.value) return;
  const list = cardToDeleteList.value;
  try {
    const token = localStorage.getItem('token');
    await deleteCard(list.id, token);
    delete loyaltyCardsMap.value[list.id];
    showDeleteCardConfirm.value = false;
    cardToDeleteList.value = null;
    successMessage.value = `Bonuskarte für „${list.name}“ entfernt.`;
    setTimeout(() => { if (successMessage.value && successMessage.value.includes('Bonuskarte')) successMessage.value = ''; }, 3000);
  } catch (err) {
    errorMessage.value = err.message || 'Fehler beim Löschen der Bonuskarte.';
    setTimeout(() => { errorMessage.value = ''; }, 3500);
  }
};

onMounted(async () => {
  if (activeTab.value === 'notifications') {
    scrollToTop();
  }
  await Promise.all([
    loadUserProfile(),
    syncUserMappings(),
    checkPermissions(),
    loadShoppingListsAndCards(),
    refreshInbox(),
    syncPaybackState(localStorage.getItem('token'))
  ]);
  try {
    const synced = await syncTemplates();
    templatesCount.value = synced.length;
  } catch {}
  if (route.query.optimization) {
    activeTab.value = 'notifications';
    openRouteSuggestionModal(String(route.query.optimization));
  }
});
</script>

<template>
  <div class="page-shell">
    <header class="page-topbar" style="justify-content: space-between;">
      <div style="display: flex; align-items: center; gap: 12px;">
        <button class="ks-icon-btn" @click="goBack" aria-label="Zurück">
          <svg viewBox="0 0 24 24"><path d="M11.175 19 4 12l7.175-7 1.425 1.4L7.85 11H20v2H7.85l4.75 4.6Z"/></svg>
        </button>
        <h1 style="margin: 0; font-size: 20px;">Mein Konto</h1>
      </div>
      <button class="ks-icon-btn logout-header-btn" @click="logout" aria-label="Logout" title="Abmelden">
        <svg viewBox="0 0 24 24"><path d="M5 21q-.825 0-1.412-.587Q3 19.825 3 19V5q0-.825.588-1.412Q4.175 3 5 3h7v2H5v14h7v2Zm11-4-1.375-1.45 2.55-2.55H9v-2h8.175l-2.55-2.55L16 7l5 5Z"/></svg>
      </button>
    </header>

    <div class="profile-container">
      <!-- HERO CARD (Concept A: Compact Inline-Editable) -->
      <div class="profile-hero-card">
        <div class="hero-top-row">
          <div class="hero-avatar">
            {{ userInitial }}
          </div>
          <div class="hero-details">
            <div class="hero-name-row">
              <h2 class="hero-name">{{ user.display_name || 'Benutzer' }}</h2>
              <button
                v-if="!isEditingDisplayName"
                type="button"
                class="hero-edit-btn"
                @click="startEditDisplayName"
                aria-label="Anzeigenamen bearbeiten"
              >
                <UiIcon name="ui-bearbeiten" :size="14" color="#94a3b8" />
              </button>
            </div>
            <span class="hero-email">{{ user.email }}</span>
          </div>
          <div
            class="hero-badge"
            :class="{ 'hero-badge--admin': user.is_admin }"
          >
            <span v-if="user.is_admin">Admin</span>
            <span v-else>Mitglied</span>
          </div>
        </div>

        <div v-if="isEditingDisplayName" class="hero-inline-edit">
          <input
            v-model="displayNameDraft"
            type="text"
            class="hero-inline-input"
            placeholder="Anzeigename"
            :disabled="!isOnline || isLoading"
            @keyup.enter="saveDisplayName"
          />
          <button
            type="button"
            class="hero-inline-save"
            :disabled="!isOnline || isLoading || !displayNameDraft.trim()"
            @click="saveDisplayName"
          >
            Speichern
          </button>
          <button type="button" class="hero-inline-cancel" @click="cancelEditDisplayName">
            Abbrechen
          </button>
        </div>
      </div>

      <!-- SEGMENTED TABS -->
      <div class="segmented-tabs-wrapper">
        <div class="segmented-tabs">
          <button
            class="seg-tab-btn"
            :class="{ 'is-active': activeTab === 'profile' }"
            @click="activeTab = 'profile'"
          >
            <svg viewBox="0 0 24 24" width="15" height="15" fill="currentColor"><path d="M12 12c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm0 2c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4z"/></svg>
            <span>Profil</span>
          </button>
          <button
            class="seg-tab-btn"
            :class="{ 'is-active': activeTab === 'notifications' }"
            @click="activeTab = 'notifications'; refreshInbox()"
          >
            <svg viewBox="0 0 24 24" width="15" height="15" fill="currentColor"><path d="M12 22c1.1 0 2-.9 2-2h-4c0 1.1.9 2 2 2zm6-6v-5c0-3.07-1.63-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.64 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2z"/></svg>
            <span>Mitteilungen</span>
            <span v-if="totalBadgeCount > 0" class="seg-count-badge">{{ formattedBadgeCount }}</span>
            <span v-else-if="permissionStatus === 'granted' && user.settings_push_async_events" class="seg-dot"></span>
          </button>
          <button
            class="seg-tab-btn"
            :class="{ 'is-active': activeTab === 'security' }"
            @click="activeTab = 'security'"
          >
            <svg viewBox="0 0 24 24" width="15" height="15" fill="currentColor"><path d="M18 8h-1V6c0-2.76-2.24-5-5-5S7 3.24 7 6v2H6c-1.1 0-2 .9-2 2v10c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V10c0-1.1-.9-2-2-2zm-6 9c-1.1 0-2-.9-2-2s.9-2 2-2 2 .9 2 2-.9 2-2 2zm3.1-9H8.9V6c0-1.71 1.39-3.1 3.1-3.1 1.71 0 3.1 1.39 3.1 3.1v2z"/></svg>
            <span>Sicherheit</span>
          </button>
        </div>
      </div>

      <!-- TAB 1: PROFIL (Concept A: Grouped Nordic Settings) -->
      <div v-if="activeTab === 'profile'" class="tab-content profile-groups-stack">
        <!-- GROUP 1: DARSTELLUNG & ANSICHT -->
        <section class="profile-group">
          <div class="profile-group-label">DARSTELLUNG &amp; ANSICHT</div>
          <div class="profile-group-card">
            <div class="profile-control-block">
              <div class="profile-control-head">
                <svg viewBox="0 0 24 24" width="18" height="18" fill="#38bdf8">
                  <path d="M3 3h8v8H3V3zm10 0h8v8h-8V3zM3 13h8v8H3v-8zm10 0h8v8h-8v-8z"/>
                </svg>
                <span>Ansicht</span>
              </div>
              <div class="profile-seg-control profile-seg-control--three" role="group" aria-label="Listenansicht wählen">
                <button
                  type="button"
                  class="profile-seg-btn"
                  :class="{ active: globalViewMode === 'tiles' }"
                  @click="selectGlobalViewMode('tiles')"
                >
                  <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor"><path d="M3 3h8v8H3V3zm10 0h8v8h-8V3zM3 13h8v8H3v-8zm10 0h8v8h-8v-8z"/></svg>
                  <span>Kacheln</span>
                </button>
                <button
                  type="button"
                  class="profile-seg-btn"
                  :class="{ active: globalViewMode === 'compact' }"
                  @click="selectGlobalViewMode('compact')"
                >
                  <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor"><path d="M3 3h5v5H3V3zm6.5 0h5v5h-5V3zM16 3h5v5h-5V3zM3 9.5h5v5H3v-5zm6.5 0h5v5h-5v-5zm6.5 0h5v5h-5v-5z"/></svg>
                  <span>Kompakt</span>
                </button>
                <button
                  type="button"
                  class="profile-seg-btn"
                  :class="{ active: globalViewMode === 'rows' }"
                  @click="selectGlobalViewMode('rows')"
                >
                  <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor"><path d="M4 6h16v2H4V6zm0 5h16v2H4v-2zm0 5h16v2H4v-2z"/></svg>
                  <span>Liste</span>
                </button>
              </div>

              <!-- Inline Mini-Preview (Option A) -->
              <div class="view-mini-preview-wrap" aria-hidden="true">
                <div class="view-mini-preview-frame">
                  <div v-if="globalViewMode === 'tiles'" class="view-mini-cat-header">
                    <span class="view-mini-cat-dot"></span>
                    <span>OBST &amp; GEMÜSE</span>
                  </div>
                  <transition name="view-preview-fade" mode="out-in">
                    <!-- Kacheln (3-Column Grid with Category Header) -->
                    <div v-if="globalViewMode === 'tiles'" key="tiles" class="view-mini-tiles">
                      <div v-for="sample in [{ n: 'Kartoffeln', q: 1 }, { n: 'Zwiebel', q: 2 }, { n: 'Paprika', q: 1 }]" :key="sample.n" class="view-mini-tile">
                        <CategoryIcon :name="sample.n" category="Obst & Gemüse" :size="20" />
                        <span class="view-mini-tile-name">{{ sample.n }}</span>
                        <span class="view-mini-tile-pill">
                          <span>−</span>
                          <span class="view-mini-pill-qty">{{ sample.q }}</span>
                          <span class="view-mini-pill-plus">+</span>
                        </span>
                      </div>
                    </div>

                    <!-- Kompakt (Flat 3-Column Vertical Mini-Tiles WITHOUT Category Headers) -->
                    <div v-else-if="globalViewMode === 'compact'" key="compact" class="view-mini-compact">
                      <div
                        v-for="sample in [
                          { n: 'Kartoffeln', cat: 'Obst & Gemüse', color: '#22c55e', q: 1 },
                          { n: 'Käse', cat: 'Kühlregal & Molkerei', color: '#f59e0b', q: 2 },
                          { n: 'Hackfleisch', cat: 'Fleisch & Fisch', color: '#ef4444', q: 1 },
                          { n: 'Milch', cat: 'Kühlregal & Molkerei', color: '#38bdf8', q: 2 },
                          { n: 'Kaffee', cat: 'Frühstück & Kaffee', color: '#ec4899', q: 1 },
                          { n: 'Mineralwasser', cat: 'Getränke', color: '#06b6d4', q: 1 }
                        ]"
                        :key="sample.n"
                        class="view-mini-tile view-mini-tile--mixed"
                        :style="{ '--mini-accent': sample.color }"
                      >
                        <span class="view-mini-compact-accent"></span>
                        <CategoryIcon :name="sample.n" :category="sample.cat" :size="18" />
                        <span class="view-mini-tile-name">{{ sample.n }}</span>
                        <span class="view-mini-tile-pill">
                          <span>−</span>
                          <span class="view-mini-pill-qty">{{ sample.q }}</span>
                          <span class="view-mini-pill-plus" :style="{ backgroundColor: sample.color }">+</span>
                        </span>
                      </div>
                    </div>

                    <!-- Liste (Grouped Glass Card with Integrated Category Band & Hairline Rows) -->
                    <div v-else key="rows" class="view-mini-rows-group">
                      <div class="view-mini-rows-header">
                        <span class="view-mini-cat-dot"></span>
                        <span>OBST &amp; GEMÜSE</span>
                      </div>
                      <div class="view-mini-rows">
                        <div
                          v-for="sample in [
                            { n: 'Kartoffeln', sub: 'Bio · 2 kg', q: 1 },
                            { n: 'Zwiebel', sub: 'Rot', q: 2 }
                          ]"
                          :key="sample.n"
                          class="view-mini-row"
                        >
                          <CategoryIcon :name="sample.n" category="Obst & Gemüse" :size="16" />
                          <div class="view-mini-row-text">
                            <span class="view-mini-row-title">{{ sample.n }}</span>
                            <span class="view-mini-row-sub">{{ sample.sub }}</span>
                          </div>
                          <span class="view-mini-row-stepper">
                            <span>−</span>
                            <span>{{ sample.q }}</span>
                            <span class="view-mini-row-plus">+</span>
                          </span>
                        </div>
                      </div>
                    </div>
                  </transition>
                </div>
                <div class="view-mini-preview-caption">{{ viewPreviewCaption }}</div>
              </div>
            </div>

            <div class="profile-row-divider"></div>

            <div class="profile-control-block">
              <div class="profile-control-head">
                <svg viewBox="0 0 24 24" width="18" height="18" fill="#a855f7">
                  <path d="M12 3a9 9 0 1 0 0 18c.83 0 1.5-.67 1.5-1.5 0-.39-.15-.74-.39-1.01-.23-.26-.38-.61-.38-.99 0-.83.67-1.5 1.5-1.5H16c2.76 0 5-2.24 5-5 0-4.42-4.03-8-9-8z"/>
                </svg>
                <span>Design-Stil</span>
              </div>
              <div class="profile-seg-control" role="group" aria-label="Design-Stil wählen">
                <button
                  type="button"
                  class="profile-seg-btn"
                  :class="{ active: currentDesignStyle === 'classic' }"
                  @click="selectDesignStyle('classic')"
                >
                  Klassisch
                </button>
                <button
                  type="button"
                  class="profile-seg-btn"
                  :class="{ active: currentDesignStyle === 'glass' }"
                  @click="selectDesignStyle('glass')"
                >
                  Glass
                </button>
              </div>
            </div>
          </div>
        </section>

        <!-- GROUP 2: LISTEN & DATEN -->
        <section class="profile-group">
          <div class="profile-group-label">LISTEN &amp; DATEN</div>
          <div class="profile-group-card">
            <button type="button" class="profile-nav-row" @click="showTemplatesModal = true">
              <div class="profile-row-leading">
                <span class="profile-row-icon" style="color: #38bdf8;">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M19 3H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm-5 14H7v-2h7v2zm3-4H7v-2h10v2zm0-4H7V7h10v2z"/></svg>
                </span>
                <span class="profile-row-title">Vorlagen</span>
              </div>
              <div class="profile-row-trailing">
                <span class="profile-count-badge">{{ templatesCount === 1 ? '1 Vorlage' : `${templatesCount} Vorlagen` }}</span>
                <svg viewBox="0 0 24 24" width="18" height="18" fill="#64748b"><path d="M8.59 16.59L13.17 12 8.59 7.41 10 6l6 6-6 6-1.41-1.41z"/></svg>
              </div>
            </button>

            <div class="profile-row-divider"></div>

            <button type="button" class="profile-nav-row" @click="showBonusCardsSheet = true">
              <div class="profile-row-leading">
                <span class="profile-row-icon" style="color: #22c55e;">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M20 4H4c-1.11 0-1.99.89-1.99 2L2 18c0 1.11.89 2 2 2h16c1.11 0 2-.89 2-2V6c0-1.11-.89-2-2-2zm0 14H4v-6h16v6zm0-10H4V6h16v2z"/></svg>
                </span>
                <span class="profile-row-title">Bonuskarten</span>
              </div>
              <div class="profile-row-trailing">
                <span class="profile-count-badge">{{ bonusCardsCount }} von {{ shoppingLists.length }} hinterlegt</span>
                <svg viewBox="0 0 24 24" width="18" height="18" fill="#64748b"><path d="M8.59 16.59L13.17 12 8.59 7.41 10 6l6 6-6 6-1.41-1.41z"/></svg>
              </div>
            </button>

            <div class="profile-row-divider"></div>

            <button type="button" class="profile-nav-row" @click="showLearnedMappingsModal = true">
              <div class="profile-row-leading">
                <span class="profile-row-icon" style="color: #f59e0b;">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M12 2a7 7 0 0 0-7 7c0 2.38 1.19 4.47 3 5.74V17a1 1 0 0 0 1 1h6a1 1 0 0 0 1-1v-2.26c1.81-1.27 3-3.36 3-5.74a7 7 0 0 0-7-7zm2 17h-4v1a1 1 0 0 0 1 1h2a1 1 0 0 0 1-1v-1z"/></svg>
                </span>
                <span class="profile-row-title">Gelernte Zuordnungen</span>
              </div>
              <div class="profile-row-trailing">
                <span class="profile-count-badge">{{ mappingsCount === 0 ? 'Keine' : (mappingsCount === 1 ? '1 Eintrag' : `${mappingsCount} Einträge`) }}</span>
                <svg viewBox="0 0 24 24" width="18" height="18" fill="#64748b"><path d="M8.59 16.59L13.17 12 8.59 7.41 10 6l6 6-6 6-1.41-1.41z"/></svg>
              </div>
            </button>
          </div>
        </section>

        <!-- GROUP 3: EINKAUFS-VERHALTEN -->
        <section class="profile-group">
          <div class="profile-group-label">EINKAUFS-VERHALTEN</div>
          <div class="profile-group-card">
            <div class="profile-toggle-row">
              <div class="profile-row-leading">
                <span class="profile-row-icon" style="color: #38bdf8;">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M12 7c-2.76 0-5 2.24-5 5s2.24 5 5 5 5-2.24 5-5-2.24-5-5-5zM2 13h2a1 1 0 0 0 0-2H2a1 1 0 0 0 0 2zm18 0h2a1 1 0 0 0 0-2h-2a1 1 0 0 0 0 2zM11 2v2a1 1 0 0 0 2 0V2a1 1 0 0 0-2 0zm0 18v2a1 1 0 0 0 2 0v-2a1 1 0 0 0-2 0z"/></svg>
                </span>
                <div class="profile-row-text">
                  <span class="profile-row-title">Bildschirm wachhalten</span>
                  <span class="profile-row-sub">Display bleibt beim Einkaufen an</span>
                </div>
              </div>
              <label class="ks-switch">
                <input type="checkbox" v-model="user.keep_screen_awake" @change="handleToggleKeepScreenAwake" />
                <span class="ks-switch-slider"></span>
              </label>
            </div>

            <div class="profile-row-divider"></div>

            <div class="profile-toggle-row">
              <div class="profile-row-leading">
                <span class="profile-row-icon" style="color: #ec4899;">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M15 4H9c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h6c1.1 0 2-.9 2-2V6c0-1.1-.9-2-2-2zm0 14H9V6h6v12zM4 8H2v8h2V8zm18 0h-2v8h2V8z"/></svg>
                </span>
                <div class="profile-row-text">
                  <span class="profile-row-title">Haptisches Feedback</span>
                  <span class="profile-row-sub">Kurze Vibration beim Abhaken</span>
                </div>
              </div>
              <label class="ks-switch">
                <input type="checkbox" v-model="user.haptic_feedback_enabled" @change="handleToggleHapticFeedback" />
                <span class="ks-switch-slider"></span>
              </label>
            </div>

            <div class="profile-row-divider"></div>

            <div class="profile-toggle-row">
              <div class="profile-row-leading">
                <span class="profile-row-icon" style="color: #22c55e;">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M17.65 6.35A7.958 7.958 0 0 0 12 4c-4.42 0-7.99 3.58-7.99 8s3.57 8 7.99 8c3.73 0 6.84-2.55 7.73-6h-2.08A5.99 5.99 0 0 1 12 18c-3.31 0-6-2.69-6-6s2.69-6 6-6c1.66 0 3.14.69 4.22 1.78L13 11h7V4l-2.35 2.35z"/></svg>
                </span>
                <div class="profile-row-text">
                  <span class="profile-row-title">Nachkauf-Vorschläge</span>
                  <span class="profile-row-sub">Hinweise für bald leere Artikel</span>
                </div>
              </div>
              <label class="ks-switch">
                <input type="checkbox" v-model="user.show_restock_suggestions" @change="handleToggleRestockSuggestions" />
                <span class="ks-switch-slider"></span>
              </label>
            </div>

            <div class="profile-row-divider"></div>

            <div class="profile-toggle-row">
              <div class="profile-row-leading">
                <span class="profile-row-icon" style="color: #fbbf24;">
                  <UiIcon name="ui-kassenbon" :size="18" color="#fbbf24" />
                </span>
                <div class="profile-row-text">
                  <span class="profile-row-title">Geschätzten Warenwert anzeigen</span>
                  <span class="profile-row-sub">Summe oben in offenen Listen</span>
                </div>
              </div>
              <label class="ks-switch">
                <input type="checkbox" v-model="user.show_price_estimate" @change="handleTogglePriceEstimate" />
                <span class="ks-switch-slider"></span>
              </label>
            </div>

            <div class="profile-row-divider"></div>

            <div class="profile-toggle-row">
              <div class="profile-row-leading">
                <span class="profile-row-icon" style="color: #38bdf8;">
                  <UiIcon name="ui-angebot" :size="18" color="#38bdf8" />
                </span>
                <div class="profile-row-text">
                  <span class="profile-row-title">Pfand in Warenwert berücksichtigen</span>
                  <span class="profile-row-sub">Geschätztes Flaschen- &amp; Kastenpfand im Listenkopf einrechnen und in der Übersicht separat ausweisen.</span>
                </div>
              </div>
              <label class="ks-switch">
                <input type="checkbox" v-model="user.include_deposit_in_estimate" @change="handleToggleDepositEstimate" />
                <span class="ks-switch-slider"></span>
              </label>
            </div>

            <div class="profile-row-divider"></div>

            <div class="profile-toggle-row">
              <div class="profile-row-leading">
                <span class="profile-row-icon" style="color: #38bdf8;">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <circle cx="6" cy="18" r="2.5"></circle>
                    <circle cx="18" cy="6" r="2.5"></circle>
                    <path d="M8.5 18h5.5a3 3 0 0 0 0-6H10a3 3 0 0 1 0-6h5.5"></path>
                  </svg>
                </span>
                <div class="profile-row-text">
                  <span class="profile-row-title">Laufweg automatisch lernen</span>
                  <span class="profile-row-sub">Analysiert deine Abhak-Reihenfolge beim Einkaufen und schlägt dir als Listen-Ersteller regelmäßig Laufweg-Optimierungen vor (nur bei Einzel-Einkäufen).</span>
                </div>
              </div>
              <label class="ks-switch">
                <input type="checkbox" v-model="user.route_learning_enabled" @change="handleToggleRouteLearning" />
                <span class="ks-switch-slider"></span>
              </label>
            </div>
          </div>
        </section>
      </div>

      <!-- TAB 2: MITTEILUNGEN (Nachrichtencenter + Push-Einstellungen) -->
      <div v-if="activeTab === 'notifications'" class="tab-content profile-groups-stack">
        <!-- SECTION 1: OFFENE ANFRAGEN & EINLADUNGEN -->
        <section class="profile-group">
          <div class="profile-group-label">OFFENE ANFRAGEN</div>
          <div class="profile-group-card">
            <div
              v-if="incomingJoinRequests.length === 0 && pendingInvitations.length === 0"
              class="inbox-empty-row"
            >
              Keine offenen Anfragen
            </div>

            <template v-else>
              <div
                v-for="(req, idx) in incomingJoinRequests"
                :key="'req-' + req.id"
                class="inbox-request-card"
                :class="{ 'has-border-top': idx > 0 }"
              >
                <div class="inbox-req-top">
                  <StoreLogo :name="req.list_name" :size="34" />
                  <div class="inbox-req-info">
                    <div class="inbox-req-title">{{ req.display_name }}</div>
                    <div class="inbox-req-sub">
                      <span>möchte <strong>{{ req.list_name }}</strong> beitreten</span>
                      <span v-if="req.created_at"> · {{ formatRelativeTime(req.created_at) }}</span>
                    </div>
                    <div v-if="req.email" class="inbox-req-email">{{ req.email }}</div>
                  </div>
                </div>
                <div class="inbox-req-actions">
                  <button
                    type="button"
                    class="inbox-btn-approve"
                    :disabled="!isOnline || isProcessingReq(req.id)"
                    @click="handleJoinRequestAction(req, 'approve')"
                  >
                    {{ getReqActionLabel(req.id, 'approve', 'Freigeben') }}
                  </button>
                  <button
                    type="button"
                    class="inbox-btn-reject"
                    :disabled="!isOnline || isProcessingReq(req.id)"
                    @click="handleJoinRequestAction(req, 'reject')"
                  >
                    {{ getReqActionLabel(req.id, 'reject', 'Ablehnen') }}
                  </button>
                </div>
              </div>

              <div
                v-for="(inv, idx) in pendingInvitations"
                :key="'inv-' + inv.id"
                class="inbox-request-card"
                :class="{ 'has-border-top': incomingJoinRequests.length > 0 || idx > 0 }"
              >
                <div class="inbox-req-top">
                  <StoreLogo :name="inv.list_name" :size="34" />
                  <div class="inbox-req-info">
                    <div class="inbox-req-title">{{ inv.list_name }}</div>
                    <div class="inbox-req-sub">Einladung von {{ inv.inviter_name }}</div>
                  </div>
                </div>
                <div class="inbox-req-actions">
                  <button
                    type="button"
                    class="inbox-btn-approve"
                    :disabled="!isOnline || isProcessingReq(inv.id)"
                    @click="handleInvitationAction(inv, 'accept')"
                  >
                    {{ getReqActionLabel(inv.id, 'accept', 'Annehmen') }}
                  </button>
                  <button
                    type="button"
                    class="inbox-btn-reject"
                    :disabled="!isOnline || isProcessingReq(inv.id)"
                    @click="handleInvitationAction(inv, 'decline')"
                  >
                    {{ getReqActionLabel(inv.id, 'decline', 'Ablehnen') }}
                  </button>
                </div>
              </div>
            </template>
          </div>
        </section>

        <!-- SECTION 2: AKTUELLE MITTEILUNGEN -->
        <section class="profile-group">
          <div class="profile-group-head-row">
            <span class="profile-group-label">MITTEILUNGEN</span>
            <button
              v-if="hasClearableNotifications"
              type="button"
              class="inbox-mark-all-btn"
              style="color: #94a3b8;"
              @click="clearAllNotifications"
            >
              Leeren
            </button>
          </div>
          <div class="profile-group-card">
            <div v-if="displayedNotifications.length === 0" class="inbox-empty-row">
              Keine aktuellen Mitteilungen
            </div>
            <div
              v-for="(notif, idx) in displayedNotifications"
              :key="notif.id"
              class="inbox-notif-row inbox-notif-row--wrap"
              :class="{
                'has-border-top': idx > 0,
                'inbox-notif-row--route-opt': notif.event_type === 'route_optimization'
              }"
              role="button"
              tabindex="0"
              @click="openNotificationItem(notif)"
              @keyup.enter="openNotificationItem(notif)"
            >
              <div class="inbox-notif-body">
                <div class="inbox-notif-top">
                  <span class="inbox-notif-title">{{ notif.title }}</span>
                  <span class="inbox-notif-time">{{ formatRelativeTime(notif.created_at) }}</span>
                </div>
                <div class="inbox-notif-text">{{ notif.body }}</div>
                <div v-if="notif.event_type === 'route_optimization'" class="inbox-route-opt-actions">
                  <button
                    type="button"
                    class="inbox-route-review-btn"
                    @click.stop="openRouteSuggestionModal(notif.suggestion_id || notif.list_id)"
                  >
                    Vorschlag prüfen
                  </button>
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- SECTION 3: PUSH-EINSTELLUNGEN (Concept A Grouped Nordic Settings) -->
        <section class="profile-group">
          <div class="profile-group-head-row">
            <span class="profile-group-label">PUSH-EINSTELLUNGEN</span>
            <span v-if="!user.settings_push_async_events" class="status-badge status-badge--disabled">Aus</span>
            <span v-else-if="permissionStatus === 'granted'" class="status-badge status-badge--active">
              <span class="status-dot"></span> Aktiv
            </span>
            <span v-else-if="permissionStatus === 'denied'" class="status-badge status-badge--denied">Blockiert</span>
            <span v-else class="status-badge status-badge--pending">Inaktiv</span>
          </div>

          <div class="profile-group-card">
            <div class="profile-toggle-row">
              <div class="profile-row-leading">
                <span class="profile-row-icon" style="color: #38bdf8;">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M12 22c1.1 0 2-.9 2-2h-4c0 1.1.9 2 2 2zm6-6v-5c0-3.07-1.63-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.64 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2z"/></svg>
                </span>
                <div class="profile-row-text">
                  <span class="profile-row-title">Benachrichtigungen erlauben</span>
                  <span class="profile-row-sub">{{ user.settings_push_async_events ? 'Push-Mitteilungen aktiv' : 'Alle Mitteilungen stummgeschaltet' }}</span>
                </div>
              </div>
              <label class="ks-switch">
                <input type="checkbox" v-model="user.settings_push_async_events" @change="handleTogglePushAsync" />
                <span class="ks-switch-slider"></span>
              </label>
            </div>

            <template v-if="user.settings_push_async_events">
              <div class="profile-row-divider"></div>

              <div v-if="permissionStatus !== 'granted'" class="profile-toggle-row">
                <div class="profile-row-leading">
                  <span class="profile-row-icon" :style="{ color: permissionStatus === 'denied' ? '#ef4444' : '#f59e0b' }">
                    <UiIcon :name="permissionStatus === 'denied' ? 'ui-ausverkauft' : 'ui-wenns-passt'" :size="18" :color="permissionStatus === 'denied' ? '#ef4444' : '#f59e0b'" />
                  </span>
                  <div class="profile-row-text">
                    <span class="profile-row-title">{{ permissionStatus === 'denied' ? 'Im System blockiert' : 'Geräte-Berechtigung' }}</span>
                    <span class="profile-row-sub">{{ permissionStatus === 'denied' ? 'In den App-Einstellungen aktivieren' : 'Für Push auf diesem Gerät freigeben' }}</span>
                  </div>
                </div>
                <button
                  type="button"
                  class="profile-inline-pill-btn"
                  :disabled="isPermissionLoading"
                  @click="enableNotifications"
                >
                  {{ permissionStatus === 'denied' ? 'Prüfen' : 'Aktivieren' }}
                </button>
              </div>

              <div v-else class="profile-toggle-row">
                <div class="profile-row-leading">
                  <span class="profile-row-icon" style="color: #22c55e;">
                    <UiIcon name="ui-verfuegbar" :size="18" color="#22c55e" />
                  </span>
                  <div class="profile-row-text">
                    <span class="profile-row-title">Test-Benachrichtigung</span>
                    <span class="profile-row-sub">Zustellung auf diesem Gerät prüfen</span>
                  </div>
                </div>
                <button
                  type="button"
                  class="profile-inline-pill-btn"
                  :disabled="isTestingNotification || !isOnline"
                  @click="sendTest"
                >
                  {{ isTestingNotification ? 'Sendet...' : 'Test senden' }}
                </button>
              </div>

              <div class="profile-row-divider"></div>

              <div class="profile-toggle-row">
                <div class="profile-row-leading">
                  <span class="profile-row-icon" style="color: #38bdf8;">
                    <UiIcon name="ui-plus" :size="17" color="#38bdf8" />
                  </span>
                  <div class="profile-row-text">
                    <span class="profile-row-title">Neue Artikel</span>
                    <span class="profile-row-sub">Wenn Artikel hinzugefügt werden</span>
                  </div>
                </div>
                <label class="ks-switch">
                  <input type="checkbox" v-model="user.settings_push_new_items" @change="() => updateProfile(true)" />
                  <span class="ks-switch-slider"></span>
                </label>
              </div>

              <div class="profile-row-divider"></div>

              <div class="profile-toggle-row">
                <div class="profile-row-leading">
                  <span class="profile-row-icon" style="color: #4ade80;">
                    <UiIcon name="ui-verfuegbar" :size="17" color="#4ade80" />
                  </span>
                  <div class="profile-row-text">
                    <span class="profile-row-title">Erledigte Artikel</span>
                    <span class="profile-row-sub">Wenn im Laden abgehakt wird</span>
                  </div>
                </div>
                <label class="ks-switch">
                  <input type="checkbox" v-model="user.settings_push_completed_items" @change="() => updateProfile(true)" />
                  <span class="ks-switch-slider"></span>
                </label>
              </div>

              <div class="profile-row-divider"></div>

              <div class="profile-toggle-row">
                <div class="profile-row-leading">
                  <span class="profile-row-icon" style="color: #94a3b8;">
                    <UiIcon name="ui-loeschen" :size="17" color="#94a3b8" />
                  </span>
                  <div class="profile-row-text">
                    <span class="profile-row-title">Aufgeräumte Artikel</span>
                    <span class="profile-row-sub">Wenn erledigte Artikel entfernt werden</span>
                  </div>
                </div>
                <label class="ks-switch">
                  <input type="checkbox" v-model="user.settings_push_cleared_items" @change="() => updateProfile(true)" />
                  <span class="ks-switch-slider"></span>
                </label>
              </div>

              <div class="profile-row-divider"></div>

              <div class="profile-toggle-row">
                <div class="profile-row-leading">
                  <span class="profile-row-icon" style="color: #f59e0b;">
                    <UiIcon name="ui-markt" :size="17" color="#f59e0b" />
                  </span>
                  <div class="profile-row-text">
                    <span class="profile-row-title">„Ich gehe einkaufen!“</span>
                    <span class="profile-row-sub">Kündigt gestartete Einkäufe an</span>
                  </div>
                </div>
                <label class="ks-switch">
                  <input type="checkbox" v-model="user.settings_push_shopping_started" @change="() => updateProfile(true)" />
                  <span class="ks-switch-slider"></span>
                </label>
              </div>

              <div class="profile-row-divider"></div>

              <div class="profile-toggle-row">
                <div class="profile-row-leading">
                  <span class="profile-row-icon" style="color: #a855f7;">
                    <UiIcon name="ui-kassenbon" :size="17" color="#a855f7" />
                  </span>
                  <div class="profile-row-text">
                    <span class="profile-row-title">Einkauf abgeschlossen</span>
                    <span class="profile-row-sub">Meldung nach beendetem Einkauf</span>
                  </div>
                </div>
                <label class="ks-switch">
                  <input type="checkbox" v-model="user.settings_push_shopping_done" @change="() => updateProfile(true)" />
                  <span class="ks-switch-slider"></span>
                </label>
              </div>

              <div class="profile-row-divider"></div>

              <div class="profile-toggle-row">
                <div class="profile-row-leading">
                  <span class="profile-row-icon" style="color: #38bdf8;">
                    <svg viewBox="0 0 24 24" width="17" height="17" fill="currentColor"><path d="M16 11c1.66 0 2.99-1.34 2.99-3S17.66 5 16 5c-1.66 0-3 1.34-3 3s1.34 3 3 3zm-8 0c1.66 0 2.99-1.34 2.99-3S9.66 5 8 5C6.34 5 5 6.34 5 8s1.34 3 3 3zm0 2c-2.33 0-7 1.17-7 3.5V19h14v-2.5c0-2.33-4.67-3.5-7-3.5zm8 0c-.29 0-.62.02-.97.05 1.16.84 1.97 1.97 1.97 3.45V19h6v-2.5c0-2.33-4.67-3.5-7-3.5z"/></svg>
                  </span>
                  <div class="profile-row-text">
                    <span class="profile-row-title">Mitglieder &amp; Anfragen</span>
                    <span class="profile-row-sub">Beitrittsanfragen und Freigaben</span>
                  </div>
                </div>
                <label class="ks-switch">
                  <input type="checkbox" v-model="user.settings_push_members" @change="() => updateProfile(true)" />
                  <span class="ks-switch-slider"></span>
                </label>
              </div>
            </template>
          </div>
        </section>
      </div>

      <!-- TAB 3: SICHERHEIT (Concept A Grouped Nordic Settings) -->
      <div v-if="activeTab === 'security'" class="tab-content profile-groups-stack">
        <!-- PASSWORT ÄNDERN -->
        <section class="profile-group">
          <div class="profile-group-label">PASSWORT ÄNDERN</div>
          <div class="profile-group-card profile-group-padded">
            <div class="ks-field" style="margin-bottom: 14px;">
              <input type="password" v-model="passwordData.oldPassword" placeholder=" " :disabled="!isOnline" />
              <label>Aktuelles Passwort</label>
            </div>
            <div class="ks-field" style="margin-bottom: 14px;">
              <input type="password" v-model="passwordData.newPassword" placeholder=" " :disabled="!isOnline" />
              <label>Neues Passwort</label>
            </div>
            <div class="ks-field" style="margin-bottom: 16px;">
              <input type="password" v-model="passwordData.confirmPassword" placeholder=" " :disabled="!isOnline" />
              <label>Passwort bestätigen</label>
            </div>
            <button
              @click="changePassword"
              :disabled="!isOnline || isLoading"
              class="ks-btn-pill-primary full-width"
            >
              Passwort ändern
            </button>
          </div>
        </section>

        <!-- ADMINISTRATION (Admin-only) -->
        <section v-if="user.is_admin" class="profile-group">
          <div class="profile-group-label">ADMINISTRATION</div>
          <div class="profile-group-card">
            <button type="button" class="profile-nav-row" @click="router.push('/admin')">
              <div class="profile-row-leading">
                <span class="profile-row-icon" style="color: #38bdf8;">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M12 1 3 5v6c0 5.55 3.84 10.74 9 12 5.16-1.26 9-6.45 9-12V5l-9-4zm0 10.99h7c-.53 4.12-3.28 7.79-7 8.94V12H5V6.3l7-3.11v8.8z"/></svg>
                </span>
                <div class="profile-row-text">
                  <span class="profile-row-title">Zum Admin Dashboard</span>
                  <span class="profile-row-sub">Benutzerverwaltung &amp; Freischaltungen</span>
                </div>
              </div>
              <svg viewBox="0 0 24 24" width="18" height="18" fill="#64748b"><path d="M8.59 16.59L13.17 12 8.59 7.41 10 6l6 6-6 6-1.41-1.41z"/></svg>
            </button>
          </div>
        </section>

        <!-- SITZUNG -->
        <section class="profile-group">
          <div class="profile-group-label">SITZUNG</div>
          <div class="profile-group-card">
            <button type="button" class="profile-nav-row" @click="logout">
              <div class="profile-row-leading">
                <span class="profile-row-icon" style="color: #cbd5e1;">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M5 21q-.825 0-1.412-.587Q3 19.825 3 19V5q0-.825.588-1.412Q4.175 3 5 3h7v2H5v14h7v2Zm11-4-1.375-1.45 2.55-2.55H9v-2h8.175l-2.55-2.55L16 7l5 5Z"/></svg>
                </span>
                <div class="profile-row-text">
                  <span class="profile-row-title">Abmelden</span>
                  <span class="profile-row-sub">Sitzung auf diesem Gerät beenden</span>
                </div>
              </div>
              <svg viewBox="0 0 24 24" width="18" height="18" fill="#64748b"><path d="M8.59 16.59L13.17 12 8.59 7.41 10 6l6 6-6 6-1.41-1.41z"/></svg>
            </button>
          </div>
        </section>

        <!-- GEFAHRENZONE -->
        <section class="profile-group">
          <div class="profile-group-label" style="color: #f87171;">GEFAHRENZONE</div>
          <div class="profile-group-card" style="border-color: rgba(239, 68, 68, 0.3);">
            <button type="button" class="profile-nav-row" :disabled="!isOnline" @click="openDeleteAccountModal">
              <div class="profile-row-leading">
                <span class="profile-row-icon" style="color: #ef4444; background: rgba(239, 68, 68, 0.14);">
                  <UiIcon name="ui-loeschen" :size="18" color="#ef4444" />
                </span>
                <div class="profile-row-text">
                  <span class="profile-row-title" style="color: #f87171;">Konto dauerhaft löschen</span>
                  <span class="profile-row-sub">Alle persönlichen Daten unwiderruflich entfernen</span>
                </div>
              </div>
              <svg viewBox="0 0 24 24" width="18" height="18" fill="#f87171"><path d="M8.59 16.59L13.17 12 8.59 7.41 10 6l6 6-6 6-1.41-1.41z"/></svg>
            </button>
          </div>
        </section>
      </div>
    </div>

    <LearnedMappingsModal
      :is-open="showLearnedMappingsModal"
      @close="showLearnedMappingsModal = false"
    />

    <!-- MODAL: KONTO LÖSCHEN BESTÄTIGEN -->
    <div v-if="showDeleteAccountModal" class="ks-sheet-scrim" @click="closeDeleteAccountModal" style="display: flex; align-items: center; justify-content: center; z-index: 100;">
      <div class="ks-modal-card" @click.stop style="max-width: 480px; width: 90%; padding: 24px; background: var(--ks-surface, #1e293b); border: 1px solid rgba(239, 68, 68, 0.35); border-radius: 20px; box-shadow: 0 16px 48px rgba(0, 0, 0, 0.6);">
        <div style="display: flex; align-items: center; gap: 12px; margin-bottom: 14px;">
          <div style="width: 42px; height: 42px; border-radius: 12px; background: rgba(239, 68, 68, 0.15); border: 1px solid rgba(239, 68, 68, 0.3); display: flex; align-items: center; justify-content: center; font-size: 20px; flex-shrink: 0;">
            ⚠️
          </div>
          <div>
            <h2 style="font-size: 18px; font-weight: 700; color: #f8fafc; margin: 0;">Konto dauerhaft löschen?</h2>
            <p style="font-size: 12px; color: var(--ks-text-muted, #94a3b8); margin: 2px 0 0;">Diese Aktion ist unwiderruflich.</p>
          </div>
        </div>

        <p style="font-size: 13px; line-height: 1.5; color: #cbd5e1; margin-bottom: 12px;">
          Folgende Daten werden dauerhaft und ohne Wiederherstellungsmöglichkeit entfernt:
        </p>
        <ul style="font-size: 13px; line-height: 1.6; color: #94a3b8; margin: 0 0 16px 18px; padding: 0;">
          <li>Dein Benutzerkonto und deine Profilinformationen</li>
          <li>Alle persönlichen Einkaufslisten und deren Einträge</li>
          <li>Deine Mitgliedschaften in geteilten Listen (geteilte Listen bleiben für verbleibende Mitglieder erhalten)</li>
          <li>Alle Push-Benachrichtigungsregistrierungen und Sitzungsdaten</li>
        </ul>

        <div v-if="deleteAccountError" class="ks-error-banner" style="background: rgba(239, 68, 68, 0.15); border: 1px solid rgba(239, 68, 68, 0.4); border-radius: 10px; padding: 10px 14px; color: #fca5a5; font-size: 13px; margin-bottom: 16px;">
          {{ deleteAccountError }}
        </div>

        <div class="ks-field" style="margin-bottom: 24px;">
          <input
            type="password"
            v-model="deleteAccountPassword"
            placeholder=" "
            @keyup.enter="confirmDeleteAccount"
            :disabled="isDeletingAccount"
          />
          <label>Aktuelles Passwort zur Bestätigung</label>
        </div>

        <div style="display: flex; gap: 12px; justify-content: flex-end;">
          <button
            class="ks-btn-pill-secondary"
            @click="closeDeleteAccountModal"
            :disabled="isDeletingAccount"
            style="flex: 1;"
          >
            Abbrechen
          </button>
          <button
            class="ks-btn-pill-danger"
            @click="confirmDeleteAccount"
            :disabled="!deleteAccountPassword || isDeletingAccount || !isOnline"
            style="flex: 1; display: flex; align-items: center; justify-content: center; gap: 8px;"
          >
            <span v-if="isDeletingAccount" class="spinner"></span>
            <span>{{ isDeletingAccount ? 'Wird gelöscht...' : 'Endgültig löschen' }}</span>
          </button>
        </div>
      </div>
    </div>

    <!-- DEDICATED STANDALONE MODAL: BONUSKARTE HINTERLEGEN / ÄNDERN -->
    <LoyaltyCardEditModal
      :is-open="showCardEditModal"
      :list="selectedCardList"
      :is-payback="isEditingPaybackCard"
      :existing-card="isEditingPaybackCard ? paybackState.card : (selectedCardList ? loyaltyCardsMap[selectedCardList.id] : null)"
      @close="showCardEditModal = false; isEditingPaybackCard = false;"
      @saved="handleCardSaved"
    />

    <!-- CONFIRM DELETE CARD MODAL (TELEPORTED TO BODY) -->
    <teleport to="body">
      <div v-if="showDeleteCardConfirm" class="ks-confirm-modal-overlay" @click.self="showDeleteCardConfirm = false">
        <div class="ks-confirm-modal-card">
          <div class="ks-confirm-modal-header">
            <StoreLogo v-if="cardToDeleteList" :name="cardToDeleteList.name" :size="32" />
            <h3 class="ks-confirm-title">Bonuskarte entfernen?</h3>
          </div>
          <p class="ks-confirm-desc">
            Möchtest du die hinterlegte Bonuskarte für <strong class="ks-highlight-name">„{{ cardToDeleteList?.name }}“</strong> wirklich löschen?
          </p>
          <div class="ks-confirm-actions">
            <button class="ks-btn-modal-cancel" @click="showDeleteCardConfirm = false">
              Abbrechen
            </button>
            <button class="ks-btn-modal-danger" @click="executeDeleteCard">
              Löschen
            </button>
          </div>
        </div>
      </div>
    </teleport>

    <!-- DEDICATED BONUSKARTEN SHEET -->
    <transition name="scrim-fade">
      <div v-if="showBonusCardsSheet" class="ks-sheet-scrim" @click="showBonusCardsSheet = false"></div>
    </transition>
    <transition name="sheet-slide">
      <div v-if="showBonusCardsSheet" class="ks-sheet ks-sheet--bonus" :style="bonusCardsDrag.sheetStyle" @click.stop>
        <div class="ks-sheet-drag-header" @touchstart="bonusCardsDrag.onTouchStart" @touchmove="bonusCardsDrag.onTouchMove" @touchend="bonusCardsDrag.onTouchEnd" style="touch-action: none; cursor: grab;">
          <div class="ks-sheet__handle"></div>
          <div class="ks-sheet-header-row">
            <div class="ks-sheet-header-titles">
              <h3 class="ks-sheet-title">Bonuskarten</h3>
              <p class="ks-sheet-subtitle">{{ bonusCardsCount }} von {{ shoppingLists.length }} hinterlegt</p>
            </div>
            <button type="button" class="ks-sheet-close-btn" @click="showBonusCardsSheet = false" aria-label="Schließen">
              <UiIcon name="ui-schliessen" :size="18" color="#cbd5e1" />
            </button>
          </div>
        </div>

        <div class="bonus-sheet-scroll">
          <!-- GLOBAL PAYBACK CARD -->
          <div class="payback-global-card">
            <div class="payback-global-header">
              <div class="loyalty-list-info">
                <StoreLogo name="PAYBACK" :size="38" />
                <div class="loyalty-list-text">
                  <div class="loyalty-list-name">PAYBACK-Karte (Global)</div>
                  <div class="loyalty-list-status">
                    <span v-if="paybackState.card" class="loyalty-status-badge has-card">
                      <span class="status-check">✓</span>
                      <span class="card-digits">{{ maskCardCode(paybackState.card.code_value) }}</span>
                    </span>
                    <span v-else class="loyalty-status-badge no-card">Nicht hinterlegt</span>
                  </div>
                </div>
              </div>
              <div class="loyalty-list-actions">
                <button v-if="!paybackState.card" class="ks-btn-action-primary" @click="openPaybackModal">+ Code</button>
                <template v-else>
                  <button class="ks-btn-action-edit" @click="openPaybackModal">Ändern</button>
                  <button class="ks-btn-action-delete" @click="showDeletePaybackConfirm = true" aria-label="PAYBACK entfernen">
                    <UiIcon name="ui-loeschen" :size="16" color="currentColor" />
                  </button>
                </template>
              </div>
            </div>

            <div v-if="paybackState.card" class="payback-market-selector">
              <div class="payback-market-label">An der Kasse mit anzeigen bei:</div>
              <div v-if="shoppingLists.length === 0" class="payback-market-empty">
                Noch keine Listen vorhanden
              </div>
              <div v-else class="payback-market-chips-wrap">
                <button
                  v-for="list in shoppingLists"
                  :key="`pb-chip-${list.id}`"
                  type="button"
                  class="payback-market-chip"
                  :class="{ active: isListPaybackLinked(list.id) }"
                  :disabled="togglingPaybackListIds.has(list.id)"
                  @click="handleToggleMarketPayback(list)"
                >
                  <StoreLogo :name="list.name" :size="18" />
                  <span class="payback-chip-name">{{ list.name }}</span>
                  <svg
                    v-if="isListPaybackLinked(list.id)"
                    class="payback-chip-check"
                    viewBox="0 0 24 24"
                    width="14"
                    height="14"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="3"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                  >
                    <polyline points="20 6 9 17 4 12" />
                  </svg>
                </button>
              </div>
            </div>
          </div>

          <div v-if="shoppingLists.length === 0" class="ks-empty-card-state" style="text-align: center; padding: 24px 12px; color: #94a3b8;">
            <p style="margin: 0 0 4px; font-weight: 600;">Noch keine Einkaufslisten vorhanden</p>
          </div>
          <div v-else class="loyalty-lists-container" style="display: flex; flex-direction: column; gap: 10px;">
            <div v-for="list in shoppingLists" :key="list.id" class="loyalty-list-row">
              <div class="loyalty-list-info">
                <StoreLogo :name="list.name" :size="36" />
                <div class="loyalty-list-text">
                  <div class="loyalty-list-name">{{ list.name }}</div>
                  <div class="loyalty-list-status">
                    <span v-if="loyaltyCardsMap[list.id]" class="loyalty-status-badge has-card">
                      <span class="status-check">✓</span>
                      <span class="card-digits">{{ maskCardCode(loyaltyCardsMap[list.id].code_value) }}</span>
                    </span>
                    <span v-else class="loyalty-status-badge no-card">Keine Karte</span>
                  </div>
                </div>
              </div>
              <div class="loyalty-list-actions">
                <button v-if="!loyaltyCardsMap[list.id]" class="ks-btn-action-primary" @click="openCardModal(list)">+ Code</button>
                <template v-else>
                  <button class="ks-btn-action-edit" @click="openCardModal(list)">Ändern</button>
                  <button class="ks-btn-action-delete" @click="confirmDeleteCard(list)" aria-label="Karte entfernen">
                    <UiIcon name="ui-loeschen" :size="16" color="currentColor" />
                  </button>
                </template>
              </div>
            </div>
          </div>
        </div>
      </div>
    </transition>

    <!-- CONFIRM DELETE PAYBACK MODAL -->
    <teleport to="body">
      <div v-if="showDeletePaybackConfirm" class="ks-confirm-overlay" @click.self="showDeletePaybackConfirm = false">
        <div class="ks-confirm-modal">
          <div class="ks-confirm-icon">
            <UiIcon name="ui-loeschen" :size="24" color="#ef4444" />
          </div>
          <h3 class="ks-confirm-title">PAYBACK-Karte löschen</h3>
          <p class="ks-confirm-desc">
            Deine globale PAYBACK-Karte und alle Verknüpfungen zu Einkaufslisten werden entfernt.
          </p>
          <div class="ks-confirm-actions">
            <button class="ks-btn-modal-cancel" @click="showDeletePaybackConfirm = false">Abbrechen</button>
            <button class="ks-btn-modal-danger" @click="executeDeletePayback">Löschen</button>
          </div>
        </div>
      </div>
    </teleport>

    <!-- GLOBAL TEMPLATES MODAL -->
    <TemplatesModal
      :is-open="showTemplatesModal"
      :available-lists="shoppingLists"
      @close="showTemplatesModal = false"
      @applied="handleTemplateApplied"
      @saved="handleTemplateSaved"
    />

    <!-- ROUTE OPTIMIZATION COMPARISON MODAL -->
    <teleport to="body">
      <div
        v-if="showRouteReviewModal && activeRouteSuggestion"
        class="ks-route-modal-overlay"
        @click.self="closeRouteSuggestionModal"
      >
        <div class="ks-route-modal-card" role="dialog" aria-modal="true" aria-labelledby="route-review-title">
          <div class="ks-route-modal-header">
            <div class="ks-route-modal-header-main">
              <div class="ks-route-modal-icon">
                <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <circle cx="6" cy="18" r="2.5"></circle>
                  <circle cx="18" cy="6" r="2.5"></circle>
                  <path d="M8.5 18h5.5a3 3 0 0 0 0-6H10a3 3 0 0 1 0-6h5.5"></path>
                </svg>
              </div>
              <div>
                <h3 id="route-review-title" class="ks-route-modal-title">Laufweg-Optimierung</h3>
                <p class="ks-route-modal-subtitle">
                  {{ activeRouteSuggestion.list_name }} · {{ activeRouteSuggestion.sample_sessions_count }} Einzel-Einkäufe
                </p>
              </div>
            </div>
            <button
              type="button"
              class="ks-route-close-btn"
              :disabled="isResolvingOptimization"
              @click="closeRouteSuggestionModal"
              aria-label="Schließen"
            >
              <UiIcon name="ui-schliessen" :size="18" color="#cbd5e1" />
            </button>
          </div>

          <div class="ks-route-summary-banner">
            <span>{{ movedCategoriesCount }} Kategorien verschoben · vorgeschlagene Reihenfolge für den Markt</span>
          </div>

          <div class="ks-route-compare-list">
            <div
              v-for="row in routeComparisonRows"
              :key="row.name"
              class="ks-route-compare-row"
              :class="{ 'is-moved': row.moved }"
            >
              <span class="ks-route-pos">{{ row.newPos }}</span>
              <span class="ks-route-color-bar" :style="{ backgroundColor: row.color }"></span>
              <span class="ks-route-cat-name">{{ row.name }}</span>
              <span v-if="row.moved" class="ks-route-delta-pill">
                vorher Pos. {{ row.oldPos }}
              </span>
              <span v-else class="ks-route-unchanged-pill">unverändert</span>
            </div>
          </div>

          <div class="ks-route-modal-actions">
            <button
              type="button"
              class="ks-route-btn-primary"
              :disabled="isResolvingOptimization || !isOnline"
              @click="handleApplyRouteOptimization"
            >
              {{ isResolvingOptimization ? 'Wird übernommen…' : 'Laufweg übernehmen' }}
            </button>
            <div class="ks-route-btn-row">
              <button
                type="button"
                class="ks-route-btn-dismiss"
                :disabled="isResolvingOptimization || !isOnline"
                @click="handleDismissRouteOptimization"
              >
                Verwerfen
              </button>
              <button
                type="button"
                class="ks-route-btn-later"
                :disabled="isResolvingOptimization"
                @click="closeRouteSuggestionModal"
              >
                Später
              </button>
            </div>
          </div>
        </div>
      </div>
    </teleport>
  </div>
</template>

<style scoped>
.logout-header-btn {
  color: var(--ks-error);
}

.profile-container {
  display: flex;
  flex-direction: column;
  gap: 18px;
  max-width: 600px;
  margin: 0 auto;
  width: 100%;
}

/* HERO CARD */
.profile-hero-card {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 20px;
  background: rgba(30, 41, 59, 0.45);
  -webkit-backdrop-filter: blur(16px);
  backdrop-filter: blur(16px);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 20px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.25);
}

.hero-top-row {
  display: flex;
  align-items: center;
  gap: 14px;
  width: 100%;
}

.hero-avatar {
  width: 50px;
  height: 50px;
  border-radius: 50%;
  background: linear-gradient(135deg, #0ea5e9, #38bdf8);
  color: #0f172a;
  font-size: 22px;
  font-weight: 800;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 4px 12px rgba(14, 165, 233, 0.35);
  flex-shrink: 0;
}

.hero-details {
  flex: 1;
  min-width: 0;
}

.hero-name {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  color: #f8fafc;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.hero-email {
  display: block;
  font-size: 13px;
  color: #94a3b8;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  margin-top: 2px;
}

.hero-badge {
  padding: 5px 12px;
  border-radius: 9999px;
  font-size: 12px;
  font-weight: 700;
  background: rgba(255, 255, 255, 0.08);
  color: #cbd5e1;
  border: 1px solid rgba(255, 255, 255, 0.12);
  white-space: nowrap;
  flex-shrink: 0;
  transition: all 0.2s ease;
}

.hero-badge--admin {
  background: rgba(56, 189, 248, 0.15);
  color: #38bdf8;
  border-color: rgba(56, 189, 248, 0.35);
}

/* SEGMENTED PILL NAVIGATION (3 TABS, FIT AUF JEDEM DISPLAY) */
.segmented-tabs-wrapper {
  width: 100%;
  padding: 2px 0;
}

.segmented-tabs {
  display: flex;
  gap: 4px;
  background: rgba(15, 23, 42, 0.6);
  padding: 5px;
  border-radius: 9999px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  width: 100%;
}

.seg-tab-btn {
  flex: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 10px 8px;
  border-radius: 9999px;
  border: none;
  background: transparent;
  color: #94a3b8;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
}

.seg-tab-btn:hover:not(.is-active) {
  color: #f1f5f9;
  background: rgba(255, 255, 255, 0.04);
}

.seg-tab-btn.is-active {
  background: #334155;
  color: #f8fafc;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.3);
}

.seg-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #4ade80;
}

/* TAB CONTENT */
.tab-content {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.settings-card {
  padding: 22px;
  border-radius: 20px;
}

.card-head {
  margin-bottom: 20px;
}

.card-head h3,
.settings-card h3 {
  margin: 0 0 6px;
  font-size: 17px;
  font-weight: 600;
  color: #f8fafc;
}

.settings-subtext {
  margin: 0;
  font-size: 13px;
  color: #94a3b8;
  line-height: 1.45;
}

.full-width {
  width: 100%;
}

.ks-field input:disabled {
  opacity: 0.55;
  background: rgba(255, 255, 255, 0.02);
  cursor: not-allowed;
}

/* NOTIFICATIONS CARD SPECIFICS */
.card-header-with-badge {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 18px;
}

.status-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 9999px;
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
  flex-shrink: 0;
}

.status-badge--active {
  background: rgba(34, 197, 94, 0.15);
  color: #4ade80;
  border: 1px solid rgba(34, 197, 94, 0.3);
}

.status-badge--disabled {
  background: rgba(148, 163, 184, 0.12);
  color: #94a3b8;
  border: 1px solid rgba(148, 163, 184, 0.25);
}

.status-badge--denied {
  background: rgba(239, 68, 68, 0.15);
  color: #f87171;
  border: 1px solid rgba(239, 68, 68, 0.3);
}

.status-badge--pending {
  background: rgba(245, 158, 11, 0.15);
  color: #fbbf24;
  border: 1px solid rgba(245, 158, 11, 0.3);
}

.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentColor;
}

/* MASTER TOGGLE CARD */
.master-toggle-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 14px 16px;
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 14px;
  margin-bottom: 20px;
}

.master-toggle-info {
  display: flex;
  flex-direction: column;
  gap: 3px;
  flex: 1;
}

.master-toggle-title {
  font-size: 14px;
  font-weight: 600;
  color: #f8fafc;
}

.master-toggle-desc {
  font-size: 12px;
  color: #94a3b8;
}

/* DISABLED NOTICE */
.notifications-disabled-notice {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 16px;
  background: rgba(255, 255, 255, 0.02);
  border: 1px dashed rgba(255, 255, 255, 0.1);
  border-radius: 14px;
  color: #94a3b8;
  font-size: 13px;
  line-height: 1.45;
}

.notifications-disabled-notice .notice-icon {
  font-size: 24px;
}

.notifications-disabled-notice p {
  margin: 0;
}

/* PERMISSION CALLOUT */
.permission-callout {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 16px;
  border-radius: 16px;
  background: rgba(56, 189, 248, 0.08);
  border: 1px solid rgba(56, 189, 248, 0.25);
  margin-bottom: 24px;
}

.permission-callout.is-denied {
  background: rgba(239, 68, 68, 0.08);
  border-color: rgba(239, 68, 68, 0.25);
}

.callout-info {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}

.callout-icon {
  font-size: 22px;
  line-height: 1;
}

.callout-text strong {
  display: block;
  font-size: 14px;
  color: #f8fafc;
  margin-bottom: 4px;
}

.callout-text p {
  margin: 0;
  font-size: 12px;
  color: #94a3b8;
  line-height: 1.4;
}

.callout-btn {
  width: 100%;
}

.test-notification-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 14px;
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid rgba(255, 255, 255, 0.06);
  border-radius: 14px;
  margin-bottom: 24px;
  gap: 10px;
}

.test-desc {
  font-size: 12px;
  color: #94a3b8;
}

.test-btn {
  padding: 0 14px !important;
  min-height: 38px !important;
  font-size: 13px !important;
  flex-shrink: 0;
}

/* NOTIFICATION GROUPS */
.notif-groups {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.notif-group {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-bottom: 18px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}

.notif-group:last-child {
  border-bottom: none;
  padding-bottom: 0;
}

.notif-group-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  color: #38bdf8;
  margin-bottom: 4px;
}

.group-icon {
  font-size: 15px;
}

.notif-option-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 8px 0;
}

.option-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: 1;
}

.option-label {
  font-size: 14px;
  font-weight: 500;
  color: #f1f5f9;
}

.option-hint {
  font-size: 12px;
  color: #94a3b8;
  line-height: 1.35;
}

.spinner-small {
  width: 16px;
  height: 16px;
  border: 2px solid rgba(255, 255, 255, 0.3);
  border-top-color: #fff;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
  display: inline-block;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

/* LOYALTY CARDS SECTION */
.loyalty-list-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 16px;
  padding: 12px 14px;
}
.loyalty-list-info {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
  flex: 1;
}
.loyalty-list-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.loyalty-list-name {
  font-size: 14px;
  font-weight: 600;
  color: #f1f5f9;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.loyalty-list-status {
  font-size: 12px;
  margin-top: 2px;
}
.loyalty-status-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 500;
  white-space: nowrap;
}
.loyalty-status-badge.has-card {
  color: #f8fafc;
}
.status-check {
  color: #10b981;
  font-weight: 700;
  font-size: 13px;
}
.card-digits {
  color: #38bdf8;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
  letter-spacing: 0.5px;
}
.loyalty-status-badge.no-card {
  color: #64748b;
}

.loyalty-list-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.ks-btn-action-primary {
  background: rgba(245, 158, 11, 0.2);
  color: #fbbf24;
  border: 1px solid rgba(245, 158, 11, 0.4);
  padding: 6px 12px;
  border-radius: 9999px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.15s ease;
}
.ks-btn-action-primary:hover {
  background: rgba(245, 158, 11, 0.3);
}
.ks-btn-action-edit {
  background: rgba(255, 255, 255, 0.08);
  color: #cbd5e1;
  border: 1px solid rgba(255, 255, 255, 0.12);
  padding: 6px 12px;
  border-radius: 9999px;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s ease;
}
.ks-btn-action-edit:hover {
  background: rgba(255, 255, 255, 0.15);
  color: #ffffff;
}
.ks-btn-action-delete {
  background: rgba(239, 68, 68, 0.12);
  color: #f87171;
  border: 1px solid rgba(239, 68, 68, 0.25);
  width: 30px;
  height: 30px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.15s ease;
}
.ks-btn-action-delete:hover {
  background: rgba(239, 68, 68, 0.25);
}

/* CONFIRM DELETE CARD MODAL */
.ks-confirm-modal-overlay {
  position: fixed;
  inset: 0;
  z-index: 9999;
  background: rgba(0, 0, 0, 0.72);
  -webkit-backdrop-filter: blur(8px);
  backdrop-filter: blur(8px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  animation: ksFadeIn 0.2s ease-out;
}

.ks-confirm-modal-card {
  background: #1e293b;
  border: 1px solid rgba(239, 68, 68, 0.35);
  border-radius: 20px;
  max-width: 400px;
  width: 100%;
  padding: 24px;
  box-shadow: 0 20px 40px rgba(0, 0, 0, 0.6);
  display: flex;
  flex-direction: column;
  gap: 16px;
  animation: ksSlideUp 0.25s cubic-bezier(0.16, 1, 0.3, 1);
}

.ks-confirm-modal-header {
  display: flex;
  align-items: center;
  gap: 12px;
}

.ks-confirm-title {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  color: #f8fafc;
}

.ks-confirm-desc {
  margin: 0;
  font-size: 14px;
  line-height: 1.5;
  color: #cbd5e1;
}

.ks-highlight-name {
  color: #f8fafc;
}

.ks-confirm-actions {
  display: flex;
  gap: 12px;
  margin-top: 4px;
}

.ks-btn-modal-cancel {
  flex: 1;
  padding: 12px;
  border-radius: 9999px;
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.12);
  color: #cbd5e1;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.15s ease;
}

.ks-btn-modal-cancel:hover {
  background: rgba(255, 255, 255, 0.14);
  color: #ffffff;
}

.ks-btn-modal-danger {
  flex: 1;
  padding: 12px;
  border-radius: 9999px;
  background: #ef4444;
  border: none;
  color: #ffffff;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  box-shadow: 0 4px 12px rgba(239, 68, 68, 0.35);
  transition: all 0.15s ease;
}

.ks-btn-modal-danger:hover {
  background: #dc2626;
  transform: translateY(-1px);
}

@keyframes ksFadeIn {
  from { opacity: 0; }
  to { opacity: 1; }
}

@keyframes ksSlideUp {
  from { opacity: 0; transform: translateY(16px) scale(0.97); }
  to { opacity: 1; transform: translateY(0) scale(1); }
}
.learned-entry-btn {
  border: 1px solid rgba(255, 255, 255, 0.08);
  transition: background-color 0.15s ease, border-color 0.15s ease;
}

.learned-entry-btn:hover {
  border-color: rgba(56, 189, 248, 0.35);
}

.learned-count-pill {
  font-size: 12px;
  font-weight: 600;
  color: #38bdf8;
  background: rgba(56, 189, 248, 0.14);
  padding: 3px 9px;
  border-radius: 9999px;
}

/* Concept A: Grouped Nordic Settings */
.hero-name-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.hero-edit-btn {
  width: 26px;
  height: 26px;
  border-radius: 8px;
  border: 1px solid rgba(148, 163, 184, 0.16);
  background: rgba(255, 255, 255, 0.04);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}

.hero-inline-edit {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 4px;
  flex-wrap: wrap;
}

.hero-inline-input {
  flex: 1;
  min-width: 140px;
  padding: 8px 12px;
  border-radius: 10px;
  border: 1px solid rgba(56, 189, 248, 0.45);
  background: rgba(15, 23, 42, 0.85);
  color: #f8fafc;
  font-size: 16px;
  outline: none;
}

.hero-inline-save {
  padding: 8px 14px;
  border-radius: 10px;
  border: none;
  background: #38bdf8;
  color: #0a0f1a;
  font-size: 13px;
  font-weight: 700;
  cursor: pointer;
}

.hero-inline-save:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.hero-inline-cancel {
  padding: 8px 10px;
  border-radius: 10px;
  border: 1px solid rgba(148, 163, 184, 0.22);
  background: transparent;
  color: #cbd5e1;
  font-size: 13px;
  cursor: pointer;
}

.profile-groups-stack {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.profile-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.profile-group-label {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #94a3b8;
  padding-left: 6px;
}

.profile-group-card {
  background: rgba(20, 27, 41, 0.92);
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 18px;
  overflow: hidden;
}

.profile-row-divider {
  height: 1px;
  background: rgba(148, 163, 184, 0.1);
  margin: 0 14px;
}

.profile-control-block {
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.profile-control-head {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 14px;
  font-weight: 600;
  color: #f8fafc;
}

.profile-seg-control {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 4px;
  padding: 4px;
  border-radius: 12px;
  background: rgba(15, 23, 42, 0.85);
  border: 1px solid rgba(148, 163, 184, 0.14);
}

.profile-seg-control--three {
  grid-template-columns: repeat(3, 1fr);
}

.profile-seg-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 8px 6px;
  border-radius: 9px;
  border: none;
  background: transparent;
  color: #94a3b8;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition: background 0.15s ease, color 0.15s ease;
}

.profile-seg-btn.active {
  background: rgba(56, 189, 248, 0.2);
  color: #f8fafc;
  box-shadow: inset 0 0 0 1px rgba(56, 189, 248, 0.4);
}

.profile-nav-row,
.profile-toggle-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
  padding: 13px 14px;
  background: transparent;
  border: none;
  color: #f8fafc;
  text-align: left;
}

.profile-nav-row {
  cursor: pointer;
}

.profile-nav-row:active {
  background: rgba(255, 255, 255, 0.04);
}

.profile-row-leading {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
  flex: 1;
}

.profile-row-icon {
  width: 32px;
  height: 32px;
  border-radius: 9px;
  background: rgba(15, 23, 42, 0.85);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.profile-row-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.profile-row-title {
  font-size: 14px;
  font-weight: 600;
  color: #f8fafc;
}

.profile-row-sub {
  font-size: 12px;
  color: #94a3b8;
}

.profile-row-trailing {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.profile-count-badge {
  font-size: 12px;
  font-weight: 600;
  color: #94a3b8;
}

.ks-sheet--bonus {
  max-height: 82vh;
  max-height: 82dvh;
  display: flex;
  flex-direction: column;
}

.bonus-sheet-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
  padding-top: 4px;
}

.ks-sheet-header-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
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
}

/* Message Center */
.seg-count-badge {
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
}

.profile-group-head-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-right: 4px;
}

.inbox-mark-all-btn {
  background: transparent;
  border: none;
  color: #38bdf8;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  padding: 2px 4px;
}

.inbox-empty-row {
  padding: 16px 14px;
  font-size: 13px;
  color: #64748b;
  text-align: center;
}

.inbox-request-card {
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.inbox-request-card.has-border-top,
.inbox-notif-row.has-border-top {
  border-top: 1px solid rgba(148, 163, 184, 0.1);
}

.inbox-req-top {
  display: flex;
  align-items: center;
  gap: 10px;
}

.inbox-req-info {
  flex: 1;
  min-width: 0;
}

.inbox-req-title {
  font-size: 14px;
  font-weight: 700;
  color: #f8fafc;
}

.inbox-req-sub {
  font-size: 12px;
  color: #cbd5e1;
}

.inbox-req-email {
  font-size: 11px;
  color: #94a3b8;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.inbox-req-actions {
  display: flex;
  gap: 8px;
}

.inbox-btn-approve {
  flex: 1;
  min-height: 36px;
  border-radius: 10px;
  border: none;
  background: #22c55e;
  color: #052e16;
  font-size: 13px;
  font-weight: 700;
  cursor: pointer;
}

.inbox-btn-approve:disabled,
.inbox-btn-reject:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.inbox-btn-reject {
  flex: 1;
  min-height: 36px;
  border-radius: 10px;
  border: 1px solid rgba(148, 163, 184, 0.22);
  background: rgba(30, 41, 59, 0.85);
  color: #e2e8f0;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.inbox-notif-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  width: 100%;
  padding: 12px 14px;
  background: transparent;
  border: none;
  text-align: left;
  cursor: pointer;
}

.inbox-notif-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.inbox-notif-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.inbox-notif-title {
  font-size: 13px;
  font-weight: 700;
  color: #f8fafc;
}

.inbox-notif-time {
  font-size: 11px;
  color: #64748b;
  flex-shrink: 0;
}

.profile-group-padded {
  padding: 16px 14px;
}

.profile-inline-pill-btn {
  padding: 6px 12px;
  border-radius: 9999px;
  border: 1px solid rgba(56, 189, 248, 0.38);
  background: rgba(56, 189, 248, 0.16);
  color: #bae6fd;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
  flex-shrink: 0;
}

.profile-inline-pill-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.payback-global-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px;
  margin-bottom: 12px;
  border-radius: 14px;
  background: rgba(0, 85, 165, 0.14);
  border: 1px solid rgba(59, 130, 246, 0.32);
}

.payback-global-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.payback-market-selector {
  padding-top: 10px;
  border-top: 1px solid rgba(59, 130, 246, 0.22);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.payback-market-label {
  font-size: 12px;
  font-weight: 600;
  color: #bfdbfe;
}

.payback-market-empty {
  font-size: 12px;
  color: #94a3b8;
}

.payback-market-chips-wrap {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.payback-market-chip {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-height: 36px;
  max-width: 100%;
  padding: 6px 11px;
  border-radius: 999px;
  border: 1px solid rgba(148, 163, 184, 0.24);
  background: rgba(15, 23, 42, 0.8);
  color: #cbd5e1;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease;
}

.payback-market-chip.active {
  background: rgba(0, 85, 165, 0.42);
  border-color: #3b82f6;
  color: #eff6ff;
}

.payback-market-chip:disabled {
  opacity: 0.55;
  cursor: wait;
}

.payback-chip-name {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 160px;
}

.payback-chip-check {
  color: #93c5fd;
  flex-shrink: 0;
}

.inbox-notif-text {
  font-size: 12px;
  color: #94a3b8;
  line-height: 1.35;
}

.inbox-notif-row--route-opt {
  background: rgba(56, 189, 248, 0.06);
}

.inbox-route-opt-actions {
  margin-top: 8px;
  display: flex;
  align-items: center;
}

.inbox-route-review-btn {
  min-height: 44px;
  padding: 8px 16px;
  border-radius: 9999px;
  border: 1px solid rgba(56, 189, 248, 0.45);
  background: rgba(56, 189, 248, 0.16);
  color: #38bdf8;
  font-size: 13px;
  font-weight: 700;
  cursor: pointer;
}

.ks-route-modal-overlay {
  position: fixed;
  inset: 0;
  z-index: 9999;
  background: rgba(10, 15, 26, 0.86);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}

.ks-route-modal-card {
  width: 100%;
  max-width: 440px;
  max-height: 88dvh;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 18px;
  border-radius: 20px;
  background: #0f172a;
  border: 1px solid rgba(56, 189, 248, 0.28);
  box-shadow: 0 24px 48px rgba(0, 0, 0, 0.65);
}

.ks-route-modal-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.ks-route-modal-header-main {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.ks-route-modal-icon {
  width: 40px;
  height: 40px;
  border-radius: 12px;
  background: rgba(56, 189, 248, 0.14);
  color: #38bdf8;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.ks-route-modal-title {
  margin: 0;
  font-size: 17px;
  font-weight: 700;
  color: #f8fafc;
}

.ks-route-modal-subtitle {
  margin: 2px 0 0;
  font-size: 12px;
  color: #94a3b8;
}

.ks-route-close-btn {
  width: 44px;
  height: 44px;
  min-width: 44px;
  min-height: 44px;
  border-radius: 9999px;
  border: 1px solid rgba(148, 163, 184, 0.2);
  background: #131b2e;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}

.ks-route-summary-banner {
  padding: 9px 12px;
  border-radius: 12px;
  background: #131b2e;
  border: 1px solid rgba(148, 163, 184, 0.16);
  font-size: 12px;
  font-weight: 600;
  color: #cbd5e1;
}

.ks-route-compare-list {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-right: 2px;
}

.ks-route-compare-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  border-radius: 12px;
  background: #131b2e;
  border: 1px solid rgba(148, 163, 184, 0.12);
}

.ks-route-compare-row.is-moved {
  border-color: rgba(56, 189, 248, 0.42);
  background: rgba(56, 189, 248, 0.08);
}

.ks-route-pos {
  width: 22px;
  font-size: 12px;
  font-weight: 700;
  color: #94a3b8;
  text-align: center;
  flex-shrink: 0;
}

.ks-route-color-bar {
  width: 4px;
  height: 18px;
  border-radius: 9999px;
  flex-shrink: 0;
}

.ks-route-cat-name {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  font-weight: 600;
  color: #f8fafc;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ks-route-delta-pill {
  font-size: 11px;
  font-weight: 700;
  color: #38bdf8;
  background: rgba(56, 189, 248, 0.14);
  padding: 3px 8px;
  border-radius: 9999px;
  flex-shrink: 0;
}

.ks-route-unchanged-pill {
  font-size: 11px;
  color: #64748b;
  flex-shrink: 0;
}

.ks-route-modal-actions {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 4px;
}

.ks-route-btn-primary {
  width: 100%;
  min-height: 46px;
  border-radius: 9999px;
  border: none;
  background: #38bdf8;
  color: #0a0f1a;
  font-size: 14px;
  font-weight: 700;
  cursor: pointer;
}

.ks-route-btn-row {
  display: flex;
  gap: 8px;
}

.ks-route-btn-dismiss,
.ks-route-btn-later {
  flex: 1;
  min-height: 44px;
  border-radius: 9999px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.ks-route-btn-dismiss {
  background: rgba(239, 68, 68, 0.14);
  border: 1px solid rgba(239, 68, 68, 0.32);
  color: #fca5a5;
}

.ks-route-btn-later {
  background: #131b2e;
  border: 1px solid rgba(148, 163, 184, 0.22);
  color: #cbd5e1;
}

.view-mini-preview-wrap {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.view-mini-preview-frame {
  height: 148px;
  border-radius: 13px;
  background: rgba(10, 15, 26, 0.9);
  border: 1px solid rgba(148, 163, 184, 0.14);
  padding: 8px 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  overflow: hidden;
}

.view-mini-cat-header {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 9px;
  font-weight: 800;
  letter-spacing: 0.06em;
  color: #94a3b8;
  flex-shrink: 0;
}

.view-mini-cat-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  background: #22c55e;
}

.view-mini-tiles {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
  flex: 1;
  min-height: 0;
}

.view-mini-tile {
  background: rgba(30, 41, 59, 0.65);
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 9px;
  padding: 5px 4px 4px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: space-between;
  gap: 3px;
  min-width: 0;
}

.view-mini-tile-name {
  font-size: 9.5px;
  font-weight: 600;
  color: #e2e8f0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 100%;
}

.view-mini-tile-pill {
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  width: 44px;
  height: 15px;
  padding: 0 3px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.85);
  border: 1px solid rgba(148, 163, 184, 0.18);
  font-size: 9px;
  font-weight: 700;
  color: #cbd5e1;
}

.view-mini-pill-plus {
  width: 11px;
  height: 11px;
  border-radius: 999px;
  background: #22c55e;
  color: #052e16;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 9px;
  line-height: 1;
}

.view-mini-compact {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  grid-auto-rows: 66px;
  gap: 6px;
  flex: 1;
  min-height: 0;
  align-content: start;
}

.view-mini-tile--mixed {
  position: relative;
  overflow: hidden;
  background: linear-gradient(180deg, color-mix(in srgb, var(--mini-accent, #38bdf8) 12%, rgba(30, 41, 59, 0.72)) 0%, rgba(30, 41, 59, 0.65) 55%);
  border-color: color-mix(in srgb, var(--mini-accent, #38bdf8) 32%, rgba(148, 163, 184, 0.14));
  padding: 6px 4px 4px;
}

.view-mini-compact-accent {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 2px;
  background: var(--mini-accent, #38bdf8);
}

.view-mini-rows-group {
  display: flex;
  flex-direction: column;
  width: 100%;
  border-radius: 11px;
  background: rgba(15, 23, 42, 0.72);
  border: 1px solid rgba(148, 163, 184, 0.18);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.08);
  overflow: hidden;
  margin: auto 0;
}

.view-mini-rows-header {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 5px 8px;
  font-size: 8.5px;
  font-weight: 800;
  letter-spacing: 0.06em;
  color: #4ade80;
  background: rgba(34, 197, 94, 0.09);
  border-bottom: 1px solid rgba(148, 163, 184, 0.14);
}

.view-mini-rows {
  display: flex;
  flex-direction: column;
  gap: 0;
}

.view-mini-row {
  background: transparent;
  padding: 6px 8px;
  display: flex;
  align-items: center;
  gap: 8px;
}

.view-mini-row + .view-mini-row {
  border-top: 1px solid rgba(148, 163, 184, 0.11);
}

.view-mini-row-text {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
}

.view-mini-row-title {
  font-size: 10px;
  font-weight: 600;
  color: #e2e8f0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.view-mini-row-sub {
  font-size: 8.5px;
  color: #94a3b8;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.view-mini-row-stepper {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 9.5px;
  font-weight: 700;
  color: #cbd5e1;
  flex-shrink: 0;
}

.view-mini-row-plus {
  width: 14px;
  height: 14px;
  border-radius: 999px;
  background: #22c55e;
  color: #052e16;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 10px;
}

.view-mini-preview-caption {
  font-size: 12px;
  color: #94a3b8;
  line-height: 1.35;
}

.view-preview-fade-enter-active,
.view-preview-fade-leave-active {
  transition: opacity 0.14s ease, transform 0.14s ease;
}

.view-preview-fade-enter-from,
.view-preview-fade-leave-to {
  opacity: 0;
  transform: translateY(2px);
}
</style>