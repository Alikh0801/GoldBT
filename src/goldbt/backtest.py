"""Keçmiş data üzərində yoxlama (yalnız texniki hissə).

1. Bal kalibrasiyası: hər bağlanmış barda TF balı hesablanır və sonrakı N bar ərzində
   qiymətin nə etdiyinə baxılır (bal qrupları üzrə qalxma faizi və orta dəyişmə).
2. İdeya simulyasiyası: canlı botun eyni qaydaları ilə (bal, uyğunluq, SL/TP) ideyalar
   yaradılır və jurnalın eyni hesab qaydası ilə nəticələri ölçülür.
Fundamental bal keçmiş üçün hesablanmır; spred və komissiya nəzərə alınmır.
"""

from __future__ import annotations

import logging
import math
import time

import numpy as np
import pandas as pd

from goldbt.config import Config
from goldbt.data.candles import TF_PERIOD, drop_closed, drop_incomplete, merge_short_daily, resample_ohlc
from goldbt.data.twelvedata import TwelveDataClient
from goldbt.journal import MAX_HOURS, advance, iso, new_entry, summarize
from goldbt.technical.mtf import HorizonView, MTFResult, _weighted
from goldbt.technical.scoring import MIN_BARS, analyze_tf, label_for
from goldbt.technical.setup import build_setups, cooldown_blocks, cooldowns, horizon_params

log = logging.getLogger(__name__)

FETCH = {"15min": 5000, "1h": 5000, "1day": 5000}
WINDOW = 600     # hər analizdə istifadə olunan son bar sayı
WARMUP = 250     # ilk analizə qədər lazım olan bar sayı
BUCKETS = [
    (-math.inf, -40, "Güclü satış"),
    (-40, -15, "Satış"),
    (-15, 15, "Neytral"),
    (15, 40, "Alış"),
    (40, math.inf, "Güclü alış"),
]
# TF -> [(irəli bar sayı, ad)]
CALIBRATE = {
    "H1": [(4, "4 saat"), (24, "1 gün")],
    "H4": [(6, "1 gün"), (30, "1 həftə")],
    "D1": [(5, "1 həftə"), (20, "1 ay")],
}
# Üslub -> nəticəni izləmək üçün şam TF-i
SIMULATE = {"intraday": "M15", "swing": "H1", "position": "D1"}


def load_frames(raw: dict[str, pd.DataFrame], now: pd.Timestamp) -> dict[str, pd.DataFrame]:
    raw = drop_closed(raw)  # həftə sonu və bayram barları canlı analizdəki kimi atılır (keşdəki köhnə data da)
    base = {"M15": raw["15min"], "H1": raw["1h"], "D1": merge_short_daily(raw["1day"])}
    frames = {
        "M15": base["M15"], "M30": resample_ohlc(base["M15"], "M30"),
        "H1": base["H1"], "H4": resample_ohlc(base["H1"], "H4"),
        "D1": base["D1"], "W1": resample_ohlc(base["D1"], "W1"), "MN": resample_ohlc(base["D1"], "MN"),
    }
    return {tf: drop_incomplete(df, tf, now) for tf, df in frames.items()}


def bar_ends(df: pd.DataFrame, tf: str) -> pd.DatetimeIndex:
    return pd.DatetimeIndex([t + TF_PERIOD[tf] for t in df.index])


