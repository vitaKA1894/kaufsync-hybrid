<script setup>
import { ref, onMounted, onUnmounted } from 'vue';
import { useRouter } from 'vue-router';
import { App as CapApp } from '@capacitor/app';
import { apiUrl, wsUrl } from './config/api';
import { isOnline, getLocalLists } from './services/syncService';
import ShareLoyaltyCardModal from './components/ShareLoyaltyCardModal.vue';
import {
  ensurePushSubscription,
  setupNotificationListeners
} from './utils/notificationService';
import {
  parseShortcutIntent,
  savePendingShortcut,
  consumePendingShortcut,
  resolveShortcutRoute,
  getLastOpenedListId
} from './utils/shortcutRouter';
import {
  syncSnapshotToNativeWidget,
  reconcileNativeWidgetCheckoffs,
  consumeNativePendingShortcut
} from './services/widgetBridgeService';
import { initDesignStyle } from './utils/designStyle';
import { activeBottomToast, dismissBottomToast, toastSuccess } from './utils/toastService';
import {
  refreshInbox
} from './utils/inboxService';
import {
  extractInviteCodeFromInput,
  savePendingInviteCode
} from './utils/inviteService';
import { extractRecipeUrlFromInput } from './utils/clientRecipeParser';
import { computeVisualViewportMetrics, resetViewportScrollOffset } from './utils/viewportScroll';

initDesignStyle();

let pillTouchStartY = 0;
const onPillTouchStart = (e) => {
  pillTouchStartY = e.touches?.[0]?.clientY || 0;
};
const onPillTouchEnd = (e) => {
  const endY = e.changedTouches?.[0]?.clientY || 0;
  if (endY - pillTouchStartY > 24) {
    dismissBottomToast();
  }
};
const handleBottomPillAction = () => {
  const fn = activeBottomToast.value?.onAction;
  dismissBottomToast();
  if (typeof fn === 'function') fn();
};

const router = useRouter();

// Global User WebSocket for silent inbox & badge synchronization (OS notifications are handled natively/via Web Push)
let userWs = null;
let userWsReconnectTimer = null;

const connectUserWs = async () => {
  const token = localStorage.getItem('token');
  if (!token || token === 'undefined') return;

  let userJson = localStorage.getItem('user') || localStorage.getItem('cachedUser');
  let user = null;
  if (userJson) {
    try { user = JSON.parse(userJson); } catch {}
  }

  if ((!user || !user.id) && isOnline.value) {
    try {
      const res = await fetch(apiUrl('/api/users/me'), {
        headers: { Authorization: `Bearer ${token}` }
      });
      if (res.ok) {
        user = await res.json();
        try {
          localStorage.setItem('user', JSON.stringify(user));
          localStorage.setItem('cachedUser', JSON.stringify(user));
        } catch {}
      }
    } catch {}
  }

  if (!user || !user.id) return;

  try {
    if (userWs && (userWs.readyState === WebSocket.OPEN || userWs.readyState === WebSocket.CONNECTING)) {
      return;
    }

    const endpoint = wsUrl(`/ws/user/${user.id}?token=${encodeURIComponent(token)}`);
    userWs = new WebSocket(endpoint);

    userWs.onopen = () => {
      if (userWsReconnectTimer) {
        clearTimeout(userWsReconnectTimer);
        userWsReconnectTimer = null;
      }
      window.dispatchEvent(new CustomEvent('ks-realtime-reconnected'));
    };

    userWs.onmessage = async (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        if (
          msg.event === 'NEW_NOTIFICATION' ||
          msg.event === 'SHOPPING_STARTED' ||
          msg.event === 'SHOPPING_FINISHED' ||
          msg.event === 'JOIN_REQUEST_RECEIVED' ||
          msg.event === 'JOIN_REQUEST_RESOLVED' ||
          msg.event === 'INVITATION_RECEIVED' ||
          msg.event === 'LIST_UPDATED' ||
          msg.event === 'ROUTE_OPTIMIZATION_CREATED' ||
          msg.event === 'ROUTE_OPTIMIZATION_RESOLVED'
        ) {
          refreshInbox();
          window.dispatchEvent(new CustomEvent('ks-inbox-updated'));
        }
        window.dispatchEvent(new CustomEvent('ks-realtime-event', { detail: msg }));
      } catch (err) {
        console.warn('Error handling user WS message:', err);
      }
    };

    userWs.onclose = () => {
      userWs = null;
      if (isOnline.value) {
        if (userWsReconnectTimer) clearTimeout(userWsReconnectTimer);
        userWsReconnectTimer = setTimeout(connectUserWs, 5000);
      }
    };

    userWs.onerror = () => {
      try { userWs.close(); } catch (e) {}
    };
  } catch (err) {
    console.warn('Error initiating user WS:', err);
  }
};

