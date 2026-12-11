"""Offline, read-only normalizer for existing APlus Options Intelligence snapshots.

This module deliberately does not import application config, broker clients, or
trading code. It consumes existing option_chain_rows.csv files and the Dhan
instrument-master CSV, then writes independent research artifacts.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import tempfile
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
SOURCE_FIELDS = (
    "captured_at", "symbol", "underlying_security_id", "expiry", "spot",
    "strike", "side", "option_security_id", "ltp", "average_price",
    "oi", "previous_oi", "oi_change", "volume", "previous_volume", "iv",
    "delta", "gamma", "theta", "vega", "bid", "bid_qty", "ask",
    "ask_qty", "previous_close",
)
OUTPUT_FIELDS = (
    "underlying", "underlying_security_id", "instrument_key", "trading_symbol",
    "expiry", "strike", "option_type", "lot_size", "tick_size",
    "snapshot_ts_utc", "snapshot_ts_source", "source", "source_version",
    "spot", "ltp", "average_price", "bid", "ask", "bid_qty", "ask_qty",
    "volume", "oi", "previous_oi", "oi_change", "oi_change_method",
    "iv", "delta", "gamma", "theta", "vega", "previous_close",
    "field_quality", "missing_fields", "research_only", "authorizes_trade",
)


class AdapterError(RuntimeError):
    """Raised when an input cannot be normalized without guessing."""


def _clean(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return "" if text.casefold() in {"none", "nan", "nat"} else text


def _number(value: Any) -> int | float | None:
    text = _clean(value)
    if not text:
        return None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return int(number) if number.is_integer() else number


def _expiry(value: Any) -> str:
    text = _clean(value)
    if not text:
        return ""
    for candidate in (text, text[:10]):
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
            try:
                return datetime.strptime(candidate, fmt).date().isoformat()
            except ValueError:
                pass
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return ""


def _side(value: Any) -> str:
    text = _clean(value).upper()
    return {"CE": "CE", "CALL": "CE", "C": "CE", "PE": "PE", "PUT": "PE", "P": "PE"}.get(text, "")


def _timestamp(value: Any) -> tuple[str, str]:
    text = _clean(value)
    if not text:
        raise AdapterError("captured_at is missing")
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AdapterError(f"captured_at is invalid: {text}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise AdapterError(f"captured_at must include a timezone offset: {text}")
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z"), text


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_instrument_master(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        raise AdapterError(f"instrument master not found: {path}")
    contracts: dict[str, dict[str, Any]] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {
            "EXCH_ID", "SEGMENT", "SECURITY_ID", "INSTRUMENT",
            "UNDERLYING_SECURITY_ID", "UNDERLYING_SYMBOL", "SYMBOL_NAME",
            "SM_EXPIRY_DATE", "STRIKE_PRICE", "OPTION_TYPE", "LOT_SIZE", "TICK_SIZE",
        }
        missing = sorted(required - set(reader.fieldnames or []))
        if missing:
            raise AdapterError(f"instrument master missing required columns: {missing}")
        for row in reader:
            security_id = _clean(row.get("SECURITY_ID"))
            if not security_id:
                continue
            # Keep NSE stock-option contracts only; don't silently mix indices or other exchanges.
            if _clean(row.get("EXCH_ID")).upper() != "NSE" or _clean(row.get("SEGMENT")).upper() != "D":
                continue
            if not _clean(row.get("INSTRUMENT")).upper().startswith("OPT"):
                continue
            expiry = _expiry(row.get("SM_EXPIRY_DATE"))
            strike = _number(row.get("STRIKE_PRICE"))
            side = _side(row.get("OPTION_TYPE"))
            lot = _number(row.get("LOT_SIZE"))
            tick_raw = _number(row.get("TICK_SIZE"))
            # Existing APlus instrument loader documents Dhan TICK_SIZE in paise.
            tick = (float(tick_raw) / 100.0) if tick_raw is not None else None
            if not expiry or strike is None or strike <= 0 or not side or not isinstance(lot, int) or lot <= 0 or tick is None or tick <= 0:
                continue
            if security_id in contracts:
                raise AdapterError(f"duplicate instrument-master SECURITY_ID: {security_id}")
            contracts[security_id] = {
                "instrument_key": security_id,
                "underlying_security_id": _clean(row.get("UNDERLYING_SECURITY_ID")),
                "underlying": _clean(row.get("UNDERLYING_SYMBOL")).upper(),
                "trading_symbol": _clean(row.get("SYMBOL_NAME")),
                "expiry": expiry,
                "strike": float(strike),
                "option_type": side,
                "lot_size": lot,
                "tick_size": tick,
            }
    if not contracts:
        raise AdapterError("instrument master contained no valid NSE stock-option contracts")
    return contracts


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def normalize_row(source: dict[str, Any], contracts: dict[str, dict[str, Any]]) -> dict[str, Any]:
    for field in SOURCE_FIELDS:
        if field not in source:
            raise AdapterError(f"source row missing column: {field}")
    contract_id = _clean(source.get("option_security_id"))
    if not contract_id:
        raise AdapterError("option_security_id is missing; exact instrument-master mapping required")
    contract = contracts.get(contract_id)
    if contract is None:
        raise AdapterError(f"option_security_id not found in instrument master: {contract_id}")
    symbol = _clean(source.get("symbol")).upper()
    expiry = _expiry(source.get("expiry"))
    strike = _number(source.get("strike"))
    side = _side(source.get("side"))
    underlying_id = _clean(source.get("underlying_security_id"))
    if not symbol or not expiry or strike is None or not side or not underlying_id:
        raise AdapterError("source contract identity fields are incomplete")
    checks = {
        "underlying": symbol == contract["underlying"],
        "underlying_security_id": underlying_id == contract["underlying_security_id"],
        "expiry": expiry == contract["expiry"],
        "strike": math.isclose(float(strike), contract["strike"], rel_tol=0, abs_tol=1e-6),
        "option_type": side == contract["option_type"],
    }
    mismatches = [key for key, ok in checks.items() if not ok]
    if mismatches:
        raise AdapterError(f"source/instrument-master contract mismatch for {contract_id}: {mismatches}")
    ts_utc, ts_source = _timestamp(source.get("captured_at"))
    row: dict[str, Any] = {
        **contract,
        "snapshot_ts_utc": ts_utc,
        "snapshot_ts_source": ts_source,
        "source": "APlus Options Intelligence Data Layer",
        "source_version": "schema_version=1;existing_normalized_csv",
        "spot": _number(source.get("spot")),
        "ltp": _number(source.get("ltp")),
        "average_price": _number(source.get("average_price")),
        "bid": _number(source.get("bid")),
        "ask": _number(source.get("ask")),
        "bid_qty": _number(source.get("bid_qty")),
        "ask_qty": _number(source.get("ask_qty")),
        "volume": _number(source.get("volume")),
        "oi": _number(source.get("oi")),
        "previous_oi": _number(source.get("previous_oi")),
        "oi_change": _number(source.get("oi_change")),
        "oi_change_method": "source_previous_oi_method_unspecified" if _number(source.get("previous_oi")) is not None else "unavailable",
        "iv": _number(source.get("iv")),
        "delta": _number(source.get("delta")),
        "gamma": _number(source.get("gamma")),
        "theta": _number(source.get("theta")),
        "vega": _number(source.get("vega")),
        "previous_close": _number(source.get("previous_close")),
        "research_only": True,
        "authorizes_trade": False,
    }
    missing = [name for name in ("spot", "ltp", "bid", "ask", "volume", "oi", "iv", "delta", "gamma", "theta", "vega") if row.get(name) is None]
    quality = "COMPLETE" if not missing else "PARTIAL"
    if row["bid"] is not None and row["ask"] is not None and row["bid"] > row["ask"]:
        quality = "INVALID_BID_ASK"
        missing.append("bid_ask_crossed")
    if row["ltp"] is not None and row["ltp"] <= 0:
        quality = "INVALID_PRICE"
        missing.append("ltp_non_positive")
    row["field_quality"] = quality
    row["missing_fields"] = missing
    return row


def run(input_root: Path, instrument_master: Path, output_dir: Path) -> dict[str, Any]:
    if not input_root.is_dir():
        raise AdapterError(f"input root not found: {input_root}")
    if output_dir.resolve() == input_root.resolve() or input_root.resolve() in output_dir.resolve().parents:
        raise AdapterError("output directory must be outside the source input tree")
    contracts = load_instrument_master(instrument_master)
    source_files = sorted(input_root.glob("**/option_chain_rows.csv"))
    if not source_files:
        raise AdapterError(f"no option_chain_rows.csv files found beneath {input_root}")
    normalized: list[dict[str, Any]] = []
    rejected: list[dict[str, str]] = []
    source_rows = 0
    seen: set[tuple[str, str]] = set()
    input_manifest = []
    for path in source_files:
        input_manifest.append({"path": str(path), "sha256": _sha256(path), "bytes": path.stat().st_size})
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            missing_cols = sorted(set(SOURCE_FIELDS) - set(reader.fieldnames or []))
            if missing_cols:
                rejected.append({"file": str(path), "row": "header", "reason": f"missing columns: {missing_cols}"})
                continue
            for line_number, source in enumerate(reader, start=2):
                source_rows += 1
                try:
                    row = normalize_row(source, contracts)
                    key = (row["instrument_key"], row["snapshot_ts_utc"])
                    if key in seen:
                        raise AdapterError(f"duplicate contract/timestamp row: {key}")
                    seen.add(key)
                    normalized.append(row)
                except AdapterError as exc:
                    rejected.append({"file": str(path), "row": str(line_number), "reason": str(exc)})
    normalized.sort(key=lambda row: (row["snapshot_ts_utc"], row["underlying"], row["expiry"], row["strike"], row["option_type"]))
    output_dir.mkdir(parents=True, exist_ok=True)
    jsonl = "".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in normalized)
    _atomic_write(output_dir / "normalized_option_chain.jsonl", jsonl)
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=OUTPUT_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for row in normalized:
        writer.writerow({**row, "missing_fields": json.dumps(row["missing_fields"], separators=(",", ":"))})
    _atomic_write(output_dir / "normalized_option_chain.csv", buffer.getvalue())
    quality_counts = Counter(row["field_quality"] for row in normalized)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "adapter": "APlus MWS-Inspired Option Chain Adapter",
        "research_only": True,
        "authorizes_trade": False,
        "read_only_inputs": True,
        "source_root": str(input_root),
        "instrument_master": {"path": str(instrument_master), "sha256": _sha256(instrument_master)},
        "source_files": input_manifest,
        "source_rows": source_rows,
        "normalized_rows": len(normalized),
        "rejected_rows": len(rejected),
        "quality_counts": dict(quality_counts),
        "rejections": rejected,
        "duplicate_policy": "reject duplicate instrument_key + snapshot_ts_utc; first valid row retained",
        "oi_change_method_note": "Source previous_oi semantics are not inferred; verify the collector/provider baseline before interpreting.",
        "lot_size_source": "Dhan detailed instrument master LOT_SIZE",
        "tick_size_source": "Dhan detailed instrument master TICK_SIZE converted from paise to rupees, matching core/instrument_loader.py",
    }
    _atomic_write(output_dir / "manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Normalize existing APlus option-chain snapshots for isolated shadow research.")
    parser.add_argument("--input-root", type=Path, default=Path("data/options_intelligence"))
    parser.add_argument("--instrument-master", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("data/mws_inspired_shadow/normalized_option_chain"))
    args = parser.parse_args()
    try:
        result = run(args.input_root, args.instrument_master, args.output_dir)
    except AdapterError as exc:
        parser.error(str(exc))
    print(json.dumps({key: result[key] for key in ("source_rows", "normalized_rows", "rejected_rows", "quality_counts")}, indent=2))
    return 0 if result["normalized_rows"] > 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
