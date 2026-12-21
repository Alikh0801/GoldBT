"""Fundamental data mənbələri: FRED, CFTC COT, iqtisadi təqvim, xəbər başlıqları.

Açar tələb olunmur. FRED_API_KEY (GitHub Secrets) varsa FRED rəsmi API ilə oxunur, yoxdursa
və ya API cavab vermirsə ictimai CSV ilə."""

from __future__ import annotations

import io
import logging
import os
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime

import pandas as pd
import requests

log = logging.getLogger(__name__)

UA = {"User-Agent": "goldbt-analysis/0.1"}

# Qızıl üçün əsas makro sıralar (FRED, gündəlik).
FRED_SERIES = {
    "DFII10": "10 illik real gəlirlik (TIPS)",
    "DGS10": "10 illik nominal gəlirlik",
    "DGS2": "2 illik gəlirlik (FED gözləntiləri)",
    "T10YIE": "10 illik breakeven inflyasiya",
    "DTWEXBGS": "Geniş dollar indeksi",
    "VIXCLS": "VIX (risk iştahı)",
}


def fetch_fred(series_id: str, start: str, session: requests.Session | None = None) -> pd.Series:
    s = session or requests
    url = "https://fred.stlouisfed.org/graph/fredgraph.csv"
    # FRED tanımadığı User-Agent-ləri ləngidir, ona görə standart requests başlığı istifadə olunur.
    resp = s.get(url, params={"id": series_id, "cosd": start}, timeout=60)
    resp.raise_for_status()
    df = pd.read_csv(io.StringIO(resp.text))
    date_col = df.columns[0]
    values = pd.to_numeric(df[series_id], errors="coerce")
    out = pd.Series(values.to_numpy(), index=pd.to_datetime(df[date_col]), name=series_id)
    return out.dropna()


FRED_API = "https://api.stlouisfed.org/fred/series/observations"


def fetch_fred_api(series_id: str, start: str, key: str, session: requests.Session | None = None) -> pd.Series:
    """FRED rəsmi API-si. Açar URL-in içində gedir, ona görə xəta mətnində URL göstərilmir."""
    s = session or requests
    try:
        resp = s.get(FRED_API, params={"series_id": series_id, "observation_start": start,
                                       "api_key": key, "file_type": "json"}, timeout=60)
    except requests.RequestException as exc:
        raise RuntimeError(f"FRED API: {type(exc).__name__}") from None
    if resp.status_code != 200:
        raise RuntimeError(f"FRED API: HTTP {resp.status_code}")
    try:
        obs = resp.json()["observations"]
    except (ValueError, KeyError, TypeError):
        raise RuntimeError("FRED API: cavab oxunmadı") from None
    values = pd.to_numeric(pd.Series([o.get("value") for o in obs], dtype=object), errors="coerce")
    out = pd.Series(values.to_numpy(dtype=float), index=pd.to_datetime([o.get("date") for o in obs]), name=series_id)
    return out.dropna()


def fred_key() -> str | None:
    return (os.environ.get("FRED_API_KEY") or "").strip() or None


def fetch_all_fred(start: str) -> dict[str, pd.Series]:
    key = fred_key()

    def one(sid: str) -> tuple[str, pd.Series | None]:
        if key:
            try:
                return sid, fetch_fred_api(sid, start, key)
            except Exception as exc:
                log.warning("FRED %s API ilə alınmadı (%s), ictimai CSV yoxlanılır", sid, exc)
        try:
            return sid, fetch_fred(sid, start)
        except Exception as exc:  # bir sıranın xətası bütün hesabatı dayandırmasın
            log.warning("FRED %s alınmadı: %s", sid, exc)
            return sid, None

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(one, FRED_SERIES))
    return {sid: s for sid, s in results if s is not None}


# CFTC Disaggregated Futures Only — Gold (COMEX), kod 088691.
CFTC_URL = "https://publicreporting.cftc.gov/resource/72hh-3qpy.json"
GOLD_CODE = "088691"


def fetch_cot(weeks: int = 160, session: requests.Session | None = None) -> pd.DataFrame:
    s = session or requests
    params = {
        "cftc_contract_market_code": GOLD_CODE,
        "$order": "report_date_as_yyyy_mm_dd DESC",
        "$limit": weeks,
        "$select": "report_date_as_yyyy_mm_dd,open_interest_all,"
                   "m_money_positions_long_all,m_money_positions_short_all",
    }
    resp = s.get(CFTC_URL, params=params, headers=UA, timeout=30)
    resp.raise_for_status()
    rows = resp.json()
    if not rows:
        raise ValueError("COT cavabı boşdur")
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["report_date_as_yyyy_mm_dd"])
    for col in ("open_interest_all", "m_money_positions_long_all", "m_money_positions_short_all"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.set_index("date").sort_index()
    df["mm_net"] = df["m_money_positions_long_all"] - df["m_money_positions_short_all"]
    df["mm_net_pct_oi"] = 100 * df["mm_net"] / df["open_interest_all"]
    return df[["open_interest_all", "mm_net", "mm_net_pct_oi"]]


CALENDAR_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"


def fetch_calendar(session: requests.Session | None = None) -> pd.DataFrame:
    """Bu həftənin iqtisadi təqvimi (bütün ölkələr)."""
    s = session or requests
    resp = s.get(CALENDAR_URL, headers=UA, timeout=30)
    resp.raise_for_status()
    df = pd.DataFrame(resp.json())
    if df.empty:
        return df
    df["time"] = pd.to_datetime(df["date"], utc=True)
    keep = [c for c in ("title", "country", "time", "impact", "forecast", "previous", "actual") if c in df.columns]
    return df[keep]


NEWS_URL = "https://news.google.com/rss/search"


GOLD_NEWS = "\"gold price\" OR \"gold prices\" OR XAUUSD when:2d"


def fetch_headlines(limit: int = 15, session: requests.Session | None = None, query: str = GOLD_NEWS) -> list[dict]:
    s = session or requests
    params = {"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"}
    resp = s.get(NEWS_URL, params=params, headers=UA, timeout=30)
    resp.raise_for_status()
    root = ET.fromstring(resp.content)
    items = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        source = (item.findtext("source") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub = item.findtext("pubDate")
        try:
            when = parsedate_to_datetime(pub) if pub else None
        except (TypeError, ValueError):
            when = None
        # Google News başlığın sonuna " - Mənbə" əlavə edir; mənbə ayrıca göstərilir.
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3].rstrip()
        # TradingView "chart image" kimi qrafik paylaşımları xəbər deyil.
        if title and "chart image" not in title.lower():
            items.append({"title": title, "source": source, "time": when,
                          "link": link if link.startswith("https://") else None})
    items.sort(key=lambda x: x["time"] or pd.Timestamp.min.tz_localize("UTC"), reverse=True)
    return items[:limit]
