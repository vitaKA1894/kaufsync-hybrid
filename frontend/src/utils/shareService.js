import { Capacitor } from '@capacitor/core';
import { Share } from '@capacitor/share';

function isUserCancelledShareError(err) {
  if (!err) return false;
  if (err.name === 'AbortError') return true;
  const msg = String(err.message || '').toLowerCase();
  return (
    msg.includes('cancel') ||
    msg.includes('aborted') ||
    msg.includes('dismissed') ||
    err.code === 'ERR_CANCELED'
  );
}

export async function copyTextToClipboard(text) {
  if (!text) return false;
  try {
    if (navigator?.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {}
  try {
    const textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.setAttribute('readonly', '');
    textarea.style.position = 'fixed';
    textarea.style.opacity = '0';
    document.body.appendChild(textarea);
    textarea.select();
    const ok = document.execCommand('copy');
    document.body.removeChild(textarea);
    return ok;
  } catch {
    return false;
  }
}

/**
 * Shares a link via native Android Share Sheet (Capacitor Share), Web Share API,
 * or falls back to clipboard copy on browsers without share support.
 * Returns { outcome: 'shared' | 'copied' | 'cancelled' | 'error' }.
 */
export async function shareLink({ title, text, url }) {
  if (Capacitor.isNativePlatform()) {
    try {
      await Share.share({
        title: title || 'Kaufpilot',
        text: text || '',
        url,
        dialogTitle: title || 'Teilen'
      });
      return { outcome: 'shared' };
    } catch (err) {
      if (isUserCancelledShareError(err)) {
        return { outcome: 'cancelled' };
      }
      const copied = await copyTextToClipboard(url);
      return { outcome: copied ? 'copied' : 'error' };
    }
  }

  if (typeof navigator !== 'undefined' && typeof navigator.share === 'function') {
    try {
      await navigator.share({ title, text, url });
      return { outcome: 'shared' };
    } catch (err) {
      if (isUserCancelledShareError(err)) {
        return { outcome: 'cancelled' };
      }
    }
  }

  const copied = await copyTextToClipboard(url);
  return { outcome: copied ? 'copied' : 'error' };
}
