from __future__ import annotations

import argparse
import logging
from pathlib import Path

import pandas as pd

from store_proximity_analysis.aggregation import (
    build_cdf_points,
    compare_nearest_share_to_store_share,
    compute_brand_counts,
    compute_nearest_chain_share,
    compute_summary_metrics,
)
from store_proximity_analysis.config import build_config
from store_proximity_analysis.distance_metrics import compute_pairwise_nearest_distances
from store_proximity_analysis.io_utils import ensure_directories, write_brand_excel, write_dataframe, write_parquet
from store_proximity_analysis.official_counts import fetch_official_counts, write_official_counts
from store_proximity_analysis.report import generate_report, generate_report_pdf
from store_proximity_analysis.visualization import plot_overall_cdf, plot_share_comparison, plot_store_counts


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )


def _build_store_table(official_stores: pd.DataFrame) -> pd.DataFrame:
    stores = official_stores.copy()
    stores["store_id"] = stores["brand"].astype(str) + ":" + stores["official_store_id"].astype(str)
    return stores[
        [
            "store_id",
            "brand",
            "official_store_id",
            "name",
            "prefecture",
            "address",
            "lat",
            "lon",
            "source_url",
            "source_label",
            "observed_on",
        ]
    ].sort_values(["brand", "prefecture", "official_store_id"]).reset_index(drop=True)


def _cleanup_legacy_outputs(output_dir: Path) -> None:
    legacy_paths = [
        "stores_enriched.csv",
        "prefecture_metrics.csv",
        "validation_summary.csv",
        "validation_by_prefecture.csv",
        "validation_flagged_cases.csv",
        "data_gap_summary.csv",
        "data_gap_prefecture_supported.csv",
        "official_prefecture_support.csv",
        "segment_sample_audit.csv",
        "mall_coverage_audit.csv",
        "data_gap_assessment.md",
        "prefecture_coverage.csv",
        "sensitivity_summary.csv",
        "win_rates.csv",
        "distance_differences.csv",
        "sanity_checks.csv",
        "sanity_check.md",
        "cdf_by_category.png",
        "cdf_by_category_capped.png",
        "cdf_by_category_reverse.png",
        "cdf_by_category_reverse_capped.png",
        "cdf_other_vs_roadside.png",
        "cdf_other_vs_roadside_capped.png",
        "prefecture_distribution.png",
    ]
    for relative_path in legacy_paths:
        path = output_dir / relative_path
        if path.exists():
            path.unlink()


