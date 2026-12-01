import type { ReactNode } from "react";
export interface Activity { id: string | number; icon: ReactNode; text: ReactNode; who?: string; when: string }
export function ActivityFeed({ items }: { items: Activity[] }) {
  return (
    <ul className="space-y-4">
      {items.map((a) => (
        <li key={a.id} className="flex gap-3">
          <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-ink-800 text-accent">{a.icon}</span>
          <div className="min-w-0 text-sm">
            <div className="text-fg">{a.text}</div>
            <div className="text-xs text-zinc-500">{a.who ? `${a.who} · ` : ""}{a.when}</div>
          </div>
        </li>
      ))}
    </ul>
  );
}
