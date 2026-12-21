"""Qiymət strukturu: swing nöqtələri, bazar strukturu, S/R zonaları, Fibonacci, divergensiya."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from goldbt.instrument import px


@dataclass
class Swing:
    pos: int          # bar indeksi (0..len-1)
    price: float
    kind: str         # "H" və ya "L"


def find_swings(df: pd.DataFrame, k: int = 3) -> list[Swing]:
    """Fraktal swing-lər: hər tərəfdə k bar daha aşağı/yuxarı olan zirvə/dib (yalnız təsdiqlənmiş)."""
    highs, lows = df["high"].to_numpy(), df["low"].to_numpy()
    swings: list[Swing] = []
    for i in range(k, len(df) - k):
        window_h = highs[i - k : i + k + 1]
        window_l = lows[i - k : i + k + 1]
        if highs[i] == window_h.max() and np.argmax(window_h) == k:
            swings.append(Swing(i, float(highs[i]), "H"))
        if lows[i] == window_l.min() and np.argmin(window_l) == k:
            swings.append(Swing(i, float(lows[i]), "L"))
    return swings


def market_structure(df: pd.DataFrame, swings: list[Swing]) -> dict:
    """HH/HL (yüksəliş), LH/LL (eniş) və son struktur qırılması (BOS)."""
    sh = [s for s in swings if s.kind == "H"]
    sl = [s for s in swings if s.kind == "L"]
    result = {"pattern": "naməlum", "score": 0.0, "bos": None, "last_high": None, "last_low": None,
              "prev_high": None, "prev_low": None}
    if len(sh) < 2 or len(sl) < 2:
        return result
    hh = sh[-1].price > sh[-2].price
    hl = sl[-1].price > sl[-2].price
    result["last_high"], result["last_low"] = sh[-1].price, sl[-1].price
    result["prev_high"], result["prev_low"] = sh[-2].price, sl[-2].price
    if hh and hl:
        result.update(pattern="HH/HL", score=1.0)
    elif not hh and not hl:
        result.update(pattern="LH/LL", score=-1.0)
    else:
        result.update(pattern="qarışıq", score=0.0)

    # Son swing-dən sonra bağlanış onu qırıbsa — BOS.
    close = df["close"].to_numpy()
    after_h = close[sh[-1].pos + 1 :]
    after_l = close[sl[-1].pos + 1 :]
    broke_up = len(after_h) and after_h.max() > sh[-1].price
    broke_down = len(after_l) and after_l.min() < sl[-1].price
    last = close[-1]
    if broke_up and last > sh[-1].price:
        result.update(bos="yuxarı", score=1.0)
    elif broke_down and last < sl[-1].price:
        result.update(bos="aşağı", score=-1.0)
    return result


LEVEL_TOL_ATR = 0.5  # zona eni: ATR-in bu payı


def cluster_levels(prices, atr_value: float) -> list[tuple[float, int]]:
    """Swing qiymətlərini ATR tolerantlığı ilə qruplaşdırır: [(səviyyə, toxunuş sayı)], artan sırada.
    Canlı analiz (sr_levels) və səviyyə araşdırması eyni funksiyanı işlədir."""
    if not np.isfinite(atr_value) or atr_value <= 0:
        return []
    tol = LEVEL_TOL_ATR * atr_value
    clusters: list[list[float]] = []
    for p in sorted(prices):
        # Klasterin ilk elementi ilə müqayisə: zona eni tol-dan böyük olmur.
        if clusters and p - clusters[-1][0] <= tol:
            clusters[-1].append(p)
        else:
            clusters.append([p])
    return [(float(np.mean(c)), len(c)) for c in clusters]


def sr_levels(swings: list[Swing], price: float, atr_value: float, max_levels: int = 3) -> dict:
    """Swing-ləri ATR tolerantlığı ilə qruplaşdırıb dəstək/müqavimət zonaları qurur."""
    if not swings or not np.isfinite(atr_value) or atr_value <= 0:
        return {"support": [], "resistance": []}
    levels = cluster_levels([s.price for s in swings], atr_value)
    support = sorted([lv for lv in levels if lv[0] < price], key=lambda x: price - x[0])[:max_levels]
    resistance = sorted([lv for lv in levels if lv[0] > price], key=lambda x: x[0] - price)[:max_levels]
    return {
        "support": [{"price": px(p), "touches": t} for p, t in support],
        "resistance": [{"price": px(p), "touches": t} for p, t in resistance],
    }


def fibonacci(swings: list[Swing], price: float) -> dict | None:
    """Son tamamlanmış dalğa üzrə retracement səviyyələri və cari dərinlik."""
    sh = [s for s in swings if s.kind == "H"]
    sl = [s for s in swings if s.kind == "L"]
    if not sh or not sl:
        return None
    hi, lo = sh[-1], sl[-1]
    rng = hi.price - lo.price
    if rng <= 0:
        return None
    up_leg = lo.pos < hi.pos  # dibdən zirvəyə dalğa → geri çəkilmə aşağı
    ratios = (0.382, 0.5, 0.618, 0.786)
    if up_leg:
        levels = {r: hi.price - r * rng for r in ratios}
        depth = (hi.price - price) / rng
    else:
        levels = {r: lo.price + r * rng for r in ratios}
        depth = (price - lo.price) / rng
    return {
        "direction": "yüksəliş dalğası" if up_leg else "eniş dalğası",
        "swing_high": px(hi.price),
        "swing_low": px(lo.price),
        "levels": {f"{r:.3f}": px(v) for r, v in levels.items()},
        "depth": round(float(depth), 3),
    }


def rsi_divergence(df: pd.DataFrame, rsi: pd.Series, swings: list[Swing], recent_bars: int = 15) -> dict:
    """Son iki swing üzrə klassik divergensiya. Yalnız ikinci swing son `recent_bars` daxilindədirsə."""
    n = len(df)
    r = rsi.to_numpy()
    out = {"type": None, "score": 0.0}
    sh = [s for s in swings if s.kind == "H"]
    sl = [s for s in swings if s.kind == "L"]
    if len(sh) >= 2 and n - 1 - sh[-1].pos <= recent_bars:
        a, b = sh[-2], sh[-1]
        if b.price > a.price and np.isfinite(r[a.pos]) and r[b.pos] < r[a.pos] - 2:
            out = {"type": "bearish", "score": -1.0}
    if len(sl) >= 2 and n - 1 - sl[-1].pos <= recent_bars:
        a, b = sl[-2], sl[-1]
        if b.price < a.price and np.isfinite(r[a.pos]) and r[b.pos] > r[a.pos] + 2:
            # Hər ikisi varsa, daha təzə olan qalib gəlir.
            if out["type"] is None or sl[-1].pos > sh[-1].pos:
                out = {"type": "bullish", "score": 1.0}
    return out
