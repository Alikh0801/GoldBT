"""Çoxtaymfreymli (MTF) konfluens: TF ballarının çəkili birləşməsi və üslub qrupları."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from goldbt.config import Config, Horizon
from goldbt.instrument import px
from goldbt.technical.indicators import classic_pivots
from goldbt.technical.scoring import TFAnalysis, label_for


@dataclass
class HorizonView:
    key: str
    name: str
    tfs: list[str]
    setup_tf: str
    score: float
    label: str
    alignment: float  # qrupdakı TF-lərin ümumi istiqamətlə eyni olan payı


@dataclass
class MTFResult:
    score: float
    label: str
    alignment: float
    horizons: list[HorizonView] = field(default_factory=list)
    pivots: dict = field(default_factory=dict)


def _weighted(results: dict[str, TFAnalysis], weights: dict[str, float], tfs: list[str]) -> tuple[float, float]:
    used = [(results[tf].score, weights.get(tf, 1.0)) for tf in tfs if tf in results and results[tf].ok]
    if not used:
        return 0.0, 0.0
    scores = np.array([s for s, _ in used])
    w = np.array([w for _, w in used])
    total = float(np.sum(scores * w) / np.sum(w))
    direction = np.sign(total)
    if direction == 0:
        alignment = float(np.mean(np.abs(scores) < 15))
    else:
        alignment = float(np.sum(w * (np.sign(scores) == direction)) / np.sum(w))
    return round(total, 1), round(alignment, 2)


def combine(results: dict[str, TFAnalysis], cfg: Config, frames: dict[str, pd.DataFrame]) -> MTFResult:
    score, alignment = _weighted(results, cfg.timeframes, list(cfg.timeframes))
    horizons = []
    for h in cfg.horizons:
        hs, ha = _weighted(results, cfg.timeframes, h.tfs)
        horizons.append(HorizonView(h.key, h.name, h.tfs, h.setup_tf, hs, label_for(hs), ha))

    pivots = {}
    for tf, name in (("D1", "Günlük"), ("W1", "Həftəlik"), ("MN", "Aylıq")):
        df = frames.get(tf)
        if df is not None and len(df) >= 1:
            pivots[name] = {k: px(v) for k, v in classic_pivots(df.iloc[-1]).items()}
    return MTFResult(score=score, label=label_for(score), alignment=alignment, horizons=horizons, pivots=pivots)


def horizon_by_key(cfg: Config, key: str) -> Horizon:
    return next(h for h in cfg.horizons if h.key == key)
