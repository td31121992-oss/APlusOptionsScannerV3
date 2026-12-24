"""Detect breakout, quiet pullback, and resume signals from closed 5-minute stories.

This is a research observer only. It never changes a scanner verdict.
"""

from __future__ import annotations

import json
import statistics
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Mapping

BREAKOUT_LABELS = {
    "BULLISH": {"BREAK_UP", "BURST_UP", "BASE_BREAK_UP"},
    "BEARISH": {"BREAK_DOWN", "BURST_DOWN", "BASE_BREAK_DOWN"},
}


def _f(value: Any) -> float | None:
    try:
        number = float(value)
        return number if number == number and abs(number) != float("inf") else None
    except (TypeError, ValueError):
        return None


def load_live(data_dir: Path, now: datetime, *, stale_seconds: int = 90) -> dict[str, Any]:
    path = Path(data_dir) / "ticks" / "candle_story_live.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        stamp = str(data.get("updated") or "")
        parsed = datetime.strptime(stamp, "%H:%M:%S").time()
        updated = datetime.combine(now.date(), parsed, tzinfo=now.tzinfo)
        age = (now - updated).total_seconds()
        if data.get("day") != now.date().isoformat() or age < -30 or age > stale_seconds:
            return {}
        return data.get("stocks") if isinstance(data.get("stocks"), dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def detect_from_stocks(stocks: Mapping[str, Any], *, day: str) -> list[dict[str, Any]]:
    """Return first observed closed-bar resume events from live candle snapshots.

    Criteria: breakout bar volume >=1.5x the prior six-bar median and signed
    delta >=0.10; one to four following pullback bars with average volume no
    more than 0.85x the breakout bar; price holds within 0.55% of the breakout
    close; latest closed bar resumes through the breakout close, closes in the
    outer quarter of its range, and has aligned signed delta >=0.10.
    """
    found: list[dict[str, Any]] = []
    for raw_symbol, item in stocks.items():
        if not isinstance(item, Mapping):
            continue
        candles = item.get("candles") or []
        if len(candles) < 8:
            continue
        last = candles[-1]
        o, h, l, c = (_f(last.get(k)) for k in ("o", "h", "l", "c"))
        if None in (o, h, l, c) or h <= l:
            continue
        for direction, sign in (("BULLISH", 1.0), ("BEARISH", -1.0)):
            labels = BREAKOUT_LABELS[direction]
            start = max(6, len(candles) - 6)
            for breakout_i in range(start, len(candles) - 2):
                breakout = candles[breakout_i]
                label = str(breakout.get("lab") or "")
                story = str(breakout.get("story") or "")
                if label not in labels and story not in labels:
                    continue
                bclose, bvolume, bdelta = _f(breakout.get("c")), _f(breakout.get("v")), _f(breakout.get("d"))
                prior = [_f(x.get("v")) for x in candles[max(0, breakout_i - 6):breakout_i]]
                prior = [x for x in prior if x is not None and x > 0]
                if bclose is None or bvolume is None or not prior or bdelta is None:
                    continue
                volume_multiple = bvolume / statistics.median(prior)
                if volume_multiple < 1.5 or sign * bdelta < 0.10:
                    continue
                pullback = candles[breakout_i + 1:-1]
                if not 1 <= len(pullback) <= 4:
                    continue
                pv = [_f(x.get("v")) for x in pullback]
                if any(x is None or x <= 0 for x in pv) or statistics.mean(pv) > bvolume * 0.85:
                    continue
                pb_lows = [_f(x.get("l")) for x in pullback]
                pb_highs = [_f(x.get("h")) for x in pullback]
                if any(x is None for x in (pb_lows + pb_highs)):
                    continue
                if direction == "BULLISH":
                    if min(pb_lows) < bclose * (1 - 0.0055) or c <= bclose or c <= o or (c - l) / (h - l) < 0.75:
                        continue
                else:
                    if max(pb_highs) > bclose * (1 + 0.0055) or c >= bclose or c >= o or (h - c) / (h - l) < 0.75:
                        continue
                rdelta = _f(last.get("d"))
                if rdelta is None or sign * rdelta < 0.10:
                    continue
                start_time = str(last.get("t") or "")
                try:
                    trigger_time = (datetime.strptime(start_time, "%H:%M") + timedelta(minutes=5)).strftime("%H:%M")
                except ValueError:
                    continue
                found.append({
                    "symbol": str(raw_symbol).upper(), "direction": direction,
                    "paper_trade_status": "SHADOW_BREAKOUT_PULLBACK_RESUME",
                    "shadow_strategy": "BREAKOUT_PULLBACK_RESUME",
                    "signal_time": f"{day}T{trigger_time}:00+05:30", "ltp": c,
                    "relative_volume": round(volume_multiple, 3),
                    "shadow_candle_context": {
                        "breakout_label": label if label in labels else story,
                        "breakout_time": str(breakout.get("t") or ""),
                        "breakout_close": bclose, "breakout_volume_multiple": round(volume_multiple, 3),
                        "breakout_delta": bdelta, "pullback_bars": len(pullback),
                        "pullback_avg_volume_vs_breakout": round(statistics.mean(pv) / bvolume, 3),
                        "pullback_low": min(pb_lows), "pullback_high": max(pb_highs),
                        "resume_close": c, "resume_delta": rdelta,
                    },
                })
                break
    return sorted(found, key=lambda r: (r["signal_time"], r["symbol"], r["direction"]))
