"""İdeya qaydalarının araşdırması: Intraday və Swing üçün filtr variantları keçmiş datada.

Dörd araşdırma var: `rules` (üslub qaydalarının variantları), `filters` (sessiya və volatillik
filtrləri: ideyanın yarandığı saat, giriş TF-in ADX-i və ATR səviyyəsi), `levels`
(dəstək/müqavimət səviyyələrində giriş, research_levels.py) və `entries` (botun ideyasının giriş yeri:
qarşı səviyyə filtri, zonadan limit, qırılmış zonanın geri testi; research_entries.py).

Hər variant canlı botun eyni kodu (build_setups + setup.by_horizon) və jurnalın eyni hesab
qaydası ilə yoxlanılır. Seçim qaydası: variantlar dövrün birinci yarısında (A) sıralanır,
ikinci yarı (B) yoxlama üçündür. A-da seçilib B-də də müsbət qalan variant təsadüfi deyil.
Spred və komissiya: hər ideyadan alətin xərci çıxılır (instrument.cost; R ilə: xərc / risk).

Çıxış yalnız yekun rəqəmlərdir (cədvəllər); qiymət datası çap olunmur.
"""

from __future__ import annotations

import dataclasses
import itertools
import logging
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd

from goldbt import instrument
from goldbt.backtest import WARMUP, WINDOW, asof, bar_ends, load_frames, rolling
from goldbt.config import Config, Horizon
from goldbt.data.candles import TF_PERIOD
from goldbt.data.twelvedata import TwelveDataClient, TwelveDataError
from goldbt.journal import MAX_HOURS, advance, iso, new_entry
from goldbt.technical.mtf import HorizonView, MTFResult, _weighted
from goldbt.technical.scoring import label_for
from goldbt.technical.setup import build_setups, cooldown_blocks

log = logging.getLogger(__name__)

PAGES = {"15min": 4, "1h": 3, "1day": 1}   # 5000 barlıq səhifələr: ~7 ay M15, ~2.4 il H1, ~19 il D1
TRACK = {"intraday": "M15", "swing": "H1"}
COOLDOWN_BARS = 6                           # stopdan sonra eyni istiqamətdə yeni ideyaya qədər setup-TF barı
ATR_RANK = 0.3                              # V: giriş TF-in ATR dərəcəsi bundan yuxarı olmalıdır (bazar sakit deyil)
MIN_TRADES = (25, 15)                       # sıralamaya düşmək üçün A və B-də ən az ideya

TRENDS = {
    "intraday": [None, ("D1", "score"), ("D1", "not_against"), ("D1", "ema")],
    "swing": [None, ("D1", "score"), ("D1", "ema"), ("W1", "score"), ("W1", "ema")],
}
GEOMETRY = [(1.5, 3.0), (1.0, 2.0)]
LEGEND = (
    "Variant kodu: T = giriş TF-i təsdiqləməlidir; D1s/W1s = böyük TF balı istiqamətdə (≥15); "
    "D1n = D1 balı əksinə güclü deyil; D1e/W1e = qiymət böyük TF-in EMA50-sinin ideya tərəfində; "
    "R = RSI həddən artıq zonadadırsa ideya yoxdur; S = sərt hədd (bal ≥45, uyğunluq ≥75%); "
    "G2 = TP1 1R, TP2 2R (əsas: 1.5R/3R); {last}; — = ümumi qaydalar (filtrsiz)."
)
# Son amil: stopdan sonrakı fasilə yalnız bloklayanda (cooldown_mode: block) yoxlanılır. Xəbərdarlıq rejimində
# canlı bot fasilədə də ideya verir, ona görə fasiləli variant canlıda təkrarlanmaz; onun yerinə ATR filtri yoxlanılır.
LAST = {
    "cooldown": "F = stopdan sonra 6 bar fasilə (ideya verilmir)",
    "atr": "V = bazar sakitdirsə ideya yoxdur (giriş TF-in ATR-i son 500 barın ən sakit 30%-ində olmamalıdır)",
}


