from __future__ import annotations

import logging

import numpy as np
import pandas as pd
from sklearn.neighbors import BallTree

LOGGER = logging.getLogger(__name__)
EARTH_RADIUS_M = 6_371_000.0


def _to_radians(df: pd.DataFrame) -> np.ndarray:
    return np.radians(df[["lat", "lon"]].to_numpy())


def compute_pairwise_nearest_distances(stores: pd.DataFrame) -> pd.DataFrame:
    outputs: list[pd.DataFrame] = []
    brands = sorted(stores["brand"].unique())
    for source_brand in brands:
        source_stores = stores.loc[stores["brand"] == source_brand].reset_index(drop=True)
        if source_stores.empty:
            continue
        source_coords = _to_radians(source_stores)
        for target_brand in brands:
            if source_brand == target_brand:
                continue
            target_stores = stores.loc[stores["brand"] == target_brand].reset_index(drop=True)
            if target_stores.empty:
                continue
            tree = BallTree(_to_radians(target_stores), metric="haversine")
            distances, indices = tree.query(source_coords, k=1)
            nearest_targets = target_stores.iloc[indices[:, 0]].reset_index(drop=True)
            result = pd.DataFrame(
                {
                    "source_store_id": source_stores["store_id"],
                    "source_brand": source_brand,
                    "source_name": source_stores["name"],
                    "source_prefecture": source_stores["prefecture"],
                    "target_store_id": nearest_targets["store_id"],
                    "target_brand": target_brand,
                    "target_name": nearest_targets["name"],
                    "target_prefecture": nearest_targets["prefecture"],
                    "distance_m": distances[:, 0] * EARTH_RADIUS_M,
                }
            )
            outputs.append(result)
    if not outputs:
        return pd.DataFrame(
            columns=[
                "source_store_id",
                "source_brand",
                "source_name",
                "source_prefecture",
                "target_store_id",
                "target_brand",
                "target_name",
                "target_prefecture",
                "distance_m",
            ]
        )
    combined = pd.concat(outputs, ignore_index=True)
    LOGGER.info("Computed %s nearest-brand distance rows", len(combined))
    return combined
