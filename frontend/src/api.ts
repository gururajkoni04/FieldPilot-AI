export type Role = "worker" | "supervisor";
export interface User { uid: string; name: string; role: Role }

const TK = "fp_token";
export const getToken = () => sessionStorage.getItem(TK) ?? "";
export const setToken = (t: string) => (t ? sessionStorage.setItem(TK, t) : sessionStorage.removeItem(TK));

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown } = {}): Promise<T> {
  const r = await fetch(path, {
    method: opts.method ?? (opts.body ? "POST" : "GET"),
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${getToken()}` },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch { /* ignore */ }
    throw new ApiError(r.status, msg);
  }
  return r.json();
}

export const wsUrl = (path: string, params: Record<string, string> = {}) => {
  const p = new URLSearchParams({ token: getToken(), ...params });
  const proto = location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${location.host}${path}?${p}`;
};

export const fmtTime = (iso?: string | null) => (iso ? new Date(iso).toLocaleString() : "-");
export const statusLabel = (s: string) => s.replace(/_/g, " ");
