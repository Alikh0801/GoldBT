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


# Analiz olunan alətlər: açar -> konfiqurasiya faylı. Açar saytdakı data qovluğudur (data/<açar>/).
PAIRS = {"xauusd": "config.yaml", "eurusd": "config.eurusd.yaml"}
DEFAULT_PAIR = "xauusd"
CALENDAR_COUNTRIES = ("USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "CNY")


@dataclass
class Instrument:
    """Alətin özünəməxsus parametrləri. Standart dəyərlər qızıldır."""
    key: str = "xauusd"
    name: str = "XAUUSD"
    title: str = "Qızıl"
    digits: int = 2                     # qiymətin onluq rəqəm sayı
    lot_size: float = 100               # 1 lot neçə vahiddir (qızıl: 100 unsiya)
    unit: str = "unsiya"                # 0.01 lotun vahidi (saytdakı qeydlər üçün)
    price_range: tuple[float, float] = (500.0, 20000.0)  # bu aralıqdan kənar qiymət səhv data sayılır
    cost: float = 0.40                  # araşdırma: bir ideya üçün spred + komissiya (qiymət vahidi ilə)
    week_open_ny: int = 18              # bazar günü bazarın açıldığı saat (Nyu-York vaxtı)
    fundamentals: str = "gold"          # gold / eurusd: alətin fundamental modeli; calendar: yalnız təqvim və xəbərlər
    calendar_countries: list[str] = field(default_factory=lambda: ["USD"])
    news_query: str = "\"gold price\" OR \"gold prices\" OR XAUUSD when:2d"
    tradingview: str = "OANDA:XAUUSD"
    demo_price: float = 2650.0          # şəbəkəsiz test datası bu qiymət ətrafında qurulur

    def public(self) -> dict:
        """Sayta gedən hissə."""
        return {"key": self.key, "name": self.name, "title": self.title, "digits": self.digits,
                "lot_size": self.lot_size, "unit": self.unit, "price_range": list(self.price_range),
                "calendar_countries": list(self.calendar_countries), "tradingview": self.tradingview,
                "fundamentals": self.fundamentals}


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
    instrument: Instrument = field(default_factory=Instrument)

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


def pair_config_path(pair: str) -> str:
    if pair not in PAIRS:
        raise ValueError(f"Naməlum alət: {pair} (mümkün: {', '.join(PAIRS)})")
    return PAIRS[pair]


def load_instrument(raw: dict | None) -> Instrument:
    raw = dict(raw or {})
    known = set(Instrument.__dataclass_fields__)
    extra = set(raw) - known
    if extra:
        raise ValueError(f"instrument: naməlum sahə(lər): {', '.join(sorted(extra))}")
    inst = Instrument(**raw)
    inst.digits = int(inst.digits)
    inst.lot_size = float(inst.lot_size)
    inst.price_range = (float(inst.price_range[0]), float(inst.price_range[1]))
    if inst.key not in PAIRS:
        raise ValueError(f"instrument.key naməlumdur: {inst.key}")
    if not 0 <= inst.digits <= 6:
        raise ValueError("instrument.digits 0..6 olmalıdır")
    if not inst.price_range[0] < inst.demo_price < inst.price_range[1]:
        raise ValueError("instrument.demo_price price_range daxilində olmalıdır")
    if inst.fundamentals not in ("gold", "eurusd", "calendar"):
        raise ValueError("instrument.fundamentals yalnız gold, eurusd və ya calendar ola bilər")
    bad = [c for c in inst.calendar_countries if c not in CALENDAR_COUNTRIES]
    if bad:
        raise ValueError(f"instrument.calendar_countries: naməlum ölkə kodu {bad}")
    return inst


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
        instrument=load_instrument(raw.get("instrument")),
    )
