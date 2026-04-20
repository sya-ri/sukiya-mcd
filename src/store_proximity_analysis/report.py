from __future__ import annotations

from pathlib import Path
from textwrap import wrap

import pandas as pd
from PIL import Image, ImageDraw, ImageFont
from matplotlib import font_manager as fm


def _metric(summary_metrics: pd.DataFrame, source_brand: str, target_brand: str) -> pd.Series:
    subset = summary_metrics.loc[
        (summary_metrics["source_brand"] == source_brand)
        & (summary_metrics["target_brand"] == target_brand)
    ]
    if subset.empty:
        raise ValueError(f"Missing metric for {source_brand} -> {target_brand}")
    return subset.iloc[0]


def _share(share_comparison: pd.DataFrame, source_brand: str, target_brand: str) -> pd.Series:
    subset = share_comparison.loc[
        (share_comparison["source_brand"] == source_brand)
        & (share_comparison["target_brand"] == target_brand)
    ]
    if subset.empty:
        raise ValueError(f"Missing share comparison for {source_brand} -> {target_brand}")
    return subset.iloc[0]


def _join_japanese(items: list[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]}、{items[1]}"
    return f"{'、'.join(items[:-1])}、{items[-1]}"


def _cap_label(plot_distance_cap_m: float) -> str:
    return f"{int(plot_distance_cap_m / 1000)}km"


