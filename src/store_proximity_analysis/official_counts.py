from __future__ import annotations

import logging
import json
import re
import time
import urllib.parse
from dataclasses import dataclass
from datetime import date
from html import unescape
from io import BytesIO
from pathlib import Path
from typing import Callable

import pandas as pd
import requests
from pypdf import PdfReader
import urllib3

from store_proximity_analysis.config import PREFECTURES, TARGET_BRANDS
from store_proximity_analysis.models import OfficialCountOutputs

LOGGER = logging.getLogger(__name__)
REQUEST_TIMEOUT_SECONDS = 120
USER_AGENT = "sukiya-mcd-urban-legend-verification/0.1 (+https://example.local)"
REQUEST_RETRY_COUNT = 3
DETAIL_FETCH_SLEEP_SECONDS = 0.2
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
MATSUYA_CATEGORY_CODE = "0101"
SUKIYA_LOCATOR_URL = "https://maps.sukiya.jp/api/search"
BURGERKING_LOCATOR_URL = "https://www.burgerking.co.jp/burgerking/BKJ0302.json"
YOSHINOYA_STORE_LIST_URL = "https://stores.yoshinoya.com/yoshinoya/api/proxy2/shop/list"
MOS_STORE_JSON_URL = "https://www.mos.jp/data/shop/shop.json"
FAMILYMART_POINTS_URL = "https://store.family.co.jp/api/points"
DOUTOR_STORE_LIST_URL = "https://pkg.navitime.co.jp/doutor/api/proxy2/shop/list"
KFC_POINTS_URL = "https://search.kfc.co.jp/api/points"
MISTERDONUT_PREFECTURE_LIST_URL = "https://md.mapion.co.jp/b/misterdonut/attr/"
MISTERDONUT_DETAIL_URL = "https://md.mapion.co.jp"
THIRTYONE_STORE_LIST_URL = "https://store.br31.jp/br31/api/proxy2/shop/list"
SAIZERIYA_LIST_URL = "https://shop.saizeriya.co.jp/sz_restaurant/spot/list"
SAIZERIYA_DETAIL_URL = "https://shop.saizeriya.co.jp"
MARUGAME_DIRECTORY_URL = "https://stores.marugame.com"
BURGERKING_REFERENCE_LON = "139.7671"
BURGERKING_REFERENCE_LAT = "35.6812"


def _session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    return session


def _fetch_text(session: requests.Session, url: str, verify: bool = True) -> str:
    last_error: Exception | None = None
    for attempt in range(REQUEST_RETRY_COUNT):
        try:
            response = session.get(url, timeout=REQUEST_TIMEOUT_SECONDS, verify=verify)
            response.raise_for_status()
            response.encoding = response.apparent_encoding or response.encoding
            return response.text
        except requests.RequestException as error:
            last_error = error
            if attempt == REQUEST_RETRY_COUNT - 1:
                break
            time.sleep(0.5 * (attempt + 1))
    assert last_error is not None
    raise last_error


