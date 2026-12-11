#!/usr/bin/env python3
"""Read-only ledger reconciliation and option-chain timestamp coverage audit."""
from __future__ import annotations

import argparse
import csv
import json
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
ID_RE = re.compile(r"^PT-(\d{8})-(\d{6})-(.+)-([A-Fa-f0-9]{6})$")
ID_FIELDS = ("paper_trade_id", "trade_id", "id")
TIME_FIELDS = ("decision_timestamp", "signal_timestamp", "entry_timestamp",
               "trade_timestamp", "created_at", "timestamp", "entry_time",
               "datetime", "date_time")
SYMBOL_FIELDS = ("symbol", "underlying_symbol", "stock_symbol", "underlying", "tradingsymbol")
CSV_NAMES = {"paper_trade_history.csv", "paper_trades.csv"}
JSON_NAMES = {"paper_trade_history.json", "paper_trades_latest.json", "paper_trade_journal.json"}
SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules"}


def first(row: dict[str, Any], fields) -> str:
    for key in fields:
        value = row.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def parse_time(value: Any) -> datetime | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=IST)
        except (OverflowError, OSError, ValueError):
            return None
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return dt.replace(tzinfo=IST) if dt.tzinfo is None else dt


def id_parts(trade_id: str):
    match = ID_RE.match(trade_id)
    if not match:
        return None, ""
    try:
        dt = datetime.strptime(match.group(1) + match.group(2), "%Y%m%d%H%M%S").replace(tzinfo=IST)
    except ValueError:
        return None, ""
    return dt, match.group(3).upper()


def trade_keys(row):
    trade_id = first(row, ID_FIELDS)
    time_key = next((k for k in TIME_FIELDS if parse_time(row.get(k)) is not None), "")
    stamp = parse_time(row.get(time_key)) if time_key else None
    symbol = first(row, SYMBOL_FIELDS).upper()
    id_stamp, id_symbol = id_parts(trade_id)
    return stamp or id_stamp, symbol or id_symbol, (
        time_key or ("trade_id_encoded_time" if id_stamp else ""),
        "row_field" if symbol else "trade_id_encoded_symbol" if id_symbol else "",
    ), trade_id


def read_rows(path: Path):
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            return [dict(row) for row in csv.DictReader(f)]
    obj = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(obj, list):
        values = obj
    elif isinstance(obj, dict):
        values = next((obj[k] for k in ("paper_trades", "trades", "items", "journal")
                       if isinstance(obj.get(k), list)), None)
        if values is None and all(isinstance(v, dict) for v in obj.values()):
            values = list(obj.values())
        if values is None:
            raise ValueError("JSON object has no recognized trade list")
    else:
        raise ValueError("JSON root must be a list or object")
    return [dict(x) for x in values if isinstance(x, dict)]


def discover(root: Path):
    found = {k: [] for k in ("csv", "json", "snapshots", "signals", "dashboard")}
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        try:
            parts = path.relative_to(root).parts[:-1]
        except ValueError:
            continue
        if any(p in SKIP_DIRS or p.startswith("backup_") for p in parts):
            continue
        name, stem = path.name.lower(), path.stem.lower()
        if name in CSV_NAMES:
            found["csv"].append(path)
        elif name in JSON_NAMES:
            found["json"].append(path)
        elif name == "option_chain_snapshots.jsonl":
            found["snapshots"].append(path)
        elif path.suffix.lower() in {".csv", ".json"} and (
            ("dashboard" in stem and ("trade" in stem or "history" in stem))
            or "trade_history_export" in stem or "history_export" in stem
        ):
            found["dashboard"].append(path)
        elif name.endswith(".csv") and (path.parent.name == "signal_snapshots" or name.startswith("chain_")):
            found["signals"].append(path)
    for values in found.values():
        values.sort(key=lambda p: str(p).lower())
    return found


def summarize(path, rows):
    ids = [first(r, ID_FIELDS) for r in rows]
    valid = [x for x in ids if x]
    statuses = Counter((first(r, ("status", "position_lifecycle_status", "position_status")) or "UNKNOWN").upper() for r in rows)
    return {"path": str(path), "rows": len(rows), "blank_ids": len(ids)-len(valid),
            "duplicate_ids": len(valid)-len(set(valid)), "id_set": set(valid),
            "status_counts": dict(sorted(statuses.items()))}


def compare(a, b, scope):
    return {"scope": scope, "left": a["path"], "right": b["path"],
            "ids_match": a["id_set"] == b["id_set"], "count_match": a["rows"] == b["rows"],
            "left_only_ids": sorted(a["id_set"]-b["id_set"])[:25],
            "right_only_ids": sorted(b["id_set"]-a["id_set"])[:25]}


