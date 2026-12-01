import type { ReactNode } from "react";
import { AlertTriangle, Plug } from "lucide-react";

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-xl font-semibold sm:text-2xl tracking-tight text-white">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-zinc-400">{subtitle}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Card({ title, children, className = "", right }: { title?: string; children: ReactNode; className?: string; right?: ReactNode }) {
  return (
    <section className={`card animate-fadein ${className}`}>
      {title && (
        <header className="flex items-center justify-between border-b border-ink-700/70 px-5 py-3">
          <h2 className="text-sm font-medium text-zinc-300">{title}</h2>
          {right}
        </header>
      )}
      <div className="p-4 sm:p-5">{children}</div>
    </section>
  );
}

export function Stat({ label, value, hint, icon }: { label: string; value: ReactNode; hint?: string; icon?: ReactNode }) {
  return (
    <div className="card animate-fadein p-4 sm:p-5">
      <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wide text-zinc-500">
        {label}
        {icon && <span className="text-accent-violet">{icon}</span>}
      </div>
      <div className="mt-2 text-2xl font-semibold sm:text-3xl tabular-nums text-white">{value}</div>
      {hint && <div className="mt-1 text-xs text-zinc-500">{hint}</div>}
    </div>
  );
}

const TONE: Record<string, string> = {
  green: "bg-emerald-500/10 text-emerald-300 ring-emerald-500/30",
  red: "bg-red-500/10 text-red-300 ring-red-500/30",
  amber: "bg-amber-500/10 text-amber-300 ring-amber-500/30",
  blue: "bg-blue-500/10 text-blue-300 ring-blue-500/30",
  violet: "bg-violet-500/10 text-violet-300 ring-violet-500/30",
  zinc: "bg-zinc-500/10 text-zinc-400 ring-zinc-500/30",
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
    <span className={`inline-flex items-center whitespace-nowrap rounded-md px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${TONE[key]}`}>
      {typeof children === "string" ? children.replace(/_/g, " ") : children}
    </span>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-ink-600 px-6 py-10 text-center">
      <div className="text-sm font-medium text-zinc-300">{title}</div>
      {children && <div className="mx-auto mt-1 max-w-md text-sm text-zinc-500">{children}</div>}
    </div>
  );
}

/** Visible marker for features whose backend is not wired yet. */
export function NotConnected({ what, phase, children }: { what: string; phase: number; children?: ReactNode }) {
  return (
    <div className="flex gap-3 rounded-lg border border-amber-500/20 bg-amber-500/5 px-4 py-3 text-sm">
      <Plug className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
      <div>
        <div className="font-medium text-amber-200">
          {what} <span className="font-normal text-amber-300/70">· not connected (Phase {phase})</span>
        </div>
        {children && <div className="mt-0.5 text-amber-100/60">{children}</div>}
      </div>
    </div>
  );
}

export function ErrorBox({ error }: { error: string }) {
  return (
    <div className="flex items-center gap-2 rounded-lg border border-red-500/30 bg-red-500/5 px-4 py-3 text-sm text-red-300">
      <AlertTriangle className="h-4 w-4" /> Could not reach the API: {error}
    </div>
  );
}

export function Loading() {
  return <div className="h-24 animate-pulse rounded-xl bg-ink-900" />;
}

export function ago(iso: string | null | undefined): string {
  if (!iso) return "—";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return `${Math.max(0, Math.round(s))}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
}