def run_pipeline(project_root: Path, skip_fetch: bool) -> None:
    config = build_config(project_root)
    ensure_directories([config.paths.data_dir, config.paths.official_dir, config.paths.output_dir])
    _cleanup_legacy_outputs(config.paths.output_dir)

    official_summary_path = config.paths.official_dir / "official_counts.csv"
    official_prefecture_path = config.paths.official_dir / "official_counts_by_prefecture.csv"
    official_stores_path = config.paths.official_dir / "official_stores.csv"

    if skip_fetch and official_summary_path.exists() and official_prefecture_path.exists() and official_stores_path.exists():
        official_summary = pd.read_csv(official_summary_path)
        official_by_prefecture = pd.read_csv(official_prefecture_path)
        official_stores = pd.read_csv(official_stores_path)
    else:
        outputs = fetch_official_counts()
        write_official_counts(outputs, config.paths.official_dir)
        official_summary = outputs.summary
        official_by_prefecture = outputs.by_prefecture
        official_stores = outputs.official_stores

    stores = _build_store_table(official_stores)
    brand_counts = compute_brand_counts(stores)
    distances = compute_pairwise_nearest_distances(stores)
    summary_metrics = compute_summary_metrics(distances)
    nearest_chain_share = compute_nearest_chain_share(distances)
    share_comparison = compare_nearest_share_to_store_share(nearest_chain_share, brand_counts)
    cdf_points = build_cdf_points(distances)

    write_dataframe(stores, config.paths.output_dir / "official_stores.csv")
    write_brand_excel(stores, config.paths.output_dir / "stores_by_brand.xlsx")
    write_dataframe(official_summary, config.paths.output_dir / "official_counts.csv")
    write_dataframe(official_by_prefecture, config.paths.output_dir / "official_counts_by_prefecture.csv")
    write_dataframe(brand_counts, config.paths.output_dir / "store_counts.csv")
    write_parquet(distances, config.paths.output_dir / "distances.parquet")
    write_dataframe(summary_metrics, config.paths.output_dir / "summary_metrics.csv")
    write_dataframe(nearest_chain_share, config.paths.output_dir / "nearest_chain_share.csv")
    write_dataframe(share_comparison, config.paths.output_dir / "share_comparison.csv")

    plot_store_counts(brand_counts, config.paths.output_dir / "store_counts.png")
    plot_overall_cdf(cdf_points, config.source_focus_brand, config.paths.output_dir / "cdf_overall.png")
    plot_overall_cdf(
        cdf_points,
        config.source_focus_brand,
        config.paths.output_dir / "cdf_overall_capped.png",
        max_distance_m=config.plot_distance_cap_m,
    )
    plot_overall_cdf(cdf_points, config.benchmark_brand, config.paths.output_dir / "cdf_overall_reverse.png")
    plot_overall_cdf(
        cdf_points,
        config.benchmark_brand,
        config.paths.output_dir / "cdf_overall_reverse_capped.png",
        max_distance_m=config.plot_distance_cap_m,
    )
    if config.convenience_brand in set(stores["brand"]):
        plot_overall_cdf(
            cdf_points,
            config.convenience_brand,
            config.paths.output_dir / "cdf_overall_familymart.png",
        )
        plot_overall_cdf(
            cdf_points,
            config.convenience_brand,
            config.paths.output_dir / "cdf_overall_familymart_capped.png",
            max_distance_m=config.plot_distance_cap_m,
        )
    plot_share_comparison(
        share_comparison,
        config.source_focus_brand,
        config.paths.output_dir / "share_comparison_focus.png",
    )
    plot_share_comparison(
        share_comparison,
        config.benchmark_brand,
        config.paths.output_dir / "share_comparison_benchmark.png",
    )
    if config.convenience_brand in set(stores["brand"]):
        plot_share_comparison(
            share_comparison,
            config.convenience_brand,
            config.paths.output_dir / "share_comparison_familymart.png",
        )

    generate_report(
        summary_metrics=summary_metrics,
        brand_counts=brand_counts,
        nearest_chain_share=nearest_chain_share,
        share_comparison=share_comparison,
        output_path=config.paths.output_dir / "report.md",
        source_focus_brand=config.source_focus_brand,
        benchmark_brand=config.benchmark_brand,
        plot_distance_cap_m=config.plot_distance_cap_m,
    )
    generate_report_pdf(
        output_path=config.paths.output_dir / "report.pdf",
        report_markdown_path=config.paths.output_dir / "report.md",
        plot_distance_cap_m=config.plot_distance_cap_m,
    )


def run_official_count_fetch(project_root: Path) -> None:
    config = build_config(project_root)
    ensure_directories([config.paths.official_dir])
    outputs = fetch_official_counts()
    write_official_counts(outputs, config.paths.official_dir)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the official-store proximity analysis pipeline.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    run_parser = subparsers.add_parser("run", help="Fetch official stores, compute distances, and render outputs.")
    run_parser.add_argument("--skip-fetch", action="store_true", help="Reuse previously fetched official CSV files.")
    subparsers.add_parser(
        "fetch-official-counts",
        help="Fetch official chain counts and store coordinates into data/official.",
    )
    return parser.parse_args()


def main() -> None:
    configure_logging()
    args = parse_args()
    project_root = Path(__file__).resolve().parents[2]
    if args.command == "run":
        run_pipeline(project_root=project_root, skip_fetch=args.skip_fetch)
    elif args.command == "fetch-official-counts":
        run_official_count_fetch(project_root=project_root)


if __name__ == "__main__":
    main()
