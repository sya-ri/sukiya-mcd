from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

LOGGER = logging.getLogger(__name__)


def ensure_directories(paths: list[Path]) -> None:
    for path in paths:
        path.mkdir(parents=True, exist_ok=True)


def write_dataframe(df: pd.DataFrame, path: Path) -> None:
    df.to_csv(path, index=False)
    LOGGER.info("Wrote %s", path)


def write_parquet(df: pd.DataFrame, path: Path) -> None:
    df.to_parquet(path, index=False)
    LOGGER.info("Wrote %s", path)


def write_brand_excel(df: pd.DataFrame, path: Path) -> None:
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for brand, brand_df in df.groupby("brand", sort=True):
            brand_df.to_excel(writer, sheet_name=brand[:31], index=False)
    LOGGER.info("Wrote %s", path)
