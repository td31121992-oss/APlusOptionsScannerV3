"""The "quality trades" record (records only; no trade is changed).

A quality trade passes BOTH shadow checks: 6 or more of the 7 entry items (check7_shadow) and the futures gap not moving against it (basis_shadow).
Registered 28 Dec 2026, counted on trades from 29 Dec. Judged after 20 trading days: it becomes a candidate for a real filter only if, on those days, it
made money after costs, still did with its 2 best days removed, and had at least 40 trades. Before registration (in-sample): 79 trades, +Rs 13,300, and
-Rs 34,092 without the 2 best days.

Report: data/quality_trades/latest.md, rewritten whenever the shadow scoreboard runs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

SINCE = "2026-12-29"
PASS_DAYS, PASS_TRADES = 20, 40


def tags(trade: Mapping[str, Any]) -> dict[str, bool | None]:
    """dx_quality_block: True = not a quality trade; None when either check could not be told. Uses the tags already worked out."""
    six, gap = trade.get("dx_check6_block"), trade.get("dx_basis_against")
    return {"dx_quality_block": None if six is None or gap is None else bool(six or gap)}


def stats(trades: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_day: dict[str, float] = {}
    for t in trades:
        day = str(t.get("entry_time"))[:10]
        by_day[day] = by_day.get(day, 0.0) + float(t["net_pnl"])
    total = sum(by_day.values())
    return {"trades": len(trades), "wins": sum(float(t["net_pnl"]) > 0 for t in trades), "net": total,
            "without_best": total - sum(sorted(by_day.values(), reverse=True)[:2])}


def verdict(quality: Mapping[str, Any], days: int) -> str:
    if days < PASS_DAYS:
        return f"Collecting: day {days} of {PASS_DAYS}."
    passed = quality["net"] > 0 and quality["without_best"] > 0 and quality["trades"] >= PASS_TRADES
    return "PASSED all three tests." if passed else "FAILED: drop it."


def report(trades: Sequence[Mapping[str, Any]], since: str = SINCE) -> str:
    known = [t for t in trades if str(t.get("entry_time"))[:10] >= since and t.get("dx_quality_block") is not None]
    quality = [t for t in known if not t["dx_quality_block"]]
    days = len({str(t.get("entry_time"))[:10] for t in known})
    lines = [f"# Quality trades record (from {since})", "", "Records only. 6 of 7 AND futures gap not against. Real trading is unchanged.", "",
             "| Group | Trades | Won | Net Rs | Without its 2 best days |", "|---|---|---|---|---|"]
    for name, group in (("Quality", quality), ("All trades with both readings", known)):
        s = stats(group)
        lines.append(f"| {name} | {s['trades']} | {s['wins']} | {s['net']:+,.0f} | {s['without_best']:+,.0f} |")
    lines += ["", verdict(stats(quality), days), "", "## Quality trades"]
    lines += [f"- {str(t.get('entry_time'))[:16].replace('T', ' ')} {t.get('symbol')} {t.get('option_type')}: Rs {float(t['net_pnl']):+,.0f}" for t in quality] or ["- none yet"]
    return "\n".join(lines) + "\n"


def write(trades: Sequence[Mapping[str, Any]], root: Path) -> None:
    folder = Path(root) / "data" / "quality_trades"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "latest.md").write_text(report(trades), encoding="utf-8")
