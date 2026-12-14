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

from goldbt.technical import indicators as ind

STATIC = Path(__file__).parent / "static"
CANDLE_BARS = 300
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


def _round(values, nd: int = 2) -> list:
    return [None if v is None or not math.isfinite(v) else round(float(v), nd) for v in values]


def candles_payload(frames: dict[str, pd.DataFrame], tfs: list[str], bars: int = CANDLE_BARS) -> dict:
    """Hər TF üçün son barlar + EMA-lar + Supertrend (sütunlu formatda, yığcam)."""
    out = {}
    for tf in tfs:
        df = frames.get(tf)
        if df is None or df.empty:
            continue
        close = df["close"]
        e20, e50, e200 = ind.ema(close, 20), ind.ema(close, 50), ind.ema(close, 200)
        stt = ind.supertrend(df)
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
        }
    return out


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
            "metrics": r.metrics,
            "structure": {k: r.structure.get(k) for k in ("pattern", "bos", "last_high", "last_low")},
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
        "price": round(ctx.price, 2),
        "market_open": ctx.market_open,
        "site_url": site_url,
        "chart_tf": cfg.chart_tf,
        "bias": {"score": ctx.bias_score, "label": ctx.bias_label},
        "blend": {"technical": cfg.blend_technical, "fundamental": cfg.blend_fundamental},
        "technical": {"score": ctx.tech.score, "label": ctx.tech.label, "alignment": ctx.tech.alignment},
        "horizons": ctx.tech.horizons,
        "timeframes": tfs,
        "setups": ctx.setups,
        "setup_rules": {"min_score": cfg.setup.get("min_score", 30),
                        "min_alignment": cfg.setup.get("min_alignment", 0.6)},
        "pivots": ctx.tech.pivots,
        "fundamental": {
            "score": fund.score,
            "label": fund.label,
            "components": fund.components,
            "event_risk": fund.event_risk,
            "upcoming": fund.upcoming,
            "recent": fund.recent,
            "errors": fund.errors,
        },
        "headlines": [h for h in fund.headlines if h.get("title")][:12],
        "commentary": commentary,
    })


def history_point(ctx) -> dict:
    return clean({
        "t": ctx.now.floor("h"),
        "price": round(ctx.price, 2),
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


def build_site(out_dir: str | Path, latest: dict, candles: dict, history: list[dict]) -> Path:
    out = Path(out_dir)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(STATIC, out)
    data = out / "data"
    data.mkdir(parents=True, exist_ok=True)
    dump = {"ensure_ascii": False, "separators": (",", ":"), "allow_nan": False}
    (data / "latest.json").write_text(json.dumps(latest, **dump), encoding="utf-8")
    (data / "candles.json").write_text(json.dumps(clean(candles), **dump), encoding="utf-8")
    (data / "history.json").write_text(json.dumps(clean(history), **dump), encoding="utf-8")
    return out
