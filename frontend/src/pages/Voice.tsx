import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, Mic, MicOff, Send, Square, XCircle } from "lucide-react";
import { api, wsUrl } from "../api";
import { MicCapture, Player } from "../audio";
import { Badge, ErrorNote, PageHeader } from "../components/ui";

type Conn = "idle" | "connecting" | "connected" | "error";
interface Line { role: "user" | "agent"; text: string; closed: boolean }
interface TL { ts: number; kind: string; label: string; ok?: boolean }
interface Draft { machine_id: string; description: string; priority: string; assessment: string }

const LANGS = [
  { v: "en", label: "English" }, { v: "hi", label: "हिन्दी (Hindi)" },
  { v: "kn", label: "ಕನ್ನಡ (Kannada) — experimental, untested" },
];
const newSid = () => crypto.randomUUID().replace(/-/g, "").slice(0, 16);

export function mergeTranscript(lines: Line[], role: Line["role"], text: string, final = false): Line[] {
  const last = lines[lines.length - 1];
  if (last && last.role === role && !last.closed && !final) return [...lines.slice(0, -1), { ...last, text: last.text + text }];
  return [...lines.map((l, i) => (i === lines.length - 1 ? { ...l, closed: true } : l)), { role, text, closed: final }];
}

export default function Voice() {
  const [conn, setConn] = useState<Conn>("idle");
  const [err, setErr] = useState("");
  const [lang, setLang] = useState("en");
  const [lines, setLines] = useState<Line[]>([]);
  const [tl, setTl] = useState<TL[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [work, setWork] = useState<{ ticket?: string; approval?: string }>({});
  const [muted, setMuted] = useState(false);
  const [text, setText] = useState("");
  const sid = useRef(newSid());
  const ws = useRef<WebSocket | undefined>(undefined);
  const mic = useRef<MicCapture | undefined>(undefined);
  const player = useRef<Player | undefined>(undefined);
  const canvas = useRef<HTMLCanvasElement>(null);
  const raf = useRef<number>(0);
  const live = useRef(false);
  const endRef = useRef<HTMLDivElement>(null);

  const addTl = (kind: string, label: string, ok?: boolean) => setTl((t) => [...t, { ts: Date.now(), kind, label, ok }]);

  const teardown = useCallback(() => {
    live.current = false;
    cancelAnimationFrame(raf.current);
    mic.current?.stop(); mic.current = undefined;
    player.current?.close(); player.current = undefined;
    if (ws.current && ws.current.readyState <= 1) ws.current.close();
    ws.current = undefined;
  }, []);
  useEffect(() => teardown, [teardown]);
  useEffect(() => { endRef.current?.scrollIntoView({ block: "nearest" }); }, [lines, tl]);

  const draw = useCallback(() => {
    const c = canvas.current;
    if (!c) return;
    const g = c.getContext("2d")!;
    const w = (c.width = c.clientWidth * devicePixelRatio), h = (c.height = c.clientHeight * devicePixelRatio);
    g.clearRect(0, 0, w, h);
    const bars = 48, bw = w / bars;
    const sample = (a?: AnalyserNode) => { const d = new Uint8Array(a?.frequencyBinCount ?? 0); a?.getByteFrequencyData(d); return d; };
    const m = sample(mic.current?.analyser), p = sample(player.current?.analyser);
    for (let i = 0; i < bars; i++) {
      const idx = Math.floor((i / bars) * 40);
      const mv = (m[idx] ?? 0) / 255, pv = (p[idx] ?? 0) / 255;
      const v = Math.max(mv, pv, 0.02);
      g.fillStyle = pv > mv ? "#f1f5f9" : "#bbf45b";
      const bh = Math.max(2, v * h * 0.9);
      g.fillRect(i * bw + bw * 0.2, (h - bh) / 2, bw * 0.6, bh);
    }
    raf.current = requestAnimationFrame(draw);
  }, []);

  async function start() {
    setErr(""); setConn("connecting"); setLines([]); setTl([]);
    try {
      player.current = new Player();
      mic.current = new MicCapture();
      await mic.current.start((buf) => { if (live.current && ws.current?.readyState === 1) ws.current.send(buf); });
    } catch (e) { setErr((e as Error).message); setConn("error"); teardown(); return; }
    mic.current.setMuted(muted);
    const sock = new WebSocket(wsUrl("/ws/voice", { lang, session_id: sid.current }));
    sock.binaryType = "arraybuffer";
    ws.current = sock;
    sock.onmessage = (e) => {
      if (e.data instanceof ArrayBuffer) { player.current?.play(e.data); return; }
      const m = JSON.parse(e.data);
      switch (m.type) {
        case "status":
          if (m.state === "connected") { live.current = true; setConn("connected"); cancelAnimationFrame(raf.current); draw(); }
          else if (m.state === "disconnected") { setConn((c) => (c === "error" ? c : "idle")); teardown(); }
          break;
        case "error": setErr(m.message); setConn("error"); addTl("error", m.message, false); teardown(); break;
        case "transcript": setLines((l) => mergeTranscript(l, m.role, m.text, m.final)); break;
        case "turn_complete": setLines((l) => l.map((x) => ({ ...x, closed: true }))); break;
        case "interrupted": player.current?.interrupt(); break;
        case "timeline": addTl(m.kind, m.label ?? m.kind, m.ok); break;
        case "draft": setDraft(m.draft); addTl("draft", "Ticket draft ready — waiting for worker confirmation"); break;
        case "workflow":
          if (m.tool === "create_maintenance_ticket") { setWork((w) => ({ ...w, ticket: m.id })); setDraft(null); }
          else setWork((w) => ({ ...w, approval: m.id }));
          break;
      }
    };
    sock.onerror = () => { setErr("Could not reach the FieldPilot server."); setConn("error"); teardown(); };
    sock.onclose = () => { setConn((c) => (c === "connected" || c === "connecting" ? "idle" : c)); live.current = false; };
  }

  function stop() {
    try { ws.current?.send(JSON.stringify({ type: "end" })); } catch { /* closing anyway */ }
    teardown(); setConn("idle");
  }
  const send = (o: object) => ws.current?.readyState === 1 && ws.current.send(JSON.stringify(o));
  function toggleMute() { const n = !muted; setMuted(n); mic.current?.setMuted(n); }
  function sendText() { if (!text.trim() || conn !== "connected") return; send({ type: "text", text: text.trim() }); setText(""); }
  async function confirm(ok: boolean) {
    if (ws.current?.readyState === 1) { send({ type: ok ? "confirm" : "cancel" }); }
    else { try { await api(`/api/sessions/${sid.current}/${ok ? "confirm" : "cancel"}`, { method: "POST" }); } catch (e) { setErr((e as Error).message); } }
    if (!ok) setDraft(null);
  }

  const dot = { idle: "bg-slate-500", connecting: "bg-warn animate-pulse", connected: "bg-lime", error: "bg-danger" }[conn];
  const busy = conn === "connecting" || conn === "connected";

  return (
    <>
      <PageHeader title="Voice Assistant" sub="Speak naturally. The agent calls real backend tools and shows every step.">
        <div className="flex items-center gap-2 text-sm" role="status"><span className={`h-2.5 w-2.5 rounded-full ${dot}`} />
          <span className="capitalize">{conn === "idle" ? "Not connected" : conn}</span></div>
      </PageHeader>
      <ErrorNote error={err} />
      <div className="grid gap-6 lg:grid-cols-5">
        <section className="card p-5 lg:col-span-3" aria-label="Conversation">
          <canvas ref={canvas} className="h-20 w-full" aria-hidden="true" />
          <div className="my-4 flex flex-wrap items-center justify-center gap-3">
            {!busy ? (
              <button onClick={start} aria-label="Start voice session"
                className="grid h-20 w-20 place-items-center rounded-full bg-lime text-navy shadow-lg hover:brightness-95"><Mic size={32} /></button>
            ) : (
              <button onClick={stop} aria-label="Stop voice session"
                className="grid h-20 w-20 place-items-center rounded-full border-2 border-danger text-danger hover:bg-danger/10"><Square size={28} /></button>
            )}
            <button className="btn btn-ghost" onClick={toggleMute} disabled={!busy} aria-pressed={muted}>{muted ? <MicOff size={16} /> : <Mic size={16} />}{muted ? "Unmute" : "Mute"}</button>
            <select className="input w-auto" aria-label="Language" value={lang} onChange={(e) => setLang(e.target.value)} disabled={busy}>
              {LANGS.map((l) => <option key={l.v} value={l.v}>{l.label}</option>)}
            </select>
          </div>
          <p className="mb-3 text-center text-xs text-muted">Try: “Machine M-102 is overheating and making an unusual noise. Please check the issue and raise a maintenance request.”</p>

          <div className="h-72 overflow-y-auto rounded-md border border-line bg-navy p-3 text-sm" aria-live="polite" aria-label="Transcript">
            {lines.length === 0 && <p className="text-muted">Transcript appears here.</p>}
            {lines.map((l, i) => (
              <div key={i} className={`mb-2 flex ${l.role === "user" ? "justify-end" : ""}`}>
                <div className={`max-w-[85%] rounded-lg px-3 py-2 ${l.role === "user" ? "bg-lime/15" : "bg-card"}`}>
                  <div className="mb-0.5 text-[10px] uppercase tracking-wide text-muted">{l.role === "user" ? "You" : "FieldPilot"}</div>{l.text}</div>
              </div>
            ))}
            <div ref={endRef} />
          </div>
          <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); sendText(); }}>
            <input className="input" placeholder={conn === "connected" ? "Type a message (text fallback)" : "Start a session to type"} aria-label="Text message"
              value={text} maxLength={1000} onChange={(e) => setText(e.target.value)} disabled={conn !== "connected"} />
            <button className="btn btn-primary" disabled={conn !== "connected" || !text.trim()} aria-label="Send"><Send size={16} /></button>
          </form>
        </section>

        <div className="space-y-6 lg:col-span-2">
          {draft && (
            <section className="card border-lime/50 p-4" aria-label="Ticket draft awaiting confirmation">
              <h2 className="mb-2 text-sm font-medium">Confirm maintenance ticket</h2>
              <dl className="space-y-1 text-sm">
                <div><dt className="inline text-muted">Machine: </dt><dd className="inline font-mono">{draft.machine_id}</dd></div>
                <div><dt className="inline text-muted">Priority: </dt><dd className="inline"><Badge value={draft.priority} /></dd></div>
                <div><dt className="text-muted">Issue</dt><dd>{draft.description}</dd></div>
                {draft.assessment && <div><dt className="text-muted">Assessment (unconfirmed)</dt><dd>{draft.assessment}</dd></div>}
              </dl>
              <p className="mt-2 text-xs text-muted">Nothing is created until you confirm. The agent cannot confirm for you.</p>
              <div className="mt-3 flex gap-2">
                <button className="btn btn-primary flex-1" onClick={() => confirm(true)}><CheckCircle2 size={16} /> Confirm</button>
                <button className="btn btn-ghost" onClick={() => confirm(false)}><XCircle size={16} /> Cancel</button>
              </div>
            </section>
          )}
          {work.ticket && (
            <section className="card p-4 text-sm" aria-label="Workflow result">
              <div>Ticket <Link className="font-mono text-lime underline" to="/tickets">{work.ticket}</Link> created.</div>
              {work.approval && <div className="mt-1">Supervisor approval <span className="font-mono">{work.approval}</span> requested.</div>}
            </section>
          )}
          <section className="card" aria-label="Agent execution timeline">
            <h2 className="border-b border-line px-4 py-3 text-sm font-medium">Agent execution timeline</h2>
            <ol className="max-h-96 divide-y divide-line overflow-y-auto text-sm">
              {tl.length === 0 && <li className="p-4 text-muted">Real tool calls and backend events appear here.</li>}
              {tl.map((t, i) => (
                <li key={i} className="flex items-start gap-2 px-4 py-2">
                  <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${t.ok === false || t.kind === "error" ? "bg-danger" : t.kind === "tool" ? "bg-lime" : "bg-slate-400"}`} />
                  <div><div className="font-mono text-xs">{t.label}</div><div className="text-[11px] text-muted">{new Date(t.ts).toLocaleTimeString()} · {t.kind}</div></div>
                </li>
              ))}
            </ol>
          </section>
        </div>
      </div>
    </>
  );
}