# ---------- data ----------
def fetch_long(client, symbol: str, interval: str, pages: int) -> pd.DataFrame:
    """5000 barlıq səhifələrlə geriyə doğru: hər növbəti səhifə əvvəlkinin ən köhnə barına qədər."""
    parts: list[pd.DataFrame] = []
    end = None
    for _ in range(pages):
        try:
            df = client.time_series(symbol, interval, 5000, end_date=end)
        except TwelveDataError as err:
            if not parts:
                raise
            log.warning("%s: köhnə səhifə alınmadı (%s), %d səhifə ilə davam", interval, err, len(parts))
            break
        if parts and len(df) and df.index[0] >= parts[-1].index[0]:
            break  # geriyə irəliləmə yoxdur
        parts.append(df)
        if len(df) < 4990:
            break
        end = df.index[0].strftime("%Y-%m-%d %H:%M:%S")
    out = pd.concat(parts).sort_index()
    return out[~out.index.duplicated(keep="last")]


def load_fine(cfg: Config, cache: Path | None, pages: dict[str, int], max_age_h: float = 72) -> dict[str, pd.DataFrame]:
    """Kiçik intervalların (M1, M5) uzun tarixçəsi: ayrıca keş faylı, əsas datadan asılı deyil."""
    path = cache.with_name(cache.stem + "-fine.pkl") if cache else None
    if path and path.exists() and time.time() - path.stat().st_mtime < max_age_h * 3600:
        raw = pd.read_pickle(path)
        if set(pages) <= set(raw):
            log.info("Data keşdən: %s", path)
            return raw
    # Saytın canlı qiymət sorğuları eyni dəqiqəlik limiti bölüşür: burada aralıq bir az böyükdür.
    client = TwelveDataClient(cfg.twelvedata_key, max(10.0, cfg.request_interval_sec))
    raw = {}
    for interval, n in pages.items():
        log.info("Twelve Data (araşdırma): %s %s, %d səhifəyə qədər", cfg.symbol, interval, n)
        raw[interval] = fetch_long(client, cfg.symbol, interval, n)
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        pd.to_pickle(raw, path)
    return raw


def load_raw(cfg: Config, cache: Path | None, max_age_h: float = 72) -> dict[str, pd.DataFrame]:
    if cache and cache.exists() and time.time() - cache.stat().st_mtime < max_age_h * 3600:
        raw = pd.read_pickle(cache)
        lo, hi = cfg.instrument.price_range
        if all(not df.empty and lo <= float(df["close"].iloc[-1]) <= hi for df in raw.values()):
            log.info("Data keşdən: %s", cache)
            return raw
        log.warning("Keşdəki data %s-ə aid deyil (qiymət aralığı): yenidən çəkilir", cfg.symbol)
    if not cfg.twelvedata_key:
        raise SystemExit("TWELVEDATA_API_KEY təyin edilməyib")
    client = TwelveDataClient(cfg.twelvedata_key, cfg.request_interval_sec)
    raw = {}
    for interval, pages in PAGES.items():
        log.info("Twelve Data (araşdırma): %s %s, %d səhifəyə qədər", cfg.symbol, interval, pages)
        raw[interval] = fetch_long(client, cfg.symbol, interval, pages)
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        pd.to_pickle(raw, cache)
    return raw


def build_rolls(frames: dict[str, pd.DataFrame], window: int = WINDOW, warmup: int = WARMUP) -> dict[str, pd.Series]:
    rolls = {}
    for tf in ("H1", "H4"):
        log.info("Araşdırma: %s analizləri (%d bar)", tf, len(frames[tf]))
        rolls[tf] = rolling(frames[tf], tf, window=window, warmup=warmup)
    start = frames["H1"].index[0] - pd.Timedelta(days=60)
    for tf in ("D1", "W1"):
        at = {e for e in bar_ends(frames[tf], tf) if e >= start}
        rolls[tf] = rolling(frames[tf], tf, at=at, window=window, warmup=warmup)
    h1 = set(rolls["H1"].index)
    for tf in ("M15", "M30"):
        log.info("Araşdırma: %s analizləri", tf)
        rolls[tf] = rolling(frames[tf], tf, at=h1, window=window, warmup=warmup)
    return rolls


# ---------- simulyasiya ----------
@dataclasses.dataclass
class Point:
    t: pd.Timestamp
    results: dict
    score: float
    alignment: float
    price: float
    feat: dict = dataclasses.field(default_factory=dict)  # filtrlər üçün: saat, ADX, ATR dərəcəsi


