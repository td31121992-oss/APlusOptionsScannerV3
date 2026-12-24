"""Evaluate forward bid-side option outcomes for candidates blocked by stock gates."""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


def _num(value: Any) -> float | None:
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _time(value: Any, day: str) -> datetime | None:
    try:
        out = datetime.fromisoformat(str(value))
        return out
    except (TypeError, ValueError):
        try:
            return datetime.fromisoformat(f"{day}T{value}+05:30")
        except (TypeError, ValueError):
            return None


def _read_ticks(path: Path, symbol: str, security_id: str, day: str) -> list[dict[str, Any]]:
    import io
    import tick_gz

    exact = path / f"{security_id}_{symbol}.csv.gz"
    candidates = [exact] if exact.exists() else list(path.glob(f"{security_id}_*.csv.gz"))
    if not candidates:
        return []
    text, _, _ = tick_gz.read_text(candidates[0])
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        when = _time(row.get("ts"), day)
        bid = _num(row.get("bid"))
        if when is not None and bid is not None and bid > 0:
            out.append({"time": when, "bid": bid, "ask": _num(row.get("ask")), "ltp": _num(row.get("ltp"))})
    out.sort(key=lambda x: x["time"])
    return out


def _summarize(rows: list[dict[str, Any]], minutes: int) -> dict[str, Any]:
    returns = [r[f"return_{minutes}m_pct"] for r in rows if r.get(f"return_{minutes}m_pct") is not None]
    pnls = [r[f"return_{minutes}m_inr"] for r in rows if r.get(f"return_{minutes}m_inr") is not None]
    return {"contracts": len(rows), "with_exit_mark": len(returns),
            "positive_pct": round(100 * sum(x > 0 for x in returns) / len(returns), 2) if returns else None,
            "mean_return_pct": round(sum(returns) / len(returns), 3) if returns else None,
            "mean_pnl_inr": round(sum(pnls) / len(pnls), 2) if pnls else None,
            "net_pnl_inr": round(sum(pnls), 2) if pnls else None}


def build_report(root: Path, days: list[str] | None = None) -> dict[str, Any]:
    base = root / "data" / "blocked_option_shadow"
    folders = [base / d for d in days] if days else sorted(p for p in base.iterdir() if p.is_dir()) if base.exists() else []
    entries: list[dict[str, Any]] = []
    for folder in folders:
        day = folder.name
        try:
            raw = json.loads((folder / "entries.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for item in raw if isinstance(raw, list) else []:
            row = dict(item)
            if row.get("status") != "SELECTED":
                continue
            symbol, sid = str(row.get("symbol") or ""), str(row.get("option_security_id") or "")
            start, entry = _time(row.get("option_quote_time"), day), _num(row.get("ask") or row.get("entry_price"))
            qty = _num(row.get("quantity")) or _num(row.get("lot_size")) or 1
            if not symbol or not sid or start is None or entry is None or entry <= 0:
                continue
            ticks = [x for x in _read_ticks(root / "data" / "option_ticks" / day, symbol, sid, day) if x["time"] >= start]
            row.update({"day": day, "entry_price": entry, "quantity": qty,
                        "option_quote_delay_seconds": round((start - (_time(row.get("signal_time"), day) or start)).total_seconds(), 1),
                        "tick_count_after_entry": len(ticks)})
            for horizon in (5, 15, 30, 60):
                marks = [x for x in ticks if x["time"] <= start + timedelta(minutes=horizon)]
                eligible = [x for x in marks if x["time"] >= start + timedelta(minutes=horizon - 1)]
                mark = eligible[-1] if eligible else None
                bid = mark["bid"] if mark else None
                row[f"bid_{horizon}m"] = bid
                row[f"return_{horizon}m_pct"] = (bid / entry - 1) * 100 if bid is not None else None
                row[f"return_{horizon}m_inr"] = (bid - entry) * qty if bid is not None else None
            horizon_ticks = [x for x in ticks if x["time"] <= start + timedelta(minutes=60)]
            row["best_bid_60m_return_pct"] = (max(x["bid"] for x in horizon_ticks) / entry - 1) * 100 if horizon_ticks else None
            entries.append(row)
    by_blocker: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_strategy: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in entries:
        by_blocker[str(row.get("blocker") or "UNKNOWN")].append(row)
        by_strategy[str(row.get("strategy") or "BLOCKED_GATE")].append(row)
    return {"research_only": True, "blocked_option_entries": len(entries),
            "method": {"entry": "option-chain ask at shadow selection time", "exits": "last valid option bid within final minute of each horizon",
                       "horizons_minutes": [5, 15, 30, 60], "pnl": "per selected quantity before fees",
                       "contract_selection": "same executable-contract selector; live safety, position limits and entry rules are not applied"},
            "horizons": {f"{m}m": _summarize(entries, m) for m in (5, 15, 30, 60)},
            "by_strategy": {key: {f"{m}m": _summarize(rows, m) for m in (5, 15, 30, 60)} for key, rows in sorted(by_strategy.items())},
            "by_blocker": {key: {f"{m}m": _summarize(rows, m) for m in (5, 15, 30, 60)} for key, rows in sorted(by_blocker.items())},
            "entries": entries,
            "limitations": ["Shadow selection occurs asynchronously after the stock gate, so its entry quote can lag the stock signal; the delay is recorded.",
                            "P&L excludes fees and assumes the selected ask and later bid were executable for the full quantity.",
                            "The shadow path does not apply live safety or portfolio constraints."]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("days", nargs="*", help="Optional session dates YYYY-MM-DD")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = json.dumps(build_report(args.root, args.days or None), indent=2, ensure_ascii=False) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="") as handle:
            handle.write(report)
        print(args.output)
    else:
        print(report, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
