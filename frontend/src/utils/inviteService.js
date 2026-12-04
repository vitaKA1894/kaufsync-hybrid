import { apiUrl } from '../config/api.js';
import { fetchWithTimeout, extractErrorDetail } from './httpClient.js';

export const PENDING_JOIN_CODE_KEY = 'pending_join_code';

/**
 * Extracts a list invite token from /join?code=..., /invite/:token, or /lists/invite/:token URLs/paths.
 * Never treats read-only /s/:token URLs as invite links.
 */
export function extractInviteCodeFromInput(rawInput) {
  if (!rawInput || typeof rawInput !== 'string') return null;
  const trimmed = rawInput.trim();
  if (!trimmed) return null;

  try {
    const urlObj = /^https?:\/\//i.test(trimmed)
      ? new URL(trimmed)
      : trimmed.startsWith('kaufsync://')
        ? new URL(trimmed.replace(/^kaufsync:\/\//i, 'https://kaufpilot.local/'))
        : new URL(trimmed.startsWith('/') ? trimmed : `/${trimmed}`, 'https://kaufpilot.local');

    const pathname = urlObj.pathname.replace(/\/+$/, '');
    if (pathname.startsWith('/s/')) return null;

    if (pathname === '/join') {
      const code = urlObj.searchParams.get('code') || urlObj.searchParams.get('token');
      return code ? code.trim().toUpperCase() : null;
    }

    const inviteMatch = pathname.match(/^\/(?:lists\/)?invite\/([^/?#]+)$/i);
    if (inviteMatch && inviteMatch[1]) {
      return decodeURIComponent(inviteMatch[1]).trim().toUpperCase();
    }
  } catch {
    return null;
  }

  return null;
}

export function savePendingInviteCode(code) {
  if (!code || typeof localStorage === 'undefined') return;
  try {
    const clean = String(code).trim().toUpperCase();
    if (clean) localStorage.setItem(PENDING_JOIN_CODE_KEY, clean);
  } catch {}
}

export function peekPendingInviteCode() {
  if (typeof localStorage === 'undefined') return null;
  try {
    const raw = localStorage.getItem(PENDING_JOIN_CODE_KEY);
    return raw ? raw.trim().toUpperCase() : null;
  } catch {
    return null;
  }
}

export function consumePendingInviteCode() {
  const code = peekPendingInviteCode();
  if (typeof localStorage !== 'undefined') {
    try { localStorage.removeItem(PENDING_JOIN_CODE_KEY); } catch {}
  }
  return code;
}

export async function fetchInvitePreview(inviteCode, authToken, timeoutMs = 11000) {
  const clean = String(inviteCode || '').trim().toUpperCase();
  if (!clean) {
    return { status: 'invalid', list_name: '', owner_name: null, list_id: null };
  }

  const res = await fetchWithTimeout(
    apiUrl(`/api/lists/invite/${encodeURIComponent(clean)}`),
    {
      headers: { Authorization: `Bearer ${authToken}` }
    },
    timeoutMs
  );

  if (res.status === 404) {
    return { status: 'invalid', list_name: '', owner_name: null, list_id: null };
  }

  if (!res.ok) {
    throw new Error(await extractErrorDetail(res, 'Einladung konnte nicht geladen werden.'));
  }

  return await res.json();
}

export async function requestListJoin(inviteCode, authToken, timeoutMs = 11000) {
  const clean = String(inviteCode || '').trim().toUpperCase();
  const res = await fetchWithTimeout(
    apiUrl('/api/lists/join'),
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${authToken}`
      },
      body: JSON.stringify({ share_code: clean })
    },
    timeoutMs
  );

  if (!res.ok) {
    throw new Error(await extractErrorDetail(res, 'Beitrittsanfrage konnte nicht gesendet werden.'));
  }

  return await res.json();
}
