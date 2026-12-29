"""Replay archived option paths against the +40% / +18% trailing-stop tier."""

from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any


def _time(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _read_tape(path: Path) -> list[tuple[datetime, float]]:
    rows: list[tuple[datetime, float]] = []
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                when = _time(row.get("timestamp"))
                price = _number(row.get("price"))
                if when is not None and price is not None and price > 0:
                    rows.append((when, price))
    except OSError:
        return []
    rows.sort(key=lambda item: item[0])
    return rows


def _replay_trade(root: Path, day: str, trade: dict[str, Any]) -> dict[str, Any]:
    entry = _number(trade.get("entry_price"))
    archived_high = _number(trade.get("highest_option_price"))
    trade_id = str(trade.get("paper_trade_id") or "")
    result: dict[str, Any] = {
        "day": day,
        "trade_id": trade_id,
        "symbol": trade.get("symbol"),
        "contract": trade.get("trading_symbol"),
        "entry_price": entry,
        "archived_high_price": archived_high,
        "archived_max_return_pct": round((archived_high / entry - 1) * 100, 2)
        if entry and archived_high is not None else None,
        "archive_exit_time": trade.get("exit_time"),
        "archive_exit_price": _number(trade.get("exit_price")),
    }
    if not entry or entry <= 0:
        result["replay_status"] = "INVALID_ENTRY"
        return result

    tape_path = root / "data" / "option_trade_tape" / day / f"{trade_id}.csv"
    ticks = _read_tape(tape_path)
    if not ticks:
        result["replay_status"] = "NO_TAPE"
        return result

    entry_time = _time(trade.get("entry_time") or trade.get("generated_at"))
    exit_time = _time(trade.get("exit_time"))
    ticks = [
        (when, price) for when, price in ticks
        if (entry_time is None or when >= entry_time)
        and (exit_time is None or when <= exit_time)
    ]
    result["tick_count_in_trade_window"] = len(ticks)
    if not ticks:
        result["replay_status"] = "NO_IN_TRADE_TICKS"
        return result

    tier = 0
    stop_price: float | None = None
    tier1_time: datetime | None = None
    tier2_time: datetime | None = None
    stop_hit_time: datetime | None = None
    stop_hit_price: float | None = None
    stop_hit_tier: int | None = None
    path_high = 0.0
    path_high_time: datetime | None = None

    for when, price in ticks:
        if price > path_high:
            path_high, path_high_time = price, when

        # A stop cannot be hit on the same quote that raises it.
        prior_stop, prior_tier = stop_price, tier
        if price >= entry * 1.40 and tier < 1:
            tier, stop_price, tier1_time = 1, entry * 1.18, when
        if price >= entry * 1.80 and tier < 2:
            tier, stop_price, tier2_time = 2, entry * 1.40, when

        if prior_stop is not None and price <= prior_stop:
            stop_hit_time, stop_hit_price, stop_hit_tier = when, price, prior_tier
            break

    result.update({
        "tape_high_price": round(path_high, 4),
        "tape_high_time": path_high_time.isoformat() if path_high_time else None,
        "tier1_trigger_time": tier1_time.isoformat() if tier1_time else None,
        "tier2_trigger_time": tier2_time.isoformat() if tier2_time else None,
        "stop_price_at_end": round(stop_price, 4) if stop_price is not None else None,
        "stop_hit_time": stop_hit_time.isoformat() if stop_hit_time else None,
        "stop_hit_price": round(stop_hit_price, 4) if stop_hit_price is not None else None,
        "stop_hit_tier": stop_hit_tier,
    })
    if stop_hit_time is not None:
        result["replay_status"] = f"TIER_{stop_hit_tier}_STOP_HIT"
    elif tier == 0:
        result["replay_status"] = "TAPE_DID_NOT_REACH_TIER_1"
    else:
        result["replay_status"] = "NO_STOP_TOUCH_BEFORE_ARCHIVED_EXIT"
    return result


def build_report(root: Path, month: str = "2026-12") -> dict[str, Any]:
    archive_dir = root / "data" / "trade_archive"
    archives = sorted(
        path for path in archive_dir.glob(f"{month}-??.json")
        if not path.name.startswith("derived_")
    )
    rows: list[dict[str, Any]] = []
    trade_count = 0
    for path in archives:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        day = str(payload.get("day") or path.stem)
        for trade in payload.get("trades", []):
            trade_count += 1
            entry = _number(trade.get("entry_price"))
            high = _number(trade.get("highest_option_price"))
            if entry is None or entry <= 0 or high is None or high < entry * 1.40:
                continue
            rows.append(_replay_trade(root, day, trade))

    counts = Counter(row["replay_status"] for row in rows)
    tier1_hits = sum(row["replay_status"] == "TIER_1_STOP_HIT" for row in rows)
    tier2_hits = sum(row["replay_status"] == "TIER_2_STOP_HIT" for row in rows)
    tier2_advancements = sum(row.get("tier2_trigger_time") is not None for row in rows)
    return {
        "month": month,
        "method": {
            "candidate": "Archived trade highest_option_price reached at least +40% from entry_price",
            "tier_1": "After first +40% quote, stop is entry price +18%",
            "tier_2": "If +80% is reached first, stop is raised to entry price +40%",
            "stop_hit": "A later recorded LTP at or below the active stop, before archived exit_time",
            "price_source": "Recorded option trade tape LTP; no bid-side execution adjustment",
        },
        "archive_days": [path.stem for path in archives],
        "archived_trade_count": trade_count,
        "tier_1_candidates": len(rows),
        "candidate_replay_status_counts": dict(sorted(counts.items())),
        "trades_reaching_tier_2": tier2_advancements,
        "replayed_tier_1_stop_hits": tier1_hits,
        "replayed_tier_2_stop_hits": tier2_hits,
        "rows": rows,
        "limitations": [
            "The archive does not record whether a live or paper alert was actually sent.",
            "Replay uses sampled LTP ticks, so a stop crossing between ticks may be missed and a fill at the stop price is not guaranteed.",
            "The model covers the +40%/+18% and +80%/+40% tiers only; later runner trailing rules are not inferred.",
            "Only sessions with archived trade files are included.",
        ],
    }


def main() -> int:
    root = Path(__file__).resolve().parent
    report = build_report(root)
    output = root / "data" / "reports" / "trailing_stop_milestone_replay_2026-12.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(output)
    print(json.dumps({key: report[key] for key in (
        "archive_days", "archived_trade_count", "tier_1_candidates",
        "candidate_replay_status_counts", "trades_reaching_tier_2", "replayed_tier_1_stop_hits",
        "replayed_tier_2_stop_hits",
    )}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