def decision_points(rolls: dict[str, pd.Series], cfg: Config, h: Horizon, track: pd.DataFrame,
                    extra: tuple[str, ...] = ("D1", "W1")) -> list[Point]:
    times = rolls[h.setup_tf].index
    t_first = max(rolls[tf].index[0] for tf in h.tfs if len(rolls[tf]))
    times = times[(times >= t_first) & (times >= track.index[0])]
    out = []
    for t in times:
        results = {tf: asof(rolls[tf], t) for tf in set(h.tfs) | {tf for tf in extra if tf in rolls}}
        if any(results[tf] is None or not results[tf].ok for tf in h.tfs):
            continue
        score, alignment = _weighted(results, cfg.timeframes, h.tfs)
        out.append(Point(t, results, score, alignment, results[h.setup_tf].close))
    return out


def run_variant(points: list[Point], cfg: Config, h: Horizon, track: pd.DataFrame, track_tf: str,
                max_hours: float, overrides: dict, gate: Callable[[Point], bool] | None = None) -> list[dict]:
    """simulate() ilə eyni qaydalar; üslubun config-dəki qaydaları yerinə `overrides` işlənir
    (cooldown_bars daxil: stopdan sonra fasilə). `gate` False qaytaran nöqtədə yeni ideya açılmır
    (açıq ideyalar izlənməyə davam edir)."""
    setup = {**cfg.setup, "by_horizon": {**(cfg.setup.get("by_horizon") or {}), h.key: overrides}}
    vcfg = dataclasses.replace(cfg, setup=setup)
    period = TF_PERIOD[track_tf]
    cooldown_bars = int(overrides.get("cooldown_bars") or 0)
    pause = TF_PERIOD[h.setup_tf] * cooldown_bars
    track_ends = bar_ends(track, track_tf)
    entries: list[dict] = []
    opened: dict[str, dict] = {}
    blocked: dict[str, pd.Timestamp] = {}
    for pt in points:
        upto = track_ends.searchsorted(pt.t, side="right")
        for key, e in list(opened.items()):
            i0 = track.index.searchsorted(pd.Timestamp(e["checked"]))
            advance(e, track.iloc[i0:upto], period)
            if e["status"] == "closed":
                del opened[key]
                if cooldown_bars and e["outcome"] == "sl":
                    blocked[key] = pd.Timestamp(e["closed_at"]) + pause
        if gate is not None and not gate(pt):
            continue
        hv = HorizonView(h.key, h.name, h.tfs, h.setup_tf, pt.score, label_for(pt.score), pt.alignment)
        mtf = MTFResult(pt.score, label_for(pt.score), pt.alignment, [hv])
        for s in build_setups(pt.results, mtf, pt.price, vcfg, None):
            key = f"{s.horizon_key}:{s.direction}"
            if key in opened or (key in blocked and pt.t < blocked[key]):
                continue
            e = new_entry(s, pt.t, pt.price, max_hours)
            entries.append(e)
            opened[key] = e
    for e in opened.values():
        i0 = track.index.searchsorted(pd.Timestamp(e["checked"]))
        advance(e, track.iloc[i0:], period)
    return entries


# ---------- ölçü ----------
def measure(entries: list[dict], split: pd.Timestamp, months: float, cost: float | None = None) -> dict:
    cost = instrument.COST if cost is None else cost
    closed = sorted((e for e in entries if e["status"] == "closed" and e.get("result_r") is not None),
                    key=lambda e: e["closed_at"])
    net = np.array([e["result_r"] - cost / e["risk"] for e in closed])
    gross = np.array([e["result_r"] for e in closed])
    in_a = np.array([pd.Timestamp(e["opened"]) < split for e in closed], dtype=bool)

    def avg(x):
        return round(float(x.mean()), 3) if len(x) else None

    cum = np.cumsum(net) if len(net) else np.array([0.0])
    dd = float(np.max(np.maximum.accumulate(np.concatenate([[0.0], cum])) - np.concatenate([[0.0], cum])))
    return {
        "n": len(closed),
        "win": round(float(np.mean([e["tp1_hit"] for e in closed])), 3) if closed else None,
        "avg": avg(gross), "net": avg(net),
        "n_a": int(in_a.sum()), "net_a": avg(net[in_a]),
        "n_b": int((~in_a).sum()), "net_b": avg(net[~in_a]),
        "total": round(float(net.sum()), 1),
        "dd": round(dd, 1),
        "per_month": round(len(closed) / months, 1) if months > 0 else None,
        "long_net": avg(net[np.array([e["direction"] == "ALIŞ" for e in closed], dtype=bool)]) if closed else None,
        "short_net": avg(net[np.array([e["direction"] == "SATIŞ" for e in closed], dtype=bool)]) if closed else None,
    }


