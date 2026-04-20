from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class Paths:
    project_root: Path
    data_dir: Path
    official_dir: Path
    output_dir: Path


@dataclass(frozen=True)
class AppConfig:
    plot_distance_cap_m: float
    source_focus_brand: str
    benchmark_brand: str
    convenience_brand: str
    paths: Paths


CHAIN_SYNONYMS: dict[str, tuple[str, ...]] = {
    "すき家": ("すき家", "sukiya"),
    "マクドナルド": ("マクドナルド", "マック", "マクド", "mcdonald", "mcdonald's", "mcdonalds"),
    "吉野家": ("吉野家", "yoshinoya"),
    "松屋": ("松屋", "matsuya"),
    "モスバーガー": ("モスバーガー", "mos burger", "mosburger"),
    "バーガーキング": ("バーガーキング", "burger king"),
    "ケンタッキー": ("ケンタッキー", "ケンタッキーフライドチキン", "kfc", "kentucky fried chicken"),
    "ドトール": ("ドトール", "ドトールコーヒーショップ", "doutor"),
    "丸亀製麺": ("丸亀製麺", "marugame", "marugame seimen"),
    "ミスタードーナツ": ("ミスタードーナツ", "ミスド", "mister donut", "misterdonut", "misdo"),
    "サーティワン": ("サーティワン", "サーティワンアイスクリーム", "31ice", "baskin robbins", "br31"),
    "サイゼリヤ": ("サイゼリヤ", "saizeriya"),
    "ファミリーマート": ("ファミリーマート", "familymart", "family mart", "famima"),
}

TARGET_BRANDS: tuple[str, ...] = tuple(CHAIN_SYNONYMS.keys())
PREFECTURES: tuple[str, ...] = (
    "北海道",
    "青森",
    "岩手",
    "宮城",
    "秋田",
    "山形",
    "福島",
    "茨城",
    "栃木",
    "群馬",
    "埼玉",
    "千葉",
    "東京",
    "神奈川",
    "新潟",
    "富山",
    "石川",
    "福井",
    "山梨",
    "長野",
    "岐阜",
    "静岡",
    "愛知",
    "三重",
    "滋賀",
    "京都",
    "大阪",
    "兵庫",
    "奈良",
    "和歌山",
    "鳥取",
    "島根",
    "岡山",
    "広島",
    "山口",
    "徳島",
    "香川",
    "愛媛",
    "高知",
    "福岡",
    "佐賀",
    "長崎",
    "熊本",
    "大分",
    "宮崎",
    "鹿児島",
    "沖縄",
)


def build_config(project_root: Path) -> AppConfig:
    return AppConfig(
        plot_distance_cap_m=15000.0,
        source_focus_brand="すき家",
        benchmark_brand="マクドナルド",
        convenience_brand="ファミリーマート",
        paths=Paths(
            project_root=project_root,
            data_dir=project_root / "data",
            official_dir=project_root / "data" / "official",
            output_dir=project_root / "output",
        ),
    )
