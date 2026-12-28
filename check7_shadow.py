"""Shadow tag "6 of 7" (records only; no trade is changed).

The user's entry checklist, registered 28 Dec 2026 and judged on trades from 29 Dec: 1 Nifty same way (from its open), 2 sector peers same way (from open),
3 futures OI up on the day, 4 past the opening range AND yesterday's level, 5 option volume / stock volume 1+, 6 relative volume 1.5x+, 7 2%+ room to the OI wall.
dx_check6_block is True when fewer than 6 are true, False when 6 or 7 are, None when any item is unknown.
Before registration (29 Oct - 28 Dec, 837 trades): 6+ averaged -Rs 7 a trade against -394 for all; first half positive, second half negative.
"""

from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parent
NEEDED = 6


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number


@lru_cache(maxsize=1)
def _sectors(root: str) -> dict[str, str]:
    path = Path(root) / "data" / "reference" / "fno_sector_map.csv"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {row["symbol"]: row["sector"] for row in csv.DictReader(handle) if row.get("sector")}


@lru_cache(maxsize=80)
def _moves(root: str, day: str) -> Any:
    """minute x symbol table of % from the open, or None."""
    path = Path(root) / "data" / "chart_history" / day / "market_watch_1m.csv"
    if not path.exists():
        return None
    import pandas as pd

    rows = pd.read_csv(path, usecols=["minute", "symbol", "from_open_pct"], encoding="utf-8-sig", on_bad_lines="skip")
    return rows.drop_duplicates(["minute", "symbol"], keep="last").pivot(index="minute", columns="symbol", values="from_open_pct").sort_index().ffill()


@lru_cache(maxsize=80)
def _passed(root: str, day: str) -> dict[tuple[str, str], list[tuple[str, float | None]]]:
    path = Path(root) / "data" / "signal_snapshots" / f"{day}.csv"
    out: dict[tuple[str, str], list[tuple[str, float | None]]] = {}
    if not path.exists():
        return out
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("status") == "PASSED_ALL_GATES":
                out.setdefault((row.get("symbol"), row.get("direction")), []).append((row.get("time") or "", _num(row.get("rel_volume"))))
    return out


def items(trade: Mapping[str, Any], root: Path = ROOT) -> list[bool | None]:
    """The seven answers in the order of the module docstring."""
    entry = str(trade.get("entry_time") or "")
    day, minute, symbol = entry[:10], entry[11:16], str(trade.get("symbol") or "")
    side = 1 if trade.get("option_type") == "CE" else -1
    nifty = _num(trade.get("rule_nifty_pct_open"))
    sector = None
    table, sectors = _moves(str(root), day), _sectors(str(root))
    if table is not None and sectors.get(symbol):
        upto = table[table.index <= minute]
        peers = [name for name in table.columns if name != symbol and sectors.get(name) == sectors[symbol]]
        if len(upto) and len(peers) >= 3:
            sector = bool(upto.iloc[-1][peers].median() * side > 0)
    oi = _num(trade.get("fut_oi_chg_day_pct"))
    opening, yesterday = _num(trade.get("kl_orh_dist_pct")), _num(trade.get("kl_pdh_dist_pct"))
    active = _num(trade.get("oc_os_ratio"))
    seen = [volume for when, volume in _passed(str(root), day).get((symbol, str(trade.get("direction") or "")), []) if when <= entry]
    room = _num(trade.get("oc_room_pct"))
    return [
        None if nifty is None else nifty * side > 0,
        sector,
        None if oi is None else oi > 0,
        None if opening is None or yesterday is None else opening > 0 and yesterday > 0,
        None if active is None else active >= 1,
        None if not seen or seen[-1] is None else seen[-1] >= 1.5,
        None if room is None else room >= 2,
    ]


def tags(trade: Mapping[str, Any], root: Path = ROOT) -> dict[str, Any]:
    answers = items(trade, root)
    if any(answer is None for answer in answers):
        return {"dx_check7_count": None, "dx_check6_block": None}
    count = sum(bool(answer) for answer in answers)
    return {"dx_check7_count": count, "dx_check6_block": count < NEEDED}
