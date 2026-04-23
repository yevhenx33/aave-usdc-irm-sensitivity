# Aave USDC IRM Sensitivity Package

Shareable analysis package for user-level USDC IRM sensitivity on Aave v3 Ethereum Core.

This repo contains:

- reconstructed user debt snapshot data,
- scenario projection outputs,
- charts and report drafts,
- scripts to regenerate forum-ready reports and test custom IRM parameters.
- deterministic config + hash manifest for input integrity checks.

## Repository Layout

- `data/base/` - user-level reconstructed snapshot inputs
- `data/derived/` - derived scenario outputs and summaries
- `reports/` - markdown reports for governance/forum communication
- `charts/` - PNG visualizations used by reports
- `scripts/` - reproducible analysis/report generation scripts
- `analysis_config.json` - canonical dataset + parameter config (no file guessing)
- `data/input_sha256_manifest.json` - canonical input file checksums

## Quick Start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

For byte-for-byte environment pinning used in this package build:

```bash
pip install -r requirements-lock.txt
```

## 1) Regenerate Forum Report + Charts

```bash
python scripts/build_forum_report.py
```

Outputs:

- `reports/aave_forum_state_reply_share.md`
- `reports/scenario_material_summary.csv`
- `reports/largest_address_scenario_breakdown.csv`
- `reports/top30_vulnerable_material_accounts.csv`
- `charts/chart_hf_distribution_material.png`
- `charts/chart_material_debt_risk_7d_30d.png`
- `charts/chart_cumulative_material_debt_90d.png`
- `charts/chart_largest_address_hf_trajectory.png`

The report build verifies canonical input checksums by default.

## 2) Simulate a Custom IRM Configuration

```bash
python scripts/simulate_custom_irm.py --s2 0.32 --u-opt 0.87
```

This computes:

- implied USDC borrow APR at current utilization,
- 7d / 30d user and debt-at-risk (all + material),
- top 10 fastest-to-liquidation material accounts,
- JSON output in `reports/custom_scenario_summary.json`.

Optional stress utilization override:

```bash
python scripts/simulate_custom_irm.py --s2 0.32 --u-opt 0.87 --utilization 0.9987
```

## 3) Full Reproducibility Verification

```bash
python scripts/verify_reproducibility.py
```

This performs:

- SHA256 integrity verification of canonical inputs,
- deterministic rebuild of report artifacts,
- cross-check of scenario table vs summary JSON,
- recomputation check for largest-address breakdown table,
- recomputation check for Top 30 vulnerability table.

## 4) Run Tests

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

Or via Makefile:

```bash
make report
make verify
make test
```

## Data Notes

- User set is reconstructed from USDC debt flow (`Borrow - Repay - LiquidationCall` debt leg) and merged with live account risk state.
- Projections assume static collateral prices and no user intervention.
- Non-USDC debt accrues at baseline debt-weighted APR from the snapshot summary.
