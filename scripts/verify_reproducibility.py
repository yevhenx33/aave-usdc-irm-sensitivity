import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aave_irm.repro import load_config, resolve_config_paths, verify_input_manifest

REPORTS = ROOT / "reports"

SCENARIO_ORDER = [
    "Current observed APR",
    "Interim @ current util",
    "Target @ current util",
    "Interim @ 99.87% util",
    "Target @ 99.87% util",
]
TTL_COLUMN_BY_SCENARIO = {
    "Current observed APR": "days_to_liq_current_observed_apr",
    "Interim @ current util": "days_to_liq_interim_u_current",
    "Target @ current util": "days_to_liq_target_u_current",
    "Interim @ 99.87% util": "days_to_liq_interim_u_pinned",
    "Target @ 99.87% util": "days_to_liq_target_u_pinned",
}


def assert_close(a: float, b: float, tol: float = 1e-9, label: str = "") -> None:
    if not math.isclose(float(a), float(b), rel_tol=tol, abs_tol=tol):
        raise AssertionError(f"Mismatch {label}: {a} vs {b}")


def scenario_apr_map(summary: dict) -> dict:
    state = summary["state"]
    return {
        "Current observed APR": state["usdc_borrow_apy_observed"],
        "Interim @ current util": state["model_rates"]["interim_at_u_current"],
        "Target @ current util": state["model_rates"]["target_at_u_current"],
        "Interim @ 99.87% util": state["model_rates"]["interim_at_u_pinned_99_87"],
        "Target @ 99.87% util": state["model_rates"]["target_at_u_pinned_99_87"],
    }


def account_hf_after_days(hf0: float, usdc_share: float, usdc_apr: float, other_apr: float, days: float) -> float:
    t = days / 365.0
    growth = usdc_share * math.exp(math.log(1 + usdc_apr) * t) + (1 - usdc_share) * math.exp(math.log(1 + other_apr) * t)
    return hf0 / growth


def days_to_liquidation(hf0: float, usdc_share: float, usdc_apr: float, other_apr: float, max_days: float = 3650) -> float:
    if hf0 <= 1:
        return 0.0

    def f(days: float) -> float:
        return account_hf_after_days(hf0, usdc_share, usdc_apr, other_apr, days) - 1.0

    if f(max_days) > 0:
        return float("inf")
    lo, hi = 0.0, max_days
    for _ in range(80):
        mid = (lo + hi) / 2
        if f(mid) > 0:
            lo = mid
        else:
            hi = mid
    return hi