const checkUnreadNotifications = async () => {
  const token = localStorage.getItem('token');
  if (!token || !isOnline.value) return;

  try {
    await refreshInbox();
  } catch (err) {
    console.warn('Error refreshing inbox:', err);
  }
};

let lastHandledShortcutKey = '';
let lastHandledShortcutAt = 0;

const handleIncomingShortcut = async (rawShortcut) => {
  const input = (rawShortcut && typeof rawShortcut === 'object' && rawShortcut.url)
    ? rawShortcut.url
    : rawShortcut;
  const parsed = parseShortcutIntent(input);
  if (!parsed) return;

  const dedupeKey = `${parsed.action}:${parsed.listId || ''}`;
  const now = Date.now();
  if (dedupeKey === lastHandledShortcutKey && (now - lastHandledShortcutAt) < 500) {
    return;
  }
  lastHandledShortcutKey = dedupeKey;
  lastHandledShortcutAt = now;

  const token = localStorage.getItem('token');
  const isLoggedIn = Boolean(token && token !== 'undefined');
  if (!isLoggedIn) {
    savePendingShortcut(parsed);
    router.push('/login');
    return;
  }

  let lists = [];
  try {
    const cached = JSON.parse(localStorage.getItem('cachedLists') || '[]');
    if (Array.isArray(cached) && cached.length > 0) lists = cached;
  } catch {}
  if (lists.length === 0) {
    lists = await getLocalLists();
  }
  if (lists.length === 0 && isOnline.value) {
    try {
      const res = await fetch(apiUrl('/api/lists'), {
        headers: { 'Authorization': `Bearer ${token}` }
      });
      if (res.ok) lists = await res.json();
    } catch {}
  }

  const dest = resolveShortcutRoute({
    action: parsed.action,
    listId: parsed.listId,
    lists,
    lastListId: getLastOpenedListId()
  });
  router.push(dest);
};

const handleAppResume = async () => {
  connectUserWs();
  await reconcileNativeWidgetCheckoffs();
  await syncSnapshotToNativeWidget();
  const nativeShortcut = await consumeNativePendingShortcut();
  if (nativeShortcut) {
    await handleIncomingShortcut(nativeShortcut);
  }
  await checkUnreadNotifications();
  await ensurePushSubscription();
};

let lastHandledInviteUrl = '';
let lastHandledInviteAt = 0;

const routePendingInviteCode = (inviteCode) => {
  if (!inviteCode) return;
  const now = Date.now();
  if (inviteCode === lastHandledInviteUrl && (now - lastHandledInviteAt) < 800) {
    return;
  }
  lastHandledInviteUrl = inviteCode;
  lastHandledInviteAt = now;

  savePendingInviteCode(inviteCode);
  const token = localStorage.getItem('token');
  const isLoggedIn = Boolean(token && token !== 'undefined');
  if (isLoggedIn) {
    router.push('/').catch(() => {});
    window.dispatchEvent(new CustomEvent('ks-pending-invite'));
  } else {
    router.push('/login?invited=1').catch(() => {});
  }
};

const handleIncomingShare = (sharedText) => {
  if (!sharedText) return;
  const targetUrl = extractRecipeUrlFromInput(sharedText);

  if (targetUrl) {
    if (targetUrl.includes('/s/')) {
      const sMatch = targetUrl.match(/\/s\/([a-zA-Z0-9_-]+)/);
      if (sMatch) {
        router.push(`/s/${sMatch[1]}`);
        return;
      }
    }
    const inviteCode = extractInviteCodeFromInput(targetUrl);
    if (inviteCode) {
      routePendingInviteCode(inviteCode);
      return;
    }

    localStorage.setItem('pending_recipe_import', JSON.stringify({ url: targetUrl }));
    window.dispatchEvent(new CustomEvent('ks-pending-recipe-import'));
    router.push(`/share-target?url=${encodeURIComponent(targetUrl)}`);
  }
};

