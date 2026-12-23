"""İdeyanın giriş yeri və dəstək/müqavimət: keçmiş datada yoxlama (`research --study entries`).

Sual: ideya hazırda analiz anındakı qiymətdən açılır. Bunun əvəzinə
  1) qarşı səviyyə yaxındırsa (dəstəyin üstündə satış, müqavimətin altında alış) ideyanı dayandırmaq,
  2) girişi zonaya qoymaq (satış ən yaxın müqavimətdən, alış ən yaxın dəstəkdən; limit order),
  3) yalnız qırılmış zonanın geri testindən girmək (qırılmış dəstək satışda giriş zonası olur)
nəticəni yaxşılaşdırırmı?

İstiqamət, bal və üslub filtrləri canlı botun eyni kodundandır (build_setups); yalnız giriş yeri dəyişir.
Səviyyələr analiz anında bilinən səviyyələrdir (TFAnalysis.levels; yalnız bağlanmış barlar). Limit ideya
journal.advance-də `pending` kimi izlənir: girişə çatmamış TP1-ə gedərsə və ya vaxtı keçərsə ideya sayılmır.
Scalping üçün M1/M5 tarixçəsi ayrıca çəkilir; Intraday və Swing əsas araşdırmanın datası ilə yoxlanılır.

Çıxış yalnız yekun rəqəmlərdir; qiymət datası çap olunmur.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from goldbt import instrument
from goldbt.backtest import WARMUP, WINDOW, bar_ends, load_frames, rolling
from goldbt.config import Config, Horizon
from goldbt.data.candles import TF_PERIOD, drop_closed, drop_incomplete
from goldbt.journal import MAX_HOURS, advance, iso
from goldbt.research import Point, decision_points, measure
from goldbt.technical.mtf import HorizonView, MTFResult
from goldbt.technical.scoring import MIN_BARS, label_for
from goldbt.technical.setup import build_setups, cooldown_blocks

log = logging.getLogger(__name__)

FINE_PAGES = {"1min": 36, "5min": 8}           # Scalping: ~4 ay M1, ~4.5 ay M5
TRACK = {"scalp": "M1", "intraday": "M15", "swing": "H1", "position": "D1"}
HIGHER = {"M15": "H1", "H1": "H4", "H4": "D1", "D1": "W1"}  # böyük TF-in səviyyələri
VALID_BARS = 12                                 # limit ideya bu qədər giriş-TF barı gözləyir
BREAK_BARS = 12                                 # geri test: zona son bu qədər barda qırılıb,
HELD_BARS, HELD_SHARE = 20, 0.8                 # qırılmadan əvvəlki 20 barın ən azı 80%-i o biri tərəfdə bağlanıb,
BREAK_ATR = 0.5                                 # qırılmadan sonra bağlanış zonadan ən azı 0.5 ATR uzaqlaşıb
TOUCH_PAD = 0.1                                 # rədd: şamın ucu səviyyəyə bu qədər ATR yaxınlaşıb
BUCKETS = [("0–0.5 ATR", 0.0, 0.5), ("0.5–1 ATR", 0.5, 1.0), ("1–2 ATR", 1.0, 2.0), (">2 ATR / yoxdur", 2.0, np.inf)]


@dataclasses.dataclass(frozen=True)
class Rule:
    code: str
    text: str
    entry: str = "price"          # price | zone (limit) | reject (zonadan rədd şamı, bağlanışda giriş)
    room: float | None = None     # qarşı səviyyə girişdən ən azı bu qədər ATR uzaqda olmalıdır
    room_r: float | None = None   # …və ya ən azı bu qədər R
    room_touches: int = 1         # yalnız bu qədər toxunuşlu qarşı səviyyələr nəzərə alınır
    higher: bool = False          # böyük TF-in səviyyələri də qarşı səviyyə sayılır
    near: float | None = None     # price: öz tərəfindəki zona qiymətdən ən çoxu bu qədər ATR uzaqda olmalıdır
    far: float = 2.0              # zone: zona qiymətdən ən çoxu bu qədər ATR uzaqda olmalıdır
    touches: int = 1              # zone/reject: zonanın ən az toxunuş sayı
    flipped: bool = False         # zone: yalnız bu yaxında qırılmış zona (geri test, bax: flipped)
    sl: float = 1.0               # zone: stop zonadan bu qədər ATR o tərəfdə
    pad: float = 0.0              # price: qiymət qarşı səviyyəni keçib, amma ondan hələ bu qədər ATR uzaqlaşmayıbsa, o da sayılır
    live: bool = False            # canlı kodun özü (config.yaml: setup.min_room_atr)
    fallback: bool = False        # price: qarşı səviyyə yaxındırsa ideyanı atmaq yox, zonadan limit


RULES = [
    Rule("filtrsiz", "S/R nəzərə alınmır: giriş analiz anındakı qiymətdən (23 dek 2026-ya qədər canlı qayda)"),
    Rule("config.yaml", "canlı botun kodu və hazırkı min_room_atr dəyərləri", live=True),
    Rule("F0.5", "qarşı səviyyə 0.5 ATR-dən yaxındırsa ideya yoxdur", room=0.5),
    Rule("F1", "qarşı səviyyə 1 ATR-dən yaxındırsa ideya yoxdur", room=1.0),
    Rule("F1-zona", "F1 + qiymət qırılmış səviyyədən hələ 0.25 ATR uzaqlaşmayıbsa da ideya yoxdur", room=1.0, pad=0.25),
    Rule("F1.5", "qarşı səviyyə 1.5 ATR-dən yaxındırsa ideya yoxdur", room=1.5),
    Rule("F1-güclü", "F1, amma yalnız ən azı 2 toxunuşlu qarşı səviyyə sayılır", room=1.0, room_touches=2),
    Rule("F1-böyük", "F1 + böyük TF-in (M15→H1, H1→H4, H4→D1, D1→W1) səviyyələri də sayılır", room=1.0, higher=True),
    Rule("Yaxın", "yalnız qiymət öz zonasına 0.5 ATR yaxındırsa (satış müqavimətin altında), cari qiymətdən", near=0.5),
    Rule("Zona", "ən yaxın öz zonasından limit (satış müqavimətdən, alış dəstəkdən), stop zonadan 1 ATR", entry="zone"),
    Rule("Zona-güclü", "Zona, ən azı 2 toxunuşlu", entry="zone", touches=2),
    Rule("Zona-yer", "Zona + girişdən qarşı səviyyəyə ən azı 1.5R yer", entry="zone", room_r=1.5),
    Rule("Zona-1.5", "Zona, stop 1.5 ATR", entry="zone", sl=1.5),
    Rule("Geri test", "yalnız qırılmış zonanın geri testindən limit (qırılmış dəstəkdən satış)", entry="zone", flipped=True),
    Rule("Geri test-güclü", "Geri test, ən azı 2 toxunuşlu", entry="zone", flipped=True, touches=2),
    Rule("Rədd", "qiymət zonaya toxunub geri bağlananda, bağlanışda giriş", entry="reject"),
    Rule("Qarışıq", "qarşı səviyyə 1 ATR-dən uzaqdırsa cari qiymətdən, yaxındırsa zonadan limit", room=1.0, fallback=True),
]


# ---------- səviyyələr ----------
def _levels(r) -> list[tuple[float, int]]:
    if r is None or not r.ok:
        return []
    return [(float(lv["price"]), int(lv["touches"])) for side in ("support", "resistance") for lv in r.levels.get(side, [])]


def own_side(levels, ref: float, long: bool, touches: int = 1) -> tuple[float, int] | None:
    """İdeyanın giriş zonası: satışda qiymətdən yuxarı, alışda aşağı ən yaxın səviyyə."""
    sel = [lv for lv in levels if lv[1] >= touches and ((lv[0] < ref) if long else (lv[0] > ref))]
    return min(sel, key=lambda lv: abs(lv[0] - ref)) if sel else None


def flipped(closes: np.ndarray, level: float, long: bool, atr: float) -> bool:
    """Qırılmış zona (geri test üçün). Satışda: zona dəstək kimi saxlayırdı, sonra qiymət onun altında bağlanıb
    və aydın uzaqlaşıb; alışda tərsinə. Yalnız son qırılmaya baxılır."""
    side = (closes[-(BREAK_BARS + HELD_BARS + 1):] - level) * (1.0 if long else -1.0)  # müsbət: ideya tərəfi
    if len(side) < HELD_BARS + 2 or side[-1] <= 0:
        return False
    c = len(side) - 1
    while c > 0 and side[c - 1] > 0:
        c -= 1
    if c == 0 or len(side) - c > BREAK_BARS:
        return False
    before = side[max(0, c - HELD_BARS):c]
    return bool(np.mean(before < 0) >= HELD_SHARE and side[c:].max() >= BREAK_ATR * atr)


@dataclasses.dataclass
class Market:
    """Giriş TF-in barları: rədd şamı və qırılma üçün (yalnız qərar anına qədər bağlanmış barlar)."""
    ends: pd.DatetimeIndex
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray

    @classmethod
    def of(cls, df: pd.DataFrame, tf: str) -> Market:
        return cls(bar_ends(df, tf), *(df[c].to_numpy(dtype=float) for c in ("high", "low", "close")))

    def upto(self, t: pd.Timestamp) -> int:
        return int(self.ends.searchsorted(t, side="right"))


# ---------- ideya ----------
def order(s, t: pd.Timestamp, entry: float, sl: float, p: dict, max_hours: float, valid: pd.Timestamp | None, feat: dict) -> dict:
    sign = 1.0 if s.is_long else -1.0
    risk = abs(entry - sl)
    return {"horizon": s.horizon_key, "horizon_name": s.horizon_name, "direction": s.direction, "opened": iso(t),
            "checked": iso(t), "expires": iso(t + pd.Timedelta(hours=float(max_hours))), "max_hours": max_hours,
            "valid_until": iso(valid) if valid is not None else None,
            "entry": entry, "sl": sl, "tp1": entry + sign * p["tp1_r"] * risk, "tp2": entry + sign * p["tp2_r"] * risk,
            "risk": risk, "status": "pending" if valid is not None else "open", "outcome": None, "tp1_hit": False,
            "tp1_at": None, "closed_at": None, "exit": None, "result_r": None, "best_r": 0.0, "worst_r": 0.0, **feat}


def apply_rule(rule: Rule, s, pt: Point, p: dict, mk: Market, max_hours: float) -> dict | None:
    """Botun ideyasını (s) qaydaya görə dəyişir: açılacaq/gözləyəcək ideya və ya None (dayandırılıb)."""
    r = pt.results[s.tf]
    atr = float(r.metrics["atr"])
    long, price = s.is_long, pt.price
    sign = 1.0 if long else -1.0
    base = _levels(r)
    hi = HIGHER.get(s.tf)
    opp_pool = base + (_levels(pt.results.get(hi)) if rule.higher and hi else [])
    n = mk.upto(pt.t)

    def room(entry: float) -> float:
        """Girişdən qarşı səviyyəyə qədər məsafə, ATR ilə (səviyyə yoxdursa sonsuz)."""
        opp = own_side(opp_pool, entry, not long, rule.room_touches)
        return np.inf if opp is None else abs(opp[0] - entry) / atr

    zone = own_side(base, price, long, rule.touches)
    feat = {"opp": room(price), "own": np.inf if zone is None else abs(zone[0] - price) / atr}
    entry_kind = rule.entry
    if rule.pad and zone is not None and feat["own"] < rule.pad:
        past = mk.close[max(0, n - 1 - BREAK_BARS):n - 1]
        if (past < zone[0]).any() if long else (past > zone[0]).any():
            return None  # səviyyə indicə qırılıb, qiymət hələ zonanın içindədir (əsl müqavimət/dəstək buraya düşmür)
    if entry_kind == "price" and rule.room is not None and room(price) < rule.room:
        if not rule.fallback:
            return None
        entry_kind = "zone"
    if entry_kind == "price":
        if rule.near is not None and feat["own"] > rule.near:
            return None
        return order(s, pt.t, price, s.stop_loss, p, max_hours, None, feat)
    if zone is None:
        return None
    level = zone[0]
    if entry_kind == "reject":
        end = mk.low[n - 1] if long else mk.high[n - 1]
        if sign * (end - level) > TOUCH_PAD * atr:
            return None  # son şam zonaya çatmayıb
        far = min(end, level) if long else max(end, level)
        dist = float(np.clip(sign * (price - far) + 0.25 * atr, atr, 3 * atr))
        return order(s, pt.t, price, price - sign * dist, p, max_hours, None, feat)
    if feat["own"] > rule.far or (rule.flipped and not flipped(mk.close[:n], level, long, atr)):
        return None
    if rule.room_r is not None and room(level) < rule.room_r * rule.sl:
        return None
    valid = pt.t + TF_PERIOD[s.tf] * VALID_BARS
    return order(s, pt.t, level, level - sign * rule.sl * atr, p, max_hours, valid, feat)


def bot_ideas(points: list[Point], cfg: Config, h: Horizon, live: bool = False) -> list:
    """Hər qərar nöqtəsində botun ideyası (bal, uyğunluq, üslub filtrləri) — bütün qaydalar üçün ortaq.
    live=False: qarşı səviyyə filtri (min_room_atr) söndürülür, onu buradakı qaydalar özləri tətbiq edir."""
    if not live:
        own = {**((cfg.setup.get("by_horizon") or {}).get(h.key) or {}), "min_room_atr": 0}
        cfg = dataclasses.replace(cfg, setup={**cfg.setup, "by_horizon": {**(cfg.setup.get("by_horizon") or {}), h.key: own}})
    out = []
    for pt in points:
        hv = HorizonView(h.key, h.name, h.tfs, h.setup_tf, pt.score, label_for(pt.score), pt.alignment)
        out.append(build_setups(pt.results, MTFResult(pt.score, label_for(pt.score), pt.alignment, [hv]), pt.price, cfg, None))
    return out


def run_rule(rule: Rule, points: list[Point], ideas: list, p: dict, mk: Market, track: pd.DataFrame, track_tf: str,
             max_hours: float) -> list[dict]:
    period = TF_PERIOD[track_tf]
    ends = bar_ends(track, track_tf)
    entries: list[dict] = []
    opened: dict[str, dict] = {}
    for pt, setups in zip(points, ideas):
        upto = ends.searchsorted(pt.t, side="right")
        for key, e in list(opened.items()):
            i0 = track.index.searchsorted(pd.Timestamp(e["checked"]))
            advance(e, track.iloc[i0:upto], period)
            if e["status"] == "closed":
                del opened[key]
        for s in setups:
            if s.direction in opened:
                continue
            e = apply_rule(rule, s, pt, p, mk, max_hours)
            if e is not None:
                entries.append(e)
                opened[s.direction] = e
    for e in opened.values():
        i0 = track.index.searchsorted(pd.Timestamp(e["checked"]))
        advance(e, track.iloc[i0:], period)
    return entries


# ---------- ölçü ----------
def score_entries(entries: list[dict], split: pd.Timestamp, months: float) -> dict:
    m = measure(entries, split, months)
    done = [e for e in entries if e["status"] == "closed" and e.get("result_r") is not None]
    net = np.array([e["result_r"] - instrument.COST / e["risk"] for e in done])
    m["se"] = round(float(net.std(ddof=1) / np.sqrt(len(net))), 3) if len(net) > 1 else None
    m["sl_first"] = round(float(np.mean([e["outcome"] == "sl" for e in done])), 3) if done else None
    m["issued"] = len(entries)
    m["filled"] = round(len(done) / len(entries), 3) if entries else None
    return m


def buckets(entries: list[dict], factor: str, split, months) -> list[dict]:
    return [{"value": name, **score_entries([e for e in entries if lo <= e[factor] < hi or (hi == np.inf and e[factor] == np.inf)],
                                            split, months)} for name, lo, hi in BUCKETS]


def own_rules(cfg: Config, key: str) -> dict:
    p = {**{k: v for k, v in cfg.setup.items() if k != "by_horizon"}, **((cfg.setup.get("by_horizon") or {}).get(key) or {})}
    return {**p, "tp1_r": p.get("tp1_r", 1.5), "tp2_r": p.get("tp2_r", 3.0)}


def study_horizon(rolls, frames, cfg: Config, h: Horizon, max_hours: float) -> dict:
    track_tf = TRACK[h.key]
    track = frames[track_tf]
    hi = HIGHER.get(h.setup_tf)
    points = decision_points(rolls, cfg, h, track, extra=tuple({"D1", "W1"} | ({hi} if hi else set())))
    head = {"key": h.key, "name": h.name, "tf": h.setup_tf, "track": track_tf, "points": len(points)}
    if len(points) < 10:
        return {**head, "rows": []}
    t0, t1 = points[0].t, points[-1].t
    split, months = t0 + (t1 - t0) / 2, (t1 - t0) / pd.Timedelta(days=30.44)
    p, mk = own_rules(cfg, h.key), Market.of(frames[h.setup_tf], h.setup_tf)
    ideas, live = bot_ideas(points, cfg, h), bot_ideas(points, cfg, h, live=True)
    rows, base = [], []
    started = time.monotonic()
    for rule in RULES:
        entries = run_rule(rule, points, live if rule.live else ideas, p, mk, track, track_tf, max_hours)
        if rule.code == "filtrsiz":
            base = entries
        rows.append({"code": rule.code, **score_entries(entries, split, months)})
    log.info("%s: %d qayda, %.0f san", h.name, len(rows), time.monotonic() - started)
    return {**head, "from": iso(t0), "to": iso(t1), "split": iso(split), "months": round(months, 1), "rows": rows,
            "opp": buckets(base, "opp", split, months), "own": buckets(base, "own", split, months)}


def _roll(job) -> pd.Series:
    df, tf, at, window, warmup = job
    return rolling(df, tf, at=at, window=window, warmup=warmup)


def all_rolls(frames: dict[str, pd.DataFrame], window: int, warmup: int, workers: int) -> dict[str, pd.Series]:
    """Bütün lazımi analizlər (research.build_rolls + Scalping), hissə-hissə paralel hesablanır.
    Hissələr yalnız hansı anların hesablandığını bölür: hər analiz yenə öz anına qədərki data ilə aparılır."""
    ends = {tf: bar_ends(df, tf) for tf, df in frames.items()}
    h1 = ends["H1"][max(MIN_BARS, min(warmup, len(ends["H1"]) // 3)) - 1:]
    at = {"H1": set(h1), "H4": set(ends["H4"]), "M15": set(h1), "M30": set(h1),
          **{tf: set(ends[tf]) for tf in ("D1", "W1", "MN")}}  # Mövqe: bütün gündəlik tarixçə
    if "M1" in frames and "M5" in frames:
        first = max(ends[tf][min(warmup, len(ends[tf]) - 1)] for tf in ("M1", "M5"))
        scalp = {e for e in ends["M15"] if e >= first}
        at.update(M1=scalp, M5=scalp, M15=at["M15"] | scalp)
    jobs = []
    for tf, moments in at.items():
        order_ = sorted(moments & set(ends[tf]))
        for i in range(0, len(order_), 1500):
            part = order_[i:i + 1500]
            hi = int(ends[tf].searchsorted(part[-1], side="right"))
            lo = max(0, int(ends[tf].searchsorted(part[0], side="left")) - window)  # hər analizə tam pəncərə çatır
            wu = warmup if lo == 0 else min(warmup, hi - lo)
            jobs.append((tf, (frames[tf].iloc[lo:hi], tf, set(part), window, wu)))
    log.info("Araşdırma: %d analiz, %d proses", sum(len(j[1][2]) for j in jobs), workers)
    if workers > 1:
        with ProcessPoolExecutor(workers) as pool:
            parts = list(pool.map(_roll, [j[1] for j in jobs]))
    else:
        parts = [_roll(j[1]) for j in jobs]
    out: dict[str, list[pd.Series]] = {}
    for (tf, _), part in zip(jobs, parts):
        out.setdefault(tf, []).append(part)
    return {tf: pd.concat(x).sort_index() for tf, x in out.items()}


def fine_frames(raw: dict[str, pd.DataFrame], frames: dict[str, pd.DataFrame], now: pd.Timestamp) -> None:
    """M1/M5 kadrları (Scalping); tarixçə yoxdursa Scalping yoxlanılmır."""
    fine = drop_closed({k: raw[k] for k in FINE_PAGES if k in raw})
    if len(fine) == len(FINE_PAGES):
        frames["M1"], frames["M5"] = (drop_incomplete(fine[k], tf, now) for k, tf in (("1min", "M1"), ("5min", "M5")))


def run_entries(cfg: Config, raw: dict[str, pd.DataFrame], now: pd.Timestamp,
                window: int = WINDOW, warmup: int = WARMUP, workers: int | None = None) -> dict:
    started = time.monotonic()
    frames = load_frames(raw, now)
    fine_frames(raw, frames, now)
    rolls = all_rolls(frames, window, warmup, workers or os.cpu_count() or 1)
    if cooldown_blocks(cfg):
        log.warning("cooldown_mode: block — bu araşdırma fasiləni nəzərə almır")
    max_hours = {**MAX_HOURS, **(cfg.journal.get("max_hours") or {})}
    out = {"generated_utc": iso(now), "cost": instrument.COST, "study": "entries",
           "data": {tf: {"from": iso(df.index[0]), "to": iso(df.index[-1]), "bars": int(len(df))}
                    for tf, df in frames.items() if len(df)}, "horizons": []}
    for h in cfg.horizons:
        if h.key in TRACK and all(tf in rolls and len(rolls[tf]) for tf in h.tfs):
            out["horizons"].append(study_horizon(rolls, frames, cfg, h, max_hours.get(h.key, 72)))
    log.info("Araşdırma bitdi: %.0f san", time.monotonic() - started)
    return out


# ---------- hesabat ----------
def markdown_entries(res: dict) -> str:
    from goldbt.research import _f, cost_text

    def pct(x):
        return "—" if x is None else f"{100 * x:.0f}%"

    lines = [f"# İdeyanın giriş yeri və dəstək/müqavimət ({res['generated_utc']})", "",
             f"Xərc: hər açılmış ideyadan {cost_text(res['cost'])}. R = girişdən stopa məsafə. ± = standart xəta: "
             "iki qaydanın fərqi bundan kiçikdirsə, təsadüf ola bilər.", "",
             "Data: " + ", ".join(f"{tf} {d['from'][:10]}…{d['to'][:10]} ({d['bars']})" for tf, d in res["data"].items()), "",
             "Qaydalar:", ""]
    lines += [f"- **{r.code}**: {r.text}" for r in RULES]
    lines += [f"- Limit ideya {VALID_BARS} giriş-TF barı gözləyir; girişə çatmamış TP1-ə gedərsə ləğv olunur.", ""]
    for h in res["horizons"]:
        lines += [f"## {h['name']} ({h['tf']}, izləmə {h['track']})", ""]
        if not h["rows"]:
            lines += [f"Kifayət qədər data yoxdur ({h['points']} nöqtə).", ""]
            continue
        lines += [f"Dövr: {h['from'][:10]} … {h['to'][:10]} ({h['months']} ay), A/B bölgüsü {h['split'][:10]}, {h['points']} qərar nöqtəsi.", "",
                  "| Qayda | Verilib | Açılıb | İdeya | TP1 | Birbaşa stop | Xalis R | ± | A: n / xalis | B: n / xalis | Alış | Satış | Cəmi R | Maks. geriləmə |",
                  "|" + "---|" * 14]
        lines += [f"| {r['code']} | {r['issued']} | {pct(r['filled'])} | {r['n']} | {pct(r['win'])} | {pct(r['sl_first'])} | "
                  f"{_f(r['net'])} | {_f(r['se']).lstrip('+')} | {r['n_a']} / {_f(r['net_a'])} | {r['n_b']} / {_f(r['net_b'])} | "
                  f"{_f(r['long_net'])} | {_f(r['short_net'])} | {r['total']:+.1f} | {r['dd']:.1f} |" for r in h["rows"]]
        for key, title in (("opp", "Qarşı səviyyəyə məsafə (satışda aşağıdakı dəstək, alışda yuxarıdakı müqavimət)"),
                           ("own", "Öz zonasına məsafə (satışda yuxarıdakı müqavimət, alışda aşağıdakı dəstək)")):
            lines += ["", f"Filtrsiz qaydanın ideyaları. {title}:", "",
                      "| Məsafə | İdeya | TP1 | Birbaşa stop | Xalis R | ± | A: n / xalis | B: n / xalis |", "|" + "---|" * 8]
            lines += [f"| {b['value']} | {b['n']} | {pct(b['win'])} | {pct(b['sl_first'])} | {_f(b['net'])} | {_f(b['se']).lstrip('+')} | "
                      f"{b['n_a']} / {_f(b['net_a'])} | {b['n_b']} / {_f(b['net_b'])} |" for b in h[key]]
        lines.append("")
    return "\n".join(lines)
