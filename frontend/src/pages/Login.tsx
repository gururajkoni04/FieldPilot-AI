import { FormEvent, useState } from "react";
import { User, api, setToken } from "../api";
import { ErrorNote } from "../components/ui";

const DEMO = [
  { uid: "worker1", pw: "worker123", label: "Worker (Ravi)" },
  { uid: "supervisor1", pw: "super123", label: "Supervisor (Priya)" },
];

export default function Login({ onLogin }: { onLogin: (u: User) => void }) {
  const [uid, setUid] = useState("");
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e?: FormEvent, u = uid, p = pw) {
    e?.preventDefault();
    setBusy(true); setErr("");
    try {
      const r = await api<{ token: string; user: User }>("/api/auth/login", { body: { uid: u, password: p } });
      setToken(r.token);
      onLogin(r.user);
    } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  }

  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <div className="card w-full max-w-sm p-6">
        <h1 className="text-xl font-semibold">FieldPilot <span className="text-lime">AI</span></h1>
        <p className="mb-5 text-sm text-muted">Speak. Diagnose. Act.</p>
        <ErrorNote error={err} />
        <form onSubmit={submit} className="space-y-3">
          <label className="block text-sm">User ID
            <input className="input mt-1" value={uid} onChange={(e) => setUid(e.target.value)} autoComplete="username" />
          </label>
          <label className="block text-sm">Password
            <input className="input mt-1" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" />
          </label>
          <button className="btn btn-primary w-full" disabled={busy || !uid || !pw}>Sign in</button>
        </form>
        <div className="mt-5 border-t border-line pt-4">
          <p className="mb-2 text-xs text-muted">Development sign-in for synthetic demo users (AUTH_MODE=dev):</p>
          <div className="flex gap-2">
            {DEMO.map((d) => (
              <button key={d.uid} className="btn btn-ghost flex-1 text-xs" disabled={busy} onClick={() => submit(undefined, d.uid, d.pw)}>{d.label}</button>
            ))}
          </div>
        </div>
        <p className="mt-4 text-xs text-warn">Synthetic demonstration data. Not connected to real machinery.</p>
      </div>
    </div>
  );
}
