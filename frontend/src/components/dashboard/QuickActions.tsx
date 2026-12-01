import type { LucideIcon } from "lucide-react";
import { Link } from "react-router-dom";
export interface QuickAction { label: string; to: string; icon: LucideIcon; hint?: string }
export function QuickActions({ actions }: { actions: QuickAction[] }) {
  return (
    <div className="grid grid-cols-2 gap-3">
      {actions.map(({ label, to, icon: I, hint }) => (
        <Link key={to + label} to={to} className="group rounded-xl bg-ink-850 p-3.5 transition active:scale-[.98] hover:bg-ink-800">
          <I className="h-5 w-5 text-accent" />
          <div className="mt-2 text-sm font-medium text-fg">{label}</div>
          {hint && <div className="text-xs text-zinc-500">{hint}</div>}
        </Link>
      ))}
    </div>
  );
}
