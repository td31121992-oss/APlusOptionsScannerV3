# APlus MWS-Inspired Research Integration

Status: Phase 1 implemented as an isolated offline adapter; Phases 2–6 remain planned.  
Target branch: `research/mws-inspired-adapters-2026-12`  
Baseline: `master`  
Related work: combined GEX / delta-gamma-flip / 3-minute shadow suite in PR #32  
Deployment: isolated shadow research only

## Phase 1 implementation

Implemented `mws_option_chain_adapter.py` and `tests/test_mws_option_chain_adapter.py`. The adapter reads existing APlus Options Intelligence `option_chain_rows.csv` files and joins each option contract by exact option security ID against the Dhan detailed instrument master. It verifies underlying, underlying security ID, expiry, strike and CE/PE type; requires timezone-aware capture timestamps; converts timestamps to UTC; gets lot size and tick size from the instrument master; flags missing Greeks and invalid bid/ask; hashes inputs; and writes separate research artifacts. It does not create a broker connection or import trading code.

Run from the repository root (confirm the instrument-master path against your local config first):

```powershell
python .\\research\\mws-inspired\\mws_option_chain_adapter.py --input-root .\\data\\options_intelligence --instrument-master .\\data\\cache\\api-scrip-master-detailed.csv --output-dir .\\data\\mws_inspired_shadow\\normalized_option_chain
```

Outputs: `normalized_option_chain.csv`, `normalized_option_chain.jsonl`, and `manifest.json` under the separate output directory. Source snapshots and paper-trade files are not modified. The output directory must be outside the source input tree.

Run focused tests:

```powershell
python -m unittest discover -s tests -p "test_mws_option_chain_adapter.py" -v
```

Ten focused tests passed in an isolated local test harness. The full Windows repository test run and execution against your local snapshot dataset have not yet been performed. The adapter does not yet implement stale-snapshot joins, market-context features, replay, GEX integration, or option P&L.

Target branch: `research/mws-inspired-adapters-2026-12`  
Baseline: `master`  
Related work: combined GEX / delta-gamma-flip / 3-minute shadow suite in PR #32  
Deployment: isolated shadow research only

## 1. Objective

Define an independently implemented, read-only research layer inspired by the workflows observed in the public
`heysanjeevv/mws-charts` project. The goal is to improve APlus market context, option-chain normalization,
historical replay and validation without copying third-party source code or changing existing trading behaviour.

This document is a technical proposal. It does not claim that an adapter, dashboard, feed, or test has already been
implemented. Implementation is gated on repository review, complete data availability, and the validation sequence below.

## 2. Non-negotiable safety boundary

- No edits to live scanner decisions, entry/exit gates, broker adapters, order placement, or position management.
- No changes to the current paper-trade ledger or its write path.
- No automatic activation of a score, threshold, alert, or strategy.
- All new outputs are tagged `research_only=true` and `authorizes_trade=false`.
- Read-only inputs only: existing market-data snapshots, instrument master, candles, and reconciled exports.
- Write outputs only beneath a dedicated `data/mws_inspired_shadow/` directory; never overwrite source data.
- Missing, stale, ambiguous, or contradictory fields fail closed and remain explicitly unavailable.
- Never infer dealer positioning, aggressor side, or opening/closing intent from OI alone.
- No profitability or win-rate conclusion until the complete current-day ledger is reconciled against dashboard/history.
- Do not copy MWS Charts code, assets, or proprietary implementation. Reimplement from documented behaviour and independently designed tests.

## 3. Proposed components

### A. Normalized option-chain research adapter

Purpose: produce a stable APlus-owned schema from existing option-chain snapshots. It must not fetch data through a new
broker session or bypass the existing provider/rate-limit layer.

Input requirements:
- Underlying and exchange/instrument identity.
- Expiry and strike.
- CE/PE option type.
- Snapshot timestamp with timezone/UTC offset.
- Spot and, where available, futures reference price.
- LTP, bid/ask and quantities, volume, OI, lot size.
- IV and Greeks with source/provider metadata when present.
- Instrument-master version or source identifier.

Proposed normalized row fields:
- `underlying`, `instrument_key`, `expiry`, `strike`, `option_type`
- `snapshot_ts_utc`, `snapshot_ts_ist`, `source`, `source_version`
- `spot`, `future`, `ltp`, `bid`, `ask`, `bid_qty`, `ask_qty`
- `volume`, `oi`, `oi_change`, `lot_size`
- `iv`, `delta`, `gamma`, `theta`, `vega`
- `field_quality`, `missing_fields`, `research_only`, `authorizes_trade`

