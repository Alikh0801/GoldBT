"""Bir taymfreym üzrə indikator səsləri və ümumi texniki bal [-100, +100]."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from goldbt.instrument import px

from goldbt.technical import indicators as ind
from goldbt.technical import structure as st

CATEGORY_WEIGHTS = {"trend": 0.40, "momentum": 0.30, "structure": 0.30}
MIN_BARS = 60
# ATR dərəcəsi: son barın ATR-i (qiymətə görə %) əvvəlki bu qədər barın neçə faizindən yüksəkdir (0..1).
ATR_RANK_LOOKBACK = 500
ATR_RANK_MIN_HISTORY = 100


@dataclass
class Signal:
    name: str
    category: str
    value: float  # -1 (satış) .. +1 (alış)
    note: str


@dataclass
class TFAnalysis:
    tf: str
    ok: bool
    score: float = 0.0
    label: str = "Neytral"
    close: float = float("nan")
    signals: list[Signal] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    structure: dict = field(default_factory=dict)
    levels: dict = field(default_factory=dict)
    fib: dict | None = None
    divergence: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    bar_time: pd.Timestamp | None = None


def label_for(score: float) -> str:
    if score >= 40:
        return "Güclü alış"
    if score >= 15:
        return "Alış"
    if score > -15:
        return "Neytral"
    if score > -40:
        return "Satış"
    return "Güclü satış"


def _clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return float(min(hi, max(lo, x)))


def _sign(x: float) -> float:
    return 0.0 if not np.isfinite(x) or x == 0 else (1.0 if x > 0 else -1.0)


def _last(s: pd.Series) -> float:
    v = s.iloc[-1]
    return float(v) if pd.notna(v) else float("nan")


SR_LOOKBACK = 300


def atr_rank_of(atr_pct: pd.Series, lookback: int = ATR_RANK_LOOKBACK,
                min_history: int = ATR_RANK_MIN_HISTORY) -> float | None:
    """Son barın ATR-i əvvəlki `lookback` barın neçə faizindən yüksəkdir (yalnız keçmiş barlarla).
    0 — son dövrün ən sakit bazarı, 1 — ən hərəkətlisi. Tarixçə azdırsa None."""
    v = atr_pct.to_numpy(dtype=float)
    if not len(v) or not np.isfinite(v[-1]):
        return None
    past = v[:-1][np.isfinite(v[:-1])][-lookback:]
    if len(past) < min_history:
        return None
    return round(float(np.mean(past < v[-1])), 3)


def analyze_tf(df: pd.DataFrame, tf: str, price: float | None = None) -> TFAnalysis:
    """price: canlı qiymət (S/R və Fibonacci üçün); verilməsə son bağlanış."""
    if len(df) < MIN_BARS:
        return TFAnalysis(tf=tf, ok=False, warnings=[f"az bar ({len(df)})"])

    close = df["close"]
    c = _last(close)
    sig: list[Signal] = []

    # ---------- Trend ----------
    e20, e50, e200 = _last(ind.ema(close, 20)), _last(ind.ema(close, 50)), _last(ind.ema(close, 200))
    parts = [_sign(c - e20), _sign(e20 - e50)]
    if np.isfinite(e200):
        parts.append(_sign(e50 - e200))
    stack = float(np.mean(parts))
    sig.append(Signal("EMA 20/50/200", "trend", stack,
                      "EMA-lar yüksəliş sırasında" if stack >= 0.99 else
                      "EMA-lar eniş sırasında" if stack <= -0.99 else "EMA-lar qarışıq"))
    if np.isfinite(e200):
        v = _sign(c - e200)
        sig.append(Signal("EMA200", "trend", v, "qiymət EMA200-dən yuxarı" if v > 0 else "qiymət EMA200-dən aşağı"))

    stt = ind.supertrend(df)
    st_dir = _last(stt["dir"])
    sig.append(Signal("Supertrend", "trend", st_dir, "Supertrend yüksəliş" if st_dir > 0 else "Supertrend eniş"))

    ich = ind.ichimoku(df)
    sa, sb = _last(ich["span_a"]), _last(ich["span_b"])
    tk, kj = _last(ich["tenkan"]), _last(ich["kijun"])
    if np.isfinite(sa) and np.isfinite(sb):
        top, bot = max(sa, sb), min(sa, sb)
        cloud = 1.0 if c > top else (-1.0 if c < bot else 0.0)
        tk_kj = 0.5 * _sign(tk - kj)
        v = _clip(0.7 * cloud + 0.6 * tk_kj)
        where = "buluddan yuxarı" if cloud > 0 else "buluddan aşağı" if cloud < 0 else "bulud daxilində"
        sig.append(Signal("Ichimoku", "trend", v, f"qiymət {where}"))

    dmi = ind.adx(df)
    adx_v, pdi, mdi = _last(dmi["adx"]), _last(dmi["plus_di"]), _last(dmi["minus_di"])
    if np.isfinite(adx_v):
        if adx_v >= 20:
            v = _sign(pdi - mdi) * _clip(0.5 + (adx_v - 20) / 20, 0, 1)
            note = f"ADX {adx_v:.0f}: trend güclü, {'+DI' if pdi > mdi else '-DI'} üstündür"
        else:
            v = 0.0
            note = f"ADX {adx_v:.0f}: zəif trend / yan bazar"
        sig.append(Signal("ADX/DMI", "trend", v, note))

    # ---------- Momentum ----------
    r = ind.rsi(close)
    rsi_v = _last(r)
    sig.append(Signal("RSI(14)", "momentum", _clip((rsi_v - 50) / 20), f"RSI {rsi_v:.0f}"))

    m = ind.macd(close)
    h_now, h_prev = _last(m["hist"]), float(m["hist"].iloc[-2])
    v = 0.5 * _sign(h_now) + 0.5 * _sign(h_now - h_prev)
    sig.append(Signal("MACD", "momentum", v,
                      f"histoqram {'müsbət' if h_now > 0 else 'mənfi'}, {'güclənir' if (h_now - h_prev) * _sign(h_now) > 0 else 'zəifləyir'}"))

    srsi = ind.stoch_rsi(close)
    k, d = _last(srsi["k"]), _last(srsi["d"])
    if np.isfinite(k) and np.isfinite(d):
        if k < 20 and k > d:
            v, note = 1.0, "Stoch RSI həddən artıq satışdan yuxarı kəsişmə"
        elif k > 80 and k < d:
            v, note = -1.0, "Stoch RSI həddən artıq alışdan aşağı kəsişmə"
        else:
            v, note = 0.5 * _sign(k - d), f"Stoch RSI K={k:.0f} D={d:.0f}"
        sig.append(Signal("Stoch RSI", "momentum", v, note))

    # ---------- Struktur ----------
    k_sw = 2 if tf in ("D1", "W1", "MN") else 3
    swings = st.find_swings(df, k_sw)
    ms = st.market_structure(df, swings)
    ms_note = f"struktur {ms['pattern']}" + (f", BOS {ms['bos']}" if ms["bos"] else "")
    sig.append(Signal("Bazar strukturu", "structure", ms["score"], ms_note))

    dc = ind.donchian(df)
    up, lo = _last(dc["upper"]), _last(dc["lower"])
    if np.isfinite(up) and np.isfinite(lo) and up > lo:
        if c > up:
            v, note = 1.0, "20 barlıq maksimum qırıldı"
        elif c < lo:
            v, note = -1.0, "20 barlıq minimum qırıldı"
        else:
            pos = (c - lo) / (up - lo)
            v, note = _clip(2 * (pos - 0.5)) * 0.5, f"Donchian kanalında {pos:.0%}"
        sig.append(Signal("Donchian(20)", "structure", v, note))

    div = st.rsi_divergence(df, r, swings)
    if div["type"]:
        sig.append(Signal("RSI divergensiya", "structure", div["score"],
                          "bullish divergensiya" if div["type"] == "bullish" else "bearish divergensiya"))

    # ---------- Bal ----------
    score = 0.0
    for cat, w in CATEGORY_WEIGHTS.items():
        vals = [s.value for s in sig if s.category == cat]
        if vals:
            score += w * float(np.mean(vals))
    score = round(100 * score, 1)

    # ---------- Volatillik və kontekst ----------
    ref_price = c if price is None or not np.isfinite(price) else float(price)
    a = ind.atr(df)
    atr_v = _last(a)
    bb = ind.bollinger(close)
    kc = ind.keltner(df)
    squeeze = bool(_last(bb["upper"]) < _last(kc["upper"]) and _last(bb["lower"]) > _last(kc["lower"]))
    width = bb["width"].dropna()
    width_pct = float((width.iloc[-100:] < width.iloc[-1]).mean()) if len(width) > 20 else float("nan")

    warnings = []
    if rsi_v >= 70:
        warnings.append("RSI həddən artıq alış zonasında (70+)")
    elif rsi_v <= 30:
        warnings.append("RSI həddən artıq satış zonasında (30-)")
    pct_b = _last(bb["pct_b"])
    if np.isfinite(pct_b) and pct_b > 1:
        warnings.append("qiymət Bollinger üst xəttindən kənarda")
    elif np.isfinite(pct_b) and pct_b < 0:
        warnings.append("qiymət Bollinger alt xəttindən kənarda")
    if squeeze:
        warnings.append("Bollinger/Keltner sıxılması — güclü hərəkət gözlənilə bilər")

    return TFAnalysis(
        tf=tf,
        ok=True,
        score=score,
        label=label_for(score),
        close=c,
        signals=sig,
        metrics={
            "rsi": round(rsi_v, 1),
            "adx": round(adx_v, 1) if np.isfinite(adx_v) else None,
            "atr": px(atr_v),
            "atr_pct": round(100 * atr_v / c, 3),
            "atr_rank": atr_rank_of(100 * a / close),
            "ema20": px(e20),
            "ema50": px(e50),
            "ema200": px(e200) if np.isfinite(e200) else None,
            "supertrend": px(_last(stt["line"])),
            "bb_width_pctile": None if math.isnan(width_pct) else round(width_pct, 2),
            "squeeze": squeeze,
        },
        structure=ms,
        levels=st.sr_levels([s for s in swings if s.pos >= len(df) - SR_LOOKBACK], ref_price, atr_v),
        fib=st.fibonacci(swings, ref_price),
        divergence=div,
        warnings=warnings,
        bar_time=df.index[-1],
    )