def rolling(df: pd.DataFrame, tf: str, at: set | None = None, window: int = WINDOW,
            warmup: int = WARMUP) -> pd.Series:
    """Hər bağlanmış bar üçün analiz (yalnız o ana qədərki data ilə). İndeks = barın bağlanma vaxtı."""
    ends = bar_ends(df, tf)
    start = max(MIN_BARS, min(warmup, len(df) // 3)) - 1
    out = {}
    for i in range(start, len(df)):
        if at is not None and ends[i] not in at:
            continue
        out[ends[i]] = analyze_tf(df.iloc[max(0, i + 1 - window): i + 1], tf)
    return pd.Series(out, dtype=object).sort_index()


def asof(series: pd.Series, t: pd.Timestamp):
    i = series.index.searchsorted(t, side="right") - 1
    return series.iloc[i] if i >= 0 else None


def calibration(roll: pd.Series, df: pd.DataFrame, tf: str, steps: list[tuple[int, str]]) -> dict:
    """Bal qrupları üzrə: sonrakı k barda qiymətin qalxma payı və orta dəyişmə (%)."""
    ends = bar_ends(df, tf)
    pos = {t: i for i, t in enumerate(ends)}
    close = df["close"].to_numpy()
    rows = []
    for end, a in roll.items():
        if not a.ok:
            continue
        i = pos[end]
        rets = [(close[i + k] / close[i] - 1) * 100 if i + k < len(close) else np.nan for k, _ in steps]
        rows.append((a.score, *rets))
    data = pd.DataFrame(rows, columns=["score", *[f"r{k}" for k, _ in steps]])

    def group(sel: pd.DataFrame, label: str, lo=None, hi=None) -> dict:
        out = {"label": label, "lo": lo, "hi": hi, "n": int(len(sel)), "up": [], "mean": [], "count": []}
        for k, _ in steps:
            r = sel[f"r{k}"].dropna()
            out["count"].append(int(len(r)))
            out["up"].append(round(float((r > 0).mean()), 3) if len(r) else None)
            out["mean"].append(round(float(r.mean()), 3) if len(r) else None)
        return out

    table = []
    for lo, hi, label in BUCKETS:
        sel = data[(data["score"] > lo if math.isfinite(lo) else True) & (data["score"] <= hi if math.isfinite(hi) else True)]
        table.append(group(sel, label, None if not math.isfinite(lo) else lo, None if not math.isfinite(hi) else hi))
    table.append(group(data, "Hamısı"))

    k_last = f"r{steps[-1][0]}"
    buy = data[data["score"] >= 15][k_last].dropna()
    sell = data[data["score"] <= -15][k_last].dropna()
    base = data[k_last].dropna()
    return {
        "tf": tf,
        "from": iso(roll.index[0]) if len(roll) else None,
        "to": iso(roll.index[-1]) if len(roll) else None,
        "steps": [name for _, name in steps],
        "rows": table,
        "summary": {
            "step": steps[-1][1],
            "buy_n": int(len(buy)), "buy_up": round(float((buy > 0).mean()), 3) if len(buy) else None,
            "sell_n": int(len(sell)), "sell_down": round(float((sell < 0).mean()), 3) if len(sell) else None,
            "base_up": round(float((base > 0).mean()), 3) if len(base) else None,
        },
    }


def simulate(rolls: dict[str, pd.Series], cfg: Config, horizon, track: pd.DataFrame, track_tf: str,
             max_hours: float) -> dict:
    """Canlı qaydalarla ideyalar yaradır və jurnal qaydası ilə nəticəni ölçür."""
    period = TF_PERIOD[track_tf]
    track_ends = bar_ends(track, track_tf)
    p = horizon_params(cfg, horizon.key)
    pause = cooldowns(cfg).get(horizon.key)
    block = cooldown_blocks(cfg)
    need = set(horizon.tfs) | {p[k] for k in ("trend_tf", "room_tf") if p.get(k) in rolls}
    times = rolls[horizon.setup_tf].index
    t_first = max(rolls[tf].index[0] for tf in horizon.tfs if len(rolls[tf]))
    times = times[(times >= t_first) & (times >= track.index[0])]
    entries: list[dict] = []
    opened: dict[str, dict] = {}
    blocked: dict[str, pd.Timestamp] = {}   # stopdan sonrakı fasilə (canlı botdakı kimi)
    for t in times:
        upto = track_ends.searchsorted(t, side="right")
        for key, e in list(opened.items()):
            i0 = track.index.searchsorted(pd.Timestamp(e["checked"]))
            advance(e, track.iloc[i0:upto], period)
            if e["status"] == "closed":
                del opened[key]
                if pause is not None and e["outcome"] == "sl":
                    blocked[key] = pd.Timestamp(e["closed_at"]) + pause
        results = {tf: asof(rolls[tf], t) for tf in need}
        if any(results[tf] is None or not results[tf].ok for tf in horizon.tfs):
            continue
        score, alignment = _weighted(results, cfg.timeframes, horizon.tfs)
        hv = HorizonView(horizon.key, horizon.name, horizon.tfs, horizon.setup_tf, score, label_for(score), alignment)
        mtf = MTFResult(score, label_for(score), alignment, [hv])
        price = results[horizon.setup_tf].close
        for s in build_setups(results, mtf, price, cfg, None):
            key = f"{s.horizon_key}:{s.direction}"
            if key in opened:
                continue
            warned = key in blocked and t < blocked[key]
            if warned and block:
                continue
            e = new_entry(s, t, price, max_hours)
            e["warned"] = warned
            entries.append(e)
            opened[key] = e
    for e in opened.values():  # qalan data ilə sona qədər
        i0 = track.index.searchsorted(pd.Timestamp(e["checked"]))
        advance(e, track.iloc[i0:], period)
    return {
        "key": horizon.key, "name": horizon.name, "tf": horizon.setup_tf, "track_tf": track_tf,
        "from": iso(times[0]) if len(times) else None, "to": iso(times[-1]) if len(times) else None,
        "max_hours": max_hours,
        "stats": summarize(entries),
        "long": summarize([e for e in entries if e["direction"] == "ALIŞ"]),
        "short": summarize([e for e in entries if e["direction"] == "SATIŞ"]),
        # cooldown_mode: warn — stopdan sonrakı fasilədə verilən (xəbərdarlıqlı) ideyalar və qalanları ayrıca
        "warned": summarize([e for e in entries if e.get("warned")]) if pause is not None and not block else None,
        "clean": summarize([e for e in entries if not e.get("warned")]) if pause is not None and not block else None,
    }


def run_backtest(cfg: Config, raw: dict[str, pd.DataFrame], now: pd.Timestamp,
                 window: int = WINDOW, warmup: int = WARMUP) -> dict:
    started = time.monotonic()
    frames = load_frames(raw, now)
    horizons = {h.key: h for h in cfg.horizons}
    max_hours = {**MAX_HOURS, **(cfg.journal.get("max_hours") or {})}

    log.info("Backtest: H1, H4, D1, W1, MN analizləri")
    rolls = {tf: rolling(frames[tf], tf, window=window, warmup=warmup) for tf in ("H1", "H4", "D1", "W1", "MN")}
    # M15/M30 yalnız intraday ideyalarının yoxlandığı anlarda (H1 bağlanışları) lazımdır.
    h1_ends = set(rolls["H1"].index)
    for tf in ("M15", "M30"):
        log.info("Backtest: %s analizləri", tf)
        rolls[tf] = rolling(frames[tf], tf, at=h1_ends, window=window, warmup=warmup)

    calib = [calibration(rolls[tf], frames[tf], tf, steps) for tf, steps in CALIBRATE.items() if len(rolls[tf])]
    sims = []
    for key, track_tf in SIMULATE.items():
        h = horizons.get(key)
        if h is None or any(tf not in rolls or not len(rolls[tf]) for tf in h.tfs):
            continue
        log.info("Backtest: %s ideyaları", h.name)
        sims.append(simulate(rolls, cfg, h, frames[track_tf], track_tf, max_hours.get(key, 72)))
    log.info("Backtest bitdi: %.0f san", time.monotonic() - started)
    return {
        "generated_utc": iso(now),
        "data": {tf: {"from": iso(df.index[0]), "to": iso(df.index[-1]), "bars": int(len(df))}
                 for tf, df in frames.items() if len(df)},
        "calibration": calib,
        "simulation": sims,
        "rules": {"min_score": cfg.setup.get("min_score", 30), "min_alignment": cfg.setup.get("min_alignment", 0.6),
                  "tp1_r": cfg.setup.get("tp1_r", 1.5), "tp2_r": cfg.setup.get("tp2_r", 3.0),
                  "min_room_atr": cfg.setup.get("min_room_atr") or 0,
                  "cooldown_mode": "block" if cooldown_blocks(cfg) else "warn",
                  "by_horizon": cfg.setup.get("by_horizon") or {}},
    }


def fetch_history(cfg: Config) -> dict[str, pd.DataFrame]:
    if not cfg.twelvedata_key:
        raise SystemExit("TWELVEDATA_API_KEY təyin edilməyib")
    client = TwelveDataClient(cfg.twelvedata_key, cfg.request_interval_sec)
    raw = {}
    for interval, size in FETCH.items():
        log.info("Twelve Data (backtest): %s %s (%d bar)", cfg.symbol, interval, size)
        raw[interval] = client.time_series(cfg.symbol, interval, size)
    return raw


def is_stale(prev: dict | None, now: pd.Timestamp, max_age_days: float) -> bool:
    if not prev or not prev.get("generated_utc"):
        return True
    try:
        age = now - pd.Timestamp(prev["generated_utc"])
    except (ValueError, TypeError):
        return True
    return age >= pd.Timedelta(days=max_age_days)
