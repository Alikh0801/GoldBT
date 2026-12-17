"""Qayda əsaslı fundamental bal [-100, +100]: qızıl və EUR/USD üçün ayrı modellər; hər iki alətdə təqvim və xəbərlər."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from goldbt.config import Instrument
from goldbt.data import macro_sources as ms
from goldbt.technical.scoring import label_for

log = logging.getLogger(__name__)

WEIGHTS = {"real_yield": 0.30, "dollar": 0.25, "fed": 0.15, "breakeven": 0.10, "vix": 0.10, "cot": 0.10}
# EUR/USD: müsbət bal avronun dollara qarşı güclənməsi deməkdir. Çəkilər keçmiş yoxlamaya görədir (README).
EUR_WEIGHTS = {"spread": 0.35, "policy": 0.25, "cot": 0.40}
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
    # Təqvimin son uğurlu nüsxəsi (vəziyyətdə saxlanır) və mənbə cavab verməyəndə saytdakı qeyd.
    calendar_cache: dict | None = None
    calendar_note: str | None = None
    # Bal hesablanmayanda saytda izah (məs. EUR/USD üçün fundamental model hələ yoxdur).
    note: str | None = None


def _clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return float(min(hi, max(lo, x)))


def _change(s: pd.Series, n: int = LOOKBACK) -> tuple[float, float] | None:
    s = s.dropna()
    if len(s) <= n:
        return None
    return float(s.iloc[-1]), float(s.iloc[-1] - s.iloc[-1 - n])


def _effect(score: float, target: str = "qızıl") -> str:
    if score >= 0.25:
        return f"{target} üçün müsbət"
    if score <= -0.25:
        return f"{target} üçün mənfi"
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


# ---------- EUR/USD ----------
EUR = "EUR/USD"
COT_WEEKS = 156  # 3 il


def _on(s: pd.Series, idx: pd.DatetimeIndex) -> pd.Series:
    """Sıranı başqa günlərə gətir (son məlum dəyər): ABŞ və avrozona bayramları fərqlidir."""
    return s.sort_index().reindex(s.index.union(idx)).ffill().reindex(idx)


def score_spread(us2y: pd.Series, eu2y: pd.Series) -> Component | None:
    """ABŞ–avrozona 2 illik faiz fərqinin 20 iş günlük dəyişməsi: fərq daralırsa avro üçün müsbət."""
    us2y, eu2y = us2y.dropna(), eu2y.dropna()
    if us2y.empty or eu2y.empty:
        return None
    idx = us2y.index.union(eu2y.index)
    spread = (_on(us2y, idx) - _on(eu2y, idx)).dropna()
    if (ch := _change(spread)) is None:
        return None
    last, d = ch
    sc = -_clip(d / 0.25)
    way = "daralır" if d < 0 else "genişlənir"
    return Component("spread", "ABŞ–avrozona 2 illik faiz fərqi",
                     f"{float(us2y.iloc[-1]):.2f}% − {float(eu2y.iloc[-1]):.2f}% = {last:.2f} (20g: {d:+.2f})", sc,
                     f"fərq {way} → {_effect(sc, EUR)}")


def score_policy(us2y: pd.Series, eu2y: pd.Series, fed: pd.Series, ecb: pd.Series) -> Component | None:
    """Bazarın FED və ECB gözləntisi: 2 illik gəlirliyin cari faizdən fərqi. ECB nisbətən sərtdirsə avro üçün müsbət."""
    vals = [x.dropna() for x in (us2y, eu2y, fed, ecb)]
    if any(v.empty for v in vals):
        return None
    us, eu, f, e = (float(v.iloc[-1]) for v in vals)
    us_path, eu_path = us - f, eu - e
    rel = eu_path - us_path
    sc = _clip(rel / 0.75)

    def word(x: float) -> str:
        return "endirim" if x <= -0.15 else "artım" if x >= 0.15 else "dəyişməz faiz"

    w_us, w_eu = word(us_path), word(eu_path)
    priced = f"FED və ECB üçün {w_us}" if w_us == w_eu else f"FED üçün {w_us}, ECB üçün {w_eu}"
    return Component("policy", "FED və ECB gözləntisi",
                     f"FED {f:.2f}% → 2 illik {us:.2f}% ({us_path:+.2f}); ECB {e:.2f}% → 2 illik {eu:.2f}% ({eu_path:+.2f})",
                     sc, f"bazar {priced} qiymətləyir, ECB nisbətən {'sərtdir' if rel > 0 else 'yumşaqdır'} "
                         f"→ {_effect(sc, EUR)}")


def score_cot_euro(cot: pd.DataFrame) -> Component | None:
    """Euro FX fyuçersində spekulyantların xalis mövqeyi 3 illik normaya görə.

    Qızıldakından fərqli olaraq kontrarian deyil: 2008–2026 datasında spekulyantların mövqe istiqaməti
    sonrakı 1–3 ayda davam edib, ifrat mövqelərdə də.
    """
    s = cot["spec_net_pct_oi"].dropna()
    if len(s) < 52:
        return None
    win = s.iloc[-COT_WEEKS:]
    sd = float(win.std())
    if not np.isfinite(sd) or sd <= 0:
        return None
    last = float(s.iloc[-1])
    z = (last - float(win.mean())) / sd
    weekly = float(cot["spec_net"].iloc[-1] - cot["spec_net"].iloc[-2])
    sc = _clip(z / 2)
    side = "alışdadır" if last > 0 else "satışdadır"
    norm = ("3 illik normadan xeyli yuxarı" if z >= 1 else "3 illik normadan xeyli aşağı" if z <= -1
            else "3 illik norma daxilində")
    date = cot.index[-1].strftime("%d.%m")
    return Component("cot", f"CFTC COT, Euro FX ({date})",
                     f"spekulyantlar xalis {last:+.1f}% OI, normadan {z:+.1f}σ, həftəlik {weekly:+,.0f}", sc,
                     f"spekulyantlar xalis {side}, mövqe {norm} → {_effect(sc, EUR)}")


def score_eurusd(fred: dict[str, pd.Series], eu2y: pd.Series | None, cot: pd.DataFrame | None) -> list[Component]:
    empty = pd.Series(dtype=float)
    us2y = fred.get("DGS2", empty)
    eu = eu2y if eu2y is not None else empty
    comps = [score_spread(us2y, eu), score_policy(us2y, eu, fred.get("DFF", empty), fred.get("ECBDFR", empty))]
    if cot is not None and not cot.empty:
        comps.append(score_cot_euro(cot))
    return [c for c in comps if c is not None]


def _important(cal: pd.DataFrame, countries) -> pd.DataFrame:
    """Alət üçün vacib ölkələrin yüksək təsirli xəbərləri."""
    return cal[cal["country"].isin(list(countries)) & (cal["impact"] == "High")].sort_values("time")


def calendar_events(cal: pd.DataFrame, now: pd.Timestamp,
                    countries=("USD",)) -> tuple[list[dict], list[dict], str | None]:
    if cal is None or cal.empty:
        return [], [], None
    usd = _important(cal, countries)
    upcoming = usd[(usd["time"] >= now) & (usd["time"] <= now + pd.Timedelta(hours=48))]
    recent = usd[(usd["time"] < now) & (usd["time"] >= now - pd.Timedelta(hours=24))]
    risk = None
    soon = upcoming[upcoming["time"] <= now + pd.Timedelta(hours=4)]
    if not soon.empty:
        first = soon.iloc[0]
        mins = int((first["time"] - now).total_seconds() // 60)
        title = first["title"] if len(countries) == 1 else f"{first['country']} {first['title']}"
        risk = f"{mins} dəq sonra yüksək təsirli xəbər: {title} — volatillik riski"

    def rows(df: pd.DataFrame) -> list[dict]:
        return [{k: (None if pd.isna(v) or v == "" else v) for k, v in r.items()} for r in df.to_dict("records")]

    return rows(upcoming), rows(recent), risk


# ---------- təqvimin ehtiyat nüsxəsi ----------
# ForexFactory lenti həftəlikdir (bazar günü başlayır) və tez-tez sorğuya 429 qaytarır.
# Son uğurlu nüsxə vəziyyətdə saxlanır: təzədirsə sorğu getmir, mənbə cavab verməyəndə ondan istifadə olunur.
CALENDAR_FRESH = pd.Timedelta(minutes=50)
CAL_FIELDS = ("title", "country", "impact", "forecast", "previous", "actual")


def week_key(ts: pd.Timestamp) -> str:
    """Həftənin başladığı bazar günü (UTC), məs. '2026-12-13'."""
    day = ts.tz_convert("UTC").normalize()
    return (day - pd.Timedelta(days=(day.weekday() + 1) % 7)).strftime("%Y-%m-%d")


def calendar_to_cache(cal: pd.DataFrame, now: pd.Timestamp, countries=("USD",)) -> dict:
    events = []
    if cal is not None and not cal.empty:
        for r in _important(cal, countries).to_dict("records"):
            e = {k: (None if k not in r or pd.isna(r[k]) or r[k] == "" else r[k]) for k in CAL_FIELDS}
            e["time"] = pd.Timestamp(r["time"]).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")
            events.append(e)
    out = {"fetched_utc": now.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ"), "week": week_key(now), "events": events}
    if list(countries) != ["USD"]:
        out["countries"] = sorted(countries)
    return out


def calendar_from_cache(cache: dict) -> pd.DataFrame:
    df = pd.DataFrame(cache.get("events") or [], columns=[*CAL_FIELDS, "time"])
    df["time"] = pd.to_datetime(df["time"], utc=True)
    return df


def _usable(cache: dict | None, now: pd.Timestamp, countries=("USD",)) -> bool:
    return bool(isinstance(cache, dict) and cache.get("week") == week_key(now) and cache.get("fetched_utc")
                and isinstance(cache.get("events"), list)
                and sorted(cache.get("countries") or ["USD"]) == sorted(countries))


def load_calendar(now: pd.Timestamp, cache: dict | None,
                  countries=("USD",)) -> tuple[pd.DataFrame, dict, str | None]:
    """Təqvim, saxlanacaq nüsxə və saytdakı qeyd. Heç nə alınmasa exception qaldırır."""
    if _usable(cache, now, countries) and now - pd.Timestamp(cache["fetched_utc"]) < CALENDAR_FRESH:
        log.info("Təqvim: %s nüsxəsi təzədir, sorğu göndərilmir", cache["fetched_utc"])
        return calendar_from_cache(cache), cache, None
    try:
        cal = ms.fetch_calendar()
    except Exception as exc:
        if not _usable(cache, now, countries):
            raise
        log.warning("Təqvim alınmadı (%s), %s nüsxəsi istifadə olunur", exc, cache["fetched_utc"])
        when = pd.Timestamp(cache["fetched_utc"]).strftime("%d.%m %H:%M")
        note = (f"Təqvim mənbəsi bu dəfə cavab vermədi; {when} UTC-də alınmış nüsxə göstərilir "
                "(faktiki rəqəmlər yenilənməmiş ola bilər).")
        return calendar_from_cache(cache), cache, note
    return cal, calendar_to_cache(cal, now, countries), None


NO_MODEL_NOTE = ("{name} üçün fundamental bal hələ hesablanmır: bias yalnız texnikidir. "
                 "Yaxın yüksək təsirli xəbərlər və başlıqlar göstərilir.")


def analyze_fundamentals(now: pd.Timestamp, fetch_news: bool = True,
                         calendar_cache: dict | None = None, inst: Instrument | None = None) -> FundamentalResult:
    """inst.fundamentals: gold — qızılın modeli (FRED, COT); eurusd — EUR/USD-nin modeli (FRED, ECB, COT);
    calendar — bal yoxdur. Hər üçündə təqvim və xəbərlər."""
    inst = inst or Instrument()
    countries = list(inst.calendar_countries)
    errors: list[str] = []
    comps: list[Component] = []
    if inst.fundamentals == "gold":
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
    elif inst.fundamentals == "eurusd":
        start = (now - pd.Timedelta(days=120)).strftime("%Y-%m-%d")
        fred = ms.fetch_all_fred(start, ms.EUR_FRED_SERIES)
        missing = [s for s in ms.EUR_FRED_SERIES if s not in fred]
        if missing:
            errors.append("FRED: " + ", ".join(missing) + " alınmadı")
        eu2y = None
        try:
            eu2y = ms.fetch_ecb_yield(start)
        except Exception as exc:
            log.warning("ECB gəlirliyi alınmadı: %s", exc)
            errors.append("ECB: avrozonanın 2 illik gəlirliyi alınmadı")
        cot = None
        try:
            cot = ms.fetch_cot_euro()
        except Exception as exc:
            log.warning("Euro FX COT alınmadı: %s", exc)
            errors.append("COT alınmadı")
        comps = score_eurusd(fred, eu2y, cot)

    cal_cache, cal_note = None, None
    try:
        cal, cal_cache, cal_note = load_calendar(now, calendar_cache, countries)
        upcoming, recent, risk = calendar_events(cal, now, countries)
    except Exception as exc:
        log.warning("Təqvim alınmadı: %s", exc)
        errors.append("iqtisadi təqvim alınmadı")
        upcoming, recent, risk = [], [], None

    headlines: list[dict] = []
    if fetch_news:
        try:
            headlines = ms.fetch_headlines(query=inst.news_query)
        except Exception as exc:
            log.warning("Xəbərlər alınmadı: %s", exc)
            errors.append("xəbər başlıqları alınmadı")

    weights = EUR_WEIGHTS if inst.fundamentals == "eurusd" else WEIGHTS
    res = build_result(comps, upcoming, recent, risk, headlines, errors, weights)
    res.calendar_cache, res.calendar_note = cal_cache, cal_note
    if inst.fundamentals == "calendar":
        res.label = "Hesablanmır"
        res.note = NO_MODEL_NOTE.format(name=inst.name)
    return res


def build_result(comps, upcoming, recent, risk, headlines, errors, weights=None) -> FundamentalResult:
    weights = weights or WEIGHTS
    if comps:
        w = np.array([weights[c.key] for c in comps])
        s = np.array([c.score for c in comps])
        score = round(100 * float(np.sum(w * s) / np.sum(w)), 1)
        label = label_for(score)
    else:
        score, label = None, "Data yoxdur"
    return FundamentalResult(score, label, comps, upcoming, recent, risk, headlines, errors)