def generate_report(
    summary_metrics: pd.DataFrame,
    brand_counts: pd.DataFrame,
    nearest_chain_share: pd.DataFrame,
    share_comparison: pd.DataFrame,
    output_path: Path,
    source_focus_brand: str,
    benchmark_brand: str,
    plot_distance_cap_m: float,
) -> None:
    cap_label = _cap_label(plot_distance_cap_m)
    focus_metric = _metric(summary_metrics, source_focus_brand, benchmark_brand)
    reverse_metric = _metric(summary_metrics, benchmark_brand, source_focus_brand)
    focus_share = _share(share_comparison, source_focus_brand, benchmark_brand)
    reverse_share = _share(share_comparison, benchmark_brand, source_focus_brand)
    convenience_brand = "ファミリーマート"
    brand_names = brand_counts["brand"].astype(str).tolist()
    comparison_restaurant_brands = [
        brand
        for brand in brand_names
        if brand not in {source_focus_brand, benchmark_brand, convenience_brand}
    ]
    convenience_to_benchmark = _metric(summary_metrics, convenience_brand, benchmark_brand)
    convenience_to_focus = _metric(summary_metrics, convenience_brand, source_focus_brand)
    convenience_share_to_benchmark = _share(share_comparison, convenience_brand, benchmark_brand)
    convenience_share_to_focus = _share(share_comparison, convenience_brand, source_focus_brand)

    top_from_focus = nearest_chain_share.loc[
        nearest_chain_share["source_brand"] == source_focus_brand
    ].sort_values(["share", "target_brand"], ascending=[False, True]).head(3)
    top_from_benchmark = nearest_chain_share.loc[
        nearest_chain_share["source_brand"] == benchmark_brand
    ].sort_values(["share", "target_brand"], ascending=[False, True]).head(3)
    top_from_focus_rest = nearest_chain_share.loc[
        (nearest_chain_share["source_brand"] == source_focus_brand)
        & (nearest_chain_share["target_brand"] != convenience_brand)
    ].sort_values(["share", "target_brand"], ascending=[False, True]).head(3)
    top_from_benchmark_rest = nearest_chain_share.loc[
        (nearest_chain_share["source_brand"] == benchmark_brand)
        & (nearest_chain_share["target_brand"] != convenience_brand)
    ].sort_values(["share", "target_brand"], ascending=[False, True]).head(3)
    focus_all_top = top_from_focus.iloc[0]
    benchmark_all_top = top_from_benchmark.iloc[0]
    focus_rest_top = top_from_focus_rest.iloc[0]
    benchmark_rest_top = top_from_benchmark_rest.iloc[0]
    focus_rest_share = focus_rest_top["share"] / top_from_focus_rest["share"].sum()
    benchmark_rest_share = benchmark_rest_top["share"] / top_from_benchmark_rest["share"].sum()

    markdown = f"""# すき家マクド隣接BOT検証

## 要旨
本稿は、日本全国の公式店舗座標を用いて、すき家から見て他チェーンよりもマクドナルドが近くにあるか、またマクドナルドから見て他チェーンよりもすき家が近くにあるかを検証した。比較対象には {_join_japanese(comparison_restaurant_brands)} に加え、コンビニエンスストアとしてファミリーマートを含めた。結果として、全チェーン比較ではファミリーマートが最寄りとなる割合が最も高かった。一方、外食チェーンに限定すると、すき家から見た最寄りはマクドナルド、マクドナルドから見た最寄りはすき家であり、都市伝説の核となる相互近接性は維持された。

## 1. 背景と目的
X 上では、すき家の近くにはマクドナルドがある、という都市伝説的な観察が繰り返し語られている。本稿の関心は、この印象が全国レベルの店舗配置でも観測できるかにある。重要なのは、単に近い店舗事例を列挙することではなく、他の代表的チェーンと比較したときに、すき家とマクドナルドの組み合わせが相対的に近いといえるかを数量的に示すことである。

## 2. データ
対象チェーンは、{_join_japanese(brand_names)} である。店舗一覧と座標はすべて各ブランドの公式ロケーターまたは公式配布データから取得した。したがって、本稿の比較は OSM 由来の店舗欠損には依存しない。ブランド別の公式店舗数は以下の通りである。

![ブランド別の公式店舗数](store_counts.png)

図1はブランド別の公式店舗数を示す。今回追加したファミリーマートは {int(brand_counts.loc[brand_counts['brand'] == convenience_brand, 'store_count'].iloc[0])} 店で突出して多く、マクドナルドは {int(brand_counts.loc[brand_counts['brand'] == benchmark_brand, 'store_count'].iloc[0])} 店、すき家は {int(brand_counts.loc[brand_counts['brand'] == source_focus_brand, 'store_count'].iloc[0])} 店である。このため、全チェーン比較ではファミリーマートが最寄りになりやすいことが事前に予想される。

## 3. CDFの読み方
以下で用いる CDF は、各起点ブランドの各店舗について、ある相手チェーンの最寄り店舗までの距離を集め、その累積割合を描いたものである。横軸は最近傍距離、縦軸はその距離以下に入る起点店舗の割合を表す。したがって、同じ図の中で曲線がより左にあるチェーンほど、「その起点ブランドに近く立地している割合が高い」と解釈できる。打ち切り版は横軸のみを制限した補助図であり、距離データ自体を削除したものではない。

## 4. 店舗数シェアと最寄りシェアの読み方
本稿では、単に「最寄りになりやすい」という結果をそのまま受け取らず、チェーン規模の影響を切り分けるために、店舗数シェアと最寄りシェアを比較する。店舗数シェアとは、比較対象集合の中で各チェーンが何割の店舗を持つかを表す指標である。たとえば比較対象に10ブランドがあり、そのうちあるチェーンが全店舗の20%を占めるなら、そのチェーンの店舗数シェアは20%である。

最寄りシェアとは、ある起点ブランドから見て「最も近い相手」として各チェーンが選ばれた割合である。たとえば、すき家の全店舗について最寄りの相手チェーンを1つずつ数えたとき、マクドナルドが30%の店舗で最寄りなら、すき家起点におけるマクドナルドの最寄りシェアは30%となる。

もし最寄りシェアが店舗数シェアとほぼ同じなら、そのチェーンが最寄りになりやすい理由の大半は「単に店舗数が多いから」と解釈できる。逆に、最寄りシェアが店舗数シェアを大きく上回る場合、そのチェーンは規模以上に近接配置されている可能性が高い。本稿では、この比を倍率として併記し、1倍に近いときは規模要因が中心、1倍を大きく超えるときは立地の偏りや共通した出店戦略が示唆される、と読む。

## 5. 検証結果
まず、すき家から見て外食チェーンの中ではマクドナルドが最も近いかを確認する。次に、逆方向としてマクドナルドから見て外食チェーンの中ではすき家が最も近いかを確認する。最後に、これらの結果が単純な店舗数規模だけで説明できるかを比較する。

すき家から見て、外食チェーンの中ではマクドナルドが最も近い、という仮説を検証する。

![すき家から見た全距離CDF](cdf_overall.png)

図2aは、すき家を起点にした全距離の CDF を示す。全チェーン比較ではファミリーマートの曲線が最も左にあり、最寄りシェアも {focus_all_top['target_brand']} {focus_all_top['share'] * 100:.1f}% で首位である。ただし、外食チェーンだけを見るとマクドナルドの曲線は他の外食チェーンより左側に位置している。すき家からマクドナルドへの最近傍距離の中央値は {focus_metric['median']:.1f}m、500m 以内割合は {focus_metric['share_le_500m'] * 100:.1f}%、1000m 以内割合は {focus_metric['share_le_1000m'] * 100:.1f}% であった。

![すき家から見た{cap_label}打ち切りCDF](cdf_overall_capped.png)

図2bは横軸を {int(plot_distance_cap_m):,}m で打ち切った同一データである。フルスケールでは長距離の裾が可読性を下げるが、打ち切り表示でも、外食チェーン群の中ではマクドナルドが主要距離帯で左にあるという関係は維持される。したがって、仮説1は「全チェーンではなく外食チェーン集合に限定すれば支持される」と解釈できる。

次に、マクドナルドから見て、外食チェーンの中ですき家が最も近い、という仮説を検証する。

![マクドナルドから見た全距離CDF](cdf_overall_reverse.png)

図3aは、マクドナルドを起点にした全距離の CDF を示す。ここでも全チェーン比較ではファミリーマートが最寄りシェア {benchmark_all_top['share'] * 100:.1f}% で首位である。しかし、外食チェーンに限れば、すき家の曲線は他の外食チェーンより左側に位置する。マクドナルドからすき家への最近傍距離の中央値は {reverse_metric['median']:.1f}m、500m 以内割合は {reverse_metric['share_le_500m'] * 100:.1f}%、1000m 以内割合は {reverse_metric['share_le_1000m'] * 100:.1f}% であった。

![マクドナルドから見た{cap_label}打ち切りCDF](cdf_overall_reverse_capped.png)

図3bは横軸を {int(plot_distance_cap_m):,}m で打ち切った表示である。フルスケールと同様に、外食チェーンの中では主要距離帯ですき家が最も左に位置するため、仮説2も外食チェーン集合では成立すると解釈できる。

最後に、マクドナルドとすき家はそもそも店舗数が多いので、互いに最寄りになりやすいだけではないか、という反論を検証する。そのために、各起点ブランドについて、比較対象側の店舗数シェアと実際の最寄りシェアを比較した。

![すき家から見た店舗数シェアと最寄りシェア](share_comparison_focus.png)

図4aはすき家起点の比較である。ファミリーマートを含めるとマクドナルドの店舗数シェアは {focus_share['comparison_store_share'] * 100:.1f}%、最寄りシェアは {focus_share['nearest_share'] * 100:.1f}% であり、倍率は {focus_share['uplift_vs_store_share']:.2f} 倍である。これは、コンビニを含む拡張集合でも、マクドナルドが単なる店舗数以上にすき家の近傍へ現れることを示す。

![マクドナルドから見た店舗数シェアと最寄りシェア](share_comparison_benchmark.png)

図4bはマクドナルド起点の比較である。すき家の店舗数シェアは {reverse_share['comparison_store_share'] * 100:.1f}% に対し、最寄りシェアは {reverse_share['nearest_share'] * 100:.1f}%、倍率は {reverse_share['uplift_vs_store_share']:.2f} 倍であった。逆方向でも、すき家は店舗数だけでは説明できない近接性を示す。

補足として、ファミリーマート起点でも同じ比較を行うと、ファミリーマートから見たマクドナルドの最寄りシェアは {convenience_share_to_benchmark['nearest_share'] * 100:.1f}%、店舗数シェアは {convenience_share_to_benchmark['comparison_store_share'] * 100:.1f}%、倍率は {convenience_share_to_benchmark['uplift_vs_store_share']:.2f} 倍であった。すき家についても、最寄りシェアは {convenience_share_to_focus['nearest_share'] * 100:.1f}%、店舗数シェアは {convenience_share_to_focus['comparison_store_share'] * 100:.1f}%、倍率は {convenience_share_to_focus['uplift_vs_store_share']:.2f} 倍にとどまる。ファミリーマートから見た最近傍距離の中央値は、マクドナルドが {convenience_to_benchmark['median']:.1f}m、すき家が {convenience_to_focus['median']:.1f}m である。したがって、ファミリーマート起点の近接性は観測されるものの、その強さはすき家とマクドナルドの相互近接ほど大きくなく、かなりの部分はファミリーマート自身の店舗数規模で説明できる。

![ファミリーマートから見た全距離CDF](cdf_overall_familymart.png)

図5aはファミリーマートを起点にした全距離の CDF を示す。マクドナルドが最も左に来るものの、すき家との差は `すき家 -> マクドナルド` ほど大きくない。これは、ファミリーマートが広く分布しているために、主要チェーン全般が一定程度近く見えることを示唆する。

![ファミリーマートから見た{cap_label}打ち切りCDF](cdf_overall_familymart_capped.png)

図5bはファミリーマート起点の CDF を横軸 {int(plot_distance_cap_m):,}m で打ち切った表示である。打ち切り後もマクドナルドが最も左に位置するが、すき家との差は大きくなく、主要チェーンが全般に近い帯へ集まっていることが分かる。

![ファミリーマートから見た店舗数シェアと最寄りシェア](share_comparison_familymart.png)

図5cはファミリーマート起点の店舗数シェアと最寄りシェアの比較である。マクドナルドもすき家も店舗数シェアをわずかに上回るが、その倍率はそれぞれ {convenience_share_to_benchmark['uplift_vs_store_share']:.2f} 倍、{convenience_share_to_focus['uplift_vs_store_share']:.2f} 倍にとどまる。ここから、ファミリーマート起点で見える近接性は、かなりの部分がチェーン規模によって説明できると解釈できる。

## 6. 考察
本稿の結果は、比較集合をどう置くかで解釈が分かれることを示す。全チェーン比較では、すき家から見た上位3位は {", ".join(f"{row.target_brand} {row.share * 100:.1f}%" for row in top_from_focus.itertuples(index=False))}、マクドナルドから見た上位3位は {", ".join(f"{row.target_brand} {row.share * 100:.1f}%" for row in top_from_benchmark.itertuples(index=False))} であり、ファミリーマートが首位になる。これは店舗数の規模からみて自然である。他方、ファミリーマートを除いた外食チェーン比較では、すき家から見た首位は {focus_rest_top['target_brand']} {focus_rest_share * 100:.1f}%、マクドナルドから見た首位は {benchmark_rest_top['target_brand']} {benchmark_rest_share * 100:.1f}% であり、都市伝説の核にあたる相互近接性は維持される。

もっとも、本稿はあくまで公式店舗点同士の幾何学的近接を扱ったものであり、商圏競合、道路ネットワーク、歩行導線、モール内配置といった要因は考慮していない。また、比較対象ブランドを増やせば最寄りシェアの水準は変化しうる。したがって、本稿の結論は「相互近接の傾向がある」であって、すべてのすき家の近くに必ずマクドナルドがある、という意味ではない。

## 7. 結論
公式店舗座標ベースの比較では、ファミリーマートを含む全チェーン集合では、すき家・マクドナルドの双方にとって最寄りとなる頻度が最も高いのはファミリーマートであった。一方、外食チェーンに限定すると、すき家から見て最も近いのはマクドナルドであり、マクドナルドから見て最も近いのはすき家であった。したがって、「すき家の近くにはマクドナルドがある」という都市伝説は、コンビニまで含めた一般的な最寄り比較としては成り立たないが、外食チェーン内の比較としては一定の経験的根拠があると結論づけられる。
"""
    output_path.write_text(markdown, encoding="utf-8")


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    font_candidates = ["Hiragino Sans", "Yu Gothic", "Noto Sans CJK JP", "IPAexGothic"]
    for candidate in font_candidates:
        try:
            font_path = fm.findfont(candidate, fallback_to_default=False)
            return ImageFont.truetype(font_path, size=size)
        except Exception:
            continue
    return ImageFont.load_default()


