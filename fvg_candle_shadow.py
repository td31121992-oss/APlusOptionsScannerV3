"""Direction-aligned Chart Lab FVG and candle-pattern shadow tags.

These tags are calculated from recorded one-minute stock bars, resampled to
completed five-minute candles at the option entry time. They never affect an
entry or exit.
"""

from __future__ import annotations

import csv
import gzip
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

_RAW: dict[tuple[str, str], dict[str, dict[int, dict[str, float]]]] = {}
_FIVE: dict[tuple[str, str, str], list[dict[str, float]]] = {}


def _number(value: Any) -> float | None:
    try:
        result = float(value)
        return result if result == result else None
    except (TypeError, ValueError):
        return None


def _load_day(day: str, root: Path) -> dict[str, dict[int, dict[str, float]]]:
    key = (str(root), day)
    if key in _RAW:
        return _RAW[key]
    result: dict[str, dict[int, dict[str, float]]] = {}
    path = root / "data" / "breakout_engine" / "bars" / f"{day}.csv.gz"
    try:
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                symbol = str(row.get("sym") or "").upper()
                minute = _number(row.get("m"))
                if not symbol or minute is None or not minute.is_integer():
                    continue
                candle = {name: _number(row.get(name)) for name in ("o", "h", "l", "c", "v")}
                if any(value is None for value in candle.values()):
                    continue
                result.setdefault(symbol, {})[int(minute)] = {name: float(value) for name, value in candle.items() if value is not None}
    except (OSError, EOFError):
        return {}
    _RAW[key] = result
    return result


def _five_minute(day: str, symbol: str, root: Path) -> list[dict[str, float]]:
    key = (str(root), day, symbol)
    if key in _FIVE:
        return _FIVE[key]
    minutes = _load_day(day, root).get(symbol, {})
    result: list[dict[str, float]] = []
    for start in range(555, 930, 5):
        rows = [minutes.get(m) for m in range(start, start + 5)]
        if any(row is None for row in rows):
            continue
        candles = [row for row in rows if row is not None]
        result.append({
            "m": float(start),
            "o": candles[0]["o"],
            "h": max(row["h"] for row in candles),
            "l": min(row["l"] for row in candles),
            "c": candles[-1]["c"],
        })
    _FIVE[key] = result
    return result


def _pattern(candles: list[dict[str, float]], index: int) -> tuple[str, bool] | None:
    """Port of Chart Lab's smCandle(): label and bullish/bearish direction."""
    current, previous = candles[index], candles[index - 1]
    body = abs(current["c"] - current["o"])
    spread = current["h"] - current["l"]
    if spread <= 0:
        return None
    upper = current["h"] - max(current["c"], current["o"])
    lower = min(current["c"], current["o"]) - current["l"]
    body_ratio = body / spread
    green = current["c"] > current["o"]
    prior = candles[max(0, index - 10):index]
    average_body = sum(abs(row["c"] - row["o"]) for row in prior) / len(prior) if prior else 0.0
    fell = current["c"] < candles[max(0, index - 6)]["c"]

    if body_ratio >= 0.9 and body >= average_body:
        return "Marubozu", green
    if body_ratio >= 0.6 and body >= 1.8 * average_body:
        return ("Big green" if green else "Big red"), green
    if body_ratio <= 0.1:
        if lower >= 0.6 * spread and upper <= 0.1 * spread:
            return "Dragonfly doji", True
        if upper >= 0.6 * spread and lower <= 0.1 * spread:
            return "Gravestone doji", False
    if previous["c"] < previous["o"] and green and current["o"] <= previous["c"] and current["c"] >= previous["o"]:
        return "Engulf", True
    if previous["c"] > previous["o"] and not green and current["o"] >= previous["c"] and current["c"] <= previous["o"]:
        return "Engulf", False
    if body_ratio <= 0.1:
        return "Doji", fell
    if body_ratio <= 0.35:
        if lower >= 2 * body and upper <= 0.15 * spread:
            return ("Hammer" if fell else "Hanging man"), fell
        if upper >= 2 * body and lower <= 0.15 * spread:
            return ("Inv. hammer" if fell else "Shooting star"), fell
        if upper >= 0.3 * spread and lower >= 0.3 * spread:
            return "Spinning top", fell
    return None


def tags(trade: Mapping[str, Any], root: Path) -> dict[str, Any]:
    """Return completed-bar, trade-direction FVG and candle tags at entry."""
    entry = str(trade.get("entry_time") or "")
    day = entry[:10]
    try:
        moment = datetime.fromisoformat(entry)
        entry_minute = moment.hour * 60 + moment.minute
    except ValueError:
        return _empty()

    direction = str(trade.get("direction") or "").upper()
    if direction not in {"BULLISH", "BEARISH"}:
        direction = {"CE": "BULLISH", "PE": "BEARISH"}.get(str(trade.get("option_type") or "").upper(), "")
    if not day or not direction:
        return _empty()

    symbol = str(trade.get("symbol") or "").upper()
    if not _load_day(day, root).get(symbol):
        return _empty()
    candles = [bar for bar in _five_minute(day, symbol, root) if bar["m"] + 5 <= entry_minute]
    if not candles:
        return _empty()

    gaps: list[tuple[str, int, float, float]] = []
    for index in range(2, len(candles)):
        older, _, newer = candles[index - 2:index + 1]
        if newer["l"] > older["h"] and (newer["l"] - older["h"]) / newer["c"] >= 0.0004:
            gaps.append(("BULLISH", index - 1, older["h"], newer["l"]))
        elif newer["h"] < older["l"] and (older["l"] - newer["h"]) / newer["c"] >= 0.0004:
            gaps.append(("BEARISH", index - 1, newer["h"], older["l"]))

    open_gaps = []
    for gap in gaps:
        gap_direction, index, low, high = gap
        filled = any(
            row["l"] <= low if gap_direction == "BULLISH" else row["h"] >= high
            for row in candles[index + 1:]
        )
        if not filled:
            open_gaps.append(gap)
    # Match Chart Lab's visible set: the ten most recent open FVGs.
    open_gaps = open_gaps[-10:]
    directional_gaps = sum(1 for gap in open_gaps if gap[0] == direction)

    patterns: list[tuple[int, str]] = []
    for index in range(max(1, len(candles) - 3), len(candles)):
        found = _pattern(candles, index)
        if found and found[1] == (direction == "BULLISH"):
            patterns.append((index, found[0]))
    last_pattern = patterns[-1] if patterns else None
    pattern_time = None
    if last_pattern:
        close_minute = int(candles[last_pattern[0]]["m"]) + 5
        pattern_time = f"{close_minute // 60:02d}:{close_minute % 60:02d}"

    return {
        "dx_fvg_dir": direction,
        "dx_fvg_open_count": directional_gaps,
        "dx_candle_pattern": last_pattern[1] if last_pattern else None,
        "dx_candle_pattern_time": pattern_time,
        "dx_fvg_candle_confirm": bool(directional_gaps and last_pattern),
    }


def _empty() -> dict[str, Any]:
    return {
        "dx_fvg_dir": None,
        "dx_fvg_open_count": None,
        "dx_candle_pattern": None,
        "dx_candle_pattern_time": None,
        "dx_fvg_candle_confirm": None,
    }
