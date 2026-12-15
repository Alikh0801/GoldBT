"""Texniki indikatorlar (yalnız pandas/numpy)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def _wilder(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()


def rsi_averages(close: pd.Series, n: int = 14) -> tuple[pd.Series, pd.Series]:
    """RSI-ın Wilder ortalamaları (orta qazanc, orta itki): sayt formalaşan şamın RSI-ını bunlardan davam etdirir."""
    delta = close.diff()
    return _wilder(delta.clip(lower=0), n), _wilder((-delta).clip(lower=0), n)


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    gain, loss = rsi_averages(close, n)
    rs = gain / loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    # Heç itki yoxdursa RSI = 100, heç qazanc yoxdursa 0.
    out = out.where(loss != 0, 100.0)
    out = out.where(~((gain == 0) & (loss == 0)), 50.0)
    return out.where(gain.notna())


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def stoch_rsi(close: pd.Series, n: int = 14, k: int = 3, d: int = 3) -> pd.DataFrame:
    r = rsi(close, n)
    lo = r.rolling(n, min_periods=n).min()
    hi = r.rolling(n, min_periods=n).max()
    raw = 100 * (r - lo) / (hi - lo).replace(0, np.nan)
    k_line = raw.rolling(k, min_periods=k).mean()
    d_line = k_line.rolling(d, min_periods=d).mean()
    return pd.DataFrame({"k": k_line, "d": d_line})


def true_range(df: pd.DataFrame) -> pd.Series:
    prev = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()], axis=1)
    return tr.max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return _wilder(true_range(df), n)


def adx(df: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    up = df["high"].diff()
    down = -df["low"].diff()
    plus_dm = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=df.index)
    tr = _wilder(true_range(df), n)
    plus_di = 100 * _wilder(plus_dm, n) / tr
    minus_di = 100 * _wilder(minus_dm, n) / tr
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    return pd.DataFrame({"adx": _wilder(dx, n), "plus_di": plus_di, "minus_di": minus_di})


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid = sma(close, n)
    std = close.rolling(n, min_periods=n).std(ddof=0)
    upper, lower = mid + k * std, mid - k * std
    width = (upper - lower) / mid
    pct_b = (close - lower) / (upper - lower).replace(0, np.nan)
    return pd.DataFrame({"mid": mid, "upper": upper, "lower": lower, "width": width, "pct_b": pct_b})


def keltner(df: pd.DataFrame, n: int = 20, mult: float = 1.5) -> pd.DataFrame:
    mid = ema(df["close"], n)
    a = atr(df, n)
    return pd.DataFrame({"mid": mid, "upper": mid + mult * a, "lower": mid - mult * a})


def supertrend(df: pd.DataFrame, n: int = 10, mult: float = 3.0) -> pd.DataFrame:
    """Supertrend xətti və istiqaməti (+1 yüksəliş, -1 eniş)."""
    a = atr(df, n).to_numpy()
    hl2 = ((df["high"] + df["low"]) / 2).to_numpy()
    close = df["close"].to_numpy()
    size = len(df)
    upper = hl2 + mult * a
    lower = hl2 - mult * a
    line = np.full(size, np.nan)
    direction = np.zeros(size)
    final_up, final_lo = np.nan, np.nan
    for i in range(size):
        if np.isnan(a[i]):
            continue
        if np.isnan(final_up):
            final_up, final_lo = upper[i], lower[i]
            direction[i] = 1 if close[i] >= hl2[i] else -1
        else:
            final_up = upper[i] if (upper[i] < final_up or close[i - 1] > final_up) else final_up
            final_lo = lower[i] if (lower[i] > final_lo or close[i - 1] < final_lo) else final_lo
            prev = direction[i - 1]
            if prev == -1 and close[i] > final_up:
                direction[i] = 1
            elif prev == 1 and close[i] < final_lo:
                direction[i] = -1
            else:
                direction[i] = prev
        line[i] = final_lo if direction[i] == 1 else final_up
    return pd.DataFrame({"line": line, "dir": direction}, index=df.index)


def ichimoku(df: pd.DataFrame, tenkan: int = 9, kijun: int = 26, senkou: int = 52) -> pd.DataFrame:
    """Cari bara aid bulud (span_a/span_b 26 bar əvvəl hesablanıb irəli çəkilib)."""
    def mid(n: int) -> pd.Series:
        return (df["high"].rolling(n, min_periods=n).max() + df["low"].rolling(n, min_periods=n).min()) / 2

    t, k = mid(tenkan), mid(kijun)
    span_a = ((t + k) / 2).shift(kijun)
    span_b = mid(senkou).shift(kijun)
    return pd.DataFrame({"tenkan": t, "kijun": k, "span_a": span_a, "span_b": span_b})


def donchian(df: pd.DataFrame, n: int = 20) -> pd.DataFrame:
    # Cari bar daxil edilmir ki, "yeni maksimum" yoxlanıla bilsin.
    hi = df["high"].shift(1).rolling(n, min_periods=n).max()
    lo = df["low"].shift(1).rolling(n, min_periods=n).min()
    return pd.DataFrame({"upper": hi, "lower": lo})


def classic_pivots(prev_bar: pd.Series) -> dict[str, float]:
    h, l, c = float(prev_bar["high"]), float(prev_bar["low"]), float(prev_bar["close"])
    p = (h + l + c) / 3
    return {
        "P": p,
        "R1": 2 * p - l,
        "S1": 2 * p - h,
        "R2": p + (h - l),
        "S2": p - (h - l),
        "R3": h + 2 * (p - l),
        "S3": l - 2 * (h - p),
    }