def _draw_wrapped_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    position: tuple[int, int],
    font: ImageFont.ImageFont,
    fill: tuple[int, int, int],
    max_width: int,
    line_spacing: int = 8,
) -> int:
    x, y = position
    current_y = y
    for paragraph in text.splitlines() or [""]:
        if not paragraph:
            current_y += font.size + line_spacing
            continue
        line = ""
        for char in paragraph:
            trial = line + char
            bbox = draw.textbbox((0, 0), trial, font=font)
            if bbox[2] - bbox[0] <= max_width or not line:
                line = trial
            else:
                draw.text((x, current_y), line, font=font, fill=fill)
                current_y += (bbox[3] - bbox[1]) + line_spacing
                line = char
        if line:
            bbox = draw.textbbox((0, 0), line, font=font)
            draw.text((x, current_y), line, font=font, fill=fill)
            current_y += (bbox[3] - bbox[1]) + line_spacing
    return current_y


def _resize_to_fit(image: Image.Image, max_width: int, max_height: int) -> Image.Image:
    width, height = image.size
    scale = min(max_width / width, max_height / height, 1.0)
    return image.resize((int(width * scale), int(height * scale)))


def _new_page(page_size: tuple[int, int], bg: tuple[int, int, int]) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    page = Image.new("RGB", page_size, bg)
    return page, ImageDraw.Draw(page)


