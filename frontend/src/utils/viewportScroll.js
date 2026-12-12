import { ref, onMounted, onUnmounted } from 'vue';

/**
 * Finds the dedicated scrolling container inside the app shell.
 */
export function getAppScrollContainer(doc = typeof document !== 'undefined' ? document : null) {
  if (!doc || typeof doc.querySelector !== 'function') return null;
  return doc.querySelector('.app-shell');
}

/**
 * Pure computation of keyboard overlay inset and visible viewport height.
 * On iOS Safari / standalone PWAs, opening the soft keyboard shrinks visualViewport.height
 * without shrinking window.innerHeight. On Android Chrome/WebView with interactive-widget=resizes-content,
 * window.innerHeight shrinks in lockstep so keyboardBottomInset remains 0.
 */
export function computeVisualViewportMetrics(win = typeof window !== 'undefined' ? window : null) {
  if (!win) {
    return {
      layoutHeight: 0,
      viewportHeight: 0,
      offsetTop: 0,
      keyboardBottomInset: 0,
      isKeyboardOpen: false
    };
  }

  const layoutHeight = Math.max(0, Math.round(win.innerHeight || 0));
  const vv = win.visualViewport;
  if (!vv || !(vv.height > 0)) {
    return {
      layoutHeight,
      viewportHeight: layoutHeight,
      offsetTop: 0,
      keyboardBottomInset: 0,
      isKeyboardOpen: false
    };
  }

  const viewportHeight = Math.max(0, Math.round(vv.height));
  const offsetTop = Math.max(0, Math.round(vv.offsetTop || 0));
  const heightDelta = Math.max(0, layoutHeight - viewportHeight);
  const bottomInset = Math.max(0, layoutHeight - (viewportHeight + offsetTop));
  const isKeyboardOpen = heightDelta > 100;

  return {
    layoutHeight,
    viewportHeight,
    offsetTop,
    keyboardBottomInset: isKeyboardOpen ? bottomInset : 0,
    isKeyboardOpen
  };
}

/**
 * Resets any accidental root document/window scroll offset introduced by iOS Safari
 * when opening or dismissing the software keyboard, without disturbing inner scroll containers
 * or stealing active focus.
 */
export function resetViewportScrollOffset(
  win = typeof window !== 'undefined' ? window : null,
  doc = typeof document !== 'undefined' ? document : null
) {
  if (!win && !doc) return;
  try {
    if (doc?.documentElement) {
      doc.documentElement.scrollTop = 0;
      doc.documentElement.scrollLeft = 0;
    }
    if (doc?.body) {
      doc.body.scrollTop = 0;
      doc.body.scrollLeft = 0;
    }
    if (win && typeof win.scrollTo === 'function') {
      if ((win.scrollY || win.pageYOffset || 0) !== 0 || (win.scrollX || 0) !== 0) {
        win.scrollTo(0, 0);
      }
    }
  } catch {
    // Ignore read-only scroll environments in tests
  }
}

/**
 * Scrolls the main app container back to top (used by views when switching tabs).
 */
export function scrollAppToTop() {
  const appShell = getAppScrollContainer();
  if (appShell && typeof appShell.scrollTo === 'function') {
    appShell.scrollTo({ top: 0, behavior: 'auto' });
  } else if (appShell) {
    appShell.scrollTop = 0;
  }
  resetViewportScrollOffset();
}

/**
 * Scrolls a focused element smoothly within its dedicated inner scroll container
 * rather than scrolling outer html/body on iOS Safari.
 */
export function scrollChildIntoContainer(target, containerSelector) {
  if (!target || typeof target.getBoundingClientRect !== 'function') return;
  const container = typeof target.closest === 'function' && containerSelector
    ? target.closest(containerSelector)
    : target.parentElement;

  if (!container || typeof container.getBoundingClientRect !== 'function') {
    if (typeof target.scrollIntoView === 'function') {
      target.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
    return;
  }

  const containerRect = container.getBoundingClientRect();
  const targetRect = target.getBoundingClientRect();
  const offsetInContainer = targetRect.top - containerRect.top + (container.scrollTop || 0);
  const desiredTop = Math.max(0, offsetInContainer - Math.max(0, (container.clientHeight - targetRect.height) / 2));

  if (typeof container.scrollTo === 'function') {
    container.scrollTo({ top: desiredTop, behavior: 'smooth' });
  } else {
    container.scrollTop = desiredTop;
  }
}

/**
 * Vue composable tracking iOS visualViewport keyboard height cleanly without
 * reacting to noisy visualViewport scroll events while typing.
 */
export function useKeyboardViewport() {
  const keyboardBottomInset = ref(0);
  const visibleViewportHeight = ref(0);
  const viewportOffsetTop = ref(0);
  const isKeyboardOpen = ref(false);
  let wasKeyboardOpen = false;
  let lastCommittedVvHeight = 0;

  const sync = () => {
    const metrics = computeVisualViewportMetrics();

    // While keyboard remains open, ignore QuickType / suggestion-bar height changes (< 120px)
    // so typing the 1st character never mutates modal layout styles mid-keystroke on iOS.
    const threshold = metrics.isKeyboardOpen && wasKeyboardOpen ? 120 : 12;
    if (
      metrics.isKeyboardOpen === wasKeyboardOpen &&
      lastCommittedVvHeight > 0 &&
      Math.abs(metrics.viewportHeight - lastCommittedVvHeight) < threshold
    ) {
      return;
    }

    lastCommittedVvHeight = metrics.viewportHeight;
    keyboardBottomInset.value = metrics.keyboardBottomInset;
    visibleViewportHeight.value = metrics.viewportHeight;
    viewportOffsetTop.value = metrics.offsetTop;
    isKeyboardOpen.value = metrics.isKeyboardOpen;

    if (wasKeyboardOpen && !metrics.isKeyboardOpen) {
      resetViewportScrollOffset();
    }
    wasKeyboardOpen = metrics.isKeyboardOpen;
  };

  onMounted(() => {
    sync();
    if (typeof window !== 'undefined') {
      if (window.visualViewport) {
        window.visualViewport.addEventListener('resize', sync);
      }
      window.addEventListener('resize', sync);
    }
  });

  onUnmounted(() => {
    if (typeof window !== 'undefined') {
      if (window.visualViewport) {
        window.visualViewport.removeEventListener('resize', sync);
      }
      window.removeEventListener('resize', sync);
    }
  });

  return {
    keyboardBottomInset,
    visibleViewportHeight,
    viewportOffsetTop,
    isKeyboardOpen,
    syncVisualViewport: sync
  };
}
