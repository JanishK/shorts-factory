import { NavLink } from "react-router-dom";
import { motion } from "framer-motion";
import { ChevronsLeft, ChevronsRight, HelpCircle } from "lucide-react";
import { brand, currentUser, helpUrl } from "../../config/brand";
import { navigation } from "../../config/navigation";
import { useApi } from "../../api";
import { cn } from "../../utils/format";

function SystemStatus({ collapsed }: { collapsed: boolean }) {
  const { data, error } = useApi<{ workers_online: number }>("/health", 10000);
  const ok = !error && data;
  const worker = ok && data.workers_online > 0;
  const text = !ok ? "API unreachable" : worker ? `${data.workers_online} worker${data.workers_online > 1 ? "s" : ""} running` : "No worker running";
  return (
    <div className={cn("flex items-center gap-2.5 rounded-xl bg-ink-850 px-3 py-2.5 text-xs", collapsed && "justify-center px-0")} title={text}>
      <span className={cn("h-2 w-2 shrink-0 rounded-full", ok && worker ? "bg-emerald-500" : ok ? "bg-amber-500" : "bg-red-500")} />
      {!collapsed && <span className="truncate text-zinc-400">{text}</span>}
    </div>
  );
}

export function Sidebar({ collapsed, onToggle, onNavigate, mobile }: { collapsed: boolean; onToggle?: () => void; onNavigate?: () => void; mobile?: boolean }) {
  const c = collapsed && !mobile;
  return (
    <nav aria-label="Main" className="flex h-full flex-col px-3 pb-3 pt-4">
      <div className={cn("mb-5 flex items-center gap-2.5 px-2", c && "justify-center px-0")}>
        <img src={brand.logo} className="h-8 w-8 shrink-0 rounded-lg" alt="" />
        {!c && (
          <div className="min-w-0">
            <div className="truncate text-[15px] font-semibold text-fg">{brand.name}</div>
            <div className="truncate text-[11px] text-zinc-500">{brand.tagline}</div>
          </div>
        )}
      </div>
      <div className="flex-1 space-y-5 overflow-y-auto">
        {navigation.map((sec, i) => {
          const items = sec.items.filter((it) => !it.roles || it.roles.includes(currentUser.role));
          if (!items.length) return null;
          return (
            <div key={i}>
              {sec.title && !c && <div className="mb-1 px-3 text-[11px] font-semibold uppercase tracking-wider text-zinc-500">{sec.title}</div>}
              {sec.title && c && <div className="mx-3 mb-2 h-px bg-ink-700" />}
              <ul className="space-y-0.5">
                {items.map(({ to, label, icon: Icon, badge }) => (
                  <li key={to}>
                    <NavLink to={to} end={to === "/"} onClick={onNavigate} title={c ? label : undefined}
                      className={({ isActive }) => cn("group relative flex items-center gap-3 rounded-[10px] px-3 py-2 text-[14px] font-medium transition-colors", c && "justify-center px-0", isActive ? "text-accent" : "text-fg/80 hover:bg-ink-800 hover:text-fg")}>
                      {({ isActive }) => (
                        <>
                          {isActive && <motion.span layoutId={mobile ? "navpill-m" : "navpill"} className="absolute inset-0 rounded-[10px] bg-accent/10" transition={{ type: "spring", stiffness: 500, damping: 40 }} />}
                          <Icon className="relative h-[18px] w-[18px] shrink-0" strokeWidth={isActive ? 2.2 : 1.9} />
                          {!c && <span className="relative truncate">{label}</span>}
                          {!c && badge && <span className="relative ml-auto rounded-full bg-accent px-1.5 text-[10px] text-accent-fg">{badge}</span>}
                        </>
                      )}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </div>
      <div className="mt-3 space-y-2">
        <SystemStatus collapsed={c} />
        <div className={cn("flex items-center gap-2", c && "flex-col")}>
          <a href={helpUrl} target="_blank" rel="noreferrer" className={cn("flex flex-1 items-center gap-2.5 rounded-[10px] px-3 py-2 text-[13px] font-medium text-zinc-400 hover:bg-ink-800 hover:text-fg", c && "flex-none px-2")} title="Help and support">
            <HelpCircle className="h-[18px] w-[18px]" />{!c && "Help & support"}
          </a>
          {!mobile && (
            <button onClick={onToggle} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} className="rounded-[10px] p-2 text-zinc-500 hover:bg-ink-800 hover:text-fg">
              {collapsed ? <ChevronsRight className="h-[18px] w-[18px]" /> : <ChevronsLeft className="h-[18px] w-[18px]" />}
            </button>
          )}
        </div>
      </div>
    </nav>
  );
}