def _measure_wrapped_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    max_width: int,
    line_spacing: int = 8,
) -> int:
    current_height = 0
    for paragraph in text.splitlines() or [""]:
        if not paragraph:
            current_height += font.size + line_spacing
            continue
        line = ""
        for char in paragraph:
            trial = line + char
            bbox = draw.textbbox((0, 0), trial, font=font)
            if bbox[2] - bbox[0] <= max_width or not line:
                line = trial
            else:
                current_height += (bbox[3] - bbox[1]) + line_spacing
                line = char
        if line:
            bbox = draw.textbbox((0, 0), line, font=font)
            current_height += (bbox[3] - bbox[1]) + line_spacing
    return current_height


def _parse_markdown_blocks(markdown: str) -> list[dict[str, str | int]]:
    blocks: list[dict[str, str | int]] = []
    paragraph_lines: list[str] = []

    def flush_paragraph() -> None:
        nonlocal paragraph_lines
        if paragraph_lines:
            blocks.append({"type": "paragraph", "text": "\n".join(paragraph_lines)})
            paragraph_lines = []

    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if not line:
            flush_paragraph()
            continue
        if line.startswith("## "):
            flush_paragraph()
            blocks.append({"type": "heading", "level": 2, "text": line[3:]})
            continue
        if line.startswith("# "):
            flush_paragraph()
            blocks.append({"type": "heading", "level": 1, "text": line[2:]})
            continue
        if line.startswith("!["):
            flush_paragraph()
            alt_end = line.find("]")
            path_start = line.rfind("(")
            path_end = line.rfind(")")
            if alt_end != -1 and path_start != -1 and path_end != -1 and path_end > path_start:
                blocks.append(
                    {
                        "type": "image",
                        "alt": line[2:alt_end],
                        "path": line[path_start + 1 : path_end],
                    }
                )
            continue
        paragraph_lines.append(line)

    flush_paragraph()
    return blocks


