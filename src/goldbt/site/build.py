"""Vercel üçün statik sayt: HTML/CSS/JS + data/*.json faylları."""

from __future__ import annotations

import json
import math
import shutil
from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from goldbt import instrument
from goldbt.config import FETCH_TO_TF, RESAMPLED
from goldbt.data.candles import TF_PERIOD, merge_short_daily, resample_ohlc
from goldbt.data.market_hours import holidays
from goldbt.instrument import px
from goldbt.journal import MAX_HOURS, stats
from goldbt.technical import indicators as ind
from goldbt.technical.scoring import CATEGORY_WEIGHTS
from goldbt.technical.setup import cooldown_blocks

STATIC = Path(__file__).parent / "static"
CANDLE_BARS = 300
HOLIDAY_DAYS = (450, 400)  # saytın bayram siyahısı: D1 qrafikinin əhatəsi (300 bar) və gələcək il
HISTORY_POINTS = 336  # 2 həftə, saatlıq


def clean(obj):
    """JSON üçün: NaN → None, Timestamp → ISO, numpy → python."""
    if is_dataclass(obj) and not isinstance(obj, type):
        return clean(asdict(obj))
    if isinstance(obj, dict):
        return {str(k): clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [clean(v) for v in obj]
    if isinstance(obj, (pd.Timestamp, datetime)):
        if pd.isna(obj):
            return None
        ts = pd.Timestamp(obj)
        ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
        return ts.strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        f = float(obj)
        return f if math.isfinite(f) else None
    return obj


def _round(values, nd: int | None = None) -> list:
    """nd verilməsə alətin qiymət rəqəm sayı (qızıl 2)."""
    nd = instrument.DIGITS if nd is None else nd
    return [None if v is None or not math.isfinite(v) else round(float(v), nd) for v in values]


def _rsi_state(gain: float, loss: float) -> list | None:
    """[orta qazanc, orta itki] və ya None (RSI üçün bar azdır)."""
    if not (math.isfinite(gain) and math.isfinite(loss)):
        return None
    nd = instrument.DIGITS + 2  # qızıl: 4 rəqəm
    return [round(float(gain), nd), round(float(loss), nd)]


def forming_bars(raw: dict[str, pd.DataFrame], tfs: list[str], now: pd.Timestamp) -> dict:
    """Analiz anında hələ bağlanmamış bar (hər TF üçün). Sayt onu canlı qiymətlə davam etdirir."""
    base = {FETCH_TO_TF[i]: df for i, df in raw.items() if i in FETCH_TO_TF and not df.empty}
    if "D1" in base:
        base["D1"] = merge_short_daily(base["D1"])
    out = {}
    for tf in tfs:
        if tf in base:
            df = base[tf]
        elif tf in RESAMPLED and RESAMPLED[tf][0] in base:
            df = resample_ohlc(base[RESAMPLED[tf][0]], tf)
        else:
            continue
        if df.empty or df.index[-1] + TF_PERIOD[tf] <= now:
            continue
        row = df.iloc[-1]
        out[tf] = {"t": int(df.index[-1].timestamp()),
                   **{k: round(float(row[c]), instrument.DIGITS) for k, c in (("o", "open"), ("h", "high"), ("l", "low"), ("c", "close"))}}
    return out


def candles_payload(frames: dict[str, pd.DataFrame], tfs: list[str], raw: dict[str, pd.DataFrame] | None = None,
                    now: pd.Timestamp | None = None, bars: int = CANDLE_BARS) -> dict:
    """Hər TF üçün son bağlanmış barlar + EMA-lar + Supertrend + RSI (sütunlu, yığcam) və formalaşan bar."""
    forming = forming_bars(raw, tfs, now) if raw is not None and now is not None else {}
    out = {}
    for tf in tfs:
        df = frames.get(tf)
        if df is None or df.empty:
            continue
        close = df["close"]
        e20, e50, e200 = ind.ema(close, 20), ind.ema(close, 50), ind.ema(close, 200)
        stt = ind.supertrend(df)
        gain, loss = ind.rsi_averages(close)
        tail = df.iloc[-bars:]
        idx = slice(len(df) - len(tail), len(df))
        st_line = stt["line"].iloc[idx].to_numpy()
        st_dir = stt["dir"].iloc[idx].to_numpy()
        out[tf] = {
            "t": [int(ts.timestamp()) for ts in tail.index],
            "o": _round(tail["open"]),
            "h": _round(tail["high"]),
            "l": _round(tail["low"]),
            "c": _round(tail["close"]),
            "ema20": _round(e20.iloc[idx]),
            "ema50": _round(e50.iloc[idx]),
            # EMA200 kifayət qədər bar olmadan mənasızdır.
            "ema200": _round(e200.iloc[idx]) if len(df) >= 200 else [None] * len(tail),
            "st_up": _round(np.where(st_dir > 0, st_line, np.nan)),
            "st_dn": _round(np.where(st_dir < 0, st_line, np.nan)),
            "rsi": _round(ind.rsi(close).iloc[idx], 1),
            # Son bağlanmış barda Wilder ortalamaları: sayt formalaşan və canlı şamların RSI-ını bunlardan hesablayır.
            "rsi_avg": _rsi_state(gain.iloc[-1], loss.iloc[-1]),
            "forming": forming.get(tf),
        }
        f = forming.get(tf)
        if f and out[tf]["t"] and f["t"] <= out[tf]["t"][-1]:
            out[tf]["forming"] = None
    return out


def journal_payload(journal: list[dict], cfg) -> dict:
    return clean({
        "entries": journal,
        "stats": stats(journal, [(h.key, h.name) for h in cfg.horizons]),
        "max_hours": {**MAX_HOURS, **(cfg.journal.get("max_hours") or {})},
    })


def latest_payload(ctx, cfg, commentary: dict | None, site_url: str | None) -> dict:
    tfs = []
    for tf in cfg.timeframes:
        r = ctx.results.get(tf)
        if r is None:
            continue
        tfs.append({
            "tf": tf,
            "ok": r.ok,
            "score": r.score,
            "label": r.label,
            "close": r.close,
            "bar_time": r.bar_time,
            "signals": r.signals,
            "parts": r.parts,
            "weights": CATEGORY_WEIGHTS,
            "metrics": r.metrics,
            "structure": {k: r.structure.get(k)
                          for k in ("pattern", "bos", "last_high", "last_low", "prev_high", "prev_low")},
            "levels": r.levels,
            "fib": r.fib,
            "divergence": r.divergence,
            "warnings": r.warnings,
        })
    fund = ctx.fund
    return clean({
        "version": 1,
        "generated_utc": ctx.now,
        "symbol": cfg.symbol,
        "instrument": cfg.instrument.public(),
        "price": px(ctx.price),
        "market_open": ctx.market_open,
        # Bayram bağlanışları: sayt canlı şamları süzür və "Bazar bağlıdır" yazır (HOLIDAY_DAYS).
        "holidays": [{"from": int(a.timestamp()), "to": int(b.timestamp()), "name": name}
                     for a, b, name in holidays(ctx.now - pd.Timedelta(days=HOLIDAY_DAYS[0]),
                                                ctx.now + pd.Timedelta(days=HOLIDAY_DAYS[1]))],
        "site_url": site_url,
        "chart_tf": cfg.chart_tf,
        "bias": {"score": ctx.bias_score, "label": ctx.bias_label},
        # Faktiki paylar: fundamental data yarımçıq olanda onun payı azalır (analysis.blend_weights).
        "blend": dict(zip(("technical", "fundamental"),
                          ctx.blend or (cfg.blend_technical, cfg.blend_fundamental))),
        "technical": {"score": ctx.tech.score, "label": ctx.tech.label, "alignment": ctx.tech.alignment},
        "horizons": ctx.tech.horizons,
        "timeframes": tfs,
        "setups": ctx.setups,
        "waiting": ctx.waiting,
        "paused": ctx.paused,
        "setup_rules": {"min_score": cfg.setup.get("min_score", 30),
                        "min_alignment": cfg.setup.get("min_alignment", 0.6),
                        "tp1_r": cfg.setup.get("tp1_r", 1.5), "tp2_r": cfg.setup.get("tp2_r", 3.0),
                        "min_room_atr": cfg.setup.get("min_room_atr") or 0,
                        "cooldown_mode": "block" if cooldown_blocks(cfg) else "warn",
                        "by_horizon": cfg.setup.get("by_horizon") or {}},
        "pivots": ctx.tech.pivots,
        "fundamental": {
            "score": fund.score,
            "label": fund.label,
            "components": fund.components,
            "event_risk": fund.event_risk,
            "upcoming": fund.upcoming,
            "recent": fund.recent,
            "calendar_note": fund.calendar_note,
            "note": fund.note,
            "coverage": fund.coverage,
            "errors": fund.errors,
        },
        "headlines": [h for h in fund.headlines if h.get("title")][:12],
        "commentary": commentary,
    })


def history_point(ctx) -> dict:
    return clean({
        "t": ctx.now.floor("h"),
        "price": px(ctx.price),
        "bias": ctx.bias_score,
        "tech": ctx.tech.score,
        "fund": ctx.fund.score,
    })


def append_history(history: list[dict], point: dict, limit: int = HISTORY_POINTS) -> list[dict]:
    """Eyni saat üçün təkrar nöqtə yaranmır: son nöqtə yenilənir."""
    hist = [h for h in history if isinstance(h, dict) and h.get("t")]
    if hist and hist[-1]["t"] == point["t"]:
        hist[-1] = point
    else:
        hist.append(point)
    return hist[-limit:]


def build_site(out_dir: str | Path, latest: dict, candles: dict, history: list[dict],
               journal: dict | None = None, backtest: dict | None = None, key: str = "xauusd") -> Path:
    """Saytın statik faylları + bu alətin datası (data/<key>/). Digər alətlərin datası site/pairs.py ilə gəlir."""
    out = Path(out_dir)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(STATIC, out, ignore=shutil.ignore_patterns("node_modules", "__pycache__"))
    data = out / "data" / key
    data.mkdir(parents=True, exist_ok=True)
    dump = {"ensure_ascii": False, "separators": (",", ":"), "allow_nan": False}
    (data / "latest.json").write_text(json.dumps(latest, **dump), encoding="utf-8")
    (data / "candles.json").write_text(json.dumps(clean(candles), **dump), encoding="utf-8")
    (data / "history.json").write_text(json.dumps(clean(history), **dump), encoding="utf-8")
    (data / "journal.json").write_text(json.dumps(clean(journal or {"entries": []}), **dump), encoding="utf-8")
    if backtest:
        (data / "backtest.json").write_text(json.dumps(clean(backtest), **dump), encoding="utf-8")
    return out