def variants(key: str, last: str = "cooldown"):
    """Variantlar şəbəkəsi. last: "cooldown" (F, stopdan sonra fasilə) və ya "atr" (V, ATR filtri)."""
    for confirm, trend, extreme, strict, geo, cd in itertools.product(
            (False, True), TRENDS[key], (False, True), (False, True), GEOMETRY, (False, True)):
        o: dict = {}
        code = []
        if confirm:
            o["require_confirm"] = True
            code.append("T")
        if trend:
            o["trend_tf"], o["trend_mode"] = trend
            code.append(trend[0] + {"score": "s", "not_against": "n", "ema": "e"}[trend[1]])
        if extreme:
            o["avoid_extreme"] = True
            code.append("R")
        if strict:
            o["min_score"], o["min_alignment"] = 45, 0.75
            code.append("S")
        if geo != GEOMETRY[0]:
            o["tp1_r"], o["tp2_r"] = geo
            code.append("G2")
        if cd and last == "cooldown":
            o["cooldown_bars"] = COOLDOWN_BARS
            code.append("F")
        elif cd:
            o["min_atr_rank"] = ATR_RANK
            code.append("V")
        yield ("+".join(code) or "—"), o, {
            "confirm": confirm, "trend": "+".join(trend) if trend else "yox", "rsi": extreme,
            "strict": strict, "geometry": f"{geo[0]:g}/{geo[1]:g}R", last: bool(cd)}


def research_horizon(rolls, frames, cfg: Config, h: Horizon, max_hours: float, study: str = "rules") -> dict:
    track_tf = TRACK[h.key]
    track = frames[track_tf]
    points = decision_points(rolls, cfg, h, track)
    if len(points) < 10:
        return {"key": h.key, "name": h.name, "points": len(points), "rows": []}
    t0, t1 = points[0].t, points[-1].t
    split = t0 + (t1 - t0) / 2
    months = (t1 - t0) / pd.Timedelta(days=30.44)
    head = {"key": h.key, "name": h.name, "tf": h.setup_tf, "from": iso(t0), "to": iso(t1),
            "split": iso(split), "months": round(months, 1), "points": len(points)}
    if study == "filters":
        started = time.monotonic()
        res = filter_study(points, cfg, h, track, track_tf, max_hours, split, months)
        log.info("%s: %d filtr variantı, %.0f san", h.name, len(res["rows"]), time.monotonic() - started)
        return {**head, "rows": [], "filters": res}
    rows = []
    started = time.monotonic()
    for code, o, factors in variants(h.key, last_factor(cfg)):
        m = measure(run_variant(points, cfg, h, track, track_tf, max_hours, o), split, months)
        rows.append({"code": code, "overrides": o, "factors": factors, **m})
    own = (cfg.setup.get("by_horizon") or {}).get(h.key) or {}
    if not cooldown_blocks(cfg):  # cooldown_mode: warn — canlı bot fasilədə də ideya göstərir
        own = {k: v for k, v in own.items() if k != "cooldown_bars"}
    current = {"code": "config.yaml", "overrides": own,
               **measure(run_variant(points, cfg, h, track, track_tf, max_hours, own), split, months)}
    log.info("%s: %d variant, %.0f san", h.name, len(rows), time.monotonic() - started)
    return {**head, "rows": rows, "current": current}


def last_factor(cfg: Config) -> str:
    return "cooldown" if cooldown_blocks(cfg) else "atr"


def factor_effects(rows: list[dict]) -> list[dict]:
    """Hər amilin hər dəyəri üçün: həmin dəyərli variantların A və B-də orta xalis nəticəsi."""
    out = []
    for f in (rows[0]["factors"] if rows else ()):
        for v in sorted({r["factors"][f] for r in rows}, key=str):
            sel = [r for r in rows if r["factors"][f] == v and r["net_a"] is not None and r["net_b"] is not None]
            if not sel:
                continue
            out.append({"factor": f, "value": v, "variants": len(sel),
                        "net_a": round(float(np.mean([r["net_a"] for r in sel])), 3),
                        "net_b": round(float(np.mean([r["net_b"] for r in sel])), 3),
                        "both_pos": sum(1 for r in sel if r["net_a"] > 0 and r["net_b"] > 0)})
    return out


