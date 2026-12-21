"""Qızıl üçün qayda əsaslı fundamental bal [-100, +100]; digər alətlər üçün yalnız təqvim və xəbərlər."""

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
    # Saytda izah: bal hesablanmayanda, data yarımçıq olanda və ya köhnə nüsxə istifadə olunanda.
    note: str | None = None
    # Balda iştirak edən mənbələrin çəki payı (0..1); bias-da fundamentalın çəkisi buna vurulur.
    coverage: float | None = None
    # Komponentlərin son uğurlu dəyərləri (vəziyyətdə saxlanır).
    macro_cache: dict | None = None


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


# ---------- komponentlərin ehtiyat nüsxəsi ----------
# FRED (və ya COT) bəzən sorğunu rədd edir (məs. 403). O zaman son uğurlu dəyərlər qısa müddət istifadə
# olunur; nüsxə köhnədirsə komponent atılır və fundamentalın bias-dakı çəkisi mövcud mənbələrin payına
# görə azalır. Bal azsaylı mənbədən (məs. yalnız COT-dan) şişirdilmir.
MACRO_MAX_AGE = {"cot": pd.Timedelta(days=10)}  # COT həftəlikdir
DEFAULT_MAX_AGE = pd.Timedelta(days=5)          # gündəlik sıralar: həftə sonu + bayram
MIN_COVERAGE = 0.5
SHORT_NAMES = {"real_yield": "real gəlirlik", "dollar": "dollar indeksi", "fed": "2 illik gəlirlik",
               "breakeven": "inflyasiya gözləntisi", "vix": "VIX", "cot": "COT"}


def _utc(ts: pd.Timestamp) -> str:
    return ts.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def _cached(cache: dict | None, key: str, now: pd.Timestamp) -> tuple[Component, pd.Timestamp] | None:
    item = ((cache or {}).get("items") or {}).get(key) if isinstance(cache, dict) else None
    if not isinstance(item, dict):
        return None
    try:
        ts = pd.Timestamp(item["fetched_utc"])
        comp = Component(key, str(item["name"]), str(item["value"]), float(item["score"]), str(item["note"]))
    except (KeyError, TypeError, ValueError):
        return None
    if ts.tzinfo is None or not np.isfinite(comp.score) or abs(comp.score) > 1:
        return None
    if not pd.Timedelta(0) <= now - ts <= MACRO_MAX_AGE.get(key, DEFAULT_MAX_AGE):
        return None
    return comp, ts


def macro_to_cache(fresh: list[Component], now: pd.Timestamp, prev: dict | None) -> dict:
    """Bu keçiddə alınan komponentlər yenilənir, alınmayanların köhnə dəyəri (vaxtı keçməyibsə) qalır."""
    items = {k: dict(((prev or {}).get("items") or {})[k]) for k in WEIGHTS if _cached(prev, k, now)}
    for c in fresh:
        items[c.key] = {"name": c.name, "value": c.value, "score": c.score, "note": c.note, "fetched_utc": _utc(now)}
    return {"items": items}


def fill_from_cache(fresh: list[Component], cache: dict | None,
                    now: pd.Timestamp) -> tuple[list[Component], list[tuple[str, pd.Timestamp]]]:
    """Alınmayan komponentləri son uğurlu nüsxədən tamamlayır; hansıların köhnə olduğunu qaytarır."""
    have = {c.key for c in fresh}
    comps, stale = list(fresh), []
    for key in WEIGHTS:
        if key in have or not (hit := _cached(cache, key, now)):
            continue
        c, ts = hit
        c.note = f"{c.note} (son dəyər {ts:%d.%m}-də alınıb)"
        comps.append(c)
        stale.append((key, ts))
    order = list(WEIGHTS)
    comps.sort(key=lambda c: order.index(c.key))
    return comps, stale


def coverage_of(comps: list[Component]) -> float:
    return round(sum(WEIGHTS[c.key] for c in comps) / sum(WEIGHTS.values()), 2)


def _missing(comps: list[Component]) -> str:
    have = {c.key for c in comps}
    return ", ".join(SHORT_NAMES[k] for k in WEIGHTS if k not in have)


def _stale_note(stale: list[tuple[str, pd.Timestamp]]) -> str:
    names = ", ".join(SHORT_NAMES[k] for k, _ in stale)
    oldest = min(ts for _, ts in stale)
    return (f"Mənbə bu dəfə cavab vermədi: {names} üçün son uğurlu dəyərlər istifadə olunur "
            f"(ən köhnəsi {oldest:%d.%m %H:%M} UTC).")


NO_MODEL_NOTE = ("{name} üçün fundamental bal hələ hesablanmır: bias yalnız texnikidir. "
                 "Yaxın yüksək təsirli xəbərlər və başlıqlar göstərilir.")


def analyze_fundamentals(now: pd.Timestamp, fetch_news: bool = True, calendar_cache: dict | None = None,
                         inst: Instrument | None = None, macro_cache: dict | None = None) -> FundamentalResult:
    """inst.fundamentals: gold — FRED, COT, təqvim, xəbərlər və bal; calendar — yalnız təqvim və xəbərlər."""
    inst = inst or Instrument()
    countries = list(inst.calendar_countries)
    errors: list[str] = []
    comps: list[Component] = []
    stale: list[tuple[str, pd.Timestamp]] = []
    new_cache = None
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

        new_cache = macro_to_cache(comps, now, macro_cache)
        comps, stale = fill_from_cache(comps, macro_cache, now)
        for key, ts in stale:
            log.warning("Fundamental: %s üçün %s nüsxəsi istifadə olunur", key, _utc(ts))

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

    res = build_result(comps, upcoming, recent, risk, headlines, errors)
    res.calendar_cache, res.calendar_note = cal_cache, cal_note
    if inst.fundamentals != "gold":
        res.label = "Hesablanmır"
        res.note = NO_MODEL_NOTE.format(name=inst.name)
        res.coverage = None
        return res
    res.macro_cache = new_cache
    if stale:
        res.note = " ".join(filter(None, [_stale_note(stale), res.note]))
    return res


def build_result(comps, upcoming, recent, risk, headlines, errors) -> FundamentalResult:
    """Bal mövcud komponentlərin çəkili ortasıdır; mənbələrin payı (coverage) MIN_COVERAGE-dən azdırsa
    bal hesablanmır: bir-iki kiçik komponent bütün fundamental fon kimi göstərilməsin."""
    coverage = coverage_of(comps)
    note = None
    if comps and coverage >= MIN_COVERAGE:
        w = np.array([WEIGHTS[c.key] for c in comps])
        s = np.array([c.score for c in comps])
        score = round(100 * float(np.sum(w * s) / np.sum(w)), 1)
        label = label_for(score)
        if coverage < 1:
            note = (f"Bal mənbələrin {coverage:.0%}-i ilə hesablanıb (çatışmır: {_missing(comps)}); "
                    "bias-da fundamentalın çəkisi də bu nisbətdə azaldılıb.")
    elif comps:
        score, label = None, "Data yarımçıqdır"
        note = (f"Fundamental bal hesablanmadı: mənbələrin yalnız {coverage:.0%}-i alındı "
                f"(çatışmır: {_missing(comps)}). Bias bu dəfə yalnız texnikidir.")
    else:
        score, label = None, "Data yoxdur"
    res = FundamentalResult(score, label, comps, upcoming, recent, risk, headlines, errors, note=note)
    res.coverage = coverage
    return res
