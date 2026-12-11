# Delta / Gamma Flip Shadow Research

**Status: isolated research only. No production integration.**

This folder contains a Black-Scholes Greek calculator, a research-only gamma-exposure zero-crossing estimator, and a read-only local-data audit. It does not modify scanner selection, entry quality, the paper-trade journal, dashboards, scheduled tasks, or orders.

## What is and is not available

- APlus option-chain snapshots contain spot, strike, CE/PE, IV and open interest.
- Delta and gamma can be model-estimated with spot, strike, IV, time to expiry, and an explicit risk-free-rate assumption.
- A dealer gamma-flip estimate requires signed dealer positioning. Open interest does **not** identify whether dealers are long or short each option.
- The calculator returns UNAVAILABLE unless each contract supplies an explicit dealer_position_sign (+1 long / -1 short). It does not infer dealer inventory.
- The exposure is an assumption-dependent proxy, not a verified exchange metric or a standalone trade signal.
- Runtime files are ignored by Git via .gitignore (data/ and logs). They can exist in the local project even though the GitHub source tree does not contain them.

## Read-only data preflight

Run this from the repository root:

~~~powershell
.\.venv\Scripts\python.exe .\research\delta-gamma-flip-shadow\shadow_data_audit.py --root .
~~~

The audit:
1. Inventories paper-trade CSV/JSON ledgers and checks blank/duplicate IDs.
2. Compares paper_trade_history.csv with paper_trade_history.json only when they are in the **same directory**. Archived audit folders are checked internally and never compared with the current ledger.
3. Reconciles recognizable dashboard/history exports (for example dashboard_trade_history.csv or trade_history_export.csv) against the current authoritative history ledger. If none is found, it reports NOT_FOUND and replay readiness remains false.
4. Reports option-chain snapshot coverage by date and symbol.
5. Aligns every current-history trade to the nearest same-symbol snapshot at or before its timestamp. Future snapshots are never used. The default maximum snapshot age is 180 seconds; change it only with a justified interval using --max-snapshot-age-seconds.
6. Reads recognized trade timestamp fields first. If absent, it reports timestamp and symbol parsed from IDs shaped like PT-YYYYMMDD-HHMMSS-SYMBOL-HASH as diagnostic fallbacks. ID-derived times do not qualify for replay readiness until an explicit trade timestamp field is available. Naive timestamps are interpreted as Asia/Kolkata local time.

An optional report can be written with --output data/reports/aplus_shadow_preflight.json. The audit never edits source ledgers or dashboard exports.

A green readiness flag requires a clean current history CSV/JSON pair, a matching dashboard/history export, and timestamp-aligned snapshots for every current-history row. This is a data-coverage gate only, not a profitability backtest or proof of dealer positioning.

## Expected local sources

- data/reports/paper_trade_history.csv
- data/reports/paper_trade_history.json
- A dashboard/history export such as dashboard_trade_history.csv or trade_history_export.csv
- data/reports/paper_trades.csv
- data/reports/paper_trades_latest.json
- data/options_intelligence/YYYY-MM-DD/option_chain_snapshots.jsonl
- data/signal_snapshots/

## Validation plan

1. Run the isolated unit tests in the project Python environment.
2. Run the local data preflight.
3. Confirm complete current-day ledger IDs/counts against dashboard/history.
4. Confirm option-chain snapshots cover decision/entry timestamps under the configured age rule.
5. Replay the same complete symbol/date sample for baseline and shadow variants.
6. Report sample size, missing-data rate, false breaks, missed winners, MFE/MAE, and option-premium outcomes separately.
7. Do not enable ENFORCE or change live logic based on this research branch alone.

## Running tests

~~~powershell
.\.venv\Scripts\python.exe -m unittest -v research\delta-gamma-flip-shadow\test_delta_gamma_flip_shadow.py research\delta-gamma-flip-shadow\test_shadow_data_audit.py
~~~
