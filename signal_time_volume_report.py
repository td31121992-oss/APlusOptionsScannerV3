"""Research-only forward P&L breakdown by paper-trade signal time and volume.

Reads the paper trade history. It does not connect to the scanner or broker.
Historical rows use entry_minute and kl_vol_x as explicitly labeled proxies;
new rows prefer the shadow signal fields captured at entry.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
from pathlib import Path
from typing import Any, Mapping


def _number(value: Any) -> float | None:
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def _minute(value: Any) -> int | None:
    number = _number(value)
    if number is not None:
        return int(number) if 0 <= number < 1440 else None
    raw = str(value or "")
    try:
        hour, minute = raw.split(":")[:2]
        return int(hour) * 60 + int(minute)
    except (ValueError, TypeError):
        try:
            from datetime import datetime
            return int(datetime.fromisoformat(raw).hour) * 60 + int(datetime.fromisoformat(raw).minute)
        except (ValueError, TypeError):
            return None


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    pnl = [r["pnl"] for r in rows if r["pnl"] is not None]
    return {
        "trades": len(rows), "with_pnl": len(pnl),
        "wins": sum(x > 0 for x in pnl),
        "win_rate_pct": round(100 * sum(x > 0 for x in pnl) / len(pnl), 2) if pnl else None,
        "net_pnl": round(sum(pnl), 2) if pnl else None,
        "mean_pnl": round(statistics.mean(pnl), 2) if pnl else None,
        "median_pnl": round(statistics.median(pnl), 2) if pnl else None,
    }


def build_report(history: list[Mapping[str, Any]], *, early_cutoff: str = "10:00", high_volume_multiple: float = 1.5) -> dict[str, Any]:
    cutoff = _minute(early_cutoff)
    if cutoff is None:
        raise ValueError("early_cutoff must be HH:MM")
    trades: list[dict[str, Any]] = []
    for item in history:
        if str(item.get("status") or "").upper() != "CLOSED":
            continue
        # Prefer the explicit shadow tag. Existing history uses scanner fields
        # as retrospective proxies and the report exposes those source counts.
        raw_time = item.get("shadow_signal_time") or item.get("signal_time") or item.get("entry_minute") or item.get("entry_time")
        minute = _minute(raw_time)
        time_source = "shadow_signal_time" if item.get("shadow_signal_time") else "historical_entry_time_proxy"
        raw_vol = item.get("shadow_signal_volume_multiple")
        vol_source = "shadow_signal_volume_multiple"
        if _number(raw_vol) is None:
            raw_vol = item.get("kl_vol_x")
            vol_source = "historical_kl_vol_x_proxy"
        vol = _number(raw_vol)
        raw_pnl = item.get("net_pnl_at_bid")
        pnl_source = "net_pnl_at_bid"
        if _number(raw_pnl) is None:
            raw_pnl = item.get("net_pnl")
            pnl_source = "net_pnl"
        trades.append({
            "id": item.get("paper_trade_id") or item.get("trade_id"),
            "symbol": item.get("symbol"), "day": str(item.get("entry_time") or "")[:10],
            "option_side": str(item.get("option_type") or item.get("side") or "UNKNOWN").upper(),
            "pnl": _number(raw_pnl), "pnl_source": pnl_source,
            "minute": minute, "time_source": time_source,
            "volume_multiple": vol, "volume_source": vol_source,
        })

    timed = [r for r in trades if r["minute"] is not None]
    volumed = [r for r in trades if r["volume_multiple"] is not None]
    buckets = {
        "early": lambda r: r["minute"] is not None and r["minute"] <= cutoff,
        "later": lambda r: r["minute"] is not None and r["minute"] > cutoff,
        "high_volume": lambda r: r["volume_multiple"] is not None and r["volume_multiple"] >= high_volume_multiple,
        "lower_volume": lambda r: r["volume_multiple"] is not None and r["volume_multiple"] < high_volume_multiple,
        "early_high_volume": lambda r: r["minute"] is not None and r["minute"] <= cutoff and r["volume_multiple"] is not None and r["volume_multiple"] >= high_volume_multiple,
        "early_lower_volume": lambda r: r["minute"] is not None and r["minute"] <= cutoff and r["volume_multiple"] is not None and r["volume_multiple"] < high_volume_multiple,
        "later_high_volume": lambda r: r["minute"] is not None and r["minute"] > cutoff and r["volume_multiple"] is not None and r["volume_multiple"] >= high_volume_multiple,
        "later_lower_volume": lambda r: r["minute"] is not None and r["minute"] > cutoff and r["volume_multiple"] is not None and r["volume_multiple"] < high_volume_multiple,
    }
    cohorts = {
        "early": _summary([r for r in timed if r["minute"] <= cutoff]),
        "later": _summary([r for r in timed if r["minute"] > cutoff]),
        "high_volume": _summary([r for r in volumed if r["volume_multiple"] >= high_volume_multiple]),
        "lower_volume": _summary([r for r in volumed if r["volume_multiple"] < high_volume_multiple]),
        "early_and_high_volume": _summary([r for r in trades if buckets["early_high_volume"](r)]),
        "early_and_lower_volume": _summary([r for r in trades if buckets["early_lower_volume"](r)]),
        "later_and_high_volume": _summary([r for r in trades if buckets["later_high_volume"](r)]),
        "later_and_lower_volume": _summary([r for r in trades if buckets["later_lower_volume"](r)]),
    }
    by_option_side = {side: {name: _summary([r for r in trades if r["option_side"] == side and predicate(r)])
                             for name, predicate in buckets.items()}
                      for side in ("CE", "PE")}
    by_option_side["unknown"] = _summary([r for r in trades if r["option_side"] not in ("CE", "PE")])
    def counts(key: str) -> dict[str, int]:
        out: dict[str, int] = {}
        for row in trades:
            source = row[key]
            if key == "volume_source" and row["volume_multiple"] is None:
                continue
            out[source] = out.get(source, 0) + 1
        return out
    return {
        "research_only": True, "pnl_unit": "INR",
        "definition": {"early_cutoff_ist": early_cutoff, "high_volume_multiple": high_volume_multiple,
                       "historical_time_proxy": "entry_minute or entry_time", "historical_volume_proxy": "kl_vol_x",
                       "pnl_preference": "net_pnl_at_bid, falling back to recorded net_pnl"},
        "counts": {"closed_trades": len(trades), "with_signal_time": len(timed), "with_volume_multiple": len(volumed),
                   "pnl_source": counts("pnl_source"), "time_source": counts("time_source"), "volume_source": counts("volume_source")},
        "cohorts": cohorts, "by_option_side": by_option_side,
        "limitations": ["Historical signal time and volume are proxies, not the new shadow tags.",
                         "Historical net P&L may use modeled fills; bid-marked net P&L is preferred where available.",
                         "This descriptive split does not establish causation or predict future results."],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--history", type=Path)
    parser.add_argument("--output", type=Path, help="Optional JSON report path; refuses to overwrite")
    parser.add_argument("--early-cutoff", default="10:00")
    parser.add_argument("--high-volume-multiple", type=float, default=1.5)
    args = parser.parse_args()
    path = args.history or args.root / "data" / "reports" / "paper_trade_history.json"
    source = json.loads(path.read_text(encoding="utf-8"))
    rows = source.get("paper_trades", source) if isinstance(source, dict) else source
    encoded = json.dumps(build_report(rows, early_cutoff=args.early_cutoff,
                                      high_volume_multiple=args.high_volume_multiple), indent=2, ensure_ascii=False) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="") as handle:
            handle.write(encoded)
        print(args.output)
    else:
        print(encoded, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
