"""İdeya qaydalarının araşdırması: Intraday və Swing üçün filtr variantları keçmiş datada.

Hər variant canlı botun eyni kodu (build_setups + setup.by_horizon) və jurnalın eyni hesab
qaydası ilə yoxlanılır. Seçim qaydası: variantlar dövrün birinci yarısında (A) sıralanır,
ikinci yarı (B) yoxlama üçündür. A-da seçilib B-də də müsbət qalan variant təsadüfi deyil.
Spred və komissiya: hər ideyadan COST dollar çıxılır (R ilə: COST / risk).

Çıxış yalnız yekun rəqəmlərdir (cədvəllər); qiymət datası çap olunmur.
"""

from __future__ import annotations

import dataclasses
import itertools
import logging
import time
from pathlib import Path

import numpy as np
import pandas as pd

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
COST = 0.40                                 # bir ideya üçün spred + komissiya, $/unsiya
TRACK = {"intraday": "M15", "swing": "H1"}
COOLDOWN_BARS = 6                           # stopdan sonra eyni istiqamətdə yeni ideyaya qədər setup-TF barı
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
    "G2 = TP1 1R, TP2 2R (əsas: 1.5R/3R); F = stopdan sonra 6 bar fasilə; — = ümumi qaydalar (filtrsiz)."
)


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


def load_raw(cfg: Config, cache: Path | None, max_age_h: float = 72) -> dict[str, pd.DataFrame]:
    if cache and cache.exists() and time.time() - cache.stat().st_mtime < max_age_h * 3600:
        log.info("Data keşdən: %s", cache)
        return pd.read_pickle(cache)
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
                max_hours: float, overrides: dict) -> list[dict]:
    """simulate() ilə eyni qaydalar; üslubun config-dəki qaydaları yerinə `overrides` işlənir
    (cooldown_bars daxil: stopdan sonra fasilə)."""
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
def measure(entries: list[dict], split: pd.Timestamp, months: float, cost: float = COST) -> dict:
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


def variants(key: str):
    for confirm, trend, extreme, strict, geo, cd in itertools.product(
            (False, True), TRENDS[key], (False, True), (False, True), GEOMETRY, (0, COOLDOWN_BARS)):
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
        if cd:
            o["cooldown_bars"] = cd
            code.append("F")
        yield ("+".join(code) or "—"), o, {
            "confirm": confirm, "trend": "+".join(trend) if trend else "yox", "rsi": extreme,
            "strict": strict, "geometry": f"{geo[0]:g}/{geo[1]:g}R", "cooldown": bool(cd)}


def research_horizon(rolls, frames, cfg: Config, h: Horizon, max_hours: float) -> dict:
    track_tf = TRACK[h.key]
    track = frames[track_tf]
    points = decision_points(rolls, cfg, h, track)
    if len(points) < 10:
        return {"key": h.key, "name": h.name, "points": len(points), "rows": []}
    t0, t1 = points[0].t, points[-1].t
    split = t0 + (t1 - t0) / 2
    months = (t1 - t0) / pd.Timedelta(days=30.44)
    rows = []
    started = time.monotonic()
    for code, o, factors in variants(h.key):
        m = measure(run_variant(points, cfg, h, track, track_tf, max_hours, o), split, months)
        rows.append({"code": code, "overrides": o, "factors": factors, **m})
    own = (cfg.setup.get("by_horizon") or {}).get(h.key) or {}
    if not cooldown_blocks(cfg):  # cooldown_mode: warn — canlı bot fasilədə də ideya göstərir
        own = {k: v for k, v in own.items() if k != "cooldown_bars"}
    current = {"code": "config.yaml", "overrides": own,
               **measure(run_variant(points, cfg, h, track, track_tf, max_hours, own), split, months)}
    log.info("%s: %d variant, %.0f san", h.name, len(rows), time.monotonic() - started)
    return {"key": h.key, "name": h.name, "tf": h.setup_tf, "from": iso(t0), "to": iso(t1),
            "split": iso(split), "months": round(months, 1), "points": len(points), "rows": rows,
            "current": current}


def factor_effects(rows: list[dict]) -> list[dict]:
    """Hər amilin hər dəyəri üçün: həmin dəyərli variantların A və B-də orta xalis nəticəsi."""
    out = []
    for f in ("confirm", "trend", "rsi", "strict", "geometry", "cooldown"):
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
                 window: int = WINDOW, warmup: int = WARMUP) -> dict:
    started = time.monotonic()
    frames = load_frames(raw, now)
    rolls = build_rolls(frames, window, warmup)
    horizons = {h.key: h for h in cfg.horizons}
    max_hours = {**MAX_HOURS, **(cfg.journal.get("max_hours") or {})}
    out = {"generated_utc": iso(now), "cost": COST,
           "data": {tf: {"from": iso(df.index[0]), "to": iso(df.index[-1]), "bars": int(len(df))}
                    for tf, df in frames.items() if len(df)},
           "horizons": []}
    for key in TRACK:
        if key in horizons:
            res = research_horizon(rolls, frames, cfg, horizons[key], max_hours.get(key, 72))
            res["effects"] = factor_effects(res["rows"])
            out["horizons"].append(res)
    log.info("Araşdırma bitdi: %.0f san", time.monotonic() - started)
    return out


# ---------- hesabat ----------
def _f(x, nd=3):
    return "—" if x is None else f"{x:+.{nd}f}" if isinstance(x, float) else str(x)


def markdown(res: dict) -> str:
    lines = [f"# İdeya qaydalarının araşdırması ({res['generated_utc']})", "",
             f"Xərc: hər ideyadan {res['cost']}$ (spred + komissiya). {LEGEND}", "",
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