def snapshot_index(paths):
    index, dates, symbols = defaultdict(list), set(), set()
    valid, missing, errors = 0, 0, []
    for path in paths:
        try:
            with path.open("r", encoding="utf-8-sig") as f:
                for n, line in enumerate(f, 1):
                    if not line.strip():
                        continue
                    try:
                        item = json.loads(line)
                    except json.JSONDecodeError as exc:
                        errors.append(f"{path}:{n}: invalid JSON ({exc.msg})")
                        continue
                    if not isinstance(item, dict):
                        errors.append(f"{path}:{n}: record is not an object")
                        continue
                    valid += 1
                    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
                    stamp = parse_time(meta.get("captured_at") or item.get("captured_at"))
                    symbol = str(meta.get("symbol") or item.get("symbol") or "").strip().upper()
                    if stamp:
                        dates.add(stamp.date().isoformat())
                    if symbol:
                        symbols.add(symbol)
                    if stamp is None or not symbol:
                        missing += 1
                    else:
                        index[symbol].append(stamp)
        except Exception as exc:
            errors.append(f"{path}: {type(exc).__name__}: {exc}")
    for values in index.values():
        values.sort()
    return index, valid, errors, missing, dates, symbols


def align(rows, index, max_age):
    aligned, no_time, no_symbol, no_prior = 0, 0, 0, 0
    id_time_fallbacks = 0
    time_sources, symbol_sources, examples = Counter(), Counter(), []
    for row in rows:
        stamp, symbol, sources, trade_id = trade_keys(row)
        if stamp is None:
            no_time += 1
            reason = "missing_recognized_trade_timestamp"
        elif not symbol:
            no_symbol += 1
            reason = "missing_underlying_symbol"
        else:
            time_sources[sources[0]] += 1
            symbol_sources[sources[1]] += 1
            if sources[0] == "trade_id_encoded_time":
                id_time_fallbacks += 1
            values = index.get(symbol, [])
            pos = bisect_right(values, stamp) - 1
            age = (stamp - values[pos]).total_seconds() if pos >= 0 else None
            if age is not None and 0 <= age <= max_age:
                aligned += 1
                continue
            no_prior += 1
            reason = "no_same_symbol_snapshot_at_or_before_trade_time" if age is None else f"prior_snapshot_age_{int(age)}s_exceeds_{max_age}s"
        if len(examples) < 25:
            examples.append({"trade_id": trade_id, "reason": reason})
    total = len(rows)
    return {"status": "ALIGNED" if total and aligned == total else "INCOMPLETE",
            "trade_rows": total, "aligned_trade_rows": aligned, "unmatched_trade_rows": total-aligned,
            "coverage_percent": round(100*aligned/total, 2) if total else 0.0,
            "max_snapshot_age_seconds": max_age,
            "rule": "same symbol; nearest snapshot at or before trade timestamp; future snapshots are excluded",
            "timestamp_sources": dict(time_sources), "symbol_sources": dict(symbol_sources),
            "explicit_timestamp_rows": sum(v for k, v in time_sources.items() if k != "trade_id_encoded_time"),
            "id_timestamp_fallback_rows": id_time_fallbacks,
            "all_timestamps_explicit": total > 0 and no_time == 0 and id_time_fallbacks == 0,
            "missing_trade_timestamp_rows": no_time, "missing_symbol_rows": no_symbol,
            "without_qualifying_prior_snapshot_rows": no_prior, "unmatched_examples": examples}


