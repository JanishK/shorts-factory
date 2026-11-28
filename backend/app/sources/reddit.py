"""Reddit via the official OAuth API (application-only). Used only when
REDDIT_CLIENT_ID / SECRET / USER_AGENT are set. Read-only."""
from __future__ import annotations

import math
import time

import httpx

from app.config import get_settings
from app.orchestrator.base import TransientError
from app.sources.common import Candidate

_token: dict = {}


def configured() -> bool:
    s = get_settings()
    return bool(s.reddit_client_id and s.reddit_client_secret and s.reddit_user_agent)


def _auth() -> str:
    s = get_settings()
    if _token.get("exp", 0) > time.time() + 60:
        return _token["value"]
    try:
        r = httpx.post("https://www.reddit.com/api/v1/access_token", data={"grant_type": "client_credentials"},
                       auth=(s.reddit_client_id, s.reddit_client_secret),
                       headers={"User-Agent": s.reddit_user_agent}, timeout=s.http_timeout_seconds)
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise TransientError(f"Reddit auth failed: {e}") from e
    d = r.json()
    _token.update(value=d["access_token"], exp=time.time() + d.get("expires_in", 3600))
    return _token["value"]


def top_today(subreddits: list[str], limit: int = 25) -> list[Candidate]:
    s = get_settings()
    out = []
    for sub in subreddits:
        try:
            r = httpx.get(f"https://oauth.reddit.com/r/{sub}/top", params={"t": "day", "limit": limit},
                          headers={"Authorization": f"bearer {_auth()}", "User-Agent": s.reddit_user_agent},
                          timeout=s.http_timeout_seconds)
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise TransientError(f"Reddit r/{sub} failed: {e}") from e
        for child in r.json().get("data", {}).get("children", []):
            p = child.get("data", {})
            if p.get("over_18") or p.get("stickied"):
                continue
            title = p.get("title", "").removeprefix("TIL ").removeprefix("TIL: ").removeprefix("TIL that ").strip()
            score = p.get("score", 0)
            out.append(Candidate(
                title=title, source_platform="reddit",
                url=p.get("url_overridden_by_dest") or f"https://www.reddit.com{p.get('permalink', '')}",
                summary=(p.get("selftext") or "")[:600] or None, category=sub.lower(),
                signal=round(min(100.0, math.log10(max(score, 1)) * 22), 1),
                raw={"subreddit": sub, "score": score, "comments": p.get("num_comments", 0),
                     "permalink": p.get("permalink")},
            ))
    return out


SELF_PROMO = ("self-promo", "self promo", "self-promotion", "self promotion", "advertis", "own content", "your own",
              "youtube", "spam", "promotional", "no promotion")


def rules(sub: str) -> list[dict]:
    """A community's posted rules (official API, read-only)."""
    s = get_settings()
    try:
        r = httpx.get(f"https://oauth.reddit.com/r/{sub}/about/rules", headers={
            "Authorization": f"bearer {_auth()}", "User-Agent": s.reddit_user_agent}, timeout=s.http_timeout_seconds)
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise TransientError(f"Reddit rules for r/{sub} failed: {e}") from e
    return [{"name": x.get("short_name", ""), "description": (x.get("description") or "")[:300]}
            for x in r.json().get("rules", [])]


def promo_restricted(rule_list: list[dict]) -> list[str]:
    """Names of rules that mention self-promotion, ads or own-content limits."""
    return [x["name"] for x in rule_list if any(k in f"{x['name']} {x['description']}".lower() for k in SELF_PROMO)]
