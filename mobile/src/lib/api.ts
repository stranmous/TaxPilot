import * as SecureStore from 'expo-secure-store';
import {
  dispatchOfflineApi,
  dispatchOfflineUpload,
  isOfflineToken,
} from './offlineEngine';
import type { TokenResponse, UserOut } from './types';

export const DEFAULT_API_BASE_URL = 'http://127.0.0.1:8000/api/v1';

const KEY_ACCESS = 'taxpilot_access_token';
const KEY_REFRESH = 'taxpilot_refresh_token';
const KEY_USER = 'taxpilot_user_json';
const KEY_API_URL = 'taxpilot_api_base_url';

export interface StoredSession {
  accessToken: string;
  refreshToken: string;
  user: UserOut;
}

export function isOfflineSession(session?: StoredSession | null): boolean {
  return Boolean(session && isOfflineToken(session.accessToken));
}

export class ApiError extends Error {
  status: number;
  detail: string;
  isNetworkError: boolean;

  constructor(status: number, detail: string, isNetworkError = false) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.isNetworkError = isNetworkError;
  }
}

let cachedApiBaseUrl: string | null = null;

export function normalizeApiBaseUrl(raw: string): string {
  const trimmed = raw.trim().replace(/\/+$/, '');
  if (!trimmed) return DEFAULT_API_BASE_URL;
  return trimmed.endsWith('/api/v1') ? trimmed : `${trimmed}/api/v1`;
}

export async function getApiBaseUrl(): Promise<string> {
  if (cachedApiBaseUrl) return cachedApiBaseUrl;
  try {
    const stored = await SecureStore.getItemAsync(KEY_API_URL);
    if (stored) {
      cachedApiBaseUrl = normalizeApiBaseUrl(stored);
      return cachedApiBaseUrl;
    }
  } catch {
    // Ignore storage read failure and return loopback default
  }
  cachedApiBaseUrl = DEFAULT_API_BASE_URL;
  return cachedApiBaseUrl;
}

export async function setApiBaseUrl(url: string | null): Promise<string> {
  if (!url || !url.trim()) {
    cachedApiBaseUrl = DEFAULT_API_BASE_URL;
    try {
      await SecureStore.deleteItemAsync(KEY_API_URL);
    } catch {
      // ignore
    }
    return cachedApiBaseUrl;
  }
  const normalized = normalizeApiBaseUrl(url);
  cachedApiBaseUrl = normalized;
  await SecureStore.setItemAsync(KEY_API_URL, normalized);
  return normalized;
}

export async function loadStoredSession(): Promise<StoredSession | null> {
  try {
    const [accessToken, refreshToken, userJson] = await Promise.all([
      SecureStore.getItemAsync(KEY_ACCESS),
      SecureStore.getItemAsync(KEY_REFRESH),
      SecureStore.getItemAsync(KEY_USER),
    ]);
    if (!accessToken || !refreshToken || !userJson) return null;
    const user = JSON.parse(userJson) as UserOut;
    if (!user?.id || !user?.email) return null;
    return { accessToken, refreshToken, user };
  } catch {
    return null;
  }
}

export async function saveStoredSession(session: StoredSession | null): Promise<void> {
  if (!session) {
    await clearStoredSession();
    return;
  }
  await Promise.all([
    SecureStore.setItemAsync(KEY_ACCESS, session.accessToken),
    SecureStore.setItemAsync(KEY_REFRESH, session.refreshToken),
    SecureStore.setItemAsync(KEY_USER, JSON.stringify(session.user)),
  ]);
}

export async function clearStoredSession(): Promise<void> {
  await Promise.allSettled([
    SecureStore.deleteItemAsync(KEY_ACCESS),
    SecureStore.deleteItemAsync(KEY_REFRESH),
    SecureStore.deleteItemAsync(KEY_USER),
  ]);
}

export function tokenResponseToSession(res: TokenResponse): StoredSession {
  return {
    accessToken: res.access_token,
    refreshToken: res.refresh_token,
    user: res.user,
  };
}

let refreshPromise: Promise<StoredSession | null> | null = null;

