import { useEffect, useState, type FormEvent } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import {
  BarChart3, Bot, CalendarDays, Clapperboard, LayoutDashboard, Megaphone, Menu, Settings as SettingsIcon, TrendingUp, X,
} from "lucide-react";
import { post, useApi } from "./api";
import Dashboard from "./pages/Dashboard";
import Trends from "./pages/Trends";
import Studio from "./pages/Studio";
import CalendarPage from "./pages/Calendar";
import Analytics from "./pages/Analytics";
import Marketing from "./pages/Marketing";
import Agents from "./pages/Agents";
import RunDetail from "./pages/RunDetail";
import Settings from "./pages/Settings";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard },
  { to: "/trends", label: "Trend Discovery", icon: TrendingUp },
  { to: "/studio", label: "Video Studio", icon: Clapperboard },
  { to: "/calendar", label: "Content Calendar", icon: CalendarDays },
  { to: "/analytics", label: "Analytics", icon: BarChart3 },
  { to: "/marketing", label: "Marketing Centre", icon: Megaphone },
  { to: "/agents", label: "Agent Monitoring", icon: Bot },
  { to: "/settings", label: "Settings", icon: SettingsIcon },
];

function SystemStatus() {
  const { data, error } = useApi<{ workers_online: number }>("/health", 10000);
  const ok = !error && data;
  return (
    <div className="rounded-lg border border-ink-700 bg-ink-850 px-3 py-2.5 text-xs">
      <div className="flex items-center gap-2">
        <span className={`h-2 w-2 rounded-full ${ok ? "bg-emerald-400" : "bg-red-400"}`} />
        <span className="text-zinc-300">{ok ? "API online" : "API unreachable"}</span>
      </div>
      {ok && (
        <div className="mt-1 flex items-center gap-2">
          <span className={`h-2 w-2 rounded-full ${data.workers_online ? "bg-emerald-400" : "bg-zinc-500"}`} />
          <span className="text-zinc-400">
            {data.workers_online ? `${data.workers_online} worker${data.workers_online > 1 ? "s" : ""} running` : "No worker running"}
          </span>
        </div>
      )}
    </div>
  );
}

interface Me { auth_enabled: boolean; logged_in: boolean }

function Login({ onDone }: { onDone: () => void }) {
  const [password, setPassword] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await post("/auth/login", { password });
      onDone();
    } catch (x) {
      setErr(x instanceof Error ? x.message : String(x));
    }
  };
  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <form onSubmit={submit} className="w-full max-w-sm rounded-xl border border-ink-700 bg-ink-900 p-6">
        <div className="mb-5 flex items-center gap-2.5">
          <img src="/favicon.svg" className="h-8 w-8" alt="" />
          <div className="text-base font-semibold text-white">Shorts Factory</div>
        </div>
        <label className="block text-sm text-zinc-400">Dashboard password
          <input type="password" autoFocus className="input mt-1" value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {err && <p className="mt-2 text-sm text-red-300">{err}</p>}
        <button className="btn-primary mt-4 w-full justify-center" disabled={!password}>Log in</button>
      </form>
    </div>
  );
}

export default function App() {
  const [open, setOpen] = useState(false);
  const me = useApi<Me>("/auth/me");
  const [needLogin, setNeedLogin] = useState(false);
  useEffect(() => {
    const h = () => setNeedLogin(true);
    window.addEventListener("sf:login-required", h);
    return () => window.removeEventListener("sf:login-required", h);
  }, []);
  if (needLogin || (me.data && me.data.auth_enabled && !me.data.logged_in)) {
    return <Login onDone={() => { setNeedLogin(false); me.reload(); window.location.reload(); }} />;
  }
  const sidebar = (
    <nav className="flex h-full flex-col gap-1 p-4">
      <div className="mb-6 flex items-center gap-2.5 px-2">
        <img src="/favicon.svg" className="h-8 w-8" alt="" />
        <div>
          <div className="text-sm font-semibold text-white">Shorts Factory</div>
          <div className="text-[11px] text-zinc-500">Phase 6 · Intelligence</div>
        </div>
      </div>
      {NAV.map(({ to, label, icon: Icon }) => (
        <NavLink
          key={to}
          to={to}
          end={to === "/"}
          onClick={() => setOpen(false)}
          className={({ isActive }) =>
            `flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors ${
              isActive ? "bg-gradient-to-r from-accent-violet/20 to-accent-blue/10 text-white ring-1 ring-inset ring-accent-violet/30" : "text-zinc-400 hover:bg-ink-800 hover:text-zinc-200"
            }`
          }
        >
          <Icon className="h-4 w-4" />
          {label}
        </NavLink>
      ))}
      <div className="mt-auto">
        <SystemStatus />
      </div>
    </nav>
  );

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 border-r border-ink-800 bg-ink-900/60 lg:block">{sidebar}</aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/60" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-64 max-w-[85vw] overflow-y-auto border-r border-ink-800 bg-ink-900">{sidebar}</aside>
        </div>
      )}
      <main className="min-w-0 flex-1">
        <div className="sticky top-0 z-30 flex items-center gap-3 border-b border-ink-800 bg-ink-950/95 px-4 pb-3 pt-[max(0.75rem,env(safe-area-inset-top))] backdrop-blur lg:hidden">
          <button className="btn-ghost px-3" onClick={() => setOpen(!open)} aria-label="Menu">
            {open ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
          </button>
          <span className="text-sm font-semibold">Shorts Factory</span>
        </div>
        <div className="mx-auto max-w-7xl px-4 pb-[max(2rem,env(safe-area-inset-bottom))] pt-5 sm:px-8 sm:py-8">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/trends" element={<Trends />} />
            <Route path="/studio" element={<Studio />} />
            <Route path="/calendar" element={<CalendarPage />} />
            <Route path="/analytics" element={<Analytics />} />
            <Route path="/marketing" element={<Marketing />} />
            <Route path="/agents" element={<Agents />} />
            <Route path="/runs/:id" element={<RunDetail />} />
            <Route path="/settings" element={<Settings />} />
          </Routes>
        </div>
      </main>
    </div>
  );
}
