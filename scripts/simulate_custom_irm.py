import argparse
import json
import math
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aave_irm.repro import load_config, resolve_config_paths, verify_input_manifest

DATA_BASE = ROOT / "data" / "base"
DATA_DERIVED = ROOT / "data" / "derived"
REPORTS = ROOT / "reports"


def irm_rate(utilization: float, s1: float, s2: float, u_opt: float, base_rate: float = 0.0) -> float:
    if utilization <= u_opt:
        return base_rate + s1 * (utilization / u_opt)
    return base_rate + s1 + s2 * ((utilization - u_opt) / (1 - u_opt))


def hf_after_days(hf0: float, usdc_share: float, usdc_apr: float, other_apr: float, days: float) -> float:
    t = days / 365.0
    growth = usdc_share * math.exp(math.log(1 + usdc_apr) * t) + (1 - usdc_share) * math.exp(math.log(1 + other_apr) * t)
    return hf0 / growth


def days_to_liquidation(hf0: float, usdc_share: float, usdc_apr: float, other_apr: float, max_days: float = 3650) -> float:
    if hf0 <= 1:
        return 0.0

    def f(days: float) -> float:
        return hf_after_days(hf0, usdc_share, usdc_apr, other_apr, days) - 1.0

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


def compute_metrics(population: pd.DataFrame, ttl_col: str, debt_col: str, material_threshold: float) -> dict:
    all_users = population[population[debt_col] > 0].copy()
    material = all_users[all_users[debt_col] >= material_threshold].copy()

    def summarize(df: pd.DataFrame, days: float) -> tuple[int, float]:
        sliced = df[df[ttl_col] <= days]
        return int(len(sliced)), float(sliced[debt_col].sum())

    all_7d = summarize(all_users, 7)
    all_30d = summarize(all_users, 30)
    material_7d = summarize(material, 7)
    material_30d = summarize(material, 30)

    top = (
        material.sort_values(ttl_col, ascending=True)
        .head(10)[["address", "hf", debt_col, "usdc_share_for_model", ttl_col]]
        .rename(columns={debt_col: "total_debt_usd", ttl_col: "days_to_liquidation"})
        .to_dict("records")
    )

    return {
        "all_users": {
            "count": int(len(all_users)),
            "users_liq_7d": all_7d[0],
            "debt_liq_7d_usd": all_7d[1],
            "users_liq_30d": all_30d[0],
            "debt_liq_30d_usd": all_30d[1],
        },
        "material_users": {
            "count": int(len(material)),
            "threshold_usd": material_threshold,
            "users_liq_7d": material_7d[0],
            "debt_liq_7d_usd": material_7d[1],
            "users_liq_30d": material_30d[0],
            "debt_liq_30d_usd": material_30d[1],
        },
        "top10_fastest_material": top,
    }


def main():
    parser = argparse.ArgumentParser(description="Simulate custom USDC IRM sensitivity on current user snapshot.")
    parser.add_argument("--s2", type=float, required=True, help="Variable rate slope 2 (decimal, e.g. 0.32)")
    parser.add_argument("--u-opt", type=float, required=True, help="Optimal usage ratio U* (decimal, e.g. 0.87)")
    parser.add_argument("--s1", type=float, default=0.035, help="Variable rate slope 1")
    parser.add_argument("--base-rate", type=float, default=0.0, help="Base variable borrow rate")
    parser.add_argument(
        "--utilization",
        type=float,
        default=None,
        help="Override utilization for APR evaluation (decimal); default uses snapshot utilization",
    )
    parser.add_argument("--material-threshold", type=float, default=100000.0, help="Material debt threshold in USD")
    parser.add_argument(
        "--out-json",
        type=str,
        default=str(REPORTS / "custom_scenario_summary.json"),
        help="Output JSON path",
    )
    parser.add_argument(
        "--out-csv",
        type=str,
        default=str(REPORTS / "custom_scenario_projection.csv"),
        help="Output CSV path with user-level TTL for this scenario",
    )
    parser.add_argument(
        "--config",
        type=str,
        default=str(ROOT / "analysis_config.json"),
        help="Path to analysis config JSON",
    )
    parser.add_argument(
        "--skip-input-manifest-check",
        action="store_true",
        help="Skip SHA256 verification of canonical input datasets.",
    )
    args = parser.parse_args()

    if not args.skip_input_manifest_check:
        mismatches = verify_input_manifest(root=ROOT)
        if mismatches:
            msg = "\n".join(f"- {line}" for line in mismatches)
            raise RuntimeError(f"Input dataset integrity check failed:\n{msg}")

    config = load_config(Path(args.config).resolve())
    paths = resolve_config_paths(config, ROOT)
    summary_path = paths["summary_json"]
    projection_path = paths["projection_csv"]

    with summary_path.open("r", encoding="utf-8") as handle:
        summary = json.load(handle)

    expected_snapshot_ts = config.get("snapshot_timestamp_utc")
    if expected_snapshot_ts and summary.get("snapshot_ts") != expected_snapshot_ts:
        raise RuntimeError(
            f"Snapshot timestamp mismatch: expected {expected_snapshot_ts}, got {summary.get('snapshot_ts')}"
        )

    base_projection = pd.read_csv(projection_path)
    utilization = args.utilization if args.utilization is not None else float(summary["state"]["usdc_utilization_true"])
    other_apr = float(summary["state"]["non_usdc_weighted_borrow_apy"])

    usdc_apr = irm_rate(
        utilization=utilization,
        s1=args.s1,
        s2=args.s2,
        u_opt=args.u_opt,
        base_rate=args.base_rate,
    )

    df = base_projection.copy()
    df["custom_days_to_liquidation"] = df.apply(
        lambda r: days_to_liquidation(
            hf0=float(r["hf"]),
            usdc_share=float(r["usdc_share_for_model"]),
            usdc_apr=usdc_apr,
            other_apr=other_apr,
        ),
        axis=1,
    )
    df["custom_hf_7d"] = df.apply(
        lambda r: hf_after_days(
            hf0=float(r["hf"]),
            usdc_share=float(r["usdc_share_for_model"]),
            usdc_apr=usdc_apr,
            other_apr=other_apr,
            days=7,
        ),
        axis=1,
    )
    df["custom_hf_30d"] = df.apply(
        lambda r: hf_after_days(
            hf0=float(r["hf"]),
            usdc_share=float(r["usdc_share_for_model"]),
            usdc_apr=usdc_apr,
            other_apr=other_apr,
            days=30,
        ),
        axis=1,
    )

    REPORTS.mkdir(parents=True, exist_ok=True)
    out_csv = Path(args.out_csv)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_csv, index=False)

    metrics = compute_metrics(
        population=df,
        ttl_col="custom_days_to_liquidation",
        debt_col="total_debt_usd",
        material_threshold=args.material_threshold,
    )

    payload = {
        "inputs": {
            "s2": args.s2,
            "u_opt": args.u_opt,
            "s1": args.s1,
            "base_rate": args.base_rate,
            "utilization_used": utilization,
            "other_apr_used": other_apr,
            "material_threshold": args.material_threshold,
            "source_summary": str(summary_path.relative_to(ROOT)),
            "source_projection": str(projection_path.relative_to(ROOT)),
        },
        "outputs": {
            "implied_usdc_borrow_apr": usdc_apr,
            "scenario_metrics": metrics,
            "projection_csv": str(out_csv),
        },
    }

    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(f"Implied USDC APR: {usdc_apr*100:.2f}%")
    print(f"Wrote user projection: {out_csv}")
    print(f"Wrote summary: {out_json}")


if __name__ == "__main__":
    main()