Normalization rules:
1. Use the instrument master as the authority for symbol, expiry, strike, option type and lot size.
2. Preserve original source values and timestamps; do not silently coerce unknown units.
3. Normalize timestamps to UTC for joins and retain the original timezone representation.
4. Reject duplicate contract/timestamp rows unless a deterministic source sequence resolves them.
5. Never substitute a later snapshot for an earlier decision timestamp.
6. OI change must carry its baseline timestamp and method. If only first-seen intraday OI is available, label it
   `first_seen_intraday_proxy`; do not call it exchange previous-day OI.
7. A missing Greek remains null; do not silently calculate a replacement without recording the model and inputs.
8. Flag crossed, zero, stale, or implausible bid/ask and price values for review; do not delete the source row.
9. Keep all source and normalized records immutable.

### B. Market-context research adapter

Purpose: provide separate contextual features for later analysis, not an order-flow truth feed.

Candidate features:
- Sector return and relative strength versus the chosen benchmark.
- Market breadth (advancers/decliners) with universe and timestamp.
- F&O universe participation and turnover/OI coverage.
- Stock relative strength versus NIFTY and its sector.
- Smart-money-like activity only where the underlying observable data and exact calculation are documented.

Every feature must include:
- `value`, `unit`, `as_of`, `source`, `universe`, `coverage_count`, `expected_count`,
  `missing_count`, `method`, `quality_status`.

Do not label an inference as institutional buying/selling unless a reliable source directly supports that claim.
If aggressor-side trades or order-level data are unavailable, true delta/footprint/liquidity heatmap are unsupported.

### C. Historical replay and strategy validation adapter

Purpose: align features to the information actually available at each historical decision point.

Requirements:
- Use completed 3-minute bars for the APlus breakout/breakdown comparison.
- A feature timestamp must be less than or equal to the decision timestamp.
- Higher-timeframe candles may only be used after their close.
- Use next-bar-open execution assumptions for candle-based strategy simulation unless a separately justified
  execution model is configured.
- Model Indian charges and explicit slippage; report gross and net results separately.
- Record stop-first handling when both stop and target fall within the same candle.
- Underlying OHLCV replay results are not option premium P&L.
- Option P&L requires timestamp-aligned option prices, contract identity, lot size, bid/ask and a documented fill model.
- Report MFE/MAE, fixed-horizon underlying return, false breaks, missed moves, slippage, costs, and missing-data rate.
- Avoid tuning thresholds on the final evaluation period; keep a chronological holdout.

## 4. Relationship to APlus GEX and Delta-Gamma Flip

The adapter may provide normalized option-chain rows to the GEX and delta/gamma-flip research modules in PR #32 after
that work is available on the local validation branch. It must not redefine their formulas in this proposal.

Mandatory interpretation controls:
- CE/PE scenario signs are modelling conventions, not observed dealer inventory.
- OI and OI change do not reveal whether positions were opened or closed, nor whether the dealer is long or short.
- A dealer-signed gamma-flip estimate requires an explicit, sourced dealer-position sign. If absent, return
  `dealer_flip_status=UNAVAILABLE`.
- A model-based zero crossing must be named `scenario_gamma_zero_crossing`, not confirmed dealer gamma flip.
- Report expiry coverage, strike coverage, snapshot age, missing Greeks, and lot-size source alongside every GEX result.
- Keep per-expiry and aggregate values separate; do not combine expiries without explicit expiry weights and a stated model.

## 5. Output layout

All files are research artifacts under:

```text
data/mws_inspired_shadow/
  manifests/
  normalized_option_chain/
  market_context/
  replay/
  reports/
```

Each run should create a unique run directory and a manifest containing:
- run ID, start/end time, code commit SHA and configuration hash;
- input file paths, hashes, row counts and date range;
- instrument-master identity;
- timezone and timestamp policy;
- feature definitions and model versions;
- excluded rows and exclusion reasons;
- test results and readiness status.

Never write into `data/reports/paper_trade_history.*` or alter archived/current ledger files.

## 6. Validation gates and test cases

### Unit tests

