import { createContext, useContext, useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { Boxes, ClipboardList, LayoutDashboard, LogOut, Mic, ShieldCheck, Wrench } from "lucide-react";
import { User, api, getToken, setToken } from "./api";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Voice from "./pages/Voice";
import Machines from "./pages/Machines";
import Inventory from "./pages/Inventory";
import Tickets from "./pages/Tickets";
import Approvals from "./pages/Approvals";

const Ctx = createContext<{ user: User; logout: () => void } | null>(null);
export const useAuth = () => useContext(Ctx)!;

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/voice", label: "Voice Assistant", icon: Mic },
  { to: "/machines", label: "Machines", icon: Wrench },
  { to: "/inventory", label: "Inventory", icon: Boxes },
  { to: "/tickets", label: "Tickets", icon: ClipboardList },
  { to: "/approvals", label: "Approvals", icon: ShieldCheck, supervisor: true },
];

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (!getToken()) { setReady(true); return; }
    api<User>("/api/me").then(setUser).catch(() => setToken("")).finally(() => setReady(true));
  }, []);

  if (!ready) return null;
  if (!user) return <Login onLogin={setUser} />;
  const logout = () => { setToken(""); setUser(null); };
  const items = NAV.filter((n) => !n.supervisor || user.role === "supervisor");

  return (
    <Ctx.Provider value={{ user, logout }}>
      <div className="min-h-screen md:flex">
        <aside className="border-b border-line bg-card md:sticky md:top-0 md:h-screen md:w-60 md:shrink-0 md:border-b-0 md:border-r">
          <div className="flex items-center justify-between px-4 py-3 md:block md:py-5">
            <div>
              <div className="text-lg font-semibold tracking-tight">FieldPilot <span className="text-lime">AI</span></div>
              <div className="text-xs text-muted">Speak. Diagnose. Act.</div>
            </div>
            <button onClick={logout} className="btn btn-ghost md:hidden" aria-label="Sign out"><LogOut size={16} /></button>
          </div>
          <nav className="flex gap-1 overflow-x-auto px-2 pb-2 md:block md:space-y-1 md:px-3" aria-label="Main">
            {items.map(({ to, label, icon: Icon, end }) => (
              <NavLink key={to} to={to} end={end}
                className={({ isActive }) => `flex shrink-0 items-center gap-2.5 rounded-md px-3 py-2 text-sm ${isActive ? "bg-lime/10 text-lime" : "text-slate-300 hover:bg-white/5"}`}>
                <Icon size={17} /> {label}
              </NavLink>
            ))}
          </nav>
          <div className="mt-auto hidden px-4 py-4 text-xs md:absolute md:bottom-0 md:block md:w-60">
            <div className="font-medium">{user.name}</div>
            <div className="mb-2 capitalize text-muted">{user.role}</div>
            <button onClick={logout} className="btn btn-ghost w-full"><LogOut size={14} /> Sign out</button>
          </div>
        </aside>
        <main className="min-w-0 flex-1">
          <div className="border-b border-warn/30 bg-warn/10 px-4 py-1.5 text-center text-xs text-warn">
            SYNTHETIC DEMONSTRATION DATA — not connected to real machinery
          </div>
          <div className="mx-auto max-w-6xl p-4 md:p-8">
            <Routes>
              <Route path="/" element={<Dashboard />} />
              <Route path="/voice" element={<Voice />} />
              <Route path="/machines" element={<Machines />} />
              <Route path="/inventory" element={<Inventory />} />
              <Route path="/tickets" element={<Tickets />} />
              <Route path="/approvals" element={user.role === "supervisor" ? <Approvals /> : <Navigate to="/" />} />
              <Route path="*" element={<Navigate to="/" />} />
            </Routes>
          </div>
        </main>
      </div>
    </Ctx.Provider>
  );
}
