import { ref } from 'vue';

export const activeBottomToast = ref(null);
let dismissTimer = null;
let toastSeq = 0;

export function dismissBottomToast() {
  if (dismissTimer) {
    clearTimeout(dismissTimer);
    dismissTimer = null;
  }
  activeBottomToast.value = null;
}

/**
 * Shows a concise floating Bottom-Pill Toast (Style A) above all sheets/bars.
 * @param {{ message: string, type?: 'success'|'info'|'warning'|'error', actionLabel?: string|null, onAction?: (()=>void)|null, duration?: number }} options
 */
export function showBottomToast({
  message,
  type = 'info',
  actionLabel = null,
  onAction = null,
  duration = 2800
} = {}) {
  const clean = String(message || '').trim();
  if (!clean) return;
  if (dismissTimer) {
    clearTimeout(dismissTimer);
    dismissTimer = null;
  }

  const effectiveDuration = actionLabel && duration < 4000 ? 4500 : duration;
  const id = ++toastSeq;
  activeBottomToast.value = {
    id,
    message: clean,
    type,
    actionLabel: actionLabel || null,
    onAction: typeof onAction === 'function' ? onAction : null
  };

  if (effectiveDuration > 0) {
    dismissTimer = setTimeout(() => {
      if (activeBottomToast.value?.id === id) {
        activeBottomToast.value = null;
      }
      dismissTimer = null;
    }, effectiveDuration);
  }
}

export const toastSuccess = (message, opts = {}) =>
  showBottomToast({ message, type: 'success', ...opts });

export const toastInfo = (message, opts = {}) =>
  showBottomToast({ message, type: 'info', ...opts });

export const toastWarning = (message, opts = {}) =>
  showBottomToast({ message, type: 'warning', ...opts });

export const toastError = (message, opts = {}) =>
  showBottomToast({ message, type: 'error', duration: 3500, ...opts });
