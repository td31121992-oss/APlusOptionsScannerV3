"""Shadow exit (a record only; no entry, stop or exit is changed). Registered 29 Dec 2026, counted on trades from 30 Dec.

dx_x_oppob   the usual stop steps, plus: sell when an order block against the trade (green for a put, red for a call) forms after entry, on 5-minute candles of
             the previous day and today, judged only when a candle is complete. Value = net Rs the trade would have made.

Replay to 29 Dec (1,134 trades with footprint data): -Rs 3.72 lakh against -Rs 4.54 lakh; better in both halves and without its 2 best days; helped 116, hurt 54.
"""

from __future__ import annotations

import csv
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping, Sequence

import order_block
from reversal_shadow import exit_pnl

ROOT = Path(__file__).resolve().parent
SINCE = "2026-12-30"
_DAYS: dict[tuple[str, str], dict[str, list[SimpleNamespace]]] = {}


def day_candles(day: str, root: Path = ROOT) -> dict[str, list[SimpleNamespace]]:
    """symbol -> 5-minute candles in time order, from the footprint record."""
    key = (str(root), day)
    if key not in _DAYS:
        out: dict[str, list[SimpleNamespace]] = {}
        try:
            with open(root / "data" / "ticks" / "footprint" / f"{day}.csv", encoding="utf-8", newline="") as handle:
                for r in csv.DictReader(handle):
                    try:
                        hm = str(r["time"])[-8:-3] if len(str(r["time"])) > 5 else str(r["time"])
                        if "09:15" <= hm <= "15:25":
                            out.setdefault(r["symbol"], []).append(SimpleNamespace(hm=hm, **{k: float(r[k]) for k in ("open", "high", "low", "close")}))
                    except (KeyError, TypeError, ValueError):
                        continue
        except OSError:
            return {}                       # not cached: the day's file may still appear
        for candles in out.values():
            candles.sort(key=lambda c: c.hm)
        _DAYS[key] = out
    return _DAYS[key]


def previous_day(day: str, root: Path = ROOT) -> str | None:
    days = [p.stem for p in (root / "data" / "ticks" / "footprint").glob("20??-??-??.csv") if p.stem < day]
    return max(days, default=None)


def _second(hm: str) -> int:
    return int(hm[:2]) * 3600 + int(hm[3:]) * 60


def opposite_block_end(entry_hm: str, call: bool, today: Sequence[SimpleNamespace], before: Sequence[SimpleNamespace] = ()) -> int | None:
    """The second of the day at which an opposite order block, born after the entry candle, is first complete."""
    candles = list(before) + list(today)
    entry = next((i for i in range(len(before), len(candles)) if _second(candles[i].hm) + 300 > _second(entry_hm)), None)
    if entry is None:
        return None
    for i in range(entry + 1, len(candles)):
        state = order_block.order_block_state(candles[:i + 1], "BEARISH" if call else "BULLISH")
        if state["state"] != "NONE" and i - state["age_bars"] > entry:
            return _second(candles[i].hm) + 300
    return None


def entry_confirmed(trade: Mapping[str, Any], root: Path = ROOT, since: str = SINCE) -> bool | None:
    """dx_ob_confirm: True when an order block in the trade's direction (bullish for a call, bearish for a put) stood at entry, judged on 5-minute candles of the
    previous day and today completed before the entry. None before `since` or without footprint data. Replay to 29 Dec: confirmed trades -Rs 315 each, others -Rs 670."""
    stamp = str(trade.get("entry_time") or "")
    day, symbol = stamp[:10], str(trade.get("symbol") or "")
    today = day_candles(day, root).get(symbol) if day >= since and len(stamp) >= 16 else None
    if not today:
        return None
    previous = previous_day(day, root)
    before = day_candles(previous, root).get(symbol, []) if previous else []
    done = before + [c for c in today if _second(c.hm) + 300 <= _second(stamp[11:16])]
    call = str(trade.get("option_type") or "").upper().startswith("C")
    return order_block.order_block_state(done, "BULLISH" if call else "BEARISH")["state"] != "NONE"


def tags(trade: Mapping[str, Any], ticks: Sequence[tuple[float, float, float]] | None, root: Path = ROOT, since: str = SINCE) -> dict[str, Any]:
    stamp = str(trade.get("entry_time") or "")
    day, symbol = stamp[:10], str(trade.get("symbol") or "")
    today = day_candles(day, root).get(symbol) if day >= since and ticks else None
    if not today:
        return {"dx_x_oppob": None}
    previous = previous_day(day, root)
    before = day_candles(previous, root).get(symbol, []) if previous else []
    cut = opposite_block_end(stamp[11:16], str(trade.get("option_type") or "").upper().startswith("C"), today, before)
    return {"dx_x_oppob": exit_pnl(trade, ticks, cut, since)}
