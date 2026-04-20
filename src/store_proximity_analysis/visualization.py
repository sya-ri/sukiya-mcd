from __future__ import annotations

import logging
import os
from pathlib import Path

import matplotlib.font_manager as font_manager
import matplotlib.pyplot as plt
import pandas as pd

LOGGER = logging.getLogger(__name__)
_FONT_CONFIGURED = False
PREFERRED_JAPANESE_FONTS: tuple[str, ...] = (
    "Hiragino Sans",
    "Yu Gothic",
    "YuGothic",
    "Osaka",
)


def _configure_matplotlib(output_path: Path) -> None:
    global _FONT_CONFIGURED
    if _FONT_CONFIGURED:
        return

    os.environ.setdefault("MPLCONFIGDIR", str(output_path.parent / ".matplotlib"))
    for font_name in PREFERRED_JAPANESE_FONTS:
        try:
            font_manager.findfont(font_name, fallback_to_default=False)
        except ValueError:
            continue
        plt.rcParams["font.family"] = font_name
        plt.rcParams["axes.unicode_minus"] = False
        LOGGER.info("Using matplotlib font: %s", font_name)
        _FONT_CONFIGURED = True
        return

    LOGGER.warning("No preferred Japanese font found; plots may render Japanese labels incorrectly.")
    _FONT_CONFIGURED = True


def plot_overall_cdf(
    cdf_points: pd.DataFrame,
    source_brand: str,
    path: Path,
    max_distance_m: float | None = None,
) -> None:
    _configure_matplotlib(path)
    subset = cdf_points.loc[cdf_points["source_brand"] == source_brand]
    figure, axis = plt.subplots(figsize=(9, 6))
    for target_brand, group in subset.groupby("target_brand", sort=True):
        axis.plot(group["distance_m"], group["cdf"], label=target_brand, linewidth=2)
    axis.set_title(f"{source_brand} から見た最寄り距離の CDF")
    axis.set_xlabel("Distance (m)")
    axis.set_ylabel("CDF")
    if max_distance_m is not None:
        axis.set_xlim(0, max_distance_m)
    axis.grid(alpha=0.2)
    axis.legend()
    figure.tight_layout()
    figure.savefig(path, dpi=200)
    plt.close(figure)
    LOGGER.info("Wrote %s", path)


def plot_store_counts(brand_counts: pd.DataFrame, path: Path) -> None:
    _configure_matplotlib(path)
    ordered = brand_counts.sort_values(["store_count", "brand"], ascending=[False, True]).reset_index(drop=True)
    figure, axis = plt.subplots(figsize=(10, 6))
    bars = axis.bar(ordered["brand"], ordered["store_count"], color="#b9302c")
    axis.set_title("ブランド別の公式店舗数")
    axis.set_xlabel("Brand")
    axis.set_ylabel("Store count")
    axis.grid(axis="y", alpha=0.2)
    axis.set_axisbelow(True)
    for bar, count in zip(bars, ordered["store_count"], strict=True):
        axis.text(bar.get_x() + bar.get_width() / 2, bar.get_height(), f"{int(count)}", ha="center", va="bottom")
    figure.tight_layout()
    figure.savefig(path, dpi=200)
    plt.close(figure)
    LOGGER.info("Wrote %s", path)


def plot_share_comparison(
    share_comparison: pd.DataFrame,
    source_brand: str,
    path: Path,
) -> None:
    _configure_matplotlib(path)
    subset = share_comparison.loc[share_comparison["source_brand"] == source_brand].copy()
    subset = subset.sort_values(["nearest_share", "target_brand"], ascending=[False, True])
    figure, axis = plt.subplots(figsize=(10, 6))
    positions = range(len(subset))
    axis.bar(
        [position - 0.18 for position in positions],
        subset["comparison_store_share"] * 100,
        width=0.36,
        label="店舗数シェア",
        color="#999999",
    )
    axis.bar(
        [position + 0.18 for position in positions],
        subset["nearest_share"] * 100,
        width=0.36,
        label="最寄りシェア",
        color="#b9302c",
    )
    axis.set_xticks(list(positions), subset["target_brand"].tolist())
    axis.set_ylabel("Share (%)")
    axis.set_title(f"{source_brand} から見た店舗数シェアと最寄りシェア")
    axis.grid(axis="y", alpha=0.2)
    axis.set_axisbelow(True)
    axis.legend()
    figure.tight_layout()
    figure.savefig(path, dpi=200)
    plt.close(figure)
    LOGGER.info("Wrote %s", path)