def ranked(rows: list[dict], top: int = 12) -> list[dict]:
    ok = [r for r in rows if r["n_a"] >= MIN_TRADES[0] and r["n_b"] >= MIN_TRADES[1] and r["net_a"] is not None]
    return sorted(ok, key=lambda r: r["net_a"], reverse=True)[:top]


def run_research(cfg: Config, raw: dict[str, pd.DataFrame], now: pd.Timestamp,
                 window: int = WINDOW, warmup: int = WARMUP, study: str = "rules") -> dict:
    if study == "levels":
        from goldbt.research_levels import run_levels

        return run_levels(cfg, raw, now)
    if study == "entries":
        from goldbt.research_entries import run_entries

        return run_entries(cfg, raw, now, window, warmup)
    started = time.monotonic()
    frames = load_frames(raw, now)
    rolls = build_rolls(frames, window, warmup)
    horizons = {h.key: h for h in cfg.horizons}
    max_hours = {**MAX_HOURS, **(cfg.journal.get("max_hours") or {})}
    out = {"generated_utc": iso(now), "cost": instrument.COST, "study": study, "last": last_factor(cfg),
           "data": {tf: {"from": iso(df.index[0]), "to": iso(df.index[-1]), "bars": int(len(df))}
                    for tf, df in frames.items() if len(df)},
           "horizons": []}
    for key in TRACK:
        if key in horizons:
            res = research_horizon(rolls, frames, cfg, horizons[key], max_hours.get(key, 72), study)
            res["effects"] = factor_effects(res["rows"])
            out["horizons"].append(res)
    log.info("Araşdırma bitdi: %.0f san", time.monotonic() - started)
    return out


# ---------- sessiya və volatillik filtrləri ----------
# İdeyanın yarandığı saat (UTC, giriş TF-in barı bağlananda): [başlanğıc, son).
SESSIONS = {
    "hamısı": None,
    "Asiyasız": (7, 21),      # London + Nyu-York
    "London+NY": (12, 17),    # iki bazarın üst-üstə düşdüyü saatlar
}
# Hesabatdakı bölgü: hansı sessiyada açılan ideyalar necə nəticə verib.
SESSION_BANDS = [("Asiya", 21, 7), ("London", 7, 12), ("London+NY", 12, 17), ("Nyu-York axşam", 17, 21)]
# Giriş TF-in volatilliyi: ADX (trendin gücü) və ATR dərəcəsi (analizdən: son 500 bar içində yeri, 0..1).
VOLATILITY = {
    "hamısı": None,
    "ADX≥20": ("adx", 20.0),
    "ADX≥25": ("adx", 25.0),
    "ATR sakit deyil": ("atr_min", 0.3),          # ATR son dövrün 30%-dən yuxarıdır
    "ATR həddən artıq deyil": ("atr_max", 0.8),   # ATR son dövrün 80%-dən aşağıdır
}
FILTER_BASES = ("config.yaml", "—")
FILTERS_LEGEND = (
    "Sessiya: ideyanın yarandığı saat, UTC (Asiyasız = 07:00–20:59, London+NY = 12:00–16:59). "
    "Volatillik: giriş TF-in ADX-i; ATR dərəcəsi = cari ATR-in son 500 bar içindəki yeri "
    "(sakit deyil: 30%-dən yuxarı; həddən artıq deyil: 80%-dən aşağı). "
    "Baza: config.yaml = botun hazırkı qaydaları (fasilə xəbərdarlıq olduğu üçün fasiləsiz); "
    "— = ümumi qaydalar (üslub filtri yoxdur)."
)


def in_hours(hour: int, lo: int, hi: int) -> bool:
    return lo <= hour < hi if lo < hi else hour >= lo or hour < hi


def add_features(points: list[Point], tf: str) -> None:
    """Hər nöqtəyə saat, giriş TF-in ADX-i və ATR dərəcəsi (analizdən: canlı botdakı ilə eyni, yalnız keçmiş barlar)."""
    for pt in points:
        m = pt.results[tf].metrics
        pt.feat = {"hour": int(pt.t.hour), "adx": m.get("adx"), "atr_rank": m.get("atr_rank")}


