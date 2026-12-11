# APlus Combined Shadow Validation Suite

## Purpose

This branch consolidates isolated research components for GEX, delta/gamma flip, and 3-minute breakout/breakdown into one reviewable shadow-validation package. It does not change the production scanner, existing entry gates, paper-trade journal, broker adapters, or order execution.

## Safety contract

- All new research outputs are non-authorizing.
- No broker order, live position, or paper-trade journal is created or modified by these research components.
- GEX scenario signs (CE positive / PE negative) are a declared research convention, not observed dealer inventory.
- OI-change GEX is a proxy only; OI change cannot distinguish opening from closing trades or aggressor side.
- A dealer-signed gamma-flip estimate remains unavailable unless explicit dealer position signs are supplied. Do not infer them from OI.
- Breakout replay measures underlying OHLCV MFE/MAE and fixed-horizon movement, not option premium returns or net P&L.
- No strategy change is justified until the complete current paper-trade ledger is reconciled against dashboard/history and timestamp-aligned option-chain snapshots.

## Components

1. gamma_exposure/gex_calculator.py: multi-expiry GEX snapshot, strike/expiry exposure, call/put walls, OI-change proxy and model-based flip estimate.
2. gamma_exposure/gex_shadow_runner.py: read-only batch runner for saved normalized option-chain CSVs; lot sizes must come from the instrument master.
3. research/delta-gamma-flip-shadow/: Black-Scholes delta/gamma, a fail-closed dealer-signed gamma-flip estimator, and local ledger/snapshot preflight.
4. breakout_breakdown_shadow.py: 3-minute aggregation, same-time-slot relative volume, breakout/breakdown classification and forward MFE/MAE.
5. run_three_minute_breakout_shadow_replay.py: historical underlying-candle replay. It writes only under data/three_minute_shadow_replay/.

Existing production branch capabilities such as Entry Quality Gate, Canary Gate and Money Flow remain unchanged and are not reimplemented here.

## One-go preflight (Windows)

From the repository root:

~~~powershell
.\run_aplus_combined_shadow_preflight.bat
~~~

The data audit compares current history CSV/JSON only within their own folder; archived audit folders are validated independently. It requires a recognizable dashboard/history export to match the current ledger before replay readiness can be true. Every current-history trade must have a same-symbol snapshot at or before its timestamp, no more than 180 seconds old by default. Explicit trade timestamp fields are required for readiness; timestamps parsed from trade IDs are diagnostic only. The maximum snapshot age is configurable with --max-snapshot-age-seconds.

A green preflight means only that coded data-integrity and timestamp-coverage checks passed. It does not prove profitability, dealer positioning, or net option P&L.

## Optional 3-minute replay

After data credentials and the existing market-watch universe report are available:

~~~powershell
.\.venv\Scripts\python.exe .\run_three_minute_breakout_shadow_replay.py --days 28
~~~

Use --limit 5 only for a connectivity smoke test, not for full-universe conclusions. The replay uses historical underlying candles and does not calculate option P&L.

## GEX replay

Run against saved normalized option-chain rows and the actual instrument master:

~~~powershell
.\.venv\Scripts\python.exe .\gamma_exposure\gex_shadow_runner.py --input .\data\options_intelligence --instrument-master .\data\cache\api-scrip-master-detailed.csv
~~~

Inspect row exclusions and coverage before interpreting any exposure values.

## Validation sequence

1. Run unit tests.
2. Run local data preflight.
3. Confirm complete current-day ledger IDs/counts against dashboard/history.
4. Confirm option-chain snapshot timestamps cover the decision and entry windows.
5. Replay the same complete symbol/date sample for baseline and shadow variants.
6. Report sample size, missing-data rate, false breaks, missed winners, MFE/MAE, and option-premium outcomes separately.
7. Do not enable ENFORCE or change live logic based on this research branch alone.
