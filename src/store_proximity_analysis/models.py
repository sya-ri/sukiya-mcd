from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class OfficialCountOutputs:
    summary: pd.DataFrame
    by_prefecture: pd.DataFrame
    official_stores: pd.DataFrame