def _number_image_blocks(blocks: list[dict[str, str | int]]) -> list[dict[str, str | int]]:
    figure_labels = {
        "store_counts.png": "図1",
        "cdf_overall.png": "図2a",
        "cdf_overall_capped.png": "図2b",
        "cdf_overall_reverse.png": "図3a",
        "cdf_overall_reverse_capped.png": "図3b",
        "share_comparison_focus.png": "図4a",
        "share_comparison_benchmark.png": "図4b",
        "cdf_overall_familymart.png": "図5a",
        "cdf_overall_familymart_capped.png": "図5b",
        "share_comparison_familymart.png": "図5c",
    }
    numbered_blocks: list[dict[str, str | int]] = []

    for block in blocks:
        if str(block["type"]) != "image":
            numbered_blocks.append(block)
            continue

        alt = str(block["alt"])
        path = str(block["path"])
        prefix = figure_labels.get(path)
        numbered_alt = f"{prefix} {alt}" if prefix else alt

        numbered_blocks.append({**block, "alt": numbered_alt})

    return numbered_blocks


def generate_report_pdf(
    output_path: Path,
    report_markdown_path: Path,
    plot_distance_cap_m: float,
) -> None:
    page_size = (1654, 2339)
    margin = 110
    title_font = _load_font(54)
    heading_font = _load_font(28)
    body_font = _load_font(22)
    caption_font = _load_font(20)
    bg = (250, 248, 244)
    text_color = (28, 28, 28)

    chart_dir = output_path.parent
    markdown = report_markdown_path.read_text(encoding="utf-8")
    blocks = _number_image_blocks(_parse_markdown_blocks(markdown))

    pages: list[Image.Image] = []
    page, draw = _new_page(page_size, bg)
    y = margin
    max_width = page_size[0] - margin * 2
    max_y = page_size[1] - margin

    def new_page() -> None:
        nonlocal page, draw, y
        pages.append(page)
        page, draw = _new_page(page_size, bg)
        y = margin

    for block in blocks:
        block_type = str(block["type"])
        if block_type == "heading":
            text = str(block["text"])
            level = int(block["level"])
            font = title_font if level == 1 else heading_font
            top_spacing = body_font.size if y > margin else 0
            needed = top_spacing + _measure_wrapped_text(draw, text, font, max_width, line_spacing=8) + 18
            if y + needed > max_y:
                new_page()
                top_spacing = 0
            y += top_spacing
            y = _draw_wrapped_text(draw, text, (margin, y), font, text_color, max_width, line_spacing=8)
            y += 10 if level == 1 else 6
            continue

        if block_type == "paragraph":
            text = str(block["text"])
            needed = _measure_wrapped_text(draw, text, body_font, max_width, line_spacing=6) + 14
            if y + needed > max_y:
                new_page()
            y = _draw_wrapped_text(draw, text, (margin, y), body_font, text_color, max_width, line_spacing=6)
            y += 8
            continue

        if block_type == "image":
            alt = str(block["alt"])
            image_path = chart_dir / str(block["path"])
            caption_height = _measure_wrapped_text(draw, alt, caption_font, max_width, line_spacing=4) + 12
            available_height = max_y - y - caption_height
            if available_height < 300:
                new_page()
                available_height = max_y - y - caption_height
            if y + caption_height > max_y:
                new_page()
                available_height = max_y - y - caption_height
            y = _draw_wrapped_text(draw, alt, (margin, y), caption_font, text_color, max_width, line_spacing=4)
            y += 6
            if image_path.exists():
                chart = Image.open(image_path).convert("RGB")
                chart = _resize_to_fit(chart, max_width, max(200, available_height))
                if y + chart.size[1] > max_y and y > margin:
                    new_page()
                    y = _draw_wrapped_text(draw, alt, (margin, y), caption_font, text_color, max_width, line_spacing=4)
                    y += 6
                    chart = _resize_to_fit(chart, max_width, max_y - y)
                x = (page_size[0] - chart.size[0]) // 2
                page.paste(chart, (x, y))
                y += chart.size[1] + 12
            else:
                y = _draw_wrapped_text(draw, "図が見つかりませんでした。", (margin, y), body_font, text_color, max_width)
                y += 12

    pages.append(page)

    first, *rest = pages
    first.save(output_path, save_all=True, append_images=rest)