const handleIncomingAppUrl = (incomingUrl) => {
  if (!incomingUrl) return;
  const sc = parseShortcutIntent(incomingUrl);
  if (sc) {
    handleIncomingShortcut(sc);
    return;
  }
  const inviteCode = extractInviteCodeFromInput(incomingUrl);
  if (inviteCode) {
    routePendingInviteCode(inviteCode);
    return;
  }
  handleIncomingShare(incomingUrl);
};

const onVisibilityChange = () => {
  if (document.visibilityState === 'visible') {
    handleAppResume();
  }
};

const onStorageChange = (e) => {
  if (e.key === 'token') {
    if (e.newValue) {
      handleAppResume();
    } else {
      if (userWs) {
        try { userWs.close(); } catch (err) {}
        userWs = null;
      }
    }
  }
};

// Shared image import (Loyalty Card from OS share sheet)
const showShareCardModal = ref(false);
const sharedImageData = ref(null);
const sharedImagePath = ref(null);

const handleIncomingShareImage = (detail) => {
  if (!detail) return;
  sharedImageData.value = detail.dataUrl || detail.image || null;
  sharedImagePath.value = detail.nativePath || null;
  if (sharedImageData.value || sharedImagePath.value) {
    showShareCardModal.value = true;
  }
};

const onSharedCardSaved = ({ list }) => {
  showShareCardModal.value = false;
  sharedImageData.value = null;
  sharedImagePath.value = null;
  toastSuccess(`Bonuskarte für „${list.name}“ gespeichert`, {
    actionLabel: 'Öffnen',
    onAction: () => router.push(`/list/${list.id}`)
  });
};

const onAuthChanged = () => {
  handleAppResume();
};

onMounted(() => {
  window.addEventListener('ks-auth-changed', onAuthChanged);

  // Listen for native Android SEND intent dispatched from MainActivity
  window.addEventListener('appShareTarget', (e) => {
    if (e.detail && e.detail.text) {
      handleIncomingShare(e.detail.text);
    }
  });

  // Listen for native Android image SEND intent
  window.addEventListener('appShareTargetImage', (e) => {
    if (e.detail) {
      handleIncomingShareImage(e.detail);
    }
  });

  if (window.__pendingShareImage) {
    handleIncomingShareImage(window.__pendingShareImage);
    window.__pendingShareImage = null;
  }

  // Listen for native Android app shortcut / widget deep-link events
  window.addEventListener('appShortcutAction', (e) => {
    if (e.detail) {
      handleIncomingShortcut(e.detail);
    }
  });

  if (window.__pendingAppShortcut) {
    handleIncomingShortcut(window.__pendingAppShortcut);
    window.__pendingAppShortcut = null;
  }

  // Listen for native Android push notification tap deep-links
  window.addEventListener('appNotificationNavigate', (e) => {
    const dest = e?.detail;
    if (typeof dest === 'string' && dest.trim()) {
      router.push(dest.trim()).catch(() => {});
    }
  });

  if (window.__pendingNotificationUrl) {
    const pendingNotifUrl = window.__pendingNotificationUrl;
    window.__pendingNotificationUrl = null;
    if (typeof pendingNotifUrl === 'string' && pendingNotifUrl.trim()) {
      router.push(pendingNotifUrl.trim()).catch(() => {});
    }
  }

  if (window.location?.search) {
    const initialUrlShortcut = parseShortcutIntent(window.location.href);
    if (initialUrlShortcut) {
      handleIncomingShortcut(initialUrlShortcut);
    }
  }

  // Listen for deep link URLs (warm resume + cold launch) opened via Capacitor App plugin
  try {
    CapApp.addListener('appUrlOpen', (data) => {
      if (data && data.url) {
        handleIncomingAppUrl(data.url);
      }
    });
    CapApp.getLaunchUrl()
      .then((launch) => {
        if (launch && launch.url) {
          handleIncomingAppUrl(launch.url);
        }
      })
      .catch(() => {});
  } catch (err) {}

  // Native notification actions & routing
  setupNotificationListeners(router);

  // Initial connect & poll
  handleAppResume();

  // Listen for app coming to foreground
  try {
    CapApp.addListener('appStateChange', ({ isActive }) => {
      if (isActive) {
        handleAppResume();
      }
    });
  } catch (err) {}

  document.addEventListener('visibilitychange', onVisibilityChange);
  window.addEventListener('storage', onStorageChange);
  window.addEventListener('online', handleAppResume);

  // Guard iOS Safari / Standalone PWA against residual upward viewport shift after keyboard dismisses
  let prevGlobalVvKeyboardOpen = computeVisualViewportMetrics().isKeyboardOpen;
  let globalScrollResetTimer = null;
  const isFormElementFocused = () => {
    const tag = document.activeElement?.tagName;
    return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT';
  };
  const onGlobalFocusOut = () => {
    if (globalScrollResetTimer) clearTimeout(globalScrollResetTimer);
    globalScrollResetTimer = setTimeout(() => {
      if (!isFormElementFocused()) {
        resetViewportScrollOffset();
      }
    }, 80);
  };
  const onGlobalVisualViewportResize = () => {
    const metrics = computeVisualViewportMetrics();
    if (prevGlobalVvKeyboardOpen && !metrics.isKeyboardOpen && !isFormElementFocused()) {
      resetViewportScrollOffset();
    }
    prevGlobalVvKeyboardOpen = metrics.isKeyboardOpen;
  };
  document.addEventListener('focusout', onGlobalFocusOut);
  window.visualViewport?.addEventListener('resize', onGlobalVisualViewportResize);
  cleanupViewportGuards = () => {
    if (globalScrollResetTimer) clearTimeout(globalScrollResetTimer);
    document.removeEventListener('focusout', onGlobalFocusOut);
    window.visualViewport?.removeEventListener('resize', onGlobalVisualViewportResize);
  };
});

