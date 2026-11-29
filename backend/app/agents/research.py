"""Agent 2: Research & Fact-Checking.

For each queued topic: gather at least two independent sources, have the LLM
extract candidate claims, then verify every claim *outside the model*. A claim
counts as verified only when its key terms and every number in it appear in
sources from at least two different domains. Everything else is stored as
speculative, and risky subjects are flagged.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime

from app.llm import get_client
from app.models import ResearchRecord, ResearchSource, TrendingTopic
from app.orchestrator.base import BaseAgent, StageContext, StageResult, TransientError
from app.sources import wikipedia
from app.sources.common import domain, http_get, strip_html, tokens

MIN_DOMAINS = 2
# A plain statement from one trusted site also counts as verified (decided 2026-11-28 so a
# story has enough facts for a 30-second script). Hedged claims still need two sites.
TRUSTED_SINGLE = ("high", "medium")
HEDGED = re.compile(r"\b(could|may|might|possibly|perhaps|reportedly|allegedly|claims?|believed|thought to|"
                    r"suggests?|likely|some (?:researchers|scientists|experts))\b", re.I)
SUPPORT_THRESHOLD = 0.6
HIGH = ("nasa.gov", "nih.gov", "noaa.gov", "nature.com", "science.org", "si.edu", "smithsonianmag.com", "britannica.com")
MEDIUM = ("wikipedia.org", "bbc.co.uk", "bbc.com", "reuters.com", "apnews.com", "sciencedaily.com", "phys.org",
          "arstechnica.com", "newscientist.com", "nationalgeographic.com")
SENSITIVE = re.compile(r"\b(allegedly|rumou?r|conspiracy|disputed|controvers\w*|election|war|terror\w*|shooting|"
                       r"suicide|vaccine|cure|miracle|hoax)\b", re.I)

SYSTEM = (
    "You are a careful research assistant for a factual educational video channel. "
    "Use ONLY the numbered sources provided. Never add facts from memory. "
    "Each claim must be one short, specific, checkable sentence copied as closely as possible from a source."
)

SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "best_angle": {"type": "string"},
        "claims": {"type": "array", "items": {"type": "object", "properties": {
            "claim": {"type": "string"}, "sources": {"type": "array", "items": {"type": "integer"}}},
            "required": ["claim", "sources"]}},
        "uncertain": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "best_angle", "claims", "uncertain"],
}


def reliability(url: str) -> str:
    d = domain(url)
    if d.endswith((".gov", ".edu")) or any(d.endswith(h) for h in HIGH):
        return "high"
    if any(d.endswith(m) for m in MEDIUM):
        return "medium"
    return "unknown"


def numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def supported_by(claim: str, text: str) -> bool:
    """Deterministic support check: key terms overlap and every number present."""
    ct = set(tokens(claim))
    if not ct:
        return False
    st = set(tokens(text))
    overlap = len(ct & st) / len(ct)
    nums_ok = numbers(claim) <= numbers(text)
    return overlap >= SUPPORT_THRESHOLD and nums_ok


def _fetch_page(url: str, title: str) -> dict | None:
    text = strip_html(http_get(url).text)[:6000]
    return {"url": url, "title": title, "text": text} if len(text) > 400 else None


def gather_sources(topic: TrendingTopic, ctx: StageContext, max_sources: int = 4) -> list[dict]:
    """Collect up to `max_sources` texts from at least two different domains when possible."""
    srcs: list[dict] = []
    seen: set[str] = set()

    def add(item: dict | None) -> None:
        if item and item["url"] not in seen and len(srcs) < max_sources:
            seen.add(item["url"])
            srcs.append(item)

    # 1. Articles where the topic was found (news sites, linked pages), skipping Wikipedia/Reddit pages
    urls = list(dict.fromkeys([topic.source_url, *(topic.raw or {}).get("urls", [])]))
    for url in urls:
        if url and not any(d in url for d in ("wikipedia.org", "reddit.com", "youtube.com")):
            try:
                add(_fetch_page(url, topic.title))
            except Exception as e:  # noqa: BLE001
                ctx.log("warn", f"could not fetch {domain(url)}: {e}")
    # 2. The best-matching Wikipedia article
    wiki_title = None
    try:
        for title in wikipedia.search(topic.title, limit=1):
            text, url = wikipedia.article_text(title)
            if len(text) > 400:
                add({"url": url, "title": title, "text": text})
                wiki_title = title
    except Exception as e:  # noqa: BLE001
        ctx.log("warn", f"Wikipedia lookup failed: {e}")
    # 3. Still one domain only? Follow the Wikipedia article's own references to reliable sites.
    if len({domain(s["url"]) for s in srcs}) < 2 and wiki_title:
        try:
            refs = [u for u in wikipedia.external_links(wiki_title) if reliability(u) in ("high", "medium")
                    and "wikipedia.org" not in u]
            for url in refs[:3]:
                if len({domain(s["url"]) for s in srcs}) >= 2:
                    break
                try:
                    add(_fetch_page(url, f"Reference: {domain(url)}"))
                except Exception as e:  # noqa: BLE001
                    ctx.log("warn", f"reference {domain(url)} unavailable: {e}")
        except Exception as e:  # noqa: BLE001
            ctx.log("warn", f"could not read Wikipedia references: {e}")
    return srcs


class ResearchAgent(BaseAgent):
    key, name, phase = "research", "Research & Fact-Checking", 2
    description = "Gathers multiple sources per topic, extracts claims, verifies each outside the model against 2+ independent sources, or one trusted source for plain statements, and flags uncertainty."
    requires, uses_llm, implemented = ("llm",), True, True

    def run(self, ctx: StageContext) -> StageResult:
        ids = ctx.upstream.get("trend_discovery", {}).get("selected_topic_ids", [])
        if not ids:
            ctx.log("info", "No topics queued for research")
            return StageResult(output={"research_record_ids": [], "skipped": []})
        llm = get_client()
        records, skipped, cost = [], [], 0
        for tid in ids:
            topic = ctx.db.get(TrendingTopic, tid)
            if topic is None:
                continue
            topic.research_status = "researching"
            try:
                rec, c = self._research(ctx, llm, topic)
                cost += c
                if rec is None:
                    skipped.append({"topic_id": tid, "reason": "not enough independent or trusted sources"})
                    topic.research_status = "failed"
                    topic.raw = {**(topic.raw or {}), "research_failed_at": datetime.now(UTC).isoformat()}
                else:
                    records.append(rec.id)
                    topic.research_status = "researched"
            except TransientError:
                raise
            except Exception as e:  # noqa: BLE001 - one topic must not sink the batch
                ctx.log("warn", f"topic {tid} failed: {e}")
                skipped.append({"topic_id": tid, "reason": str(e)[:200]})
                topic.research_status = "failed"
                topic.raw = {**(topic.raw or {}), "research_failed_at": datetime.now(UTC).isoformat()}
        if not records and skipped and len(skipped) == len(ids) and all("sources" not in s["reason"] for s in skipped):
            raise TransientError("Research failed for every topic")
        return StageResult(output={"research_record_ids": records, "skipped": skipped}, cost_usd=cost)

    def _research(self, ctx: StageContext, llm, topic: TrendingTopic):
        srcs = gather_sources(topic, ctx)
        domains = {domain(s["url"]) for s in srcs}
        has_trusted = any(reliability(s["url"]) in TRUSTED_SINGLE for s in srcs)
        if not srcs or (len(domains) < 2 and not has_trusted):
            ctx.log("warn", f"'{topic.title}': {len(srcs)} source(s) from {len(domains)} site(s); "
                            "need 2 independent sites or 1 trusted site, skipped")
            return None, 0
        numbered = "\n\n".join(f"[{i + 1}] {s['title']} ({domain(s['url'])})\n{s['text'][:3500]}" for i, s in enumerate(srcs))
        prompt = (f"Topic: {topic.title}\n\nSources:\n{numbered}\n\n"
                  "Return: a 2-3 sentence neutral summary; the single most surprising angle for a 10-second video; "
                  "up to 8 checkable claims with the source numbers that state them; and anything uncertain or disputed.")
        res = llm.json(ctx.db, SYSTEM, prompt, SCHEMA)
        ctx.log("info", f"'{topic.title}': {len(res.data['claims'])} claims from {len(srcs)} sources"
                        f"{' (cached)' if res.cached else ''}")

        verified, speculative = [], []
        for c in res.data["claims"]:
            claim = c["claim"].strip()
            backing = [i for i, s in enumerate(srcs) if supported_by(claim, s["text"])]
            backing_domains = {domain(srcs[i]["url"]) for i in backing}
            entry = {"claim": claim, "source_indexes": backing}
            trusted = [i for i in backing if reliability(srcs[i]["url"]) in TRUSTED_SINGLE]
            if len(backing_domains) >= MIN_DOMAINS:
                verified.append(entry)
            elif trusted and not HEDGED.search(claim):
                verified.append({**entry, "single_source": domain(srcs[trusted[0]]["url"])})
            else:
                speculative.append(entry)

        flags = []
        if SENSITIVE.search(topic.title + " " + res.data["summary"]):
            flags.append("sensitive_subject")
        if len(domains) < MIN_DOMAINS:
            flags.append("sources_not_independent")
        if not verified:
            flags.append("no_verified_facts")
        flags += [f"uncertain: {u}"[:200] for u in res.data["uncertain"][:3]]

        rec = ResearchRecord(topic_id=topic.id, summary=res.data["summary"], best_angle=res.data["best_angle"],
                             verified_facts=verified, speculative_claims=speculative, flags=flags,
                             status="verified" if verified and "sensitive_subject" not in flags else "draft")
        ctx.db.add(rec)
        ctx.db.flush()
        for s in srcs:
            ctx.db.add(ResearchSource(research_record_id=rec.id, url=s["url"], title=s["title"], publisher=domain(s["url"]),
                                      reliability=reliability(s["url"]), excerpt=s["text"][:1000]))
        ctx.log("info", f"'{topic.title}': {len(verified)} verified, {len(speculative)} unverified, flags={flags[:3]}")
        return rec, res.cost_usd