def make_gate(session: str, vol: str) -> Callable[[Point], bool] | None:
    hours, rule = SESSIONS[session], VOLATILITY[vol]
    if hours is None and rule is None:
        return None

    def gate(pt: Point) -> bool:
        f = pt.feat
        if hours is not None and not in_hours(f["hour"], *hours):
            return False
        if rule is not None:
            kind, x = rule
            if kind == "adx":
                return f["adx"] is not None and f["adx"] >= x
            if f["atr_rank"] is None:   # tarixçə azdırsa filtr tətbiq olunmur
                return True
            return f["atr_rank"] > x if kind == "atr_min" else f["atr_rank"] < x
        return True

    return gate


def session_breakdown(entries: list[dict], split: pd.Timestamp, months: float) -> list[dict]:
    out = []
    for name, lo, hi in SESSION_BANDS:
        sel = [e for e in entries if in_hours(pd.Timestamp(e["opened"]).hour, lo, hi)]
        out.append({"session": name, **measure(sel, split, months)})
    return out


def filter_study(points: list[Point], cfg: Config, h: Horizon, track: pd.DataFrame, track_tf: str,
                 max_hours: float, split: pd.Timestamp, months: float) -> dict:
    add_features(points, h.setup_tf)
    own = (cfg.setup.get("by_horizon") or {}).get(h.key) or {}
    if not cooldown_blocks(cfg):
        own = {k: v for k, v in own.items() if k != "cooldown_bars"}
    bases = {"config.yaml": own, "—": {}}
    rows, breakdown = [], {}
    for base in FILTER_BASES:
        for session, vol in itertools.product(SESSIONS, VOLATILITY):
            entries = run_variant(points, cfg, h, track, track_tf, max_hours, bases[base], make_gate(session, vol))
            rows.append({"base": base, "session": session, "vol": vol, **measure(entries, split, months)})
            if session == "hamısı" and vol == "hamısı":
                breakdown[base] = session_breakdown(entries, split, months)
    for r in rows:
        ref = next(x for x in rows if x["base"] == r["base"] and x["session"] == "hamısı" and x["vol"] == "hamısı")
        r["better_both"] = bool(
            r is not ref and None not in (r["net_a"], r["net_b"], ref["net_a"], ref["net_b"])
            and r["net_a"] > ref["net_a"] and r["net_b"] > ref["net_b"])
    return {"rows": rows, "breakdown": breakdown}


# ---------- hesabat ----------
def cost_text(cost: float) -> str:
    """Bir ideyanın xərci: valyuta cütündə pip-lə (1 pip = 0.0001), qızılda unsiya başına dollarla."""
    if instrument.DIGITS >= 4:
        return f"{cost / 10 ** -(instrument.DIGITS - 1):g} pip ({cost:g})"
    return f"{cost:g}$"


def _f(x, nd=3):
    return "—" if x is None else f"{x:+.{nd}f}" if isinstance(x, float) else str(x)


