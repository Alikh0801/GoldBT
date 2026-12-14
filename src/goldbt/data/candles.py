"""Taymfreymlərin yığılması (resample), tamamlanmamış barların atılması və test datası."""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from goldbt.config import FETCH_TO_TF, RESAMPLED, Config

log = logging.getLogger(__name__)

TF_PERIOD = {
    "M1": pd.Timedelta(minutes=1),
    "M5": pd.Timedelta(minutes=5),
    "M15": pd.Timedelta(minutes=15),
    "M30": pd.Timedelta(minutes=30),
    "H1": pd.Timedelta(hours=1),
    "H4": pd.Timedelta(hours=4),
    "D1": pd.Timedelta(days=1),
    "W1": pd.Timedelta(days=7),
    "MN": pd.DateOffset(months=1),
}

RESAMPLE_RULE = {"M30": "30min", "H4": "4h", "W1": "W-SUN", "MN": "MS"}


def resample_ohlc(df: pd.DataFrame, tf: str) -> pd.DataFrame:
    """Barları böyük taymfreymə yığır. Bar etiketi = barın açılış vaxtı."""
    agg = {"open": "first", "high": "max", "low": "min", "close": "last"}
    if "volume" in df.columns:
        agg["volume"] = "sum"
    out = df.resample(RESAMPLE_RULE[tf], closed="left", label="left").agg(agg)
    return out.dropna(subset=["open", "high", "low", "close"])


def merge_weekend_daily(df: pd.DataFrame) -> pd.DataFrame:
    """UTC gündəlik datada bazar günü axşamkı qısa sessiya ayrıca bar olur.
    Onu bazar ertəsinə birləşdiririk (brokerlərin D1 şamı kimi), yoxsa pivot və ATR təhrif olunur."""
    if df.empty:
        return df
    day = df.index.normalize()
    shift = pd.to_timedelta(((7 - day.dayofweek) % 7).where(day.dayofweek >= 5, 0), unit="D")
    trade_day = day + shift
    agg = {"open": "first", "high": "max", "low": "min", "close": "last"}
    if "volume" in df.columns:
        agg["volume"] = "sum"
    out = df.groupby(trade_day).agg(agg)
    out.index.name = df.index.name
    return out


def drop_incomplete(df: pd.DataFrame, tf: str, now: pd.Timestamp) -> pd.DataFrame:
    """Hələ bağlanmamış son barı atır ki, siqnallar 'titrəməsin'."""
    if df.empty:
        return df
    end = df.index[-1] + TF_PERIOD[tf]
    if end > now:
        return df.iloc[:-1]
    return df


def build_timeframes(raw: dict[str, pd.DataFrame], cfg: Config, now: pd.Timestamp) -> dict[str, pd.DataFrame]:
    """raw: Twelve Data intervalı -> DataFrame. Nəticə: TF -> yalnız bağlanmış barlar."""
    base = {FETCH_TO_TF[interval]: df for interval, df in raw.items()}
    if "D1" in base:
        base["D1"] = merge_weekend_daily(base["D1"])
    frames: dict[str, pd.DataFrame] = {}
    for tf in cfg.timeframes:
        if tf in base:
            df = base[tf]
        elif tf in RESAMPLED:
            src = RESAMPLED[tf][0]
            df = resample_ohlc(base[src], tf)
        else:  # config yoxlaması bunu qabaqcadan tutur
            raise KeyError(tf)
        frames[tf] = drop_incomplete(df, tf, now)
    return frames


def last_price(raw: dict[str, pd.DataFrame]) -> float:
    """Ən kiçik intervalın son (formalaşan bar daxil) bağlanış qiyməti."""
    for interval in ("1min", "5min", "15min", "1h", "1day"):
        if interval in raw and not raw[interval].empty:
            return float(raw[interval]["close"].iloc[-1])
    raise ValueError("Qiymət datası yoxdur")


def synthetic_raw(cfg: Config, now: pd.Timestamp, seed: int = 7, last: float = 2650.0) -> dict[str, pd.DataFrame]:
    """Şəbəkəsiz test/demo üçün təsadüfi, amma real görünüşlü XAUUSD datası."""
    rng = np.random.default_rng(seed)
    freq = {"1min": "1min", "5min": "5min", "15min": "15min", "1h": "1h", "1day": "1D"}
    vol = {"1min": 0.00025, "5min": 0.0006, "15min": 0.001, "1h": 0.0018, "1day": 0.009}
    raw = {}
    for interval, n in cfg.fetch.items():
        idx = pd.date_range(end=now.floor(freq[interval]), periods=n, freq=freq[interval], tz="UTC")
        # Trend rejimləri dəyişən təsadüfi gəzinti.
        regime = np.repeat(rng.normal(0, vol[interval] * 0.15, n // 150 + 1), 150)[:n]
        rets = rng.normal(0, vol[interval], n) + regime
        close = last * np.exp(np.cumsum(rets) - np.sum(rets))
        open_ = np.concatenate([[close[0]], close[:-1]])
        spread = np.abs(rng.normal(0, vol[interval], n)) * close
        high = np.maximum(open_, close) + spread * 0.6
        low = np.minimum(open_, close) - spread * 0.6
        raw[interval] = pd.DataFrame({"open": open_, "high": high, "low": low, "close": close}, index=idx)
    return raw
