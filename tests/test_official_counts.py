from store_proximity_analysis.official_counts import (
    _prefecture_from_address,
    _is_doutor_store_item,
    _is_kfc_store_item,
    _is_mos_store_item,
    _is_yoshinoya_store_item,
    parse_burgerking_summary_count,
    parse_matsuya_summary_count,
    parse_mcdonalds_summary_count,
    parse_mos_prefecture_counts,
    parse_sukiya_result_count,
    parse_sukiya_summary_count,
    parse_sukiya_store_details,
    parse_yoshinoya_prefecture_counts,
)


def test_parse_yoshinoya_prefecture_counts() -> None:
    html = """
    北海道/東北 110件
    北海道 33件
    青森 9件
    岩手 8件
    """
    counts = parse_yoshinoya_prefecture_counts(html)
    assert counts["北海道"] == 33
    assert counts["青森"] == 9


def test_parse_mos_prefecture_counts() -> None:
    html = """
    都道府県 加盟店 直営店 合計
    北海道 53 0 53
    青森 13 0 13
    東京 157 23 180
    """
    counts = parse_mos_prefecture_counts(html)
    assert counts["北海道"] == 53
    assert counts["東京"] == 180


def test_parse_sukiya_summary_count() -> None:
    html = "すき家は現在、国内約1,969店舗、海外652店舗(2025年3月末時点)"
    assert parse_sukiya_summary_count(html) == 1969


def test_parse_sukiya_result_count() -> None:
    html = '<p class="number">検索結果：<strong>241</strong>件 （1〜50件）</p>'
    assert parse_sukiya_result_count(html) == 241


def test_parse_sukiya_store_details() -> None:
    html = """
    <li>
      <a href="/jp/detail/2.html">
        <div class="shop"><h2>すき家　長原駅東店</h2></div>
        <dl class="address"><dt>住所：</dt><dd>東京都大田区上池台1-44-1</dd></dl>
      </a>
    </li>
    """
    details = parse_sukiya_store_details(html)
    assert details == [
        {
            "link": "/jp/detail/2.html",
            "name": "長原駅東店",
            "address": "東京都大田区上池台1-44-1",
        }
    ]


def test_parse_matsuya_summary_count() -> None:
    html = "4月 124.8 114.2 105.8 108.0 1350 1113 194 43"
    assert parse_matsuya_summary_count(html) == 1113


def test_parse_burgerking_summary_count() -> None:
    pdf_text = "バーガーキングは、このたび新規出店する店舗を合わせて 全国に352店舗となります。"
    assert parse_burgerking_summary_count(pdf_text) == 352


def test_parse_mcdonalds_summary_count() -> None:
    html = "※1 マクドナルド全2,990店舗中、2,489店舗で販売[2025年5月28日(水)時点]"
    assert parse_mcdonalds_summary_count(html) == 2990


def test_is_yoshinoya_store_item_filters_office_and_other_brand() -> None:
    assert _is_yoshinoya_store_item(
        {
            "code": "ysn_041316",
            "name": "吉野家 大森店",
            "categories": [{"name": "吉野家"}],
        }
    )
    assert not _is_yoshinoya_store_item(
        {
            "code": "ysn_000001",
            "name": "株式会社 吉野家",
            "categories": [{"name": "オフィス"}],
        }
    )
    assert not _is_yoshinoya_store_item(
        {
            "code": "hnmr_000001",
            "name": "株式会社 はなまる",
            "categories": [{"name": "オフィス"}],
        }
    )


def test_is_mos_store_item_accepts_mos_brands_and_rejects_non_mos_concepts() -> None:
    assert _is_mos_store_item({"name": "モスバーガー札幌伏見店", "bus_cd": "MOS_GREEN"})
    assert _is_mos_store_item({"name": "Stand by Mos〈東武池袋駅店〉", "bus_cd": "MOS_PR"})
    assert not _is_mos_store_item({"name": "玄米食堂あえん エキュート大宮店", "bus_cd": "AEN"})


def test_is_doutor_store_item_keeps_core_doutor_only() -> None:
    assert _is_doutor_store_item({"categories": [{"name": "ドトールコーヒーショップ"}]})
    assert not _is_doutor_store_item({"categories": [{"name": "エクセルシオール カフェ"}]})


def test_is_kfc_store_item_excludes_future_opening() -> None:
    assert _is_kfc_store_item({"extra_fields": {"OPEN日": "2025-01-01"}})
    assert not _is_kfc_store_item({"extra_fields": {"OPEN日": "2099-01-01"}})


def test_prefecture_from_address_handles_special_cases() -> None:
    assert _prefecture_from_address("東京都大田区萩中２－１１－１") == "東京"
    assert _prefecture_from_address("大阪府大阪市北区梅田3-1-1") == "大阪"
    assert _prefecture_from_address("北海道札幌市中央区北1条西2丁目") == "北海道"
