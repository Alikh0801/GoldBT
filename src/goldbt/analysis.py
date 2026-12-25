"""Bütün analizin bir yerdə toplanması."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import pandas as pd

from goldbt.config import Config
from goldbt.data.candles import build_timeframes, drop_closed, last_price, synthetic_raw
from goldbt.data.market_hours import shut_at
from goldbt.data.twelvedata import TwelveDataClient
from goldbt.fundamental.macro import FundamentalResult, analyze_fundamentals
from goldbt.instrument import px
from goldbt.technical.mtf import MTFResult, combine
from goldbt.technical.scoring import TFAnalysis, analyze_tf, label_for
from goldbt.technical.setup import Setup, Wait, build_setups

log = logging.getLogger(__name__)


@dataclass
class Context:
    now: pd.Timestamp
    price: float
    raw: dict[str, pd.DataFrame]
    frames: dict[str, pd.DataFrame]
    results: dict[str, TFAnalysis]
    tech: MTFResult
    fund: FundamentalResult
    bias_score: float
    bias_label: str
    setups: list[Setup]
    market_open: bool
    commentary: str | None = None
    new_setup_keys: set[str] = field(default_factory=set)
    paused: list[dict] = field(default_factory=list)   # stopdan sonra fasilədə olan ideyalar
    name: str = "XAUUSD"                                # alətin adı (mesajlar və qrafik üçün)
    waiting: list[Wait] = field(default_factory=list)   # qarşı səviyyə yaxındır: ideya verilmir, gözləmə
    blend: tuple[float, float] | None = None            # bias-da texniki və fundamentalın faktiki payı


def fetch_prices(cfg: Config, offline: bool, now: pd.Timestamp) -> dict[str, pd.DataFrame]:
    if offline:
        return synthetic_raw(cfg, now)
    if not cfg.twelvedata_key:
        raise SystemExit("TWELVEDATA_API_KEY təyin edilməyib")
    client = TwelveDataClient(cfg.twelvedata_key, cfg.request_interval_sec)
    raw = {}
    for interval, size in cfg.fetch.items():
        log.info("Twelve Data: %s %s (%d bar)", cfg.symbol, interval, size)
        raw[interval] = client.time_series(cfg.symbol, interval, size)
    return raw


def blend_weights(cfg: Config, fund: FundamentalResult) -> tuple[float, float]:
    """Texniki və fundamentalın bias-dakı çəkiləri. Fundamental data yarımçıqdırsa (coverage < 1),
    onun çəkisi mənbələrin payına vurulur, qalan hissə texnikiyə keçir; bal yoxdursa bias yalnız texnikidir."""
    if fund.score is None:
        return cfg.blend_technical + cfg.blend_fundamental, 0.0
    cov = 1.0 if fund.coverage is None else min(1.0, max(0.0, fund.coverage))
    wf = cfg.blend_fundamental * cov
    return cfg.blend_technical + cfg.blend_fundamental - wf, wf


def run_analysis(cfg: Config, now: pd.Timestamp | None = None, offline: bool = False,
                 fundamentals: bool = True, calendar_cache: dict | None = None,
                 macro_cache: dict | None = None) -> Context:
    now = now or pd.Timestamp.now(tz="UTC")
    # Həftə sonu və bayram barları atılır: göstəricilər, son qiymət və "bazar açıqdır" yalnız ticarət saatlarına görədir.
    raw = drop_closed(fetch_prices(cfg, offline, now))
    price = last_price(raw)
    lo, hi = cfg.instrument.price_range
    if not lo <= price <= hi:
        # Səhv alət və ya pozulmuş data: başqa alətin qiyməti bu alətin saytına düşməsin.
        raise SystemExit(f"{cfg.symbol}: qiymət {price} gözlənilən aralıqdan ({lo}–{hi}) kənardır")
    frames = build_timeframes(raw, cfg, now)
    results = {tf: analyze_tf(frames[tf], tf, price) for tf in cfg.timeframes}
    tech = combine(results, cfg, frames)

    if fundamentals and not offline:
        fund = analyze_fundamentals(now, calendar_cache=calendar_cache, inst=cfg.instrument, macro_cache=macro_cache)
    else:
        fund = FundamentalResult(score=None, label="Data yoxdur", errors=["fundamental data bu keçiddə çəkilmədi"])

    wt, wf = blend_weights(cfg, fund)
    bias = tech.score if fund.score is None else (wt * tech.score + wf * fund.score) / (wt + wf)
    bias = round(bias, 1)

    fund_weight = 1.0 if fund.coverage is None else min(1.0, max(0.0, fund.coverage))
    waiting: list[Wait] = []
    setups = build_setups(results, tech, price, cfg, fund.score, fund_weight=fund_weight, waiting=waiting)
    first_interval = next(iter(raw))
    latest_bar = raw[first_interval].index[-1]
    market_open = bool(now - latest_bar <= pd.Timedelta(minutes=30)) and not shut_at(now)
    return Context(now, price, raw, frames, results, tech, fund, bias, label_for(bias), setups, market_open,
                   name=cfg.instrument.name, waiting=waiting, blend=(round(wt / (wt + wf), 2), round(wf / (wt + wf), 2)))


def ai_payload(ctx: Context) -> dict:
    """Claude-a göndərilən yığcam xülasə (xam şamlar göndərilmir)."""
    tfs = {}
    for tf, r in ctx.results.items():
        if not r.ok:
            continue
        tfs[tf] = {
            "score": r.score,
            "label": r.label,
            "metrics": r.metrics,
            "structure": {k: r.structure.get(k) for k in ("pattern", "bos", "last_high", "last_low")},
            "support": [lv["price"] for lv in r.levels.get("support", [])],
            "resistance": [lv["price"] for lv in r.levels.get("resistance", [])],
            "signals": [f"{s.name}: {s.note} ({s.value:+.1f})" for s in r.signals],
            "warnings": r.warnings,
        }
    return {
        "time_utc": ctx.now.strftime("%Y-%m-%d %H:%M"),
        "price": px(ctx.price),
        "overall": {"score": ctx.bias_score, "label": ctx.bias_label},
        "technical": {"score": ctx.tech.score, "alignment": ctx.tech.alignment,
                      "horizons": [{"name": h.name, "tfs": h.tfs, "score": h.score, "alignment": h.alignment}
                                   for h in ctx.tech.horizons]},
        "timeframes": tfs,
        "pivots": ctx.tech.pivots,
        "fibonacci_D1": ctx.results["D1"].fib if "D1" in ctx.results and ctx.results["D1"].ok else None,
        "setups": [s.__dict__ for s in ctx.setups],
        "waiting": [w.__dict__ for w in ctx.waiting],
        "fundamental": {
            "score": ctx.fund.score,
            "coverage": ctx.fund.coverage,
            "note": ctx.fund.note,
            "components": [c.__dict__ for c in ctx.fund.components],
            "upcoming_usd_high_impact": ctx.fund.upcoming[:8],
            "recent_usd_high_impact": ctx.fund.recent[:6],
            "event_risk": ctx.fund.event_risk,
            "data_errors": ctx.fund.errors,
        },
    }
