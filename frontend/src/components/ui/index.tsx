import type { ReactNode } from "react";
import { AlertTriangle, Plug } from "lucide-react";
import { motion } from "framer-motion";
import { cn } from "../../utils/format";

export { Button } from "./Button";
export { Modal } from "./Modal";
export { Tooltip } from "./Tooltip";
export { Tabs } from "./Tabs";
export { Dropdown, DropdownItem } from "./Dropdown";
export { SearchInput } from "./SearchInput";
export { Skeleton } from "./Skeleton";
export { StatCard } from "./StatCard";

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4 sm:mb-8">
      <div className="min-w-0">
        <h1 className="text-[28px] font-bold leading-tight tracking-tight text-fg sm:text-[34px]">{title}</h1>
        {subtitle && <p className="mt-1.5 max-w-2xl text-[15px] text-zinc-400">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Card({ title, children, className = "", right, flush }: { title?: string; children: ReactNode; className?: string; right?: ReactNode; flush?: boolean }) {
  return (
    <motion.section initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, ease: [0.2, 0.8, 0.2, 1] }} className={cn("card", className)}>
      {title && (
        <header className="flex items-center justify-between gap-3 px-5 pb-0 pt-4 sm:px-6">
          <h2 className="text-[15px] font-semibold text-fg">{title}</h2>
          {right}
        </header>
      )}
      <div className={flush ? "pt-3" : "p-5 sm:p-6" + (title ? " !pt-3" : "")}>{children}</div>
    </motion.section>
  );
}

/** Simple stat (kept for existing pages). For deltas and sparklines use StatCard. */
export function Stat({ label, value, hint, icon }: { label: string; value: ReactNode; hint?: string; icon?: ReactNode }) {
  return (
    <div className="card animate-fadein p-4 sm:p-5">
      <div className="flex items-center justify-between text-[13px] font-medium text-zinc-400">
        {label}
        {icon && <span className="text-accent">{icon}</span>}
      </div>
      <div className="mt-2 text-2xl font-semibold tabular-nums text-fg sm:text-[32px] sm:leading-9">{value}</div>
      {hint && <div className="mt-1 text-xs text-zinc-500">{hint}</div>}
    </div>
  );
}

const TONE: Record<string, string> = {
  green: "bg-emerald-500/10 text-emerald-300",
  red: "bg-red-500/10 text-red-300",
  amber: "bg-amber-500/10 text-amber-300",
  blue: "bg-blue-500/10 text-blue-300",
  violet: "bg-violet-500/10 text-violet-300",
  zinc: "bg-ink-800 text-zinc-400",
};

const STATUS_TONE: Record<string, keyof typeof TONE> = {
  succeeded: "green", online: "green", ready: "green", approved: "green", published: "green", uploaded: "green",
  running: "blue", pending: "blue", queued: "blue", rendering: "blue", researching: "blue",
  retrying: "amber", awaiting_approval: "violet", blocked: "amber", not_implemented: "zinc", not_built: "zinc",
  not_connected: "amber", not_configured: "amber", missing_binary: "amber", budget_exceeded: "amber", disabled: "zinc",
  failed: "red", rejected: "red", qc_failed: "red", offline: "zinc", cancelled: "zinc", waiting: "zinc",
  proposed: "violet", free: "green", free_tier: "amber", paid: "red",
  unreachable: "amber", model_missing: "amber", archived: "zinc", researched: "green", in_production: "blue", produced: "green",
  skipped: "zinc", rendered: "blue", qc_passed: "green", draft: "zinc", scheduled: "violet", "login on": "green", posted: "green",
};

export function Badge({ children, tone }: { children: ReactNode; tone?: keyof typeof TONE }) {
  const key = tone ?? STATUS_TONE[String(children)] ?? "zinc";
  return (
    <span className={cn("inline-flex items-center whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium", TONE[key])}>
      {typeof children === "string" ? children.replace(/_/g, " ") : children}
    </span>
  );
}

export function Empty({ title, children, icon }: { title: string; children?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center rounded-xl bg-ink-850 px-6 py-10 text-center">
      {icon && <div className="mb-3 text-zinc-500">{icon}</div>}
      <div className="text-sm font-semibold text-fg">{title}</div>
      {children && <div className="mx-auto mt-1 max-w-md text-sm text-zinc-400">{children}</div>}
    </div>
  );
}

/** Visible marker for features whose backend is not wired yet. */
export function NotConnected({ what, phase, children }: { what: string; phase: number; children?: ReactNode }) {
  return (
    <div className="flex gap-3 rounded-xl bg-amber-500/10 px-4 py-3 text-sm">
      <Plug className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
      <div>
        <div className="font-medium text-amber-300">
          {what} <span className="font-normal opacity-70">· not connected (Phase {phase})</span>
        </div>
        {children && <div className="mt-0.5 text-zinc-400">{children}</div>}
      </div>
    </div>
  );
}

export function ErrorBox({ error }: { error: string }) {
  return (
    <div className="flex items-center gap-2 rounded-xl bg-red-500/10 px-4 py-3 text-sm text-red-300">
      <AlertTriangle className="h-4 w-4" /> Could not reach the API: {error}
    </div>
  );
}

export function Loading() {
  return <div className="skeleton h-24 w-full rounded-xl" />;
}

/** "3D render 42% · about 6 min left" style text for a Blender render. */
export function renderText(r: { state: string; percent: number; eta_s: number | null; frame: number; total: number }): string {
  if (r.state === "queued") return "3D render queued, starts at the next render run";
  if (r.state === "checking") return "3D render: checking the scene";
  if (r.state === "stalled") return "3D render stopped reporting; is the render worker running?";
  const left = r.eta_s == null ? "" : r.eta_s < 90 ? " · about 1 min left" : ` · about ${Math.round(r.eta_s / 60)} min left`;
  return `3D render ${r.percent}%${left}`;
}

export function ago(iso: string | null | undefined): string {
  if (!iso) return "—";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return `${Math.max(0, Math.round(s))}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
}
