"""Heuristic hook score, 0-100. Separates weak openers from strong ones; it does not predict hits."""
from __future__ import annotations

import re

FILLER = ("did you know", "in today's video", "let's dive", "today we", "welcome", "hey guys", "so,", "ever wondered",
          "have you ever", "let me tell you", "stay tuned")
CURIOSITY = ("never", "secret", "nobody", "no one", "wrong", "actually", "only", "last", "first", "banned", "lost",
             "hidden", "mistake", "why", "how", "but", "instead", "turns out", "vanished", "worth", "cost")
CONCRETE = re.compile(r"\b(\d[\d,.]*|\$\d[\d,.]*|[A-Z][a-z]{2,})\b")


def score_hook(hook: str) -> dict:
    """Return {"score": int, "notes": [str]} for one hook line."""
    text = hook.strip()
    low = text.lower()
    words = re.findall(r"[\w'$%,.-]+", text)
    n = len(words)
    score, notes = 50, []
    if n == 0:
        return {"score": 0, "notes": ["empty hook"]}
    if n <= 8:
        score += 15
    elif n <= 12:
        score += 8
    else:
        score -= 3 * (n - 12)
        notes.append("longer than 12 words: viewers swipe before it lands")
    for f in FILLER:
        if low.startswith(f) or f in low[:40]:
            score -= 20
            notes.append(f"filler opener '{f}'")
            break
    if any(re.search(rf"\b{re.escape(c)}\b", low) for c in CURIOSITY):
        score += 10
    else:
        notes.append("no curiosity word (why, never, only, instead...)")
    nums = len(re.findall(r"\d", text))
    names = len(CONCRETE.findall(text[1:] if text[:1].isupper() else text))
    if nums:
        score += 10
    if names:
        score += 8
    if not nums and not names:
        score -= 5
        notes.append("nothing concrete (number or name)")
    if text.endswith("?"):
        score += 3
    if sum(1 for w in words if w.isupper() and len(w) > 2) > 1:
        score -= 10
        notes.append("shouting")
    if "!" in text:
        score -= 5
    return {"score": max(0, min(100, score)), "notes": notes}


def best_hook(hooks: list[str]) -> tuple[str, int]:
    """The highest-scoring hook; ties keep the earlier one."""
    scored = [(score_hook(h)["score"], -i, h) for i, h in enumerate(hooks) if h and h.strip()]
    if not scored:
        return "", 0
    s, _, h = max(scored)
    return h, s
