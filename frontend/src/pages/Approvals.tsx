import { useState } from "react";
import { api, fmtTime } from "../api";
import { Badge, Empty, ErrorNote, PageHeader, useLiveRefresh } from "../components/ui";

interface Approval {
  id: string; ticket_id: string; status: string; requested_by: string; requested_at: string; decided_by: string | null; decided_at: string | null; comment: string;
  ticket: { machine_id: string; description: string; priority: string; assessment: string; assigned_technician: string | null };
}
interface Log { id: string; ts: string; actor: string; role: string; action: string; target: string; outcome: string }

export default function Approvals() {
  const [items, setItems] = useState<Approval[]>([]);
  const [logs, setLogs] = useState<Log[]>([]);
  const [comments, setComments] = useState<Record<string, string>>({});
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");

  const load = () => {
    api<Approval[]>("/api/approvals").then((x) => { setItems(x); setErr(""); }).catch((e) => setErr(e.message));
    api<Log[]>("/api/audit?limit=15").then(setLogs).catch(() => {});
  };
  useLiveRefresh(load);

  async function decide(id: string, decision: "approve" | "reject") {
    setBusy(id); setErr("");
    try { await api(`/api/approvals/${id}/decision`, { body: { decision, comment: comments[id] ?? "" } }); load(); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  }
  const pending = items.filter((i) => i.status === "pending");
  const done = items.filter((i) => i.status !== "pending");

  return (
    <>
      <PageHeader title="Supervisor Approval" sub="Decisions are recorded with your identity, timestamp and an audit entry. The agent cannot approve." />
      <ErrorNote error={err} />
      <h2 className="mb-3 text-sm font-medium">Pending ({pending.length})</h2>
      {pending.length === 0 && <div className="card mb-6"><Empty>No requests are waiting for approval.</Empty></div>}
      <div className="mb-8 space-y-3">
        {pending.map((a) => (
          <div key={a.id} className="card p-4">
            <div className="flex flex-wrap items-center gap-2"><span className="font-mono text-lime">{a.ticket_id}</span><span className="font-mono text-xs">{a.ticket.machine_id}</span>
              <Badge value={a.ticket.priority} /><span className="ml-auto text-xs text-muted">requested by {a.requested_by} · {fmtTime(a.requested_at)}</span></div>
            <p className="mt-2 text-sm">{a.ticket.description}</p>
            {a.ticket.assessment && <p className="mt-1 text-sm text-muted">Assessment (unconfirmed): {a.ticket.assessment}</p>}
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <input className="input max-w-sm flex-1" placeholder="Comment (optional)" aria-label={`Comment for ${a.ticket_id}`} value={comments[a.id] ?? ""} onChange={(e) => setComments({ ...comments, [a.id]: e.target.value })} />
              <button className="btn btn-primary" disabled={busy === a.id} onClick={() => decide(a.id, "approve")}>Approve</button>
              <button className="btn btn-danger" disabled={busy === a.id} onClick={() => decide(a.id, "reject")}>Reject</button>
            </div>
          </div>
        ))}
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <section><h2 className="mb-3 text-sm font-medium">Decided</h2>
          <div className="card divide-y divide-line text-sm">{done.length === 0 && <Empty>None yet.</Empty>}
            {done.map((a) => (<div key={a.id} className="p-3"><span className="font-mono">{a.ticket_id}</span> <Badge value={a.status} /><div className="text-xs text-muted">{a.decided_by} · {fmtTime(a.decided_at)}{a.comment && ` · "${a.comment}"`}</div></div>))}</div></section>
        <section><h2 className="mb-3 text-sm font-medium">Audit log</h2>
          <ul className="card divide-y divide-line text-xs">{logs.map((l) => (<li key={l.id} className="px-3 py-2"><span className="text-muted">{fmtTime(l.ts)}</span> · {l.action.replace(/_/g, " ")} {l.target && `· ${l.target}`} · {l.actor}{l.outcome !== "success" && <span className="text-danger"> · {l.outcome}</span>}</li>))}</ul></section>
      </div>
    </>
  );
}
