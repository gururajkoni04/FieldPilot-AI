import { useEffect, useState } from "react";
import { api } from "../api";
import { Badge, ErrorNote, PageHeader } from "../components/ui";

interface Part { id: string; name: string; part_number: string; quantity: number; compatible_machines: string[]; status: string }

export default function Inventory() {
  const [parts, setParts] = useState<Part[]>([]);
  const [q, setQ] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => { api<Part[]>("/api/inventory").then(setParts).catch((e) => setErr(e.message)); }, []);
  const shown = parts.filter((p) => (p.name + p.part_number + p.compatible_machines.join(" ")).toLowerCase().includes(q.toLowerCase()));

  return (
    <>
      <PageHeader title="Inventory" sub="Spare-part availability from the database (synthetic).">
        <input className="input max-w-56" placeholder="Filter parts or machine" aria-label="Filter parts" value={q} onChange={(e) => setQ(e.target.value)} />
      </PageHeader>
      <ErrorNote error={err} />
      <div className="card overflow-x-auto">
        <table className="w-full min-w-[640px] text-sm">
          <thead className="border-b border-line"><tr><th className="p-3">Part</th><th>Part number</th><th>Qty</th><th>Compatible machines</th><th>Status</th></tr></thead>
          <tbody className="divide-y divide-line">
            {shown.map((p) => (
              <tr key={p.id}>
                <td className="p-3 font-medium">{p.name}</td><td className="font-mono text-xs text-muted">{p.part_number}</td>
                <td className="tabular-nums">{p.quantity}</td><td className="font-mono text-xs">{p.compatible_machines.join(", ")}</td>
                <td><Badge value={p.status} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        {shown.length === 0 && <div className="p-6 text-center text-sm text-muted">No parts match.</div>}
      </div>
    </>
  );
}
