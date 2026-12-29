"""Candidates of each day (the trades taken and the ones rejected, with the reason) and their summary."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "data" / "breakout_engine"
FIELDS = ["day", "detector", "symbol", "side", "signal_time", "price", "strike", "status", "entry", "result_pct",
          "stop", "level", "vwap_pct", "rel_volume", "oi_chg_pct", "sector_pct", "market_pct"]


def save(day: str, rows: list[dict[str, Any]], folder: Path = FOLDER) -> Path:
    path = folder / "candidates" / f"{day}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        out = csv.DictWriter(handle, fieldnames=FIELDS)
        out.writeheader()
        out.writerows(rows)
    return path


def load(folder: Path = FOLDER) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for path in sorted((folder / "candidates").glob("*.csv")):
        with path.open(encoding="utf-8") as handle:
            rows += list(csv.DictReader(handle))
    return rows


def summary(rows: list[dict[str, str]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for name in ("EARLY", "CONFIRMED"):
        mine = [r for r in rows if r["detector"] == name]
        trades = [(r["day"], float(r["result_pct"])) for r in mine if r["status"] == "TRADED"]
        days: dict[str, float] = {}
        for day, value in trades:
            days[day] = days.get(day, 0.0) + value
        best = sorted(days, key=days.get, reverse=True)[:2]
        rest = [v for d, v in trades if d not in best]
        out[name] = {"candidates": len(mine), "trades": len(trades), "days": len(days), "days_up": sum(v > 0 for v in days.values()),
                     "average": sum(v for _, v in trades) / len(trades) if trades else None,
                     "won": 100 * sum(v > 0 for _, v in trades) / len(trades) if trades else None,
                     "without_two_best_days": sum(rest) / len(rest) if rest else None}
    return out
