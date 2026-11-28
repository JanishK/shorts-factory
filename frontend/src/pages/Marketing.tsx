import { useState } from "react";
import { Check, Copy, Download } from "lucide-react";
import { patch, useApi } from "../api";
import { Badge, Card, Empty, ErrorBox, PageHeader } from "../components/ui";

interface Promo {
  id: number; video_id: number; video_title: string | null; platform: string; community: string | null; caption: string;
  status: string; suggested_post_at: string | null; notes: string | null; asset_path: string | null; referral_url: string | null;
}
interface M { promotions: Promo[]; communities: string[]; referrals: { platform: string; clicks: number }[] }

const PLATFORM: Record<string, string> = { tiktok: "TikTok", instagram: "Instagram Reels", x: "X", reddit: "Reddit" };

export default function Marketing() {
  const m = useApi<M>("/marketing", 30000);
  const groups = new Map<number, Promo[]>();
  m.data?.promotions.forEach((p) => groups.set(p.video_id, [...(groups.get(p.video_id) ?? []), p]));
  return (
    <>
      <PageHeader title="Marketing Centre" subtitle="Promotion drafts for you to review and post yourself. Nothing is posted, liked, followed or commented automatically." />
      {m.error && <ErrorBox error={m.error} />}
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          {m.data && groups.size === 0 && (
            <Card title="Promotion drafts"><Empty title="No promotion drafts yet">The Organic Marketing agent drafts posts for each video after its title and description are written.</Empty></Card>
          )}
          {[...groups.entries()].map(([vid, promos]) => (
            <Card key={vid} title={promos[0].video_title ?? `Video ${vid}`}>
              <ul className="space-y-3">{[...promos].reverse().map((p) => <PromoItem key={p.id} p={p} onChange={m.reload} />)}</ul>
            </Card>
          ))}
        </div>
        <div className="space-y-6">
          <Card title="Suggested communities">
            {m.data && m.data.communities.length === 0 ? <Empty title="None yet" /> : (
              <ul className="space-y-1 text-sm text-zinc-300">{m.data?.communities.map((c) => <li key={c}>{c}</li>)}</ul>
            )}
            <p className="mt-3 text-xs text-zinc-500">Each draft says whether the community allows self-promotion. Where it doesn't, take part in discussions instead of posting the video.</p>
          </Card>
          <Card title="Referral performance">
            {m.data && m.data.referrals.length === 0 ? <Empty title="No referral data">Links carry UTM tags for your own tracking. YouTube Analytics groups outside traffic by site, not by tag.</Empty> : (
              <ul className="space-y-1 text-sm">{m.data?.referrals.map((r, i) => <li key={i} className="flex justify-between"><span>{r.platform}</span><span className="tabular-nums">{r.clicks}</span></li>)}</ul>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}

function PromoItem({ p, onChange }: { p: Promo; onChange: () => void }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(p.caption);
  const [copied, setCopied] = useState(false);
  const update = async (body: Record<string, string>) => {
    await patch(`/promotions/${p.id}`, body);
    setEditing(false);
    onChange();
  };
  const copy = async () => {
    await navigator.clipboard.writeText(p.caption);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  return (
    <li className="rounded-lg border border-ink-700 bg-ink-850 p-4 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="blue">{PLATFORM[p.platform] ?? p.platform}</Badge>
        {p.community && <span className="text-zinc-300">{p.community}</span>}
        {p.suggested_post_at && <span className="text-xs text-zinc-500">post around {new Date(p.suggested_post_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}</span>}
        <span className="ml-auto"><Badge>{p.status}</Badge></span>
      </div>
      {editing ? (
        <div className="mt-2 space-y-2">
          <textarea className="input h-24" value={text} onChange={(e) => setText(e.target.value)} />
          <div className="flex gap-2"><button className="btn-primary" onClick={() => update({ caption: text })}>Save</button><button className="btn-ghost" onClick={() => { setEditing(false); setText(p.caption); }}>Cancel</button></div>
        </div>
      ) : (
        <p className="mt-2 whitespace-pre-wrap text-zinc-200">{p.caption}</p>
      )}
      {p.notes && <p className="mt-2 text-xs text-zinc-400">{p.notes}</p>}
      {p.caption.includes("{link}") && <p className="mt-1 text-xs text-zinc-500">{"{link}"} is filled in with the YouTube link once the video is uploaded.</p>}
      {!editing && (
        <div className="mt-3 flex flex-wrap gap-2">
          <button className="btn-ghost" onClick={copy}>{copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}{copied ? "Copied" : "Copy"}</button>
          {p.asset_path && <a className="btn-ghost" href={`/api/promotions/${p.id}/asset`}><Download className="h-4 w-4" />Square video</a>}
          {p.status === "draft" && <button className="btn-ghost" onClick={() => setEditing(true)}>Edit</button>}
          {p.status !== "posted" && <button className="btn-ghost" onClick={() => update({ status: "posted" })}>I posted this</button>}
          {p.status === "draft" && <button className="btn-ghost" onClick={() => update({ status: "skipped" })}>Skip</button>}
        </div>
      )}
    </li>
  );
}
