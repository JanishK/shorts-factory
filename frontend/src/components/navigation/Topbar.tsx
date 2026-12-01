import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Bell, ChevronRight, LogOut, Menu, Monitor, Moon, Search, Sun } from "lucide-react";
import { brand, currentUser } from "../../config/brand";
import { accents } from "../../config/theme";
import { crumbsFor, flatNav } from "../../config/navigation";
import { useApi } from "../../api";
import { useTheme } from "../../contexts/ThemeContext";
import { Dropdown, DropdownItem } from "../ui";
import { cn } from "../../utils/format";

function CommandSearch() {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const nav = useNavigate();
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); ref.current?.focus(); } };
    document.addEventListener("keydown", k);
    return () => document.removeEventListener("keydown", k);
  }, []);
  const hits = useMemo(() => flatNav.filter((n) => n.label.toLowerCase().includes(q.toLowerCase())).slice(0, 6), [q]);
  const go = (to: string) => { nav(to); setQ(""); setOpen(false); ref.current?.blur(); };
  return (
    <div className="relative hidden w-64 md:block lg:w-80">
      <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />
      <input ref={ref} value={q} aria-label="Search pages" placeholder="Search" onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 120)}
        onKeyDown={(e) => { if (e.key === "Enter" && hits[0]) go(hits[0].to); if (e.key === "Escape") ref.current?.blur(); }}
        className="input !bg-ink-800 border-transparent pl-9 pr-12" />
      <kbd className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 rounded bg-ink-900 px-1.5 text-[11px] text-zinc-500">⌘K</kbd>
      {open && q && (
        <div className="glass absolute left-0 right-0 top-full z-50 mt-2 rounded-xl p-1.5 shadow-pop">
          {hits.length ? hits.map((h) => (
            <button key={h.to} onMouseDown={() => go(h.to)} className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-sm text-fg hover:bg-ink-800">
              <h.icon className="h-4 w-4 text-zinc-400" />{h.label}
            </button>
          )) : <div className="px-3 py-2 text-sm text-zinc-500">No matches</div>}
        </div>
      )}
    </div>
  );
}

function Notifications() {
  const { data } = useApi<{ awaiting_approval: number; ideas_proposed: number }>("/dashboard", 30000);
  const items = [
    data && data.awaiting_approval > 0 && { to: "/studio", text: `${data.awaiting_approval} video${data.awaiting_approval > 1 ? "s" : ""} awaiting your approval` },
    data && data.ideas_proposed > 0 && { to: "/trends", text: `${data.ideas_proposed} new idea${data.ideas_proposed > 1 ? "s" : ""} proposed` },
  ].filter(Boolean) as { to: string; text: string }[];
  return (
    <Dropdown label="Notifications" width="w-72" trigger={
      <span className="relative rounded-full p-2 text-zinc-400 hover:bg-ink-800 hover:text-fg">
        <Bell className="h-[18px] w-[18px]" />
        {items.length > 0 && <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-red-500 ring-2 ring-ink-900" />}
      </span>}>
      {(close) => (
        <div>
          <div className="px-3 py-2 text-xs font-semibold uppercase tracking-wider text-zinc-500">Notifications</div>
          {items.length ? items.map((i) => <Link key={i.to} to={i.to} onClick={close} className="block rounded-lg px-3 py-2 text-sm text-fg hover:bg-ink-800">{i.text}</Link>)
            : <div className="px-3 py-4 text-sm text-zinc-500">You're all caught up.</div>}
        </div>
      )}
    </Dropdown>
  );
}

function UserMenu() {
  const t = useTheme();
  const modes = [{ id: "light", icon: Sun, label: "Light" }, { id: "dark", icon: Moon, label: "Dark" }, { id: "system", icon: Monitor, label: "Auto" }] as const;
  return (
    <Dropdown label="Account menu" width="w-72" trigger={<span className="flex h-8 w-8 items-center justify-center rounded-full bg-accent text-[13px] font-semibold text-accent-fg">{currentUser.name[0]}</span>}>
      {() => (
        <div>
          <div className="px-3 py-2">
            <div className="text-sm font-semibold text-fg">{currentUser.name}</div>
            <div className="text-xs text-zinc-500">{currentUser.email} · {currentUser.role}</div>
          </div>
          <div className="my-1 h-px bg-ink-700" />
          <div className="px-3 py-2">
            <div className="mb-1.5 text-xs text-zinc-500">Appearance</div>
            <div className="grid grid-cols-3 gap-1 rounded-[10px] bg-ink-800 p-0.5">
              {modes.map((m) => (
                <button key={m.id} onClick={() => t.setPref(m.id)} aria-pressed={t.pref === m.id}
                  className={cn("flex items-center justify-center gap-1.5 rounded-[8px] py-1 text-xs font-medium", t.pref === m.id ? "bg-ink-900 text-fg shadow-sm" : "text-zinc-400")}>
                  <m.icon className="h-3.5 w-3.5" />{m.label}
                </button>
              ))}
            </div>
            <div className="mb-1.5 mt-3 text-xs text-zinc-500">Accent</div>
            <div className="flex gap-2">
              {accents.map((a) => (
                <button key={a.id} aria-label={a.label} title={a.label} onClick={() => t.setAccent(a.id)}
                  className={cn("h-6 w-6 rounded-full ring-offset-2 ring-offset-ink-900 transition", t.accent === a.id && "ring-2 ring-fg/60")} style={{ background: `rgb(${t.mode === "dark" ? a.dark : a.light})` }} />
              ))}
            </div>
          </div>
          <div className="my-1 h-px bg-ink-700" />
          <DropdownItem icon={<LogOut className="h-4 w-4" />} onClick={async () => { await fetch("/api/auth/logout", { method: "POST" }).catch(() => {}); window.location.reload(); }}>Sign out</DropdownItem>
        </div>
      )}
    </Dropdown>
  );
}

export function Topbar({ onMenu }: { onMenu: () => void }) {
  const { pathname } = useLocation();
  const crumbs = crumbsFor(pathname);
  return (
    <header className="glass sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-ink-700/60 px-4 pt-[env(safe-area-inset-top)] sm:px-8" style={{ height: "calc(3.5rem + env(safe-area-inset-top))" }}>
      <button className="-ml-2 rounded-full p-2 text-fg hover:bg-ink-800 lg:hidden" onClick={onMenu} aria-label="Open navigation"><Menu className="h-5 w-5" /></button>
      <nav aria-label="Breadcrumb" className="min-w-0 flex-1">
        <ol className="flex items-center gap-1 text-[13px]">
          {crumbs.map((c, i) => (
            <li key={i} className={cn("flex items-center gap-1 truncate", i < crumbs.length - 1 && "hidden sm:flex")}>
              {i > 0 && <ChevronRight className="hidden h-3.5 w-3.5 text-zinc-500 sm:block" />}
              {c.to ? <Link to={c.to} className="text-zinc-400 hover:text-fg">{c.label}</Link> : <span aria-current="page" className="truncate font-semibold text-fg">{c.label}</span>}
            </li>
          ))}
        </ol>
      </nav>
      <CommandSearch />
      <Notifications />
      <UserMenu />
      <span className="sr-only">{brand.name}</span>
    </header>
  );
}
