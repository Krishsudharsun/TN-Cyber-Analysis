export type User = { id: number; username: string; role: "analyst" | "admin"; active: boolean };

export type IndicatorRow = {
  id: number;
  type: string;
  value: string;
  complaints: number;
  status: string;
};

export type Paged<T> = { total: number; page_size: number; items: T[] };

const KEY = "cp.session";

export function loadSession(): { token: string; user: User } | null {
  try {
    return JSON.parse(sessionStorage.getItem(KEY) ?? "null");
  } catch {
    return null;
  }
}

export function saveSession(session: { token: string; user: User } | null) {
  if (session) sessionStorage.setItem(KEY, JSON.stringify(session));
  else sessionStorage.removeItem(KEY);
}

export async function api<T>(path: string, options: RequestInit & { json?: unknown } = {}) {
  const { json, ...init } = options;
  const headers = new Headers(init.headers);
  const session = loadSession();
  if (session) headers.set("Authorization", `Bearer ${session.token}`);
  if (json !== undefined) {
    headers.set("Content-Type", "application/json");
    init.body = JSON.stringify(json);
  }
  const response = await fetch(`/api${path}`, { ...init, headers });
  if (response.status === 401 && path !== "/login") {
    saveSession(null);
    window.location.assign("/");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    throw new Error(
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d) => `${d.loc?.at(-1)}: ${d.msg}`).join("; ")
          : `Request failed (${response.status})`,
    );
  }
  return (response.status === 204 ? null : await response.json()) as T;
}

export const message = (error: unknown) => (error instanceof Error ? error.message : String(error));
