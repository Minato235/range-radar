# Phase 4 result publication v1

Range Radar displays approved result receipts automatically in the Research workspace. Current Research lists each experiment. Data shows its stock eligibility, Results displays its annual summaries and trade evidence, and Journal links the approved record to its evidence. The API reads and validates local files. Strategy execution, market-data retrieval and legacy SQLite publication remain separate operations.

## Format and approval

The authoritative JSON Schema is generated from `research/publication.py` (from the repo root, run `.venv/bin/python -B -c 'from research.publication import Result; import json; print(json.dumps(Result.model_json_schema(), indent=2))'`). Synthetic fixtures for the supported form are in `tests/test_phase4_publication.py` and are written to temporary directories only during tests.

For a future reviewed release, place one completed, approved JSON receipt per configuration or comparator under `artifacts/approved-research/training/<experiment_id>.json` or `artifacts/approved-research/validation/<experiment_id>.json`. Put approved receipts there only after reconciling metrics, outcome completeness and manifest hashes off-dashboard. Write to a sibling temporary file and atomically rename it into place. The directory boundary and receipt approval flag represent an operator's publication action, not independent validation. `verification` records the reviewer-reported evidence status. `summary_only` allows aggregate records but rejects trade and selection detail.

| Key | Required meaning |
| --- | --- |
| `schema_version`, `approved`, `experiment_id` | Version 1, literal true for publication, stable ID matching the filename stem and unique across publishable partitions. |
| `title`, `strategy_version`, `configuration` | Display title, immutable strategy/code version, strategy, entry/stop/target variants, reward rung and configuration notes. |
| `manifest`, `period` | Manifest ID, provenance, SHA-256 and coverage, plus the exact date bounds and partition. Do not place raw input paths or credential-bearing URLs in provenance. |
| `execution_assumptions`, `limitations`, `verification` | Reported execution assumptions and limits, and reported/reconciled/summary-only evidence status. |
| `question`, `hypothesis`, `conclusion`, `next_step` | Optional narrative fields for the experiment record and journal. |
| `annual`, `funnel`, `selection`, `trades` | Optional approved evidence. Keep stock counts separate from opportunities or trades. Year and accounting-basis rows use null for missing statistics. Report genuine observed zero as zero. Selection and trade rows preserve a stable security ID and an as-of symbol. Trade detail may contain approved chart candles and verified execution levels, with entry timing and unresolved-outcome invariants. |

Annual metrics include both entry-year cohorts and calendar-year realized results. Entry-year cohorts assign outcomes to the entry year, including a later exit inside the same partition. Calendar-year figures map realized outcomes to their year and cannot substitute a portfolio measure for descriptive trade-level R. Capital utilization and drawdown require a named portfolio model. An unresolved trade has no realized P/L or exit price, even if the publisher supplies a known status and reason.

The loader bounds file size at 64 MiB per receipt, excludes mismatched, symlinked, unapproved, duplicated and incompatible files, validates nonfinite inputs and date limits, and shows excluded-receipt counts without exposing paths. Training can display 2016–2020; previously examined validation can display 2021–2022. The loader does not enumerate a holdout directory. A record that crosses these boundaries cannot be published by this schema. Trade charts are optional and read from saved evidence, with no fallback to market-data requests. For a production-scale universe, compact the reviewed evidence into partitioned receipts or introduce a reviewed indexed sidecar format before attempting to publish millions of opportunities.

The legacy research index and fixed-horizon studies retain their original format. The Research Archive links Phases 3.5A and 3.5B to their tracked summaries when complete local reports and ledgers are absent. Annual mean realized R can be supplied in `mean_r` if published independently of `expectancy_r`.
