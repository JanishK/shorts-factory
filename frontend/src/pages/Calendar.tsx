import { Link } from "react-router-dom";
import { useApi } from "../api";
import { Badge, Card, Empty, ErrorBox, NotConnected, PageHeader, ago } from "../components/ui";

interface Cal {
  items: { video_id: number; title: string; status: string; date: string; url: string | null }[];
  tasks: { run_id: number; kind: string; status: string; stage: string | null; created_at: string }[];
}

function dayKey(d: Date) {
  return d.toISOString().slice(0, 10);
}

export default function CalendarPage() {
  const cal = useApi<Cal>("/calendar?days=14", 30000);
  const today = new Date();
  const days = Array.from({ length: 21 }, (_, i) => {
    const d = new Date(today);
    d.setDate(today.getDate() - 7 + i);
    return d;
  });
  const byDay = new Map<string, Cal["items"]>();
  cal.data?.items.forEach((it) => {
    const k = it.date.slice(0, 10);
    byDay.set(k, [...(byDay.get(k) ?? []), it]);
  });

  return (
    <>
      <PageHeader title="Content Calendar" subtitle="Drafts, scheduled and published videos, plus production work in flight." />
      <div className="mb-6">
        <NotConnected what="Publishing schedule" phase={4}>Scheduled uploads are created by the YouTube publisher. Draft and in-production items already appear as soon as they exist.</NotConnected>
      </div>
      {cal.error && <ErrorBox error={cal.error} />}
      <Card title="Next three weeks">
        <div className="grid grid-cols-7 gap-2">
          {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <div key={d} className="hidden text-center text-xs text-zinc-500 sm:block">{d}</div>)}
          {Array.from({ length: (days[0].getDay() + 6) % 7 }).map((_, i) => <div key={`pad${i}`} className="hidden sm:block" />)}
          {days.map((d) => {
            const k = dayKey(d);
            const items = byDay.get(k) ?? [];
            const isToday = k === dayKey(today);
            return (
              <div key={k} className={`col-span-7 min-h-20 rounded-lg border p-2 sm:col-span-1 ${isToday ? "border-accent-violet/60 bg-accent-violet/5" : "border-ink-700 bg-ink-850"}`}>
                <div className={`text-xs ${isToday ? "text-accent-violet" : "text-zinc-500"}`}>{d.toLocaleDateString(undefined, { month: "short", day: "numeric" })}</div>
                {items.map((it) => (
                  <div key={it.video_id} className="mt-1 truncate rounded bg-ink-700/60 px-1.5 py-0.5 text-[11px] text-zinc-200" title={`${it.title} (${it.status})`}>{it.title}</div>
                ))}
              </div>
            );
          })}
        </div>
      </Card>
      <Card title="Upcoming production tasks" className="mt-6">
        {cal.data && cal.data.tasks.length === 0 ? <Empty title="Nothing in production" /> : (
          <ul className="divide-y divide-ink-700/60">
            {cal.data?.tasks.map((t) => (
              <li key={t.run_id} className="flex items-center gap-3 py-2.5 text-sm">
                <Link to={`/runs/${t.run_id}`} className="text-accent-violet hover:underline">Run #{t.run_id}</Link>
                <span className="capitalize text-zinc-300">{t.kind}</span>
                <Badge>{t.status}</Badge>
                <span className="text-zinc-500">{t.stage?.replace(/_/g, " ")}</span>
                <span className="ml-auto text-xs text-zinc-500">{ago(t.created_at)}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
