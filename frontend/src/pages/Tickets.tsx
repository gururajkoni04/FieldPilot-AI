import { useState } from "react";
import { api, fmtTime } from "../api";
import { Badge, Empty, ErrorNote, PageHeader, useLiveRefresh } from "../components/ui";

interface Ticket {
  id: string; machine_id: string; description: string; priority: string; assessment: string; assigned_technician: string | null;
  status: string; created_by: string; created_at: string; updated_at: string;
  status_history: { status: string; at: string; by: string; note: string }[];
}
interface Detail extends Ticket {
  approvals: { id: string; status: string; decided_by: string | null; decided_at: string | null; comment: string }[];
  audit: { id: string; ts: string; actor: string; action: string; outcome: string }[];
}

export default function Tickets() {
  const [list, setList] = useState<Ticket[]>([]);
  const [f, setF] = useState({ status: "", priority: "", machine_id: "" });
  const [sel, setSel] = useState<string>("");
  const [det, setDet] = useState<Detail>();
  const [err, setErr] = useState("");

  const load = (filters = f, id = sel) => {
    const qs = new URLSearchParams(Object.entries(filters).filter(([, v]) => v)).toString();
    api<Ticket[]>(`/api/tickets?${qs}`).then((x) => { setList(x); setErr(""); }).catch((e) => setErr(e.message));
    if (id) api<Detail>(`/api/tickets/${id}`).then(setDet).catch(() => {});
  };
  useLiveRefresh(() => load());
  const setFilter = (k: string, v: string) => { const n = { ...f, [k]: v }; setF(n); load(n); };
  const open = (id: string) => { setSel(id); load(f, id); };

  const Sel = ({ k, opts, label }: { k: keyof typeof f; opts: string[]; label: string }) => (
    <select className="input w-auto" aria-label={label} value={f[k]} onChange={(e) => setFilter(k, e.target.value)}>
      <option value="">{label}: all</option>{opts.map((o) => <option key={o} value={o}>{o.replace(/_/g, " ")}</option>)}
    </select>
  );

  return (
    <>
      <PageHeader title="Maintenance Tickets" sub="Tickets update in real time as backend events arrive.">
        <div className="flex flex-wrap gap-2">
          <Sel k="status" label="Status" opts={["open", "pending_approval", "approved", "rejected"]} />
          <Sel k="priority" label="Priority" opts={["critical", "high", "medium", "low"]} />
          <Sel k="machine_id" label="Machine" opts={["M-101", "M-102", "M-103", "M-104", "M-105"]} />
        </div>
      </PageHeader>
      <ErrorNote error={err} />
      <div className="grid gap-6 lg:grid-cols-5">
        <div className="card overflow-x-auto lg:col-span-3">
          {list.length === 0 ? <Empty>No tickets match. Tickets are created from the Voice Assistant after worker confirmation.</Empty> : (
            <table className="w-full min-w-[560px] text-sm">
              <thead className="border-b border-line"><tr><th className="p-3">Ticket</th><th>Machine</th><th>Issue</th><th>Priority</th><th>Status</th></tr></thead>
              <tbody className="divide-y divide-line">
                {list.map((t) => (
                  <tr key={t.id} onClick={() => open(t.id)} className={`cursor-pointer hover:bg-white/5 ${sel === t.id ? "bg-white/5" : ""}`}>
                    <td className="p-3 font-mono"><button className="text-lime" onClick={(e) => { e.stopPropagation(); open(t.id); }}>{t.id}</button></td>
                    <td className="font-mono text-xs">{t.machine_id}</td><td className="max-w-64 truncate pr-2" title={t.description}>{t.description}</td>
                    <td><Badge value={t.priority} /></td><td><Badge value={t.status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
        <div className="lg:col-span-2">
          {!det || det.id !== sel ? <div className="card p-6 text-center text-sm text-muted">Select a ticket for details and status history.</div> : (
            <div className="card space-y-4 p-5 text-sm">
              <div className="flex items-center justify-between"><h2 className="font-mono text-lg">{det.id}</h2><Badge value={det.status} /></div>
              <p>{det.description}</p>
              <dl className="grid grid-cols-2 gap-2 text-muted">
                <div>Machine<dd className="text-white">{det.machine_id}</dd></div><div>Priority<dd><Badge value={det.priority} /></dd></div>
                <div>Technician<dd className="text-white">{det.assigned_technician ?? "Unassigned"}</dd></div><div>Raised by<dd className="text-white">{det.created_by}</dd></div>
                <div>Created<dd className="text-white">{fmtTime(det.created_at)}</dd></div><div>Updated<dd className="text-white">{fmtTime(det.updated_at)}</dd></div>
              </dl>
              {det.assessment && <div><div className="mb-1 text-xs uppercase tracking-wide text-muted">Suggested assessment (not a confirmed diagnosis)</div><p>{det.assessment}</p></div>}
              <div><div className="mb-2 text-xs uppercase tracking-wide text-muted">Status history</div>
                <ol className="space-y-2 border-l border-line pl-4">
                  {det.status_history.map((h, i) => (<li key={i}><Badge value={h.status} /> <span className="text-xs text-muted">{fmtTime(h.at)} · {h.by}</span><div className="text-muted">{h.note}</div></li>))}
                </ol></div>
              <div><div className="mb-2 text-xs uppercase tracking-wide text-muted">Audit events</div>
                <ul className="space-y-1 text-xs text-muted">{det.audit.map((a) => (<li key={a.id}>{fmtTime(a.ts)} · {a.action.replace(/_/g, " ")} · {a.actor}</li>))}</ul></div>
            </div>
          )}
        </div>
      </div>
    </>
  );
}
