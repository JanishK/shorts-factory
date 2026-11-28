"""Model -> JSON helpers. Secrets (OAuth tokens) are never serialised."""
from typing import Any

from sqlalchemy.inspection import inspect

HIDDEN = {"oauth_token_encrypted"}


def row(obj: Any, *exclude: str) -> dict[str, Any]:
    if obj is None:
        return None
    out = {}
    for c in inspect(obj).mapper.column_attrs:
        if c.key in HIDDEN or c.key in exclude:
            continue
        v = getattr(obj, c.key)
        if hasattr(v, "isoformat"):
            v = v.isoformat()
        elif v.__class__.__name__ == "Decimal":
            v = float(v)
        out[c.key] = v
    return out


def execution(ex, with_logs: bool = False) -> dict[str, Any]:
    d = row(ex)
    d["agent_name"] = ex.agent.name if ex.agent else ex.stage
    if with_logs:
        d["logs"] = [row(l) for l in ex.logs]
    return d


def run(r, with_logs: bool = False) -> dict[str, Any]:
    d = row(r)
    d["stages"] = [execution(e, with_logs) for e in r.executions]
    return d