def verify(config_path: Path, rebuild: bool = True) -> None:
    config = load_config(config_path)
    paths = resolve_config_paths(config, ROOT)

    manifest_errors = verify_input_manifest(root=ROOT)
    if manifest_errors:
        raise AssertionError("Input manifest check failed:\n" + "\n".join(manifest_errors))

    if rebuild:
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "build_forum_report.py"), "--config", str(config_path)],
            cwd=str(ROOT),
            check=True,
        )

    with paths["summary_json"].open("r", encoding="utf-8") as handle:
        summary = json.load(handle)
    projection_df = pd.read_csv(paths["projection_csv"])
    base_df = pd.read_csv(paths["base_csv"])

    expected_ts = config.get("snapshot_timestamp_utc")
    if expected_ts and summary.get("snapshot_ts") != expected_ts:
        raise AssertionError(f"Snapshot timestamp mismatch: {summary.get('snapshot_ts')} vs {expected_ts}")

    scenario_table = pd.read_csv(REPORTS / "scenario_material_summary.csv")
    largest_table = pd.read_csv(REPORTS / "largest_address_scenario_breakdown.csv")
    top30_table = pd.read_csv(REPORTS / "top30_vulnerable_material_accounts.csv")
    forum_md = (REPORTS / "aave_forum_state_reply_share.md").read_text(encoding="utf-8")

    # 1) Scenario table must exactly match summary material metrics
    for scenario in SCENARIO_ORDER:
        row = scenario_table[scenario_table["scenario"] == scenario]
        if row.empty:
            raise AssertionError(f"Missing scenario row: {scenario}")
        row = row.iloc[0]
        m = summary["scenarios"][scenario]["material_users_debt_ge_100k"]
        assert int(row["users_liq_7d"]) == int(m["users_liq_7d"])
        assert int(row["users_liq_30d"]) == int(m["users_liq_30d"])
        assert_close(row["debt_liq_7d_usd"], m["debt_liq_7d_usd"], tol=1e-6, label=f"{scenario} debt_7d")
        assert_close(row["debt_liq_30d_usd"], m["debt_liq_30d_usd"], tol=1e-6, label=f"{scenario} debt_30d")

    # 2) Largest address table must match direct recomputation from projection + summary
    largest_address = config["constants"]["largest_address"].lower()
    largest = projection_df[projection_df["address"].str.lower() == largest_address]
    if largest.empty:
        raise AssertionError(f"Largest address not found in projection: {largest_address}")
    largest = largest.iloc[0]
    aprs = scenario_apr_map(summary)
    other_apr = float(summary["state"]["non_usdc_weighted_borrow_apy"])
    hf0 = float(largest["hf"])
    usdc_share = float(largest["usdc_share_for_model"])
    usdc_debt = float(largest["usdc_debt_events_usd"])
    total_debt = float(largest["total_debt_usd"])

    for scenario in SCENARIO_ORDER:
        row = largest_table[largest_table["scenario"] == scenario]
        if row.empty:
            raise AssertionError(f"Missing largest scenario row: {scenario}")
        row = row.iloc[0]
        apr = float(aprs[scenario])
        ttl_expected = days_to_liquidation(hf0, usdc_share, apr, other_apr)
        hf7_expected = account_hf_after_days(hf0, usdc_share, apr, other_apr, 7)
        hf30_expected = account_hf_after_days(hf0, usdc_share, apr, other_apr, 30)
        day_carry_expected = usdc_debt * ((1 + apr) ** (1 / 365) - 1)
        month_carry_expected = usdc_debt * ((1 + apr) ** (30 / 365) - 1)
        scenario_30d_material = float(summary["scenarios"][scenario]["material_users_debt_ge_100k"]["debt_liq_30d_usd"])
        contrib_expected = (total_debt / scenario_30d_material) if (ttl_expected <= 30 and scenario_30d_material > 0) else 0.0

        assert_close(row["ttl"], ttl_expected, tol=1e-6, label=f"{scenario} ttl")
        assert_close(row["hf_7d"], hf7_expected, tol=1e-9, label=f"{scenario} hf_7d")
        assert_close(row["hf_30d"], hf30_expected, tol=1e-9, label=f"{scenario} hf_30d")
        assert_close(row["daily_carry"], day_carry_expected, tol=1e-6, label=f"{scenario} daily_carry")
        assert_close(row["monthly_carry"], month_carry_expected, tol=1e-6, label=f"{scenario} monthly_carry")
        assert_close(row["contribution"], contrib_expected, tol=1e-9, label=f"{scenario} contribution")

    # 3) Top30 table must match deterministic selection from base snapshot
    top30_threshold = float(config["constants"]["top30_threshold_usd"])
    expected_top30 = base_df[(base_df["hf"] >= 1.0) & (base_df["total_debt_usd"] >= top30_threshold)].copy()
    expected_top30 = expected_top30.sort_values("hf", ascending=True).head(30)
    expected_top30.insert(0, "rank", range(1, len(expected_top30) + 1))
    expected_top30 = expected_top30[["rank", "address", "total_debt_usd", "usdc_debt_events_usd", "hf"]].reset_index(drop=True)
    observed_top30 = top30_table[["rank", "address", "total_debt_usd", "usdc_debt_events_usd", "hf"]].reset_index(drop=True)
    if len(observed_top30) != 30:
        raise AssertionError(f"Top30 table has {len(observed_top30)} rows")
    for idx in range(30):
        if str(observed_top30.loc[idx, "address"]).lower() != str(expected_top30.loc[idx, "address"]).lower():
            raise AssertionError(f"Top30 address mismatch at rank {idx+1}")
        assert_close(observed_top30.loc[idx, "total_debt_usd"], expected_top30.loc[idx, "total_debt_usd"], tol=1e-6)
        assert_close(observed_top30.loc[idx, "usdc_debt_events_usd"], expected_top30.loc[idx, "usdc_debt_events_usd"], tol=1e-6)
        assert_close(observed_top30.loc[idx, "hf"], expected_top30.loc[idx, "hf"], tol=1e-12)

    # 4) Markdown must include key verifiable blocks
    required_snippets = [
        "## Scenario Table (Material Users)",
        f"## Largest Address Deep-Dive: `{largest_address}`",
        "## Top 30 Most Vulnerable Material Accounts",
        "| Current observed APR | 0 | $0 | 1 | $903,834 |",
    ]
    for snippet in required_snippets:
        if snippet not in forum_md:
            raise AssertionError(f"Missing markdown snippet: {snippet}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run deterministic reproducibility verification checks.")
    parser.add_argument(
        "--config",
        type=str,
        default=str(ROOT / "analysis_config.json"),
        help="Path to analysis config JSON",
    )
    parser.add_argument(
        "--skip-rebuild",
        action="store_true",
        help="Skip regenerating report artifacts before checks.",
    )
    args = parser.parse_args()

    verify(Path(args.config).resolve(), rebuild=not args.skip_rebuild)
    print("PASS: reproducibility verification completed with no mismatches.")


if __name__ == "__main__":
    main()
