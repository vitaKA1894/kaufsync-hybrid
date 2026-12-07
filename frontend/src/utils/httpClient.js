export const DEFAULT_REQUEST_TIMEOUT_MS = 11000;
export const RECIPE_PARSE_TIMEOUT_MS = 20000;

export class RequestTimeoutError extends Error {
  constructor(message = 'Zeitüberschreitung – bitte erneut versuchen') {
    super(message);
    this.name = 'RequestTimeoutError';
    this.code = 'TIMEOUT';
    this.isTimeout = true;
  }
}

/**
 * Fetch wrapper with bounded AbortController timeout so mobile/tablet UI actions
 * never remain stuck indefinitely on stalled sockets.
 */
export async function fetchWithTimeout(url, options = {}, timeoutMs = DEFAULT_REQUEST_TIMEOUT_MS) {
  const { signal: outerSignal, ...restOptions } = options || {};
  const controller = new AbortController();
  let timedOut = false;

  const onOuterAbort = () => controller.abort();
  if (outerSignal) {
    if (outerSignal.aborted) {
      controller.abort();
    } else {
      outerSignal.addEventListener('abort', onOuterAbort, { once: true });
    }
  }

  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  try {
    return await fetch(url, {
      ...restOptions,
      signal: controller.signal
    });
  } catch (err) {
    if (timedOut || err?.name === 'AbortError') {
      throw new RequestTimeoutError();
    }
    throw err;
  } finally {
    clearTimeout(timer);
    if (outerSignal) {
      outerSignal.removeEventListener('abort', onOuterAbort);
    }
  }
}

export async function extractErrorDetail(response, fallback = 'Aktion fehlgeschlagen.') {
  if (!response) return fallback;
  try {
    const data = await response.json();
    if (data?.detail) {
      return typeof data.detail === 'string' ? data.detail : (data.detail.message || fallback);
    }
  } catch {}
  return fallback;
}
