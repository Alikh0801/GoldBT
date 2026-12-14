"""Qızıl üçün qayda əsaslı fundamental bal [-100, +100]."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from goldbt.data import macro_sources as ms
from goldbt.technical.scoring import label_for

log = logging.getLogger(__name__)

WEIGHTS = {"real_yield": 0.30, "dollar": 0.25, "fed": 0.15, "breakeven": 0.10, "vix": 0.10, "cot": 0.10}
LOOKBACK = 20  # ~1 ay (iş günü)


@dataclass
class Component:
    key: str
    name: str
    value: str
    score: float  # -1..+1, qızıl üçün
    note: str


@dataclass
class FundamentalResult:
    score: float | None
    label: str
    components: list[Component] = field(default_factory=list)
    upcoming: list[dict] = field(default_factory=list)
    recent: list[dict] = field(default_factory=list)
    event_risk: str | None = None
    headlines: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return float(min(hi, max(lo, x)))


def _change(s: pd.Series, n: int = LOOKBACK) -> tuple[float, float] | None:
    s = s.dropna()
    if len(s) <= n:
        return None
    return float(s.iloc[-1]), float(s.iloc[-1] - s.iloc[-1 - n])


def _effect(score: float) -> str:
    if score >= 0.25:
        return "qızıl üçün müsbət"
    if score <= -0.25:
        return "qızıl üçün mənfi"
    return "neytral"


def score_fred(fred: dict[str, pd.Series]) -> list[Component]:
    comps: list[Component] = []

    if (ch := _change(fred.get("DFII10", pd.Series(dtype=float)))) is not None:
        last, d = ch
        sc = -_clip(d / 0.25)
        comps.append(Component("real_yield", "Real gəlirlik (10Y TIPS)", f"{last:.2f}% (20g: {d:+.2f})", sc,
                               f"real gəlirlik {'düşür' if d < 0 else 'artır'} → {_effect(sc)}"))

    dxy = fred.get("DTWEXBGS", pd.Series(dtype=float)).dropna()
    if len(dxy) > LOOKBACK:
        last, prev = float(dxy.iloc[-1]), float(dxy.iloc[-1 - LOOKBACK])
        pct = 100 * (last / prev - 1)
        sc = -_clip(pct / 2.0)
        comps.append(Component("dollar", "Dollar indeksi (geniş)", f"{last:.2f} (20g: {pct:+.2f}%)", sc,
                               f"dollar {'zəifləyir' if pct < 0 else 'güclənir'} → {_effect(sc)}"))

    if (ch := _change(fred.get("DGS2", pd.Series(dtype=float)))) is not None:
        last, d = ch
        sc = -_clip(d / 0.30)
        comps.append(Component("fed", "2 illik gəlirlik (FED gözləntisi)", f"{last:.2f}% (20g: {d:+.2f})", sc,
                               f"bazar {'yumşalma' if d < 0 else 'sərtləşmə'} qiymətləyir → {_effect(sc)}"))

    if (ch := _change(fred.get("T10YIE", pd.Series(dtype=float)))) is not None:
        last, d = ch
        sc = _clip(d / 0.15)
        comps.append(Component("breakeven", "İnflyasiya gözləntisi (10Y)", f"{last:.2f}% (20g: {d:+.2f})", sc,
                               f"inflyasiya gözləntisi {'artır' if d > 0 else 'azalır'} → {_effect(sc)}"))

    vix = fred.get("VIXCLS", pd.Series(dtype=float)).dropna()
    if len(vix):
        last = float(vix.iloc[-1])
        sc = _clip((last - 18) / 12, -0.5, 1.0)
        mood = "qorxu yüksəkdir (sığınacaq tələbi)" if last >= 25 else "sakit bazar" if last < 16 else "orta"
        comps.append(Component("vix", "VIX", f"{last:.1f}", sc, f"{mood} → {_effect(sc)}"))

    return comps


def score_cot(cot: pd.DataFrame) -> Component | None:
    s = cot["mm_net_pct_oi"].dropna()
    if len(s) < 20:
        return None
    last = float(s.iloc[-1])
    pctile = float((s < last).mean())
    weekly = float(cot["mm_net"].iloc[-1] - cot["mm_net"].iloc[-2])
    sc = 0.5 * float(np.sign(weekly))
    if pctile >= 0.9:
        sc -= 0.5
        crowd = "spekulyativ alışlar həddən artıq (kontrarian risk)"
    elif pctile <= 0.1:
        sc += 0.5
        crowd = "spekulyativ alışlar çox aşağı (kontrarian dəstək)"
    else:
        crowd = "mövqelər normal diapazonda"
    sc = _clip(sc)
    date = cot.index[-1].strftime("%d.%m")
    return Component("cot", f"CFTC COT ({date})",
                     f"managed money xalis {last:.1f}% OI, 3 illik {pctile:.0%} persentil, həftəlik {weekly:+,.0f}",
                     sc, f"{crowd}; həftəlik axın {'alışa' if weekly > 0 else 'satışa'} → {_effect(sc)}")


def calendar_events(cal: pd.DataFrame, now: pd.Timestamp) -> tuple[list[dict], list[dict], str | None]:
    if cal is None or cal.empty:
        return [], [], None
    usd = cal[(cal["country"] == "USD") & (cal["impact"] == "High")].sort_values("time")
    upcoming = usd[(usd["time"] >= now) & (usd["time"] <= now + pd.Timedelta(hours=48))]
    recent = usd[(usd["time"] < now) & (usd["time"] >= now - pd.Timedelta(hours=24))]
    risk = None
    soon = upcoming[upcoming["time"] <= now + pd.Timedelta(hours=4)]
    if not soon.empty:
        first = soon.iloc[0]
        mins = int((first["time"] - now).total_seconds() // 60)
        risk = f"{mins} dəq sonra yüksək təsirli xəbər: {first['title']} — volatillik riski"

    def rows(df: pd.DataFrame) -> list[dict]:
        return [{k: (None if pd.isna(v) or v == "" else v) for k, v in r.items()} for r in df.to_dict("records")]

    return rows(upcoming), rows(recent), risk


def analyze_fundamentals(now: pd.Timestamp, fetch_news: bool = True) -> FundamentalResult:
    errors: list[str] = []
    start = (now - pd.Timedelta(days=200)).strftime("%Y-%m-%d")
    fred = ms.fetch_all_fred(start)
    missing = [s for s in ms.FRED_SERIES if s not in fred]
    if missing:
        errors.append("FRED: " + ", ".join(missing) + " alınmadı")
    comps = score_fred(fred)

    try:
        c = score_cot(ms.fetch_cot())
        if c:
            comps.append(c)
    except Exception as exc:
        log.warning("COT alınmadı: %s", exc)
        errors.append("COT alınmadı")

    try:
        upcoming, recent, risk = calendar_events(ms.fetch_calendar(), now)
    except Exception as exc:
        log.warning("Təqvim alınmadı: %s", exc)
        errors.append("iqtisadi təqvim alınmadı")
        upcoming, recent, risk = [], [], None

    headlines: list[dict] = []
    if fetch_news:
        try:
            headlines = ms.fetch_headlines()
        except Exception as exc:
            log.warning("Xəbərlər alınmadı: %s", exc)
            errors.append("xəbər başlıqları alınmadı")

    return build_result(comps, upcoming, recent, risk, headlines, errors)


def build_result(comps, upcoming, recent, risk, headlines, errors) -> FundamentalResult:
    if comps:
        w = np.array([WEIGHTS[c.key] for c in comps])
        s = np.array([c.score for c in comps])
        score = round(100 * float(np.sum(w * s) / np.sum(w)), 1)
        label = label_for(score)
    else:
        score, label = None, "Data yoxdur"
    return FundamentalResult(score, label, comps, upcoming, recent, risk, headlines, errors)
