import { useEffect, useState } from "react";
import { api, fmtTime } from "../api";
import { Badge, ErrorNote, PageHeader } from "../components/ui";

interface Machine { id: string; name: string; location: string; status: string; specs: Record<string, string | number> }
interface Detail extends Machine {
  history: { id: string; date: string; summary: string; performed_by: string }[];
  manuals: { id: string; title: string; text: string; source: string }[];
  open_tickets: { id: string; status: string; priority: string; description: string }[];
}

export default function Machines() {
  const [list, setList] = useState<Machine[]>([]);
  const [sel, setSel] = useState<Detail>();
  const [err, setErr] = useState("");
  useEffect(() => { api<Machine[]>("/api/machines").then(setList).catch((e) => setErr(e.message)); }, []);
  const open = (id: string) => api<Detail>(`/api/machines/${id}`).then(setSel).catch((e) => setErr(e.message));

  return (
    <>
      <PageHeader title="Machine Registry" sub="Fictional equipment — synthetic demonstration data." />
      <ErrorNote error={err} />
      <div className="grid gap-6 lg:grid-cols-5">
        <div className="space-y-3 lg:col-span-2">
          {list.map((m) => (
            <button key={m.id} onClick={() => open(m.id)} aria-pressed={sel?.id === m.id}
              className={`card block w-full p-4 text-left hover:border-lime/50 ${sel?.id === m.id ? "border-lime/60" : ""}`}>
              <div className="flex items-center justify-between">
                <span className="font-mono text-sm text-lime">{m.id}</span><Badge value={m.status} />
              </div>
              <div className="mt-1 font-medium">{m.name}</div>
              <div className="text-sm text-muted">{m.location}</div>
            </button>
          ))}
        </div>
        <div className="lg:col-span-3">
          {!sel ? <div className="card p-8 text-center text-sm text-muted">Select a machine to see specifications, maintenance history and documentation.</div> : (
            <div className="card space-y-5 p-5">
              <div><h2 className="text-lg font-semibold">{sel.id} · {sel.name}</h2><p className="text-sm text-muted">{sel.location}</p></div>
              <section><h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted">Specifications</h3>
                <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-sm">
                  {Object.entries(sel.specs).map(([k, v]) => (<div key={k}><dt className="inline text-muted">{k.replace(/_/g, " ")}: </dt><dd className="inline">{String(v)}</dd></div>))}
                </dl></section>
              <section><h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted">Maintenance history</h3>
                {sel.history.length === 0 ? <p className="text-sm text-muted">No records.</p> : (
                  <ul className="space-y-2 text-sm">{sel.history.map((h) => (<li key={h.id}><span className="text-muted">{h.date} · {h.performed_by}</span><br />{h.summary}</li>))}</ul>)}</section>
              <section><h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted">Technical documentation (synthetic)</h3>
                <ul className="space-y-3 text-sm">{sel.manuals.map((m) => (<li key={m.id}><div className="font-medium">{m.title}</div><p className="text-muted">{m.text}</p><div className="font-mono text-xs text-muted/70">{m.source}</div></li>))}</ul></section>
              {sel.open_tickets.length > 0 && <section><h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted">Open tickets</h3>
                <ul className="text-sm">{sel.open_tickets.map((t) => (<li key={t.id} className="flex gap-2"><span className="font-mono">{t.id}</span><Badge value={t.status} /><Badge value={t.priority} /></li>))}</ul></section>}
              <p className="text-xs text-muted">Loaded {fmtTime(new Date().toISOString())}</p>
            </div>
          )}
        </div>
      </div>
    </>
  );
}
