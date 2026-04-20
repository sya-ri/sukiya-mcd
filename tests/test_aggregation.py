import pandas as pd

from store_proximity_analysis.aggregation import (
    compare_nearest_share_to_store_share,
    compute_brand_counts,
    compute_nearest_chain_share,
    compute_summary_metrics,
)


def test_compute_brand_counts_adds_share() -> None:
    stores = pd.DataFrame(
        [
            {"brand": "A", "store_id": "a1"},
            {"brand": "A", "store_id": "a2"},
            {"brand": "B", "store_id": "b1"},
        ]
    )
    result = compute_brand_counts(stores)
    assert result.to_dict("records") == [
        {"brand": "A", "store_count": 2, "share": 2 / 3},
        {"brand": "B", "store_count": 1, "share": 1 / 3},
    ]


def test_compute_summary_metrics_returns_basic_distribution_columns() -> None:
    distances = pd.DataFrame(
        [
            {"source_brand": "A", "target_brand": "B", "distance_m": 100.0},
            {"source_brand": "A", "target_brand": "B", "distance_m": 300.0},
            {"source_brand": "A", "target_brand": "B", "distance_m": 700.0},
        ]
    )
    result = compute_summary_metrics(distances)
    row = result.iloc[0]
    assert row["n"] == 3
    assert row["median"] == 300.0
    assert row["share_le_300m"] == 2 / 3
    assert row["share_le_500m"] == 2 / 3


def test_compare_nearest_share_to_store_share_computes_uplift() -> None:
    distances = pd.DataFrame(
        [
            {"source_store_id": "a1", "source_brand": "A", "target_brand": "B", "distance_m": 100.0},
            {"source_store_id": "a1", "source_brand": "A", "target_brand": "C", "distance_m": 200.0},
            {"source_store_id": "a2", "source_brand": "A", "target_brand": "B", "distance_m": 150.0},
            {"source_store_id": "a2", "source_brand": "A", "target_brand": "C", "distance_m": 120.0},
        ]
    )
    nearest_share = compute_nearest_chain_share(distances)
    brand_counts = pd.DataFrame(
        [
            {"brand": "A", "store_count": 2, "share": 0.4},
            {"brand": "B", "store_count": 3, "share": 0.3},
            {"brand": "C", "store_count": 5, "share": 0.5},
        ]
    )
    result = compare_nearest_share_to_store_share(nearest_share, brand_counts)
    row_b = result.loc[(result["source_brand"] == "A") & (result["target_brand"] == "B")].iloc[0]
    assert row_b["nearest_share"] == 0.5
    assert row_b["comparison_store_share"] == 3 / 8
    assert round(row_b["uplift_vs_store_share"], 4) == round(0.5 / (3 / 8), 4)
