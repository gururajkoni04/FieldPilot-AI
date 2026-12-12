import { ReactNode, useEffect } from "react";
import { getToken, statusLabel, wsUrl } from "../api";

const TONES: Record<string, string> = {
  critical: "bg-danger/15 text-danger", high: "bg-warn/15 text-warn", medium: "bg-sky-400/15 text-sky-300",
  low: "bg-slate-400/15 text-slate-300", open: "bg-sky-400/15 text-sky-300", pending_approval: "bg-warn/15 text-warn",
  approved: "bg-lime/15 text-lime", rejected: "bg-danger/15 text-danger", operational: "bg-lime/15 text-lime",
  maintenance: "bg-warn/15 text-warn", in_stock: "bg-lime/15 text-lime", low_stock: "bg-warn/15 text-warn",
  out_of_stock: "bg-danger/15 text-danger", pending: "bg-warn/15 text-warn",
};

export function Badge({ value }: { value: string }) {
  return (
    <span className={`inline-block rounded px-2 py-0.5 text-xs font-medium capitalize ${TONES[value] ?? "bg-slate-400/15 text-slate-300"}`}>
      {statusLabel(value)}
    </span>
  );
}

export function PageHeader({ title, sub, children }: { title: string; sub?: string; children?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold">{title}</h1>
        {sub && <p className="mt-1 text-sm text-muted">{sub}</p>}
      </div>
      {children}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="p-8 text-center text-sm text-muted">{children}</div>;
}

export function ErrorNote({ error }: { error: string }) {
  return error ? <div role="alert" className="mb-4 rounded-md border border-danger/40 bg-danger/10 px-3 py-2 text-sm text-danger">{error}</div> : null;
}

/** Re-run `cb` whenever the backend publishes an event (ticket/approval/audit). Falls back to a 15 s poll. */
export function useLiveRefresh(cb: () => void) {
  useEffect(() => {
    cb();
    let ws: WebSocket | undefined;
    try {
      if (getToken()) { ws = new WebSocket(wsUrl("/ws/events")); ws.onmessage = () => cb(); }
    } catch { /* polling covers it */ }
    const t = setInterval(cb, 15000);
    return () => { ws?.close(); clearInterval(t); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
}
