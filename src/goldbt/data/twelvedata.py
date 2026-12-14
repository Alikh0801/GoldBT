"""Twelve Data REST API — XAU/USD şam datası."""

from __future__ import annotations

import logging
import time

import pandas as pd
import requests

log = logging.getLogger(__name__)

BASE_URL = "https://api.twelvedata.com"


class TwelveDataError(RuntimeError):
    pass


class TwelveDataClient:
    def __init__(self, api_key: str, request_interval_sec: float = 8.0, session: requests.Session | None = None):
        self.session = session or requests.Session()
        # Açar URL-də yox, başlıqda göndərilir ki, loglara düşməsin.
        self.session.headers["Authorization"] = f"apikey {api_key}"
        self.request_interval_sec = request_interval_sec
        self._last_request = 0.0

    def _throttle(self) -> None:
        wait = self._last_request + self.request_interval_sec - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.monotonic()

    def time_series(self, symbol: str, interval: str, outputsize: int, end_date: str | None = None) -> pd.DataFrame:
        params = {
            "symbol": symbol,
            "interval": interval,
            "outputsize": min(outputsize, 5000),
            "timezone": "UTC",
            "order": "ASC",
        }
        if end_date:  # daha köhnə səhifə: bu vaxta qədərki barlar ("YYYY-MM-DD HH:MM:SS", UTC)
            params["end_date"] = end_date
        for attempt in range(3):
            self._throttle()
            resp = self.session.get(f"{BASE_URL}/time_series", params=params, timeout=30)
            if resp.status_code == 429:
                log.warning("Twelve Data limit (429), 60 san gözlənilir")
                time.sleep(60)
                continue
            resp.raise_for_status()
            payload = resp.json()
            if payload.get("status") == "error":
                if payload.get("code") == 429 and attempt < 2:
                    log.warning("Twelve Data dəqiqəlik limit: %s", payload.get("message"))
                    time.sleep(60)
                    continue
                raise TwelveDataError(f"{interval}: {payload.get('code')} {payload.get('message')}")
            return parse_values(payload.get("values", []))
        raise TwelveDataError(f"{interval}: limit səbəbindən data alınmadı")


def parse_values(values: list[dict]) -> pd.DataFrame:
    if not values:
        raise TwelveDataError("Boş cavab")
    df = pd.DataFrame(values)
    df["datetime"] = pd.to_datetime(df["datetime"], utc=True)
    df = df.set_index("datetime").sort_index()
    df = df[~df.index.duplicated(keep="last")]
    cols = ["open", "high", "low", "close"]
    out = df[cols].astype(float)
    if "volume" in df.columns:
        out["volume"] = pd.to_numeric(df["volume"], errors="coerce")
    return out