let cleanupViewportGuards = null;

onUnmounted(() => {
  if (cleanupViewportGuards) {
    cleanupViewportGuards();
    cleanupViewportGuards = null;
  }
  if (userWsReconnectTimer) clearTimeout(userWsReconnectTimer);
  if (userWs) {
    try { userWs.close(); } catch (e) {}
    userWs = null;
  }
  document.removeEventListener('visibilitychange', onVisibilityChange);
  window.removeEventListener('storage', onStorageChange);
  window.removeEventListener('online', handleAppResume);
  window.removeEventListener('ks-auth-changed', onAuthChanged);
});
</script>

<template>
  <div class="app-shell shadow-2xl">
    <div class="app-shell__glow app-shell__glow--one"></div>
    <div class="app-shell__glow app-shell__glow--two"></div>

    <router-view />

    <!-- UNIFIED BOTTOM-PILL TOAST (Style A) -->
    <transition name="bottom-pill">
      <div v-if="activeBottomToast" class="ks-bottom-pill-wrap">
        <div
          class="ks-bottom-pill-toast"
          :class="`ks-bottom-pill-toast--${activeBottomToast.type}`"
          role="status"
          aria-live="polite"
          @click="dismissBottomToast"
          @touchstart.passive="onPillTouchStart"
          @touchend.passive="onPillTouchEnd"
        >
          <span class="ks-bottom-pill-dot" aria-hidden="true"></span>
          <span class="ks-bottom-pill-msg">{{ activeBottomToast.message }}</span>
          <button
            v-if="activeBottomToast.actionLabel"
            type="button"
            class="ks-bottom-pill-action"
            @click.stop="handleBottomPillAction"
          >
            {{ activeBottomToast.actionLabel }}
          </button>
        </div>
      </div>
    </transition>

    <!-- GLOBAL SHARE TARGET: LOYALTY CARD IMPORT MODAL -->
    <ShareLoyaltyCardModal
      v-if="showShareCardModal"
      :shared-image="sharedImageData"
      :shared-image-path="sharedImagePath"
      @close="showShareCardModal = false; sharedImageData = null; sharedImagePath = null;"
      @saved="onSharedCardSaved"
    />
  </div>
</template>

<style scoped>
.app-shell {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  height: 100dvh;
  overflow-y: auto;
  overflow-x: clip;
  -webkit-overflow-scrolling: touch;
  overscroll-behavior-y: contain;
  background: transparent;
}

.app-shell__glow {
  position: fixed;
  inset: auto;
  pointer-events: none;
  filter: blur(72px);
  opacity: 0.32;
  z-index: 0;
}

.app-shell__glow--one {
  top: -120px;
  left: -60px;
  width: 320px;
  height: 320px;
  background: radial-gradient(circle, rgba(168, 199, 250, 0.34) 0%, rgba(168, 199, 250, 0) 72%);
}

.app-shell__glow--two {
  right: -80px;
  bottom: 60px;
  width: 280px;
  height: 280px;
  background: radial-gradient(circle, rgba(194, 231, 255, 0.18) 0%, rgba(194, 231, 255, 0) 72%);
}
</style>
