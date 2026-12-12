import { useState } from "react";
import { api, fmtTime, statusLabel } from "../api";
import { Empty, ErrorNote, PageHeader, useLiveRefresh } from "../components/ui";

interface Dash {
  registered_machines: number; operational_machines: number; open_tickets: number; pending_approvals: number;
  critical_incidents: number;
  recent_activity: { id: string; ts: string; actor: string; role: string; action: string; target: string; outcome: string }[];
}
interface Integ { gemini_live: { configured: boolean }; gemini_enterprise_registration: { status: string; note: string }; firestore: { active: boolean } }

export default function Dashboard() {
  const [d, setD] = useState<Dash>();
  const [integ, setInteg] = useState<Integ>();
  const [err, setErr] = useState("");
  useLiveRefresh(() => {
    api<Dash>("/api/dashboard").then((x) => { setD(x); setErr(""); }).catch((e) => setErr(e.message));
    api<Integ>("/api/integration-status").then(setInteg).catch(() => {});
  });

  const tiles = d && [
    ["Registered machines", d.registered_machines, ""],
    ["Operational", d.operational_machines, ""],
    ["Open tickets", d.open_tickets, ""],
    ["Pending approvals", d.pending_approvals, d.pending_approvals ? "text-warn" : ""],
    ["Critical incidents", d.critical_incidents, d.critical_incidents ? "text-danger" : ""],
  ] as const;

  return (
    <>
      <PageHeader title="Dashboard" sub="Live metrics computed from the database." />
      <ErrorNote error={err} />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        {tiles?.map(([label, v, tone]) => (
          <div key={label} className="card p-4">
            <div className="text-xs text-muted">{label}</div>
            <div className={`mt-1 text-3xl font-semibold tabular-nums ${tone}`}>{v}</div>
          </div>
        ))}
      </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <section className="card lg:col-span-2" aria-labelledby="act">
          <h2 id="act" className="border-b border-line px-4 py-3 text-sm font-medium">Recent activity</h2>
          {d && d.recent_activity.length === 0 && <Empty>No activity yet. Start a voice session to report an issue.</Empty>}
          <ul className="divide-y divide-line">
            {d?.recent_activity.map((a) => (
              <li key={a.id} className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-2.5 text-sm">
                <span><span className="font-medium capitalize">{statusLabel(a.action)}</span>
                  {a.target && <span className="text-muted"> · {a.target}</span>}
                  <span className="text-muted"> · {a.actor} ({a.role})</span>
                  {a.outcome !== "success" && <span className="ml-2 text-danger">{a.outcome}</span>}</span>
                <time className="text-xs text-muted">{fmtTime(a.ts)}</time>
              </li>
            ))}
          </ul>
        </section>
        <section className="card p-4 text-sm" aria-labelledby="int">
          <h2 id="int" className="mb-3 font-medium">Integration status</h2>
          {integ && (
            <ul className="space-y-2.5 text-muted">
              <li>Gemini Live: <b className={integ.gemini_live.configured ? "text-lime" : "text-warn"}>{integ.gemini_live.configured ? "configured (verified on first connect)" : "not configured"}</b></li>
              <li>Persistence: <b className="text-slate-200">{integ.firestore.active ? "Firestore" : "development memory adapter"}</b></li>
              <li>Gemini Enterprise registration: <b className="text-warn">{integ.gemini_enterprise_registration.status.replace("_", " ")}</b>
                <div className="mt-1 text-xs">{integ.gemini_enterprise_registration.note}</div></li>
            </ul>
          )}
        </section>
      </div>
    </>
  );
}