def markdown(res: dict) -> str:
    if res.get("study") == "filters":
        return markdown_filters(res)
    if res.get("study") == "levels":
        from goldbt.research_levels import markdown_levels

        return markdown_levels(res)
    if res.get("study") == "entries":
        from goldbt.research_entries import markdown_entries

        return markdown_entries(res)
    lines = [f"# İdeya qaydalarının araşdırması ({res['generated_utc']})", "",
             f"Xərc: hər ideyadan {cost_text(res['cost'])} (spred + komissiya). " + LEGEND.format(last=LAST[res.get("last", "cooldown")]), "",
             "Data: " + ", ".join(f"{tf} {d['from'][:10]}…{d['to'][:10]} ({d['bars']})" for tf, d in res["data"].items()), ""]
    cols = "| Variant | İdeya | Ayda | TP1 % | Orta R | Xalis R | A: n / xalis | B: n / xalis | Alış | Satış | Cəmi xalis | Maks. geriləmə |"
    sep = "|" + "---|" * 12

    def row(r):
        return (f"| {r['code']} | {r['n']} | {r['per_month']} | {r['win'] if r['win'] is not None else '—'} | "
                f"{_f(r['avg'])} | {_f(r['net'])} | {r['n_a']} / {_f(r['net_a'])} | {r['n_b']} / {_f(r['net_b'])} | "
                f"{_f(r['long_net'])} | {_f(r['short_net'])} | {r['total']:+.1f} | {r['dd']:.1f} |")

    for h in res["horizons"]:
        lines += [f"## {h['name']} ({h.get('tf', '')})", ""]
        if not h["rows"]:
            lines += [f"Kifayət qədər data yoxdur ({h['points']} nöqtə).", ""]
            continue
        lines += [f"Dövr: {h['from'][:10]} … {h['to'][:10]} ({h['months']} ay), A/B bölgüsü {h['split'][:10]}, "
                  f"{h['points']} qərar nöqtəsi, {len(h['rows'])} variant.", ""]
        base = next(r for r in h["rows"] if r["code"] == "—")
        lines += ["Ümumi qaydalar (üslub filtri yoxdur) və config.yaml-dakı qaydalar:", "", cols, sep, row(base),
                  row(h["current"]), "",
                  "A-da ən yaxşı variantlar (sıralama yalnız A ilə; B yoxlamadır):", "", cols, sep]
        lines += [row(r) for r in ranked(h["rows"])]
        lines += ["", "Amillərin təsiri (həmin dəyərli bütün variantların orta xalis R-i):", "",
                  "| Amil | Dəyər | Variant | A | B | A və B müsbət |", "|---|---|---|---|---|---|"]
        lines += [f"| {e['factor']} | {e['value']} | {e['variants']} | {_f(e['net_a'])} | {_f(e['net_b'])} | {e['both_pos']} |"
                  for e in h["effects"]]
        lines.append("")
    return "\n".join(lines)


def markdown_filters(res: dict) -> str:
    lines = [f"# Sessiya və volatillik filtrlərinin araşdırması ({res['generated_utc']})", "",
             f"Xərc: hər ideyadan {cost_text(res['cost'])} (spred + komissiya). {FILTERS_LEGEND}", "",
             "Filtr yalnız o halda faydalı sayılır ki, öz bazasından həm A-da, həm B-də yaxşı olsun "
             "(cədvəldə ✓) və ideya sayı çox azalmasın.", "",
             "Data: " + ", ".join(f"{tf} {d['from'][:10]}…{d['to'][:10]} ({d['bars']})" for tf, d in res["data"].items()), ""]
    cols = ("| Baza | Sessiya | Volatillik | İdeya | Ayda | TP1 % | Xalis R | A: n / xalis | B: n / xalis | "
            "Bazadan yaxşı (A və B) | Cəmi xalis | Maks. geriləmə |")
    sep = "|" + "---|" * 12
    for h in res["horizons"]:
        lines += [f"## {h['name']} ({h.get('tf', '')})", ""]
        f = h.get("filters")
        if not f:
            lines += [f"Kifayət qədər data yoxdur ({h['points']} nöqtə).", ""]
            continue
        lines += [f"Dövr: {h['from'][:10]} … {h['to'][:10]} ({h['months']} ay), A/B bölgüsü {h['split'][:10]}, "
                  f"{h['points']} qərar nöqtəsi.", ""]
        for base in FILTER_BASES:
            lines += [f"Sessiyalar üzrə bölgü (baza {base}, filtrsiz): ideya hansı saatda açılıb", "",
                      "| Sessiya | İdeya | TP1 % | Xalis R | A: n / xalis | B: n / xalis | Cəmi xalis |",
                      "|---|---|---|---|---|---|---|"]
            lines += [f"| {b['session']} | {b['n']} | {b['win'] if b['win'] is not None else '—'} | {_f(b['net'])} | "
                      f"{b['n_a']} / {_f(b['net_a'])} | {b['n_b']} / {_f(b['net_b'])} | {b['total']:+.1f} |"
                      for b in f["breakdown"].get(base, [])]
            lines.append("")
        lines += ["Filtrlər:", "", cols, sep]
        lines += [f"| {r['base']} | {r['session']} | {r['vol']} | {r['n']} | {r['per_month']} | "
                  f"{r['win'] if r['win'] is not None else '—'} | {_f(r['net'])} | {r['n_a']} / {_f(r['net_a'])} | "
                  f"{r['n_b']} / {_f(r['net_b'])} | {'✓' if r['better_both'] else ''} | {r['total']:+.1f} | {r['dd']:.1f} |"
                  for r in f["rows"]]
        lines.append("")
    return "\n".join(lines)
