import { useApi } from "../api";
import { Badge, Card, Empty, ErrorBox, NotConnected, PageHeader } from "../components/ui";

interface M {
  promotions: { id: number; video_id: number; platform: string; community: string | null; caption: string; status: string; suggested_post_at: string | null }[];
  communities: string[];
  referrals: { platform: string; clicks: number }[];
}

export default function Marketing() {
  const m = useApi<M>("/marketing", 30000);
  return (
    <>
      <PageHeader title="Marketing Centre" subtitle="Organic promotion drafts for you to review and post. Nothing is posted, liked or commented automatically." />
      <div className="mb-6">
        <NotConnected what="Organic Marketing agent" phase={5}>Platform-specific captions, relevant communities and a cross-posting schedule will be drafted here for approval. No paid promotion, bots, fake accounts or automated engagement, ever.</NotConnected>
      </div>
      {m.error && <ErrorBox error={m.error} />}
      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Promotional content" className="lg:col-span-2">
          {m.data && m.data.promotions.length === 0 ? <Empty title="No promotion drafts yet" /> : (
            <ul className="space-y-3">{m.data?.promotions.map((p) => (
              <li key={p.id} className="rounded-lg border border-ink-700 bg-ink-850 p-4 text-sm">
                <div className="flex items-center gap-2"><Badge tone="blue">{p.platform}</Badge>{p.community && <span className="text-zinc-400">{p.community}</span>}<span className="ml-auto"><Badge>{p.status}</Badge></span></div>
                <p className="mt-2 whitespace-pre-wrap text-zinc-200">{p.caption}</p>
              </li>
            ))}</ul>
          )}
        </Card>
        <div className="space-y-6">
          <Card title="Suggested communities">
            {m.data && m.data.communities.length === 0 ? <Empty title="None yet" /> : <ul className="space-y-1 text-sm text-zinc-300">{m.data?.communities.map((c) => <li key={c}>{c}</li>)}</ul>}
          </Card>
          <Card title="Referral performance">
            {m.data && m.data.referrals.length === 0 ? <Empty title="No referral data">Tracked only where a platform reports it.</Empty> : <ul className="space-y-1 text-sm">{m.data?.referrals.map((r, i) => <li key={i} className="flex justify-between"><span>{r.platform}</span><span className="tabular-nums">{r.clicks}</span></li>)}</ul>}
          </Card>
        </div>
      </div>
    </>
  );
}
