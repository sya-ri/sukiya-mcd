from __future__ import annotations

import numpy as np
import pandas as pd


def compute_brand_counts(stores: pd.DataFrame) -> pd.DataFrame:
    counts = (
        stores.groupby("brand", dropna=False)
        .size()
        .rename("store_count")
        .reset_index()
        .sort_values(["store_count", "brand"], ascending=[False, True])
        .reset_index(drop=True)
    )
    total = int(counts["store_count"].sum())
    counts["share"] = counts["store_count"] / total if total else 0.0
    return counts


def compute_summary_metrics(distances: pd.DataFrame) -> pd.DataFrame:
    def summarize(group: pd.DataFrame) -> pd.Series:
        values = group["distance_m"]
        return pd.Series(
            {
                "n": int(len(values)),
                "median": float(values.median()),
                "p25": float(values.quantile(0.25)),
                "p75": float(values.quantile(0.75)),
                "share_le_100m": float((values <= 100).mean()),
                "share_le_300m": float((values <= 300).mean()),
                "share_le_500m": float((values <= 500).mean()),
                "share_le_1000m": float((values <= 1000).mean()),
            }
        )

    if distances.empty:
        return pd.DataFrame(
            columns=[
                "source_brand",
                "target_brand",
                "n",
                "median",
                "p25",
                "p75",
                "share_le_100m",
                "share_le_300m",
                "share_le_500m",
                "share_le_1000m",
            ]
        )

    return (
        distances.groupby(["source_brand", "target_brand"], dropna=False)
        .apply(summarize)
        .reset_index()
        .sort_values(["source_brand", "median", "target_brand"])
        .reset_index(drop=True)
    )


def compute_nearest_chain_share(distances: pd.DataFrame) -> pd.DataFrame:
    if distances.empty:
        return pd.DataFrame(columns=["source_brand", "target_brand", "n", "share"])

    winners = distances.sort_values(["source_store_id", "distance_m", "target_brand"]).drop_duplicates("source_store_id")
    shares = (
        winners.groupby(["source_brand", "target_brand"], dropna=False)
        .size()
        .rename("n")
        .reset_index()
    )
    shares["share"] = shares["n"] / shares.groupby("source_brand")["n"].transform("sum")
    return shares.sort_values(["source_brand", "share", "target_brand"], ascending=[True, False, True]).reset_index(drop=True)


def build_cdf_points(distances: pd.DataFrame) -> pd.DataFrame:
    outputs: list[pd.DataFrame] = []
    for (source_brand, target_brand), group in distances.groupby(["source_brand", "target_brand"], dropna=False):
        ordered = np.sort(group["distance_m"].to_numpy())
        cdf = np.arange(1, len(ordered) + 1) / len(ordered)
        outputs.append(
            pd.DataFrame(
                {
                    "source_brand": source_brand,
                    "target_brand": target_brand,
                    "distance_m": ordered,
                    "cdf": cdf,
                }
            )
        )
    return pd.concat(outputs, ignore_index=True) if outputs else pd.DataFrame(
        columns=["source_brand", "target_brand", "distance_m", "cdf"]
    )


def compare_nearest_share_to_store_share(
    nearest_chain_share: pd.DataFrame,
    brand_counts: pd.DataFrame,
) -> pd.DataFrame:
    count_map = brand_counts.set_index("brand")["store_count"].to_dict()
    rows: list[dict[str, object]] = []
    for source_brand, group in nearest_chain_share.groupby("source_brand", dropna=False):
        comparison_total = sum(
            count for brand, count in count_map.items() if brand != source_brand
        )
        if comparison_total <= 0:
            continue
        for row in group.itertuples(index=False):
            target_count = int(count_map.get(row.target_brand, 0))
            store_share = target_count / comparison_total
            uplift = row.share / store_share if store_share > 0 else np.nan
            rows.append(
                {
                    "source_brand": source_brand,
                    "target_brand": row.target_brand,
                    "nearest_share": float(row.share),
                    "comparison_store_count": target_count,
                    "comparison_store_share": float(store_share),
                    "uplift_vs_store_share": float(uplift),
                }
            )
    return pd.DataFrame(rows).sort_values(
        ["source_brand", "nearest_share", "target_brand"],
        ascending=[True, False, True],
    ).reset_index(drop=True)
