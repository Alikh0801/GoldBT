"""Konfiqurasiyanın oxunması və yoxlanması."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

# Analiz olunan taymfreymlər və onların pandas müddətləri.
TF_DURATION = {
    "M1": "1min",
    "M5": "5min",
    "M15": "15min",
    "M30": "30min",
    "H1": "1h",
    "H4": "4h",
    "D1": "1D",
    "W1": "7D",
    "MN": "31D",
}

# Twelve Data interval adı -> bizim TF adı.
FETCH_TO_TF = {"1min": "M1", "5min": "M5", "15min": "M15", "1h": "H1", "1day": "D1"}

# Yığılan taymfreymlər: TF -> (mənbə TF,). Qaydalar data/candles.py-dadır.
RESAMPLED = {
    "M30": ("M15",),
    "H4": ("H1",),
    "W1": ("D1",),
    "MN": ("D1",),
}


@dataclass
class Horizon:
    key: str
    name: str
    tfs: list[str]
    setup_tf: str


@dataclass
class Config:
    symbol: str
    fetch: dict[str, int]
    request_interval_sec: float
    timeframes: dict[str, float]
    horizons: list[Horizon]
    blend_technical: float
    blend_fundamental: float
    setup: dict
    alerts: dict
    ai: dict
    chart_tf: str
    telegram: dict = field(default_factory=dict)
    site: dict = field(default_factory=dict)
    journal: dict = field(default_factory=dict)
    secrets: dict[str, str | None] = field(default_factory=dict)

    @property
    def telegram_mode(self) -> str:
        return str(self.telegram.get("mode", "alerts"))

    @property
    def site_url(self) -> str | None:
        url = (self.site.get("url") or "").strip()
        return url.rstrip("/") or None

    @property
    def twelvedata_key(self) -> str | None:
        return self.secrets.get("TWELVEDATA_API_KEY")

    @property
    def telegram_token(self) -> str | None:
        return self.secrets.get("TELEGRAM_BOT_TOKEN")

    @property
    def telegram_chat_id(self) -> str | None:
        return self.secrets.get("TELEGRAM_CHAT_ID")

    @property
    def anthropic_key(self) -> str | None:
        return self.secrets.get("ANTHROPIC_API_KEY")


SECRET_NAMES = ("TWELVEDATA_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "ANTHROPIC_API_KEY")


def load_config(path: str | Path = "config.yaml") -> Config:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))

    for interval in raw["fetch"]:
        if interval not in FETCH_TO_TF:
            raise ValueError(f"Naməlum fetch intervalı: {interval}")
    for tf in raw["timeframes"]:
        if tf not in TF_DURATION:
            raise ValueError(f"Naməlum taymfreym: {tf}")
        src = RESAMPLED.get(tf, (tf, None))[0]
        if src not in FETCH_TO_TF.values():
            raise ValueError(f"{tf} üçün mənbə data ({src}) fetch siyahısında yoxdur")

    horizons = []
    for key, h in raw["horizons"].items():
        for tf in h["tfs"] + [h["setup_tf"]]:
            if tf not in raw["timeframes"]:
                raise ValueError(f"'{key}' qrupunda naməlum TF: {tf}")
        horizons.append(Horizon(key=key, name=h["name"], tfs=list(h["tfs"]), setup_tf=h["setup_tf"]))

    telegram = raw.get("telegram") or {}
    if telegram.get("mode", "alerts") not in ("alerts", "full", "off"):
        raise ValueError("telegram.mode yalnız alerts, full və ya off ola bilər")

    blend = raw.get("blend", {})
    return Config(
        symbol=raw["symbol"],
        fetch={k: int(v) for k, v in raw["fetch"].items()},
        request_interval_sec=float(raw.get("request_interval_sec", 8)),
        timeframes={k: float(v) for k, v in raw["timeframes"].items()},
        horizons=horizons,
        blend_technical=float(blend.get("technical", 0.65)),
        blend_fundamental=float(blend.get("fundamental", 0.35)),
        setup=raw.get("setup", {}),
        alerts=raw.get("alerts", {}),
        ai=raw.get("ai", {}),
        chart_tf=raw.get("chart_tf", "H4"),
        telegram=telegram,
        site=raw.get("site") or {},
        journal=raw.get("journal") or {},
        secrets={name: (os.environ.get(name) or None) for name in SECRET_NAMES},
    )
