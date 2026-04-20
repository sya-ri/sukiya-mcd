# すき家マクド隣接BOT検証

公式店舗データだけを使って、すき家とマクドナルドの近接性を他チェーンと比較するパイプラインです。  
駅近、道路沿い、モール内、都道府県別感度分析のような地理レイヤー依存の処理は使いません。

## 何をするか

1. 各ブランドの公式ロケーターから店舗一覧と座標を取得する
2. ブランド別の公式店舗数を集計する
3. 各店舗から他チェーンの最寄り店舗までの距離を計算する
4. CDF と店舗数シェア比較で、すき家とマクドナルドの相互近接を検証する
5. Markdown と PDF のレポートを生成する

## 対象チェーン

- すき家
- マクドナルド
- 吉野家
- 松屋
- モスバーガー
- バーガーキング
- ケンタッキー
- ドトール
- ファミリーマート

## セットアップ

```bash
cd sukiya-mcd-urban-legend-verification
mise install
mise run install
```

## 実行

公式データ取得からレポート生成まで一括で実行:

```bash
mise run run
```

既存の公式 CSV を再利用してレポートだけ再生成:

```bash
mise x -- uv run python -m store_proximity_analysis.main run --skip-fetch
```

公式店舗一覧だけ単発取得:

```bash
mise run fetch-official-counts
```

## 保存先

公式取得データ:

- `data/official/official_counts.csv`
- `data/official/official_counts_by_prefecture.csv`
- `data/official/official_stores.csv`

分析結果:

- `output/official_stores.csv`
- `output/stores_by_brand.xlsx`
- `output/store_counts.csv`
- `output/distances.parquet`
- `output/summary_metrics.csv`
- `output/nearest_chain_share.csv`
- `output/share_comparison.csv`
- `output/store_counts.png`
- `output/cdf_overall.png`
- `output/cdf_overall_capped.png`
- `output/cdf_overall_reverse.png`
- `output/cdf_overall_reverse_capped.png`
- `output/share_comparison_focus.png`
- `output/share_comparison_benchmark.png`
- `output/cdf_overall_familymart.png`
- `output/cdf_overall_familymart_capped.png`
- `output/share_comparison_familymart.png`
- `output/report.md`
- `output/report.pdf`

## 実装方針

- 店舗点は公式データのみを使う
- 近接性の比較は最近傍距離と CDF に限定する
- 「店舗数が多いだけではないか」を見るため、店舗数シェアと最寄りシェアを併記する
- 出力は再実行しやすいフラットな CSV / PNG / PDF に寄せる

## 依存ライブラリ

- `pandas`
- `requests`
- `scikit-learn`
- `matplotlib`
- `openpyxl`
- `pyarrow`
- `pypdf`
