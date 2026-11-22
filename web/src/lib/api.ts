import type { TokenResponse, UserOut } from "./types";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000/api/v1";

const SESSION_KEY = "taxpilot_session_v1";

export interface StoredSession {
  accessToken: string;
  refreshToken: string;
  user: UserOut;
}

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export function loadStoredSession(): StoredSession | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as StoredSession;
    if (!parsed?.accessToken || !parsed?.refreshToken || !parsed?.user?.id) {
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

export function saveStoredSession(session: StoredSession | null): void {
  if (typeof window === "undefined") return;
  if (!session) {
    window.sessionStorage.removeItem(SESSION_KEY);
    return;
  }
  window.sessionStorage.setItem(SESSION_KEY, JSON.stringify(session));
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
  if (refreshPromise) return refreshPromise;
  refreshPromise = (async () => {
    try {
      const resp = await fetch(`${API_BASE_URL}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: current.refreshToken }),
      });
      if (!resp.ok) {
        saveStoredSession(null);
        onSessionUpdate?.(null);
        return null;
      }
      const data = (await resp.json()) as TokenResponse;
      const updated = tokenResponseToSession(data);
      saveStoredSession(updated);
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

async function parseErrorDetail(resp: Response): Promise<string> {
  try {
    const body = (await resp.json()) as { detail?: unknown; message?: string };
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail)) {
      return body.detail
        .map((item) =>
          typeof item === "object" && item && "msg" in item
            ? String((item as { msg: unknown }).msg)
            : JSON.stringify(item),
        )
        .join("; ");
    }
    if (typeof body.message === "string") return body.message;
  } catch {
    // fallback below
  }
  return `Request failed with HTTP ${resp.status}`;
}

export async function apiFetch<T>(
  path: string,
  options: {
    method?: string;
    body?: unknown;
    session?: StoredSession | null;
    onSessionUpdate?: (s: StoredSession | null) => void;
    signal?: AbortSignal;
  } = {},
): Promise<T> {
  const { method = "GET", body, session, onSessionUpdate, signal } = options;
  const headers: Record<string, string> = {};
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (session?.accessToken) {
    headers.Authorization = `Bearer ${session.accessToken}`;
  }

  let resp = await fetch(`${API_BASE_URL}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
    signal,
  });

  if (resp.status === 401 && session) {
    const refreshed = await refreshAccessToken(session, onSessionUpdate);
    if (refreshed) {
      headers.Authorization = `Bearer ${refreshed.accessToken}`;
      resp = await fetch(`${API_BASE_URL}${path}`, {
        method,
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
        signal,
      });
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

export async function apiUpload<T>(
  path: string,
  formData: FormData,
  session: StoredSession,
  onSessionUpdate?: (s: StoredSession | null) => void,
): Promise<T> {
  let resp = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers: { Authorization: `Bearer ${session.accessToken}` },
    body: formData,
  });

  if (resp.status === 401) {
    const refreshed = await refreshAccessToken(session, onSessionUpdate);
    if (refreshed) {
      resp = await fetch(`${API_BASE_URL}${path}`, {
        method: "POST",
        headers: { Authorization: `Bearer ${refreshed.accessToken}` },
        body: formData,
      });
    }
  }

  if (!resp.ok) {
    const detail = await parseErrorDetail(resp);
    throw new ApiError(resp.status, detail);
  }
  return (await resp.json()) as T;
}

export async function apiDownloadBlob(
  path: string,
  filename: string,
  session: StoredSession,
  onSessionUpdate?: (s: StoredSession | null) => void,
): Promise<void> {
  let resp = await fetch(`${API_BASE_URL}${path}`, {
    method: "GET",
    headers: { Authorization: `Bearer ${session.accessToken}` },
  });

  if (resp.status === 401) {
    const refreshed = await refreshAccessToken(session, onSessionUpdate);
    if (refreshed) {
      resp = await fetch(`${API_BASE_URL}${path}`, {
        method: "GET",
        headers: { Authorization: `Bearer ${refreshed.accessToken}` },
      });
    }
  }

  if (!resp.ok) {
    const detail = await parseErrorDetail(resp);
    throw new ApiError(resp.status, detail);
  }

  const blob = await resp.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
