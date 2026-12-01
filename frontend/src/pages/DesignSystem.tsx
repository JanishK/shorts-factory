import { useState } from "react";
import { Bell, CheckCircle2, Eye, Film, Trash2, UserPlus } from "lucide-react";
import { Badge, Button, Card, Dropdown, DropdownItem, Empty, Modal, PageHeader, SearchInput, Skeleton, StatCard, Tabs, Tooltip } from "../components/ui";
import { AreaSeries, BarSeries, Donut, LineSeries } from "../components/charts/MockCharts";
import { DataTable } from "../components/tables/DataTable";
import { ActivityFeed } from "../components/dashboard/ActivityFeed";
import { useToast } from "../contexts/ToastContext";
import { accents } from "../config/theme";
import { useTheme } from "../contexts/ThemeContext";
import { revenue, rows, spark, traffic, type Row } from "../mock/data";

/** Living style guide. Everything here uses MOCK data from src/mock; nothing calls the API. */
export default function DesignSystem() {
  const [tab, setTab] = useState<"area" | "line" | "bar">("area");
  const [range, setRange] = useState<"3m" | "6m">("6m");
  const [modal, setModal] = useState(false);
  const [q, setQ] = useState("");
  const toast = useToast();
  const t = useTheme();
  const data = range === "3m" ? revenue.slice(-3) : revenue;
  return (
    <>
      <PageHeader title="Design System" subtitle="The reusable foundation behind this dashboard. All figures on this page are mock data." actions={<Badge tone="amber">Mock data</Badge>} />

      <div className="grid grid-cols-2 gap-4 sm:gap-5 xl:grid-cols-4">
        <StatCard label="Views" value="74.0K" delta={42} compare="vs last month" icon={<Eye className="h-4 w-4" />} trend={spark.views} />
        <StatCard label="Subscribers" value="1,100" delta={44.7} compare="vs last month" icon={<UserPlus className="h-4 w-4" />} trend={spark.subs} delay={0.05} />
        <StatCard label="Videos" value="128" delta={12} compare="vs last month" icon={<Film className="h-4 w-4" />} trend={spark.views} delay={0.1} />
        <StatCard label="Avg % viewed" value="71%" delta={-3.2} compare="vs last month" icon={<CheckCircle2 className="h-4 w-4" />} trend={spark.watch} delay={0.15} />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card title="Performance" className="lg:col-span-2" right={
          <div className="flex gap-2"><Tabs tabs={[{ id: "area", label: "Area" }, { id: "line", label: "Line" }, { id: "bar", label: "Bar" }]} value={tab} onChange={setTab} />
            <Tabs tabs={[{ id: "3m", label: "3M" }, { id: "6m", label: "6M" }]} value={range} onChange={setRange} className="hidden sm:inline-flex" /></div>}>
          {tab === "area" && <AreaSeries data={data} x="month" y="views" />}
          {tab === "line" && <LineSeries data={data} x="month" keys={["subs", "likes"]} />}
          {tab === "bar" && <BarSeries data={data} x="month" keys={["subs", "likes"]} />}
        </Card>
        <Card title="Traffic sources"><Donut data={traffic} />
          <ul className="mt-2 space-y-1.5 text-sm">{traffic.map((r, i) => (
            <li key={r.name} className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full" style={{ background: t.colors[i] }} /><span className="text-zinc-400">{r.name}</span><span className="ml-auto tabular-nums text-fg">{r.value}%</span></li>))}</ul>
        </Card>
      </div>

      <Card title="Content library" flush className="mt-6">
        <DataTable<Row> rows={rows} rowKey={(r) => r.id} searchText={(r) => r.title + r.owner + r.status}
          columns={[
            { key: "title", header: "Title", sort: (r) => r.title, render: (r) => <span className="font-medium text-fg">{r.title}</span> },
            { key: "owner", header: "Owner", sort: (r) => r.owner },
            { key: "status", header: "Status", sort: (r) => r.status, render: (r) => <Badge>{r.status}</Badge> },
            { key: "views", header: "Views", align: "right", sort: (r) => r.views, render: (r) => r.views.toLocaleString() },
            { key: "date", header: "Date", sort: (r) => r.date },
          ]}
          actions={(r) => <Tooltip label="Remove"><button aria-label={`Remove ${r.title}`} onClick={() => toast(`Removed "${r.title}" (demo)`, "success")} className="rounded-md p-1.5 text-zinc-500 hover:bg-ink-800 hover:text-red-400"><Trash2 className="h-4 w-4" /></button></Tooltip>} />
      </Card>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card title="Buttons and inputs">
          <div className="flex flex-wrap gap-2">
            <Button>Primary</Button><Button variant="secondary">Secondary</Button><Button variant="ghost">Ghost</Button><Button variant="danger">Danger</Button><Button loading>Loading</Button>
          </div>
          <div className="mt-4 space-y-3">
            <SearchInput value={q} onChange={setQ} placeholder="Search anything" />
            <input className="input" placeholder="Text field" aria-label="Text field" />
          </div>
          <div className="mt-4 flex flex-wrap gap-2"><Badge tone="green">Success</Badge><Badge tone="amber">Warning</Badge><Badge tone="red">Error</Badge><Badge tone="blue">Info</Badge><Badge>Neutral</Badge></div>
        </Card>
        <Card title="Overlays and feedback">
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="secondary" onClick={() => setModal(true)}>Open modal</Button>
            <Button variant="secondary" onClick={() => toast("Changes saved", "success")} icon={<Bell className="h-4 w-4" />}>Toast</Button>
            <Dropdown label="Menu" align="left" trigger={<span className="btn-ghost">Menu</span>}>{(c) => <><DropdownItem onClick={c}>Duplicate</DropdownItem><DropdownItem onClick={c}>Archive</DropdownItem><DropdownItem danger onClick={c}>Delete</DropdownItem></>}</Dropdown>
          </div>
          <div className="mt-5 space-y-2"><Skeleton className="h-4 w-3/4" /><Skeleton className="h-4 w-1/2" /><Skeleton className="h-16" /></div>
          <div className="mt-5"><Empty title="Nothing here yet">Empty states explain what will appear.</Empty></div>
        </Card>
        <Card title="Activity feed">
          <ActivityFeed items={[
            { id: 1, icon: <Film className="h-4 w-4" />, text: <>Rendered <b>The Wu-Tang origin story</b></>, who: "Ava", when: "12m ago" },
            { id: 2, icon: <CheckCircle2 className="h-4 w-4" />, text: <>Approved 2 videos for publishing</>, who: "Noah", when: "1h ago" },
            { id: 3, icon: <UserPlus className="h-4 w-4" />, text: <>Channel passed 1,000 subscribers</>, when: "Yesterday" },
          ]} />
          <div className="mt-5 text-xs text-zinc-500">Accent colours</div>
          <div className="mt-2 flex gap-2">{accents.map((a) => <button key={a.id} onClick={() => t.setAccent(a.id)} aria-label={a.label} className="h-7 w-7 rounded-full ring-offset-2 ring-offset-ink-900 data-[on=true]:ring-2 data-[on=true]:ring-fg/60" data-on={t.accent === a.id} style={{ background: `rgb(${t.mode === "dark" ? a.dark : a.light})` }} />)}</div>
        </Card>
      </div>
      <Modal open={modal} onClose={() => setModal(false)} title="Archive this video?" footer={<><Button variant="secondary" onClick={() => setModal(false)}>Cancel</Button><Button onClick={() => { setModal(false); toast("Archived", "success"); }}>Archive</Button></>}>
        You can restore it later from the library.
      </Modal>
    </>
  );
}