1. CE/PE contract mapping uses instrument-master metadata, not inferred symbol parsing alone.
2. Unknown expiry, strike, option type or lot size is rejected or marked unavailable.
3. IST timestamps convert to UTC correctly, including midnight/date boundaries.
4. Duplicate contract/timestamp rows are detected deterministically.
5. Stale snapshots are flagged against configurable age limits.
6. Future snapshots are never joined to earlier decision timestamps.
7. Missing IV/Greeks remain null and are counted in coverage.
8. OI-change baseline is timestamped and clearly distinguished from previous-day OI.
9. Crossed/invalid bid-ask rows are flagged without mutating source input.
10. Dealer gamma flip returns unavailable when dealer-position sign is absent.
11. Scenario gamma zero crossing is never labelled confirmed dealer flip.
12. Context features carry source, universe and coverage metadata.
13. Higher-timeframe values are unavailable before their candle close.
14. Replay prefix results match full-series results at the same cutoff (no look-ahead).
15. Candle signals fill no earlier than the configured next-bar execution point.
16. Stop/target same-bar collision follows the documented conservative stop-first rule.
17. Costs and slippage are included in net P&L and reported separately.
18. Option P&L is refused when option-price snapshots or contract mapping are missing.
19. Every output contains `research_only=true` and `authorizes_trade=false`.
20. Running the research adapter leaves source ledgers and live configuration hashes unchanged.

### Integration tests

- Normalize one complete underlying/expiry snapshot and compare row counts with the instrument master.
- Reconcile normalized rows against raw input by contract key and timestamp.
- Join context features to 3-minute bars only when timestamps are valid and coverage is sufficient.
- Run GEX/flip calculations on the same immutable option-chain sample and preserve their existing sign conventions.
- Replay identical dates/universe/configuration for baseline and research-feature variants.
- Verify deterministic outputs from identical inputs and configuration.
- Verify incomplete or stale data produces a blocked/inconclusive report rather than a signal.

### Acceptance criteria

A run is `READY_FOR_RESEARCH_REVIEW` only when:
- input hashes and counts are recorded;
- contract and timestamp integrity checks pass;
- no future-data joins occur;
- required feature coverage meets configured minimums;
- missing data and exclusions are reported;
- the full paper-trade ledger is reconciled against dashboard/history before any trade-performance comparison;
- source ledger and live scanner configuration hashes are unchanged.

A passing audit is not evidence of profitability or permission to enable a strategy.

## 7. Shadow validation protocol

1. Confirm the full current-day paper-trade CSV/JSON pair and matching dashboard/history export.
2. Reconcile total rows, unique IDs, duplicate IDs, missing IDs, symbol, timestamps and status.
3. Confirm option-chain snapshots cover each decision/entry timestamp for the relevant contract and underlying.
4. Record snapshot age distribution, missing Greek percentage, strike/expiry coverage and OI baseline type.
5. Run baseline replay and research-context replay on identical complete dates, symbols and candles.
6. Use a chronological holdout; do not select thresholds on the evaluation period.
7. Compare signal count, coverage, false-break rate, missed moves, MFE/MAE, underlying returns and costs.
8. Report option-premium outcomes only when exact historical option prices and a documented fill model exist.
9. Publish all exclusions and inconclusive cases; do not silently drop them.
10. Keep the output observational. No live or paper execution integration.

The existing APlus instruction remains in force: never report daily trade counts, wins/losses, win rate or P&L from a
partial ledger. Reconcile the complete current-day ledger against dashboard/history first.

## 8. Implementation sequence

| Phase | Work | Exit condition |
|---|---|---|
| 0 | Review repository paths and existing data contracts | No duplicate provider or ledger implementation |
| 1 | Implement read-only option-chain normalizer | Unit tests and raw-to-normalized reconciliation pass |
| 2 | Implement market-context features with provenance | Coverage and timestamp tests pass |
| 3 | Add replay joins and execution assumptions | Prefix/no-look-ahead tests pass |
| 4 | Connect to GEX/flip research modules | Existing formula tests unchanged and passing |
| 5 | Run shadow evaluation | Full-ledger audit and snapshot coverage pass |
| 6 | Review results | Written approval required before any future integration proposal |

## 9. Explicitly out of scope

- Live trading, broker order routing, position management or execution automation.
- Changes to production scanner, Entry Quality Gate, Canary Gate, Money Flow or current thresholds.
- Creating or modifying paper trades.
- Treating OI as dealer positioning or true order flow.
- Claiming option P&L from underlying candle replay.
- Copying MWS Charts implementation or assets.
- Merging or deploying this proposal as production logic.

## 10. External reference reviewed

The public MWS Charts repository was reviewed for architectural patterns and documented limitations:
- Architecture: https://github.com/heysanjeevv/mws-charts/blob/main/docs/ARCHITECTURE.md
- Acceptance matrix: https://github.com/heysanjeevv/mws-charts/blob/main/docs/ACCEPTANCE.md
- Option chain implementation: https://github.com/heysanjeevv/mws-charts/blob/main/server/options.py
- Backtest engine: https://github.com/heysanjeevv/mws-charts/blob/main/web/js/quant/backtest.js
- Licensing notes: https://github.com/heysanjeevv/mws-charts/blob/main/docs/LICENSING.md

These references informed the feature scope and caveats only. No third-party source code is included in this proposal.
