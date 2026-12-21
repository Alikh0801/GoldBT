"""Bir taymfreym üzrə indikator səsləri və ümumi texniki bal [-100, +100]."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from goldbt.instrument import fmt, px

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
    note: str     # qısa: nə görünür (rəqəmlərlə)
    detail: str = ""  # nə deməkdir: siqnalın izahı


@dataclass
class TFAnalysis:
    tf: str
    ok: bool
    score: float = 0.0
    label: str = "Neytral"
    close: float = float("nan")
    signals: list[Signal] = field(default_factory=list)
    parts: dict = field(default_factory=dict)  # kateqoriyanın bala töhfəsi (bal = cəmi)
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


# ---------- siqnalların izahı ----------
def _side(x: float, up: str = "yuxarı", down: str = "aşağı") -> str:
    return up if x > 0 else down


def _ema_text(c: float, e20: float, e50: float, e200: float) -> tuple[str, str]:
    """EMA sırası: qısa (qiymət/EMA20), orta (EMA20/50), uzun (EMA50/200) müddət."""
    rel = [("qiymət", "EMA20", _sign(c - e20)), ("EMA20", "EMA50", _sign(e20 - e50))]
    if np.isfinite(e200):
        rel.append(("EMA50", "EMA200", _sign(e50 - e200)))
    signs = [x[2] for x in rel]
    if all(v > 0 for v in signs):
        chain = " > ".join(["qiymət"] + [x[1] for x in rel])
        return (f"yüksəliş sırası: {chain}",
                "Qısa, orta" + (" və uzun" if len(rel) == 3 else "") + " müddətli trend eyni istiqamətdədir: yuxarı. "
                "Bu, trend üçün ən güclü düzülüşdür.")
    if all(v < 0 for v in signs):
        chain = " < ".join(["qiymət"] + [x[1] for x in rel])
        return (f"eniş sırası: {chain}",
                "Qısa, orta" + (" və uzun" if len(rel) == 3 else "") + " müddətli trend eyni istiqamətdədir: aşağı. "
                "Bu, trend üçün ən güclü düzülüşdür.")
    note = "qarışıq: " + ", ".join(f"{a} {'>' if v > 0 else '<' if v < 0 else '='} {b}" for a, b, v in rel)
    names = ["qısa", "orta", "uzun"]
    dirs = "; ".join(f"{names[i]} müddət {'yuxarı' if v > 0 else 'aşağı' if v < 0 else 'neytral'}"
                     for i, v in enumerate(signs))
    detail = dirs[0].upper() + dirs[1:] + ". "
    if len(signs) == 3 and 0 not in signs:
        sh, md, lg = signs
        trend = "yüksəliş" if lg > 0 else "eniş"
        if md == lg != sh:
            detail += (f"Bu, {trend} trendi içində qısa müddətli {'geri çəkilmədir' if lg > 0 else 'qalxmadır'}: "
                       f"qiymət EMA20-nin {_side(sh, 'üstünə', 'altına')} keçib. "
                       f"EMA20 EMA50-ni {_side(sh)} kəssə, trend zəifləyər.")
        elif sh == md != lg:
            detail += (f"Qısa və orta müddətli hərəkət uzun müddətli {trend} trendinə qarşıdır: trend dönə bilər, "
                       f"amma EMA50 hələ EMA200-ü {_side(sh)} kəsməyib.")
        else:
            detail += (f"Qiymət EMA20-ni {_side(sh)} keçib və uzun trend {trend}dir, amma EMA20 hələ EMA50-dən "
                       f"{_side(md)}dır: düzəliş bitməyə yaxın ola bilər. EMA20 EMA50-ni {_side(sh)} kəssə, sıra bərpa olar.")
    else:
        detail += "Orta xətlər eyni istiqamətdə düzülməyib: trend aydın deyil."
    return note, detail


def _rsi_zone(v: float) -> str:
    if v >= 70:
        return "həddən artıq alış zonası"
    if v >= 55:
        return "alıcılar üstündür"
    if v > 45:
        return "neytral"
    if v > 30:
        return "satıcılar üstündür"
    return "həddən artıq satış zonası"


def _structure_text(ms: dict) -> tuple[str, str]:
    pat = ms["pattern"]
    if pat == "naməlum":
        return "kifayət qədər swing yoxdur", "Struktur üçün ən azı iki zirvə və iki dib lazımdır."
    h1, h0, l1, l0 = ms["last_high"], ms["prev_high"], ms["last_low"], ms["prev_low"]
    if pat == "HH/HL":
        note = "HH/HL: zirvələr və diblər yüksəlir"
    elif pat == "LH/LL":
        note = "LH/LL: zirvələr və diblər alçalır"
    elif h1 > h0:
        note = "qarışıq: zirvə yüksəlir, dib alçalır (diapazon genişlənir)"
    else:
        note = "qarışıq: zirvə alçalır, dib yüksəlir (diapazon daralır)"
    detail = f"Son zirvə {fmt(h1)} (əvvəlki {fmt(h0)}), son dib {fmt(l1)} (əvvəlki {fmt(l0)}). "
    if ms["bos"] == "yuxarı":
        note += ", BOS yuxarı"
        detail += f"Bağlanış son zirvəni ({fmt(h1)}) yuxarı qırıb: struktur yüksəliş tərəfə dönür."
    elif ms["bos"] == "aşağı":
        note += ", BOS aşağı"
        detail += f"Bağlanış son dibi ({fmt(l1)}) aşağı qırıb: struktur eniş tərəfə dönür."
    elif pat == "HH/HL":
        detail += f"Yüksəliş strukturu {fmt(l1)} dibi qorunduqca davam edir."
    elif pat == "LH/LL":
        detail += f"Eniş strukturu {fmt(h1)} zirvəsi qırılmadıqca davam edir."
    else:
        detail += "İstiqamət yoxdur: son zirvənin və ya dibin qırılması istiqaməti göstərəcək."
    return note, detail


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
    sig.append(Signal("EMA 20/50/200", "trend", stack, *_ema_text(c, e20, e50, e200)))
    if np.isfinite(e200):
        v = _sign(c - e200)
        gap = abs(c - e200)
        sig.append(Signal(
            "EMA200", "trend", v, f"qiymət EMA200-dən {fmt(gap)} ({100 * gap / c:.1f}%) {_side(v)}",
            "EMA200 uzun müddətli trendin sərhədidir: qiymət onun "
            + ("üstündədir, uzun müddətli üstünlük alıcılardadır." if v > 0 else
               "altındadır, uzun müddətli üstünlük satıcılardadır.")))

    stt = ind.supertrend(df)
    st_dir = _last(stt["dir"])
    st_line = _last(stt["line"])
    if st_dir > 0:
        st_note = f"yüksəliş: xətt {fmt(st_line)}, qiymətdən {fmt(c - st_line)} aşağıda"
        st_detail = ("Bağlanış xəttin altına düşsə, Supertrend enişə dönər. "
                     "Xətt yüksəliş trendində dinamik dəstək və alışlar üçün stop yeridir.")
    else:
        st_note = f"eniş: xətt {fmt(st_line)}, qiymətdən {fmt(st_line - c)} yuxarıda"
        st_detail = ("Bağlanış xəttin üstünə çıxsa, Supertrend yüksəlişə dönər. "
                     "Xətt eniş trendində dinamik müqavimət və satışlar üçün stop yeridir.")
    sig.append(Signal("Supertrend", "trend", st_dir, st_note, st_detail))

    ich = ind.ichimoku(df)
    sa, sb = _last(ich["span_a"]), _last(ich["span_b"])
    tk, kj = _last(ich["tenkan"]), _last(ich["kijun"])
    if np.isfinite(sa) and np.isfinite(sb):
        top, bot = max(sa, sb), min(sa, sb)
        cloud = 1.0 if c > top else (-1.0 if c < bot else 0.0)
        tk_kj = 0.5 * _sign(tk - kj)
        v = _clip(0.7 * cloud + 0.6 * tk_kj)
        where = "buluddan yuxarı" if cloud > 0 else "buluddan aşağı" if cloud < 0 else "bulud daxilində"
        meaning = ("yüksəliş trendi; bulud indi dəstək zonasıdır" if cloud > 0 else
                   "eniş trendi; bulud indi müqavimət zonasıdır" if cloud < 0 else
                   "qərarsız zona; buluddan hansı tərəfə çıxış olsa, istiqamət ora olar")
        tk_txt = ("Tenkan Kijun-dan yuxarıdır: qısa müddətli impuls yuxarı." if tk > kj else
                  "Tenkan Kijun-dan aşağıdır: qısa müddətli impuls aşağı." if tk < kj else "Tenkan Kijun-a bərabərdir.")
        sig.append(Signal("Ichimoku", "trend", v, f"qiymət {where} (bulud {fmt(bot)}–{fmt(top)})",
                          f"Qiymət {where}: {meaning}. {tk_txt}"))

    dmi = ind.adx(df)
    adx_v, pdi, mdi = _last(dmi["adx"]), _last(dmi["plus_di"]), _last(dmi["minus_di"])
    if np.isfinite(adx_v):
        di = f"+DI {pdi:.0f}, −DI {mdi:.0f}"
        if adx_v >= 20:
            v = _sign(pdi - mdi) * _clip(0.5 + (adx_v - 20) / 20, 0, 1)
            note = f"ADX {adx_v:.0f}: trend {'güclü' if adx_v >= 25 else 'var'}, {'+DI' if pdi > mdi else '−DI'} üstündür ({di})"
            detail = ("ADX trendin istiqamətini yox, gücünü ölçür: 20-dən yuxarı trend var, 25-dən yuxarı güclüdür. "
                      + ("+DI üstündür: hərəkəti alıcılar idarə edir." if pdi > mdi else
                         "−DI üstündür: hərəkəti satıcılar idarə edir."))
        else:
            v = 0.0
            note = f"ADX {adx_v:.0f}: zəif trend, yan bazar ({di})"
            detail = ("ADX 20-dən aşağıdır: bazar yan gedir, trend indikatorlarının (EMA, Supertrend) siqnalları "
                      "tez-tez yalançı olur. Bu siqnal bala təsir etmir.")
        sig.append(Signal("ADX/DMI", "trend", v, note, detail))

    # ---------- Momentum ----------
    r = ind.rsi(close)
    rsi_v = _last(r)
    if rsi_v >= 70 or rsi_v <= 30:
        rsi_detail = ("Qiymət qısa müddətdə çox " + ("qalxıb" if rsi_v >= 70 else "düşüb")
                      + ": trend davam edə bilər, amma bu zonada geri dönmə riski yüksəkdir və yeni "
                      + ("alış" if rsi_v >= 70 else "satış") + " riskli girişdir.")
    else:
        rsi_detail = ("50-dən yuxarı impuls alıcıların, aşağı satıcıların tərəfindədir; "
                      "70-dən yuxarı və 30-dan aşağı zonalarda geri dönmə riski artır.")
    sig.append(Signal("RSI(14)", "momentum", _clip((rsi_v - 50) / 20), f"RSI {rsi_v:.0f}: {_rsi_zone(rsi_v)}",
                      rsi_detail))

    m = ind.macd(close)
    h_now, h_prev = _last(m["hist"]), float(m["hist"].iloc[-2])
    v = 0.5 * _sign(h_now) + 0.5 * _sign(h_now - h_prev)
    stronger = (h_now - h_prev) * _sign(h_now) > 0
    up_side = h_now > 0
    macd_detail = (f"MACD xətti siqnal xəttindən {'yuxarıdır' if up_side else 'aşağıdır'} və fərq "
                   + ("artır: " if stronger else "azalır: ")
                   + ("yüksəliş" if up_side else "eniş") + " impulsu "
                   + ("güclənir." if stronger else "zəifləyir, xətlərin kəsişməsi yaxınlaşa bilər."))
    sig.append(Signal("MACD", "momentum", v,
                      f"histoqram {'müsbət' if up_side else 'mənfi'}, {'güclənir' if stronger else 'zəifləyir'}",
                      macd_detail))

    srsi = ind.stoch_rsi(close)
    k, d = _last(srsi["k"]), _last(srsi["d"])
    if np.isfinite(k) and np.isfinite(d):
        kd = f"K={k:.0f}, D={d:.0f}"
        if k < 20 and k > d:
            v, note = 1.0, f"{kd}: həddən artıq satış zonasında yuxarı kəsişmə"
            detail = "K xətti 20-dən aşağıda D-ni yuxarı kəsib: qısa müddətli dönüş yuxarı ola bilər."
        elif k > 80 and k < d:
            v, note = -1.0, f"{kd}: həddən artıq alış zonasında aşağı kəsişmə"
            detail = "K xətti 80-dən yuxarıda D-ni aşağı kəsib: qısa müddətli dönüş aşağı ola bilər."
        else:
            zone = "həddən artıq alış zonası" if k > 80 else "həddən artıq satış zonası" if k < 20 else "orta zona"
            v, note = 0.5 * _sign(k - d), f"{kd}: {zone}, K D-dən {_side(k - d)}"
            detail = ("K D-dən " + ("yuxarıdır: qısa müddətli impuls yuxarı. " if k > d else
                                    "aşağıdır: qısa müddətli impuls aşağı. " if k < d else "fərqlənmir. ")
                      + "20-dən aşağı və 80-dən yuxarı zonalardakı kəsişmələr daha önəmlidir.")
        sig.append(Signal("Stoch RSI", "momentum", v, note,
                          detail + " Ən həssas osilatordur, tək başına az etibarlıdır."))

    # ---------- Struktur ----------
    k_sw = 2 if tf in ("D1", "W1", "MN") else 3
    swings = st.find_swings(df, k_sw)
    ms = st.market_structure(df, swings)
    sig.append(Signal("Bazar strukturu", "structure", ms["score"], *_structure_text(ms)))

    dc = ind.donchian(df)
    up, lo = _last(dc["upper"]), _last(dc["lower"])
    if np.isfinite(up) and np.isfinite(lo) and up > lo:
        if c > up:
            v, note = 1.0, f"20 barlıq maksimum ({fmt(up)}) qırıldı"
            detail = "Qiymət son 20 barın ən yüksək səviyyəsindən yuxarı bağlanıb: yeni yüksəliş hərəkəti başlaya bilər."
        elif c < lo:
            v, note = -1.0, f"20 barlıq minimum ({fmt(lo)}) qırıldı"
            detail = "Qiymət son 20 barın ən aşağı səviyyəsindən aşağı bağlanıb: yeni eniş hərəkəti başlaya bilər."
        else:
            pos = (c - lo) / (up - lo)
            v, note = _clip(2 * (pos - 0.5)) * 0.5, f"son 20 barın aralığının {pos:.0%}-ində ({fmt(lo)}–{fmt(up)})"
            detail = ("0% son 20 barın minimumu, 100% maksimumudur. Qiymət aralığın "
                      + ("yuxarı yarısındadır: alıcılar üstündür." if pos > 0.5 else
                         "aşağı yarısındadır: satıcılar üstündür." if pos < 0.5 else "ortasındadır.")
                      + " Sərhədin qırılması yeni hərəkətin başlanğıcı ola bilər.")
        sig.append(Signal("Donchian(20)", "structure", v, note, detail))

    div = st.rsi_divergence(df, r, swings)
    if div["type"]:
        if div["type"] == "bullish":
            sig.append(Signal("RSI divergensiya", "structure", div["score"],
                              "bullish: qiymət daha aşağı dib, RSI daha yüksək dib",
                              "Qiymət yeni dib edib, amma RSI etməyib: satış təzyiqi zəifləyir, yuxarı dönüş ehtimalı artır."))
        else:
            sig.append(Signal("RSI divergensiya", "structure", div["score"],
                              "bearish: qiymət daha yüksək zirvə, RSI daha aşağı zirvə",
                              "Qiymət yeni zirvə edib, amma RSI etməyib: alış təzyiqi zəifləyir, aşağı dönüş ehtimalı artır."))

    # ---------- Bal ----------
    score = 0.0
    parts = {}
    for cat, w in CATEGORY_WEIGHTS.items():
        vals = [s.value for s in sig if s.category == cat]
        if vals:
            score += w * float(np.mean(vals))
            parts[cat] = round(100 * w * float(np.mean(vals)), 1)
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
        parts=parts,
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