def audit(root: Path, max_snapshot_age_seconds=180):
    root = root.resolve()
    found = discover(root)
    reports, rows_by_path, errors = [], {}, []
    for path in found["csv"] + found["json"]:
        try:
            rows = read_rows(path)
            rows_by_path[str(path)] = rows
            reports.append(summarize(path, rows))
        except Exception as exc:
            errors.append(f"{path}: {type(exc).__name__}: {exc}")

    histories = [r for r in reports if Path(r["path"]).name.lower() in
                 {"paper_trade_history.csv", "paper_trade_history.json"}]
    by_dir = defaultdict(dict)
    for r in histories:
        by_dir[str(Path(r["path"]).parent)][Path(r["path"]).suffix.lower()] = r
    checks = []
    current_dir = root / "data" / "reports"
    for folder, formats in sorted(by_dir.items()):
        if ".csv" in formats and ".json" in formats:
            scope = "current_data_reports_pair" if Path(folder) == current_dir else "archive_pair"
            checks.append(compare(formats[".csv"], formats[".json"], scope))

    current_csv, current_json = current_dir/"paper_trade_history.csv", current_dir/"paper_trade_history.json"
    csv_report = next((r for r in histories if Path(r["path"]) == current_csv), None)
    json_report = next((r for r in histories if Path(r["path"]) == current_json), None)
    current_check = next((x for x in checks if x["scope"] == "current_data_reports_pair"), None)
    pair_ok = bool(csv_report and json_report and current_check and current_check["ids_match"] and current_check["count_match"])
    current_reports = [r for r in reports if Path(r["path"]).parent == current_dir]
    current_rows_ok = bool(current_reports) and all(r["blank_ids"] == 0 and r["duplicate_ids"] == 0 for r in current_reports)
    current_errors = [e for e in errors if str(current_dir) in e]
    ledger_ok = pair_ok and current_rows_ok and not current_errors

    dashboard_reports, dashboard_errors = [], []
    for path in found["dashboard"]:
        try:
            dashboard_reports.append(summarize(path, read_rows(path)))
        except Exception as exc:
            dashboard_errors.append(f"{path}: {type(exc).__name__}: {exc}")
    canonical = csv_report or json_report
    dashboard_checks = [compare(canonical, r, "current_vs_dashboard_export")
                        for r in dashboard_reports] if canonical else []
    dashboard_ok = bool(dashboard_checks) and not dashboard_errors and all(
        x["ids_match"] and x["count_match"] for x in dashboard_checks)

    index, snapshot_count, snapshot_errors, snapshot_missing, dates, symbols = snapshot_index(found["snapshots"])
    canonical_path = str(current_csv if str(current_csv) in rows_by_path else current_json)
    current_rows = rows_by_path.get(canonical_path, [])
    alignment = align(current_rows, index, max_snapshot_age_seconds)
    ready = (ledger_ok and dashboard_ok and alignment["status"] == "ALIGNED"
             and alignment["all_timestamps_explicit"] and snapshot_count > 0 and not snapshot_errors)

    return {
        "root": str(root),
        "files": {"csv_ledgers": [str(p) for p in found["csv"]],
                  "json_ledgers": [str(p) for p in found["json"]],
                  "option_chain_snapshot_files": [str(p) for p in found["snapshots"]],
                  "signal_snapshot_csv_files": [str(p) for p in found["signals"]],
                  "dashboard_history_exports": [str(p) for p in found["dashboard"]]},
        "ledgers": [{k:v for k,v in r.items() if k != "id_set"} for r in reports],
        "history_reconciliation": checks,
        "current_history_pair": {"csv_found": bool(csv_report), "json_found": bool(json_report),
                                 "ids_match": current_check["ids_match"] if current_check else False,
                                 "count_match": current_check["count_match"] if current_check else False,
                                 "archives_compared_independently": True},
        "dashboard_history_reconciliation": dashboard_checks,
        "dashboard_history_export_status": "INVALID" if dashboard_errors else (
            "MATCHED" if dashboard_ok else "MISMATCH" if dashboard_checks else "NOT_FOUND"),
        "dashboard_history_export_errors": dashboard_errors,
        "ledger_integrity_ok": ledger_ok,
        "snapshot_coverage": {"files": len(found["snapshots"]), "valid_records": snapshot_count,
                              "dates": sorted(dates), "symbols": sorted(symbols),
                              "records_missing_timestamp_or_symbol": snapshot_missing,
                              "errors": snapshot_errors},
        "timestamp_alignment": alignment, "errors": errors,
        "ready_for_strategy_replay": ready,
        "notes": [
            "Read-only inventory and coverage audit; not a profitability backtest.",
            "Archived history CSV/JSON pairs are compared only within their own folder, never against the current ledger.",
            "Current paper_trade_history.csv and .json must match by ID set and row count.",
            "A recognizable dashboard/history export must be present and match the current ledger before replay readiness is true.",
            "Every current-history trade must have a same-symbol snapshot at or before its timestamp, no more than the configured age.",
            "Recognized timestamp fields are required for replay readiness; PT-YYYYMMDD-HHMMSS-SYMBOL-HASH IDs provide diagnostic fallback time/symbol only.",
            "Naive timestamps and ID-encoded times are interpreted as Asia/Kolkata local time.",
            "Option-chain OI alone does not establish dealer positioning or dealer gamma sign."
        ]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--max-snapshot-age-seconds", type=int, default=180)
    args = parser.parse_args()
    if args.max_snapshot_age_seconds < 0:
        parser.error("--max-snapshot-age-seconds must be non-negative")
    result = audit(args.root, args.max_snapshot_age_seconds)
    rendered = json.dumps(result, indent=2, ensure_ascii=False)
    print(rendered)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    return 0 if not result["errors"] and not result["snapshot_coverage"]["errors"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
