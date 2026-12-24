"""Bounded, shadow-only option watches for stock signals held back by gates."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

_LOCK = threading.RLock()
DEFAULT_DAILY_CAP = 10


def _path(data_dir: Path, day: str) -> Path:
    return Path(data_dir) / "blocked_option_shadow" / day / "entries.json"


def _read(path: Path) -> list[dict[str, Any]]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return [dict(x) for x in raw if isinstance(x, Mapping)] if isinstance(raw, list) else []
    except (OSError, ValueError):
        return []


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="entries.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            json.dump(rows, handle, ensure_ascii=False, indent=2, default=str)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        try:
            if os.path.exists(temporary):
                os.unlink(temporary)
        except OSError:
            pass


def reserve(data_dir: Path, candidate: Mapping[str, Any], when: datetime, *, daily_cap: int = DEFAULT_DAILY_CAP) -> str | None:
    """Reserve one first blocked episode; duplicate symbol/side rows are ignored."""
    symbol = str(candidate.get("symbol") or "").strip().upper()
    direction = str(candidate.get("direction") or "").strip().upper()
    strategy = str(candidate.get("shadow_strategy") or "BLOCKED_GATE")
    blocker = str(candidate.get("paper_trade_status") or "HELD_BACK")
    if not symbol or direction not in ("BULLISH", "BEARISH"):
        return None
    day = when.date().isoformat()
    path = _path(data_dir, day)
    key = f"{day}|{strategy}|{symbol}|{direction}"
    with _LOCK:
        rows = _read(path)
        strategy_rows = [r for r in rows if str(r.get("strategy") or "BLOCKED_GATE") == strategy]
        if any(r.get("key") == key for r in rows) or len(strategy_rows) >= max(0, int(daily_cap)):
            return None
        rows.append({
            "key": key, "day": day, "symbol": symbol, "direction": direction,
            "strategy": strategy, "blocker": blocker,
            "signal_time": str(candidate.get("signal_time") or when.isoformat(timespec="seconds")),
            "signal_price": candidate.get("ltp"),
            "move_from_open_pct": candidate.get("move_from_0915_open_percent"),
            "relative_volume": candidate.get("relative_volume"),
            "relative_volume_15m": candidate.get("recent_relative_volume_15m"),
            "trade_quality": candidate.get("trade_quality_score"),
            "movement_capture": candidate.get("movement_capture_score"),
            "candle_context": candidate.get("shadow_candle_context") or {},
            "status": "PENDING_OPTION_CHAIN",
        })
        _write(path, rows)
    return key


def update(data_dir: Path, day: str, key: str, values: Mapping[str, Any]) -> bool:
    path = _path(data_dir, day)
    with _LOCK:
        rows = _read(path)
        for row in rows:
            if row.get("key") == key:
                row.update(dict(values))
                _write(path, rows)
                return True
    return False


def watch_contracts(data_dir: Path, day: str) -> dict[str, dict[str, str]]:
    """Return selected shadow contracts for the existing option tick recorder."""
    out: dict[str, dict[str, str]] = {}
    for row in _read(_path(Path(data_dir), day)):
        sid = str(row.get("option_security_id") or "").strip()
        if sid and row.get("status") == "SELECTED":
            out[sid] = {"symbol": str(row.get("symbol") or "UNKNOWN"),
                        "option_type": str(row.get("option_type") or ""),
                        "strike": str(row.get("strike") or ""), "source": "BLOCKED_SHADOW"}
    return out