def _fetch_pdf_text(session: requests.Session, url: str) -> str:
    response = session.get(url, timeout=REQUEST_TIMEOUT_SECONDS)
    response.raise_for_status()
    reader = PdfReader(BytesIO(response.content))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _html_to_text(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", text).strip()


def _normalize_prefecture_name(name: str) -> str:
    if name in {"東京都", "北海道", "京都府", "大阪府"}:
        return name.replace("都", "").replace("府", "") if name != "北海道" else name
    return name.removesuffix("県")


def _full_prefecture_name(name: str) -> str:
    if name == "北海道":
        return name
    if name == "東京":
        return "東京都"
    if name == "京都":
        return "京都府"
    if name == "大阪":
        return "大阪府"
    return f"{name}県"


def _clean_number(text: str) -> int:
    digits = re.sub(r"[^\d]", "", text)
    if not digits:
        raise ValueError(f"Could not parse integer from: {text}")
    return int(digits)


def _build_summary_row(brand: str, official_count: int, source_url: str, source_label: str) -> dict[str, object]:
    return {
        "brand": brand,
        "official_count": official_count,
        "source_url": source_url,
        "source_label": source_label,
        "observed_on": date.today().isoformat(),
    }


def _build_prefecture_rows(
    brand: str,
    counts: dict[str, int],
    source_url: str,
    source_label: str,
) -> list[dict[str, object]]:
    return [
        {
            "brand": brand,
            "prefecture": prefecture,
            "official_count": counts[prefecture],
            "source_url": source_url,
            "source_label": source_label,
            "observed_on": date.today().isoformat(),
        }
        for prefecture in PREFECTURES
        if prefecture in counts
    ]


def _build_official_store_rows(
    brand: str,
    stores: list[dict[str, object]],
    source_url: str,
    source_label: str,
) -> list[dict[str, object]]:
    return [
        {
            "brand": brand,
            "official_store_id": str(store["official_store_id"]),
            "name": str(store["name"]),
            "prefecture": str(store["prefecture"]),
            "address": str(store["address"]),
            "lat": float(store["lat"]),
            "lon": float(store["lon"]),
            "source_url": source_url,
            "source_label": source_label,
            "observed_on": date.today().isoformat(),
        }
        for store in stores
    ]


def _prefecture_from_address(address: str) -> str:
    normalized = str(address).strip()
    for prefecture in PREFECTURES:
        if normalized.startswith(_full_prefecture_name(prefecture)):
            return prefecture
    raise ValueError(f"Could not determine prefecture from address: {address}")


def _is_yoshinoya_store_item(item: dict[str, object]) -> bool:
    code = str(item.get("code", "")).strip()
    name = str(item.get("name", "")).strip()
    category_names = {str(category.get("name", "")).strip() for category in item.get("categories", [])}
    if not code.startswith("ysn_"):
        return False
    if "オフィス" in category_names or name.startswith("株式会社"):
        return False
    return "吉野家" in name


def _is_mos_store_item(item: dict[str, object]) -> bool:
    name = str(item.get("name", "")).strip()
    bus_cd = str(item.get("bus_cd", "")).strip()
    return bus_cd.startswith("MOS") or any(token in name for token in ("モス", "Mos", "MOS"))


def _is_doutor_store_item(item: dict[str, object]) -> bool:
    category_names = {str(category.get("name", "")).strip() for category in item.get("categories", [])}
    return "ドトールコーヒーショップ" in category_names


def _is_kfc_store_item(item: dict[str, object]) -> bool:
    open_on = str(item.get("extra_fields", {}).get("OPEN日", "")).strip()
    if not open_on:
        return True
    try:
        return date.fromisoformat(open_on) <= date.today()
    except ValueError:
        return True


def _prefecture_code(prefecture: str) -> str:
    return str(PREFECTURES.index(prefecture) + 1).zfill(2)


def _extract_tag_text(html: str, tag_name: str) -> str:
    match = re.search(rf"<{tag_name}[^>]*>(.*?)</{tag_name}>", html, re.DOTALL)
    if not match:
        raise ValueError(f"Could not find <{tag_name}> tag.")
    return _html_to_text(unescape(match.group(1)))


def _extract_itemprop_content(html: str, itemprop: str) -> str:
    match = re.search(rf'itemprop="{re.escape(itemprop)}" content="([^"]+)"', html)
    if not match:
        raise ValueError(f"Could not find itemprop {itemprop}.")
    return unescape(match.group(1)).strip()


def _extract_saizeriya_detail_payload(html: str) -> dict[str, str]:
    address = re.search(r'"addressName":"([^"]+)"', html)
    lat = re.search(r'"lat":"([^"]+)"', html)
    lon = re.search(r'"lon":"([^"]+)"', html)
    if not address or not lat or not lon:
        raise ValueError("Could not parse Saizeriya detail payload.")
    return {
        "address": unescape(address.group(1)),
        "lat": lat.group(1),
        "lon": lon.group(1),
    }


def _extract_marugame_page_document(html: str) -> dict[str, object]:
    match = re.search(r'pageProps: JSON\.parse\(decodeURIComponent\("([^"]+)"\)\)', html)
    if not match:
        raise ValueError("Could not find Marugame embedded page props.")
    payload = json.loads(urllib.parse.unquote(match.group(1)))
    return payload["document"]


def _collect_marugame_store_nodes(node: object) -> list[dict[str, object]]:
    stores: list[dict[str, object]] = []
    if isinstance(node, dict):
        brand_entries = node.get("c_cp_BrandName")
        coord = node.get("yextDisplayCoordinate")
        address = node.get("address")
        if isinstance(brand_entries, list) and isinstance(coord, dict) and isinstance(address, dict):
            if any(str(entry.get("value")) == "MARUGAME_SEIMEN" and bool(entry.get("selected")) for entry in brand_entries):
                stores.append(node)
        for value in node.values():
            stores.extend(_collect_marugame_store_nodes(value))
    elif isinstance(node, list):
        for item in node:
            stores.extend(_collect_marugame_store_nodes(item))
    return stores


def _fetch_misterdonut_store_detail(prefecture: str, detail_path: str) -> dict[str, object]:
    session = _session()
    detail_url = f"{MISTERDONUT_DETAIL_URL}{detail_path}"
    detail_html = _fetch_text(session, detail_url)
    address = _extract_itemprop_content(detail_html, "fullAddress")
    lat = _extract_itemprop_content(detail_html, "latitude")
    lon = _extract_itemprop_content(detail_html, "longitude")
    full_prefecture = _full_prefecture_name(prefecture)
    normalized_address = address if address.startswith(full_prefecture) else f"{full_prefecture}{address}"
    return {
        "official_store_id": detail_path.rstrip("/").split("/")[-1],
        "name": _extract_tag_text(detail_html, "h1"),
        "prefecture": prefecture,
        "address": normalized_address,
        "lat": lat,
        "lon": lon,
    }


def _fetch_saizeriya_store_detail(detail_path: str) -> dict[str, object]:
    session = _session()
    detail_url = f"{SAIZERIYA_DETAIL_URL}{detail_path}"
    detail_html = _fetch_text(session, detail_url)
    payload = _extract_saizeriya_detail_payload(detail_html)
    return {
        "official_store_id": detail_path.split("code=")[-1],
        "name": _extract_tag_text(detail_html, "h1"),
        "prefecture": _prefecture_from_address(payload["address"]),
        "address": payload["address"],
        "lat": payload["lat"],
        "lon": payload["lon"],
    }


def parse_yoshinoya_prefecture_counts(html: str) -> dict[str, int]:
    text = _html_to_text(html)
    counts: dict[str, int] = {}
    for prefecture in PREFECTURES:
        pattern = rf"{re.escape(prefecture)}\s+(\d+)件"
        match = re.search(pattern, text)
        if match:
            counts[prefecture] = int(match.group(1))
    if not counts:
        raise ValueError("No prefecture counts found on Yoshinoya store page.")
    return counts


def parse_mos_prefecture_counts(html: str) -> dict[str, int]:
    text = _html_to_text(html)
    counts: dict[str, int] = {}
    for prefecture in PREFECTURES:
        pattern = rf"{re.escape(prefecture)}\s+(\d+)\s+(\d+)\s+(\d+)"
        match = re.search(pattern, text)
        if not match:
            continue
        counts[prefecture] = int(match.group(3))
    if not counts:
        raise ValueError("No prefecture counts found on MOS store data page.")
    return counts


def parse_matsuya_prefecture_counts(html: str) -> dict[str, int]:
    pairs = re.findall(
        r'<span class="w_7_areamap_1_1-pref-name">\s*([^<\s]+)\s*</span>\s*<span class="w_7_areamap_1_1-pref-count">(\d+)件',
        html,
    )
    counts = {
        _normalize_prefecture_name(prefecture): int(count)
        for prefecture, count in pairs
        if _normalize_prefecture_name(prefecture) in PREFECTURES
    }
    if not counts:
        raise ValueError("No prefecture counts found on Matsuya locator page.")
    return counts


def parse_sukiya_summary_count(html: str) -> int:
    match = re.search(r"国内約?([\d,]+)店舗", _html_to_text(html))
    if not match:
        raise ValueError("Could not find Sukiya domestic store count.")
    return _clean_number(match.group(1))


def parse_sukiya_result_count(list_html: str) -> int:
    match = re.search(r"検索結果：<strong>([\d,]+)</strong>件", list_html)
    if not match:
        raise ValueError("Could not find Sukiya locator result count.")
    return _clean_number(match.group(1))


def parse_sukiya_store_details(list_html: str) -> list[dict[str, str]]:
    pattern = re.compile(
        r'<a href="(?P<link>/jp/detail/\d+\.html)">.*?<h2>(?P<name>.*?)</h2>.*?'
        r'<dl class="address"><dt>住所：</dt><dd>(?P<address>.*?)</dd>',
        re.DOTALL,
    )
    details: list[dict[str, str]] = []
    for match in pattern.finditer(list_html):
        name = _html_to_text(unescape(match.group("name"))).replace("すき家", "", 1).strip(" 　")
        address = _html_to_text(unescape(match.group("address")))
        details.append(
            {
                "link": match.group("link"),
                "name": name,
                "address": address,
            }
        )
    if not details:
        raise ValueError("Could not parse Sukiya store details from locator HTML.")
    return details


def parse_matsuya_summary_count(html: str) -> int:
    text = _html_to_text(html)
    match = re.search(
        r"4月\s+[\d.]+\s+[\d.]+\s+[\d.]+\s+[\d.]+\s+\d+\s+(\d+)\s+\d+\s+\d+",
        text,
    )
    if not match:
        raise ValueError("Could not find Matsuya monthly store count row.")
    return int(match.group(1))


def parse_burgerking_summary_count(pdf_text: str) -> int:
    normalized = re.sub(r"\s+", "", pdf_text)
    match = re.search(r"全国に(\d+)店舗", normalized)
    if not match:
        raise ValueError("Could not find Burger King domestic store count in PDF.")
    return int(match.group(1))


def parse_mcdonalds_summary_count(article_html: str) -> int:
    match = re.search(r"マクドナルド全([\d,]+)店舗中", _html_to_text(article_html))
    if not match:
        raise ValueError("Could not find McDonald's domestic store count in article.")
    return _clean_number(match.group(1))


def fetch_mcdonalds_prefecture_counts(session: requests.Session) -> dict[str, int]:
    counts: dict[str, int] = {}
    for prefecture in PREFECTURES:
        full_prefecture_name = _full_prefecture_name(prefecture)
        response = session.get(
            "https://map.mcdonalds.co.jp/api/poi",
            params={"q": full_prefecture_name},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        stores = response.json()
        filtered_stores = [
            store for store in stores if str(store.get("address", "")).startswith(full_prefecture_name)
        ]
        counts[prefecture] = len(filtered_stores)
    if not counts:
        raise ValueError("No prefecture counts returned from McDonald's locator API.")
    return counts


def fetch_mcdonalds_official_stores(session: requests.Session) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    source_url = "https://map.mcdonalds.co.jp/api/poi"
    source_label = "mcdonalds_locator_api"
    for prefecture in PREFECTURES:
        full_prefecture_name = _full_prefecture_name(prefecture)
        response = session.get(
            source_url,
            params={"q": full_prefecture_name},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        stores = response.json()
        filtered_stores = [
            {
                "official_store_id": store["key"],
                "name": store["name"],
                "prefecture": prefecture,
                "address": store["address"],
                "lat": store["latitude"],
                "lon": store["longitude"],
            }
            for store in stores
            if str(store.get("address", "")).startswith(full_prefecture_name)
        ]
        rows.extend(_build_official_store_rows("マクドナルド", filtered_stores, source_url, source_label))
    return pd.DataFrame(rows)


def fetch_sukiya_prefecture_counts_and_stores(session: requests.Session) -> tuple[dict[str, int], pd.DataFrame]:
    counts: dict[str, int] = {}
    rows: list[dict[str, object]] = []
    for prefecture in PREFECTURES:
        address_query = _full_prefecture_name(prefecture)
        response = session.post(
            SUKIYA_LOCATOR_URL,
            data={"address": address_query},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
        total = parse_sukiya_result_count(str(payload["list"]))
        counts[prefecture] = total
        if total == 0:
            continue
        if len(payload.get("mapdata", [])) < total:
            response = session.post(
                SUKIYA_LOCATOR_URL,
                data={"morelist": total},
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            payload = response.json()
        detail_map = {
            detail["link"]: detail
            for detail in parse_sukiya_store_details(str(payload["list"]))
        }
        stores = []
        for item in payload["mapdata"]:
            link = str(item["link"])
            detail = detail_map.get(link, {})
            stores.append(
                {
                    "official_store_id": Path(link).stem,
                    "name": detail.get("name") or str(item["name"]),
                    "prefecture": prefecture,
                    "address": detail.get("address") or address_query,
                    "lat": item["lat"],
                    "lon": item["lng"],
                }
            )
        stores = [
            store
            for store in stores
            if str(store["address"]).startswith(address_query)
        ]
        counts[prefecture] = len(stores)
        rows.extend(_build_official_store_rows("すき家", stores, SUKIYA_LOCATOR_URL, "sukiya_locator_api"))
    return counts, pd.DataFrame(rows)


def _matsuya_api_params(prefecture_code: int, limit: int, offset: int = 0) -> dict[str, object]:
    return {
        "address": f"{prefecture_code:02d}",
        "search": "address",
        "category": MATSUYA_CATEGORY_CODE,
        "limit": limit,
        "offset": offset,
        "ex-code": "only.prior",
        "ignore-i18n": "true",
        "exclude-i18n": "detail-text",
    }


def fetch_matsuya_prefecture_counts_and_stores(session: requests.Session) -> tuple[dict[str, int], pd.DataFrame]:
    url = "https://pkg.navitime.co.jp/matsuyafoods/api/proxy2/shop/list"
    counts: dict[str, int] = {}
    rows: list[dict[str, object]] = []
    for prefecture_code, prefecture in enumerate(PREFECTURES, start=1):
        first_response = session.get(
            url,
            params=_matsuya_api_params(prefecture_code=prefecture_code, limit=1),
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        first_response.raise_for_status()
        first_payload = first_response.json()
        total = int(first_payload["count"]["total"])
        counts[prefecture] = total
        if total == 0:
            continue
        response = session.get(
            url,
            params=_matsuya_api_params(prefecture_code=prefecture_code, limit=total),
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
        stores = [
            {
                "official_store_id": item["code"],
                "name": item["name"],
                "prefecture": prefecture,
                "address": item["address_name"],
                "lat": item["coord"]["lat"],
                "lon": item["coord"]["lon"],
            }
            for item in payload["items"]
        ]
        rows.extend(_build_official_store_rows("松屋", stores, url, "matsuya_locator_api"))
    return counts, pd.DataFrame(rows)


def _burgerking_request_message(body: dict[str, object]) -> dict[str, str]:
    return {
        "message": (
            '{"header":{"result":true,"error_code":"","error_text":"","info_text":"","message_version":"",'
            '"login_session_id":"","trcode":"BKJ0302","cdCallChnn":"01"},"body":'
            + json.dumps(body, ensure_ascii=False, separators=(",", ":"))
            + "}"
        )
    }


def fetch_burgerking_prefecture_counts_and_stores(session: requests.Session) -> tuple[dict[str, int], pd.DataFrame]:
    counts: dict[str, int] = {}
    rows: list[dict[str, object]] = []
    headers = {"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"}

    for prefecture in PREFECTURES:
        full_prefecture_name = _full_prefecture_name(prefecture)
        body = {
            "tpSearchStore": "03",
            "searchKeyword": full_prefecture_name,
            "storeServiceCode": [""],
            "sort": "01",
            "xCoordinates": BURGERKING_REFERENCE_LON,
            "yCoordinates": BURGERKING_REFERENCE_LAT,
            "page": 1,
            "dataCount": 500,
        }
        response = session.post(
            BURGERKING_LOCATOR_URL,
            data=_burgerking_request_message(body),
            headers=headers,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
        raw_stores = payload["body"]["data"]
        total = int(payload["body"]["dataCount"])
        if len(raw_stores) < total:
            body["dataCount"] = total
            response = session.post(
                BURGERKING_LOCATOR_URL,
                data=_burgerking_request_message(body),
                headers=headers,
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            payload = response.json()
            raw_stores = payload["body"]["data"]

        stores = [
            {
                "official_store_id": store["storCd"],
                "name": store["storNm"],
                "prefecture": prefecture,
                "address": store["storAddr"],
                "lat": float(store["storCoordY"]),
                "lon": float(store["storCoordX"]),
            }
            for store in raw_stores
            if str(store.get("storAddr", "")).strip().startswith(full_prefecture_name)
        ]
        counts[prefecture] = len(stores)
        rows.extend(_build_official_store_rows("バーガーキング", stores, BURGERKING_LOCATOR_URL, "burgerking_locator_api"))

    return counts, pd.DataFrame(rows)


def fetch_yoshinoya_prefecture_counts_and_stores(session: requests.Session) -> tuple[dict[str, int], pd.DataFrame]:
    rows: list[dict[str, object]] = []
    for prefecture_code, prefecture in enumerate(PREFECTURES, start=1):
        response = session.get(
            YOSHINOYA_STORE_LIST_URL,
            params={"address": f"{prefecture_code:02d}", "search": "address", "limit": 500},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
        stores = []
        for item in payload["items"]:
            if not _is_yoshinoya_store_item(item):
                continue
            code = str(item.get("code", ""))
            name = str(item.get("name", "")).strip()
            stores.append(
                {
                    "official_store_id": code,
                    "name": name,
                    "prefecture": prefecture,
                    "address": item["address_name"],
                    "lat": item["coord"]["lat"],
                    "lon": item["coord"]["lon"],
                }
            )
        rows.extend(_build_official_store_rows("吉野家", stores, YOSHINOYA_STORE_LIST_URL, "yoshinoya_locator_api"))

    official_stores = pd.DataFrame(rows)
    counts = (
        official_stores.groupby("prefecture").size().reindex(PREFECTURES, fill_value=0).astype(int).to_dict()
        if not official_stores.empty
        else {prefecture: 0 for prefecture in PREFECTURES}
    )
    return counts, official_stores


def fetch_mos_prefecture_counts_and_stores(session: requests.Session) -> tuple[dict[str, int], pd.DataFrame]:
    response = session.get(MOS_STORE_JSON_URL, timeout=REQUEST_TIMEOUT_SECONDS)
    response.raise_for_status()
    payload = response.json()
    stores = []
    for item in payload["shops"]:
        if not _is_mos_store_item(item):
            continue
        name = str(item.get("name", "")).strip()
        prefecture = _normalize_prefecture_name(str(item.get("pref_name", "")).strip())
        if prefecture not in PREFECTURES:
            continue
        stores.append(
            {
                "official_store_id": item["shop_cd"],
                "name": name,
                "prefecture": prefecture,
                "address": item["addr_all"],
                "lat": item["lat"],
                "lon": item["lon"],
            }
        )
    official_stores = pd.DataFrame(
        _build_official_store_rows("モスバーガー", stores, MOS_STORE_JSON_URL, "mos_shop_json")
    )
    counts = (
        official_stores.groupby("prefecture").size().reindex(PREFECTURES, fill_value=0).astype(int).to_dict()
        if not official_stores.empty
        else {prefecture: 0 for prefecture in PREFECTURES}
    )
    return counts, official_stores


def fetch_familymart_prefecture_counts_and_stores(session: requests.Session) -> tuple[dict[str, int], pd.DataFrame]:
    response = session.get(
        FAMILYMART_POINTS_URL,
        headers={"Sl-As": "2527 1234"},
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    payload = response.json()
    rows: list[dict[str, object]] = []
    for item in payload["items"]:
        prefecture = _prefecture_from_address(str(item["address"]))
        rows.append(
            {
                "official_store_id": item["key"],
                "name": item["name"],
                "prefecture": prefecture,
                "address": item["address"],
                "lat": item["latitude"],
                "lon": item["longitude"],
            }
        )
    official_stores = pd.DataFrame(
        _build_official_store_rows("ファミリーマート", rows, FAMILYMART_POINTS_URL, "familymart_locator_api")
    )
    counts = (
        official_stores.groupby("prefecture").size().reindex(PREFECTURES, fill_value=0).astype(int).to_dict()
        if not official_stores.empty
        else {prefecture: 0 for prefecture in PREFECTURES}
    )
    return counts, official_stores


def fetch_doutor_prefecture_counts_and_stores(session: requests.Session) -> tuple[dict[str, int], pd.DataFrame]:
    payload_items: list[dict[str, object]] = []
    offset = 0
    limit = 500
    total = None
    while total is None or offset < total:
        response = session.get(
            DOUTOR_STORE_LIST_URL,
            params={"limit": limit, "offset": offset},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
        if total is None:
            total = int(payload["count"]["total"])
        items = list(payload["items"])
        payload_items.extend(items)
        offset += len(items)
        if not items:
            break
    rows: list[dict[str, object]] = []
    for item in payload_items:
        if not _is_doutor_store_item(item):
            continue
        prefecture = _prefecture_from_address(str(item["address_name"]))
        coord = item.get("coord", {})
        rows.append(
            {
                "official_store_id": item["code"],
                "name": item["name"],
                "prefecture": prefecture,
                "address": item["address_name"],
                "lat": coord["lat"],
                "lon": coord["lon"],
            }
        )
    official_stores = pd.DataFrame(
        _build_official_store_rows("ドトール", rows, DOUTOR_STORE_LIST_URL, "doutor_locator_api")
    )
    counts = (
        official_stores.groupby("prefecture").size().reindex(PREFECTURES, fill_value=0).astype(int).to_dict()
        if not official_stores.empty
        else {prefecture: 0 for prefecture in PREFECTURES}
    )
    return counts, official_stores


def fetch_kfc_prefecture_counts_and_stores(session: requests.Session) -> tuple[dict[str, int], pd.DataFrame]:
    response = session.get(
        KFC_POINTS_URL,
        params={"limit": 5000, "start": 0},
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    payload = response.json()
    rows: list[dict[str, object]] = []
    for item in payload["items"]:
        if not _is_kfc_store_item(item):
            continue
        prefecture = _prefecture_from_address(str(item["address"]))
        rows.append(
            {
                "official_store_id": item["key"],
                "name": item["name"],
                "prefecture": prefecture,
                "address": item["address"],
                "lat": item["latitude"],
                "lon": item["longitude"],
            }
        )
    official_stores = pd.DataFrame(
        _build_official_store_rows("ケンタッキー", rows, KFC_POINTS_URL, "kfc_locator_api")
    )
    counts = (
        official_stores.groupby("prefecture").size().reindex(PREFECTURES, fill_value=0).astype(int).to_dict()
        if not official_stores.empty
        else {prefecture: 0 for prefecture in PREFECTURES}
    )
    return counts, official_stores


def fetch_thirtyone_prefecture_counts_and_stores(session: requests.Session) -> tuple[dict[str, int], pd.DataFrame]:
    payload_items: list[dict[str, object]] = []
    offset = 0
    limit = 500
    total = None
    while total is None or offset < total:
        response = session.get(
            THIRTYONE_STORE_LIST_URL,
            params={"limit": limit, "offset": offset},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
        if total is None:
            total = int(payload["count"]["total"])
        items = list(payload["items"])
        payload_items.extend(items)
        offset += len(items)
        if not items:
            break

    rows: list[dict[str, object]] = []
    for item in payload_items:
        prefecture = _prefecture_from_address(str(item["address_name"]))
        coord = item.get("coord", {})
        rows.append(
            {
                "official_store_id": item["code"],
                "name": item["name"],
                "prefecture": prefecture,
                "address": item["address_name"],
                "lat": coord["lat"],
                "lon": coord["lon"],
            }
        )
    official_stores = pd.DataFrame(
        _build_official_store_rows("サーティワン", rows, THIRTYONE_STORE_LIST_URL, "thirtyone_locator_api")
    )
    counts = (
        official_stores.groupby("prefecture").size().reindex(PREFECTURES, fill_value=0).astype(int).to_dict()
        if not official_stores.empty
        else {prefecture: 0 for prefecture in PREFECTURES}
    )
    return counts, official_stores


def fetch_marugame_prefecture_counts_and_stores(session: requests.Session) -> tuple[dict[str, int], pd.DataFrame]:
    rows: list[dict[str, object]] = []
    for prefecture in PREFECTURES:
        prefecture_slug = urllib.parse.quote(_full_prefecture_name(prefecture))
        html = _fetch_text(session, f"{MARUGAME_DIRECTORY_URL}/{prefecture_slug}/")
        document = _extract_marugame_page_document(html)
        store_nodes = _collect_marugame_store_nodes(document.get("dm_directoryChildren", []))
        for store in store_nodes:
            address = store.get("address", {})
            coord = store.get("yextDisplayCoordinate", {})
            rows.append(
                {
                    "official_store_id": str(store["id"]),
                    "name": str(store["name"]),
                    "prefecture": prefecture,
                    "address": _full_prefecture_name(prefecture) + str(address.get("city", "")) + str(address.get("line1", "")) + str(address.get("line2", "")),
                    "lat": coord["latitude"],
                    "lon": coord["longitude"],
                }
            )
    official_stores = pd.DataFrame(
        _build_official_store_rows("丸亀製麺", rows, MARUGAME_DIRECTORY_URL, "marugame_directory_html")
    )
    counts = (
        official_stores.groupby("prefecture").size().reindex(PREFECTURES, fill_value=0).astype(int).to_dict()
        if not official_stores.empty
        else {prefecture: 0 for prefecture in PREFECTURES}
    )
    return counts, official_stores


def fetch_misterdonut_prefecture_counts_and_stores(session: requests.Session) -> tuple[dict[str, int], pd.DataFrame]:
    detail_urls: list[tuple[str, str]] = []
    for prefecture in PREFECTURES:
        pref_code = _prefecture_code(prefecture)
        first_page = session.get(
            MISTERDONUT_PREFECTURE_LIST_URL,
            params={"t": "attr_con", "kencode": pref_code},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        first_page.raise_for_status()
        first_html = first_page.text
        pager_match = re.search(r'class="pager-num">(\d+)/(\d+)</li>', first_html)
        total_pages = int(pager_match.group(2)) if pager_match else 1
        page_htmls = [first_html]
        for page_number in range(2, total_pages + 1):
            response = session.get(
                MISTERDONUT_PREFECTURE_LIST_URL,
                params={"start": page_number, "t": "attr_con", "kencode": pref_code},
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            page_htmls.append(response.text)
        for html in page_htmls:
            detail_urls.extend((prefecture, path) for path in re.findall(r'/b/misterdonut/info/\d+/', html))

    rows: list[dict[str, object]] = []
    for prefecture, detail_path in dict.fromkeys(detail_urls):
        rows.append(_fetch_misterdonut_store_detail(prefecture, detail_path))
        time.sleep(DETAIL_FETCH_SLEEP_SECONDS)

    official_stores = pd.DataFrame(
        _build_official_store_rows("ミスタードーナツ", rows, MISTERDONUT_PREFECTURE_LIST_URL, "misterdonut_locator_html")
    )
    counts = (
        official_stores.groupby("prefecture").size().reindex(PREFECTURES, fill_value=0).astype(int).to_dict()
        if not official_stores.empty
        else {prefecture: 0 for prefecture in PREFECTURES}
    )
    return counts, official_stores


def fetch_saizeriya_prefecture_counts_and_stores(session: requests.Session) -> tuple[dict[str, int], pd.DataFrame]:
    first_page_html = _fetch_text(session, f"{SAIZERIYA_LIST_URL}?type=search")
    total_match = re.search(r"var K=(\d+),", first_page_html)
    if not total_match:
        raise ValueError("Could not determine Saizeriya total store count.")
    expected_total = int(total_match.group(1))

    detail_paths: list[str] = []
    page = 1
    while len(dict.fromkeys(detail_paths)) < expected_total:
        page_html = first_page_html if page == 1 else _fetch_text(session, f"{SAIZERIYA_LIST_URL}?type=search&page={page}")
        page_links = re.findall(r'/sz_restaurant/spot/detail\?code=[^"\']+', page_html)
        if not page_links:
            break
        detail_paths.extend(page_links)
        page += 1

    rows: list[dict[str, object]] = []
    for detail_path in dict.fromkeys(detail_paths):
        rows.append(_fetch_saizeriya_store_detail(detail_path))
        time.sleep(DETAIL_FETCH_SLEEP_SECONDS)

    official_stores = pd.DataFrame(
        _build_official_store_rows("サイゼリヤ", rows, SAIZERIYA_LIST_URL, "saizeriya_locator_html")
    )
    counts = (
        official_stores.groupby("prefecture").size().reindex(PREFECTURES, fill_value=0).astype(int).to_dict()
        if not official_stores.empty
        else {prefecture: 0 for prefecture in PREFECTURES}
    )
    return counts, official_stores


def _crawl_mcdonalds_news_article_urls(session: requests.Session) -> list[str]:
    article_urls: list[str] = []
    for year in ("2026", "2025"):
        html = _fetch_text(session, f"https://www.mcdonalds.co.jp/company/news/{year}/")
        for relative_url in re.findall(r"/company/news/\d{4}/[0-9a-z]+/?", html):
            full_url = f"https://www.mcdonalds.co.jp{relative_url}"
            if full_url not in article_urls:
                article_urls.append(full_url)
    return article_urls


def _scrape_summary_from_single_page(
    session: requests.Session,
    brand: str,
    url: str,
    source_label: str,
    parser: Callable[[str], int],
) -> dict[str, object]:
    html = _fetch_text(session, url)
    return _build_summary_row(brand, parser(html), url, source_label)


def _scrape_yoshinoya(session: requests.Session) -> OfficialCountOutputs:
    prefecture_counts, official_stores = fetch_yoshinoya_prefecture_counts_and_stores(session)
    summary = pd.DataFrame(
        [_build_summary_row("吉野家", sum(prefecture_counts.values()), YOSHINOYA_STORE_LIST_URL, "yoshinoya_locator_api")]
    )
    by_prefecture = pd.DataFrame(
        _build_prefecture_rows("吉野家", prefecture_counts, YOSHINOYA_STORE_LIST_URL, "yoshinoya_locator_api")
    )
    return OfficialCountOutputs(summary=summary, by_prefecture=by_prefecture, official_stores=official_stores)


def _scrape_mos(session: requests.Session) -> OfficialCountOutputs:
    prefecture_counts, official_stores = fetch_mos_prefecture_counts_and_stores(session)
    summary = pd.DataFrame(
        [_build_summary_row("モスバーガー", sum(prefecture_counts.values()), MOS_STORE_JSON_URL, "mos_shop_json")]
    )
    by_prefecture = pd.DataFrame(
        _build_prefecture_rows("モスバーガー", prefecture_counts, MOS_STORE_JSON_URL, "mos_shop_json")
    )
    return OfficialCountOutputs(summary=summary, by_prefecture=by_prefecture, official_stores=official_stores)


def _scrape_sukiya(session: requests.Session) -> OfficialCountOutputs:
    url = "https://recruit.sukiya.jp/aboutus/history.html"
    prefecture_counts, official_stores = fetch_sukiya_prefecture_counts_and_stores(session)
    summary = pd.DataFrame(
        [
            _build_summary_row(
                "すき家",
                sum(prefecture_counts.values()),
                SUKIYA_LOCATOR_URL,
                "sukiya_locator_api",
            )
        ]
    )
    by_prefecture = pd.DataFrame(
        _build_prefecture_rows("すき家", prefecture_counts, SUKIYA_LOCATOR_URL, "sukiya_locator_api")
    )
    return OfficialCountOutputs(summary=summary, by_prefecture=by_prefecture, official_stores=official_stores)


def _scrape_matsuya(session: requests.Session) -> OfficialCountOutputs:
    locator_url = "https://pkg.navitime.co.jp/matsuyafoods/api/proxy2/shop/list"
    prefecture_counts, official_stores = fetch_matsuya_prefecture_counts_and_stores(session)
    summary = pd.DataFrame(
        [
            _build_summary_row(
                "松屋",
                sum(prefecture_counts.values()),
                locator_url,
                "matsuya_locator_api",
            )
        ]
    )
    by_prefecture = pd.DataFrame(
        _build_prefecture_rows("松屋", prefecture_counts, locator_url, "matsuya_locator_api")
    )
    return OfficialCountOutputs(summary=summary, by_prefecture=by_prefecture, official_stores=official_stores)


def _scrape_mcdonalds(session: requests.Session) -> OfficialCountOutputs:
    locator_url = "https://map.mcdonalds.co.jp/api/poi"
    prefecture_counts = fetch_mcdonalds_prefecture_counts(session)
    official_stores = fetch_mcdonalds_official_stores(session)
    summary = pd.DataFrame(
        [
            _build_summary_row(
                "マクドナルド",
                sum(prefecture_counts.values()),
                locator_url,
                "mcdonalds_locator_api",
            )
        ]
    )
    by_prefecture = pd.DataFrame(
        _build_prefecture_rows("マクドナルド", prefecture_counts, locator_url, "mcdonalds_locator_api")
    )
    return OfficialCountOutputs(summary=summary, by_prefecture=by_prefecture, official_stores=official_stores)


def _scrape_burgerking(session: requests.Session) -> OfficialCountOutputs:
    prefecture_counts, official_stores = fetch_burgerking_prefecture_counts_and_stores(session)
    summary = pd.DataFrame(
        [
            _build_summary_row(
                "バーガーキング",
                sum(prefecture_counts.values()),
                BURGERKING_LOCATOR_URL,
                "burgerking_locator_api",
            )
        ]
    )
    by_prefecture = pd.DataFrame(
        _build_prefecture_rows("バーガーキング", prefecture_counts, BURGERKING_LOCATOR_URL, "burgerking_locator_api")
    )
    return OfficialCountOutputs(summary=summary, by_prefecture=by_prefecture, official_stores=official_stores)


def _scrape_familymart(session: requests.Session) -> OfficialCountOutputs:
    prefecture_counts, official_stores = fetch_familymart_prefecture_counts_and_stores(session)
    summary = pd.DataFrame(
        [
            _build_summary_row(
                "ファミリーマート",
                sum(prefecture_counts.values()),
                FAMILYMART_POINTS_URL,
                "familymart_locator_api",
            )
        ]
    )
    by_prefecture = pd.DataFrame(
        _build_prefecture_rows("ファミリーマート", prefecture_counts, FAMILYMART_POINTS_URL, "familymart_locator_api")
    )
    return OfficialCountOutputs(summary=summary, by_prefecture=by_prefecture, official_stores=official_stores)


def _scrape_doutor(session: requests.Session) -> OfficialCountOutputs:
    prefecture_counts, official_stores = fetch_doutor_prefecture_counts_and_stores(session)
    summary = pd.DataFrame(
        [
            _build_summary_row(
                "ドトール",
                sum(prefecture_counts.values()),
                DOUTOR_STORE_LIST_URL,
                "doutor_locator_api",
            )
        ]
    )
    by_prefecture = pd.DataFrame(
        _build_prefecture_rows("ドトール", prefecture_counts, DOUTOR_STORE_LIST_URL, "doutor_locator_api")
    )
    return OfficialCountOutputs(summary=summary, by_prefecture=by_prefecture, official_stores=official_stores)


def _scrape_kfc(session: requests.Session) -> OfficialCountOutputs:
    prefecture_counts, official_stores = fetch_kfc_prefecture_counts_and_stores(session)
    summary = pd.DataFrame(
        [
            _build_summary_row(
                "ケンタッキー",
                sum(prefecture_counts.values()),
                KFC_POINTS_URL,
                "kfc_locator_api",
            )
        ]
    )
    by_prefecture = pd.DataFrame(
        _build_prefecture_rows("ケンタッキー", prefecture_counts, KFC_POINTS_URL, "kfc_locator_api")
    )
    return OfficialCountOutputs(summary=summary, by_prefecture=by_prefecture, official_stores=official_stores)


def _scrape_thirtyone(session: requests.Session) -> OfficialCountOutputs:
    prefecture_counts, official_stores = fetch_thirtyone_prefecture_counts_and_stores(session)
    summary = pd.DataFrame(
        [
            _build_summary_row(
                "サーティワン",
                sum(prefecture_counts.values()),
                THIRTYONE_STORE_LIST_URL,
                "thirtyone_locator_api",
            )
        ]
    )
    by_prefecture = pd.DataFrame(
        _build_prefecture_rows("サーティワン", prefecture_counts, THIRTYONE_STORE_LIST_URL, "thirtyone_locator_api")
    )
    return OfficialCountOutputs(summary=summary, by_prefecture=by_prefecture, official_stores=official_stores)


def _scrape_misterdonut(session: requests.Session) -> OfficialCountOutputs:
    prefecture_counts, official_stores = fetch_misterdonut_prefecture_counts_and_stores(session)
    summary = pd.DataFrame(
        [
            _build_summary_row(
                "ミスタードーナツ",
                sum(prefecture_counts.values()),
                MISTERDONUT_PREFECTURE_LIST_URL,
                "misterdonut_locator_html",
            )
        ]
    )
    by_prefecture = pd.DataFrame(
        _build_prefecture_rows("ミスタードーナツ", prefecture_counts, MISTERDONUT_PREFECTURE_LIST_URL, "misterdonut_locator_html")
    )
    return OfficialCountOutputs(summary=summary, by_prefecture=by_prefecture, official_stores=official_stores)


def _scrape_saizeriya(session: requests.Session) -> OfficialCountOutputs:
    prefecture_counts, official_stores = fetch_saizeriya_prefecture_counts_and_stores(session)
    summary = pd.DataFrame(
        [
            _build_summary_row(
                "サイゼリヤ",
                sum(prefecture_counts.values()),
                SAIZERIYA_LIST_URL,
                "saizeriya_locator_html",
            )
        ]
    )
    by_prefecture = pd.DataFrame(
        _build_prefecture_rows("サイゼリヤ", prefecture_counts, SAIZERIYA_LIST_URL, "saizeriya_locator_html")
    )
    return OfficialCountOutputs(summary=summary, by_prefecture=by_prefecture, official_stores=official_stores)


def _scrape_marugame(session: requests.Session) -> OfficialCountOutputs:
    prefecture_counts, official_stores = fetch_marugame_prefecture_counts_and_stores(session)
    summary = pd.DataFrame(
        [
            _build_summary_row(
                "丸亀製麺",
                sum(prefecture_counts.values()),
                MARUGAME_DIRECTORY_URL,
                "marugame_directory_html",
            )
        ]
    )
    by_prefecture = pd.DataFrame(
        _build_prefecture_rows("丸亀製麺", prefecture_counts, MARUGAME_DIRECTORY_URL, "marugame_directory_html")
    )
    return OfficialCountOutputs(summary=summary, by_prefecture=by_prefecture, official_stores=official_stores)


SCRAPERS: dict[str, Callable[[requests.Session], OfficialCountOutputs]] = {
    "すき家": _scrape_sukiya,
    "マクドナルド": _scrape_mcdonalds,
    "吉野家": _scrape_yoshinoya,
    "松屋": _scrape_matsuya,
    "モスバーガー": _scrape_mos,
    "バーガーキング": _scrape_burgerking,
    "ケンタッキー": _scrape_kfc,
    "ドトール": _scrape_doutor,
    "丸亀製麺": _scrape_marugame,
    "ミスタードーナツ": _scrape_misterdonut,
    "サーティワン": _scrape_thirtyone,
    "サイゼリヤ": _scrape_saizeriya,
    "ファミリーマート": _scrape_familymart,
}


def fetch_official_counts(brands: tuple[str, ...] = TARGET_BRANDS) -> OfficialCountOutputs:
    session = _session()
    summary_frames: list[pd.DataFrame] = []
    prefecture_frames: list[pd.DataFrame] = []
    official_store_frames: list[pd.DataFrame] = []
    for brand in brands:
        scraper = SCRAPERS.get(brand)
        if scraper is None:
            LOGGER.warning("No official-count scraper configured for brand: %s", brand)
            continue
        try:
            outputs = scraper(session)
        except Exception as error:
            LOGGER.warning("Failed to scrape official counts for %s: %s", brand, error)
            continue
        summary_frames.append(outputs.summary)
        if not outputs.by_prefecture.empty:
            prefecture_frames.append(outputs.by_prefecture)
        if not outputs.official_stores.empty:
            official_store_frames.append(outputs.official_stores)

    summary = pd.concat(summary_frames, ignore_index=True) if summary_frames else pd.DataFrame(
        columns=["brand", "official_count", "source_url", "source_label", "observed_on"]
    )
    by_prefecture = (
        pd.concat(prefecture_frames, ignore_index=True)
        if prefecture_frames
        else pd.DataFrame(columns=["brand", "prefecture", "official_count", "source_url", "source_label", "observed_on"])
    )
    official_stores = (
        pd.concat(official_store_frames, ignore_index=True)
        if official_store_frames
        else pd.DataFrame(
            columns=["brand", "official_store_id", "name", "prefecture", "address", "lat", "lon", "source_url", "source_label", "observed_on"]
        )
    )
    return OfficialCountOutputs(
        summary=summary.sort_values("brand").reset_index(drop=True),
        by_prefecture=by_prefecture.sort_values(["brand", "prefecture"]).reset_index(drop=True),
        official_stores=official_stores.sort_values(["brand", "prefecture", "official_store_id"]).reset_index(drop=True),
    )


def write_official_counts(outputs: OfficialCountOutputs, raw_dir: Path) -> None:
    summary_path = raw_dir / "official_counts.csv"
    prefecture_path = raw_dir / "official_counts_by_prefecture.csv"
    official_stores_path = raw_dir / "official_stores.csv"
    outputs.summary.to_csv(summary_path, index=False)
    outputs.by_prefecture.to_csv(prefecture_path, index=False)
    outputs.official_stores.to_csv(official_stores_path, index=False)
    LOGGER.info("Wrote %s", summary_path)
    LOGGER.info("Wrote %s", prefecture_path)
    LOGGER.info("Wrote %s", official_stores_path)