async function refreshAccessToken(
  current: StoredSession,
  onSessionUpdate?: (s: StoredSession | null) => void,
): Promise<StoredSession | null> {
  if (isOfflineSession(current)) {
    return current;
  }
  if (refreshPromise) return refreshPromise;
  refreshPromise = (async () => {
    try {
      const baseUrl = await getApiBaseUrl();
      const resp = await fetchWithTimeout(`${baseUrl}/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: current.refreshToken }),
      });
      if (!resp.ok) {
        await clearStoredSession();
        onSessionUpdate?.(null);
        return null;
      }
      const data = (await resp.json()) as TokenResponse;
      const updated = tokenResponseToSession(data);
      await saveStoredSession(updated);
      onSessionUpdate?.(updated);
      return updated;
    } catch {
      return null;
    } finally {
      refreshPromise = null;
    }
  })();
  return refreshPromise;
}

async function fetchWithTimeout(
  url: string,
  init: RequestInit,
  timeoutMs = 15000,
  externalSignal?: AbortSignal,
): Promise<Response> {
  const controller = new AbortController();
  let timedOut = false;

  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  const onExternalAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) {
      clearTimeout(timer);
      throw new ApiError(0, 'Request canceled.', false);
    }
    externalSignal.addEventListener('abort', onExternalAbort, { once: true });
  }

  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } catch (err) {
    if (timedOut) {
      throw new ApiError(
        0,
        `Request timed out after ${Math.round(timeoutMs / 1000)}s. Please check your internet or server connection.`,
        true,
      );
    }
    if (externalSignal?.aborted) {
      const abortErr = new Error('Aborted');
      abortErr.name = 'AbortError';
      throw abortErr;
    }
    const detail = err instanceof Error ? err.message : 'Network error';
    throw new ApiError(
      0,
      `Unable to connect to the TaxPilot server (${detail}). Please check your connection or server settings.`,
      true,
    );
  } finally {
    clearTimeout(timer);
    if (externalSignal) {
      externalSignal.removeEventListener('abort', onExternalAbort);
    }
  }
}

async function parseErrorDetail(resp: Response): Promise<string> {
  try {
    const body = (await resp.json()) as { detail?: unknown; message?: string };
    if (typeof body.detail === 'string') return body.detail;
    if (Array.isArray(body.detail)) {
      return body.detail
        .map((item) =>
          typeof item === 'object' && item && 'msg' in item
            ? String((item as { msg: unknown }).msg)
            : JSON.stringify(item),
        )
        .join('; ');
    }
    if (typeof body.message === 'string') return body.message;
  } catch {
    // Fallback to status below
  }
  return `Request failed with HTTP ${resp.status}`;
}

export async function pingBackendHealth(overrideUrl?: string): Promise<{ ok: boolean; detail: string; baseUrl: string }> {
  const baseUrl = overrideUrl ? normalizeApiBaseUrl(overrideUrl) : await getApiBaseUrl();
  try {
    const resp = await fetchWithTimeout(`${baseUrl}/health`, { method: 'GET' }, 6000);
    if (!resp.ok) {
      return { ok: false, detail: `HTTP ${resp.status}`, baseUrl };
    }
    return { ok: true, detail: 'Connected cleanly (200 OK)', baseUrl };
  } catch (err) {
    return {
      ok: false,
      detail: err instanceof Error ? err.message : 'Connection failed',
      baseUrl,
    };
  }
}

export async function apiFetch<T>(
  path: string,
  options: {
    method?: string;
    body?: unknown;
    session?: StoredSession | null;
    onSessionUpdate?: (s: StoredSession | null) => void;
    signal?: AbortSignal;
    timeoutMs?: number;
    offlineOnly?: boolean;
  } = {},
): Promise<T> {
  const {
    method = 'GET',
    body,
    session,
    onSessionUpdate,
    signal,
    timeoutMs = 15000,
    offlineOnly = false,
  } = options;

  if (offlineOnly || isOfflineSession(session)) {
    return dispatchOfflineApi<T>(path, { method, body, session });
  }

  const isAuthAttempt = path === '/auth/login' || path === '/auth/register';
  const effectiveTimeout = isAuthAttempt ? Math.min(timeoutMs, 2500) : timeoutMs;
  const baseUrl = await getApiBaseUrl();
  const headers: Record<string, string> = {};
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (session?.accessToken) {
    headers.Authorization = `Bearer ${session.accessToken}`;
  }

  let resp: Response;
  try {
    resp = await fetchWithTimeout(
      `${baseUrl}${path}`,
      {
        method,
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
      },
      effectiveTimeout,
      signal,
    );
  } catch (err) {
    if (isAuthAttempt && err instanceof ApiError && err.isNetworkError) {
      return dispatchOfflineApi<T>(path, { method, body, session });
    }
    throw err;
  }

  if (resp.status === 401 && session) {
    const refreshed = await refreshAccessToken(session, onSessionUpdate);
    if (refreshed) {
      headers.Authorization = `Bearer ${refreshed.accessToken}`;
      resp = await fetchWithTimeout(
        `${baseUrl}${path}`,
        {
          method,
          headers,
          body: body !== undefined ? JSON.stringify(body) : undefined,
        },
        timeoutMs,
        signal,
      );
    }
  }

  if (!resp.ok) {
    const detail = await parseErrorDetail(resp);
    throw new ApiError(resp.status, detail);
  }
  if (resp.status === 204) {
    return undefined as T;
  }
  return (await resp.json()) as T;
}

async function parseJsonErrorFromText(status: number, bodyText: string): Promise<string> {
  try {
    const body = JSON.parse(bodyText) as { detail?: unknown; message?: string };
    if (typeof body.detail === 'string') return body.detail;
    if (Array.isArray(body.detail)) {
      return body.detail
        .map((item) =>
          typeof item === 'object' && item && 'msg' in item
            ? String((item as { msg: unknown }).msg)
            : JSON.stringify(item),
        )
        .join('; ');
    }
    if (typeof body.message === 'string') return body.message;
  } catch {
    // fallback below
  }
  return `Request failed with HTTP ${status}`;
}

function sendMultipartXhr(
  url: string,
  accessToken: string,
  file: { uri: string; name: string; mimeType: string },
  fields: Record<string, string>,
  timeoutMs = 45000,
): Promise<{ status: number; responseText: string }> {
  return new Promise((resolve, reject) => {
    const fd = new FormData();
    fd.append('file', {
      uri: file.uri,
      name: file.name,
      type: file.mimeType || 'application/octet-stream',
    } as unknown as Blob);
    for (const [k, v] of Object.entries(fields)) {
      fd.append(k, v);
    }

    const xhr = new XMLHttpRequest();
    xhr.open('POST', url);
    xhr.timeout = timeoutMs;
    xhr.setRequestHeader('Authorization', `Bearer ${accessToken}`);
    xhr.setRequestHeader('Accept', 'application/json');

    xhr.onload = () => {
      resolve({ status: xhr.status, responseText: xhr.responseText ?? '' });
    };
    xhr.onerror = () => {
      reject(
        new ApiError(
          0,
          `Unable to reach the TaxPilot server during upload. Please check your connection or server settings.`,
          true,
        ),
      );
    };
    xhr.ontimeout = () => {
      reject(
        new ApiError(
          0,
          `Upload timed out after ${Math.round(timeoutMs / 1000)}s. Verify backend is reachable.`,
          true,
        ),
      );
    };
    xhr.send(fd);
  });
}

export async function apiUploadFile<T>(
  path: string,
  file: { uri: string; name: string; mimeType: string },
  fields: Record<string, string>,
  session: StoredSession,
  onSessionUpdate?: (s: StoredSession | null) => void,
): Promise<T> {
  if (isOfflineSession(session)) {
    return dispatchOfflineUpload<T>(path, file, fields, session);
  }
  const baseUrl = await getApiBaseUrl();
  const url = `${baseUrl}${path}`;

  let result = await sendMultipartXhr(url, session.accessToken, file, fields);

  if (result.status === 401) {
    const refreshed = await refreshAccessToken(session, onSessionUpdate);
    if (refreshed) {
      result = await sendMultipartXhr(url, refreshed.accessToken, file, fields);
    }
  }

  if (result.status < 200 || result.status >= 300) {
    const detail = await parseJsonErrorFromText(result.status, result.responseText);
    throw new ApiError(result.status, detail);
  }
  return JSON.parse(result.responseText) as T;
}
