"""Dəstək/müqavimət səviyyələrində giriş: keçmiş datada yoxlama (`research --study levels`).

Səviyyələr canlı botun qaydası ilə qurulur: təsdiqlənmiş fraktal swing-lər (hər tərəfdə 3 bar), son 300 bar,
0.5·ATR klasteri (structure.cluster_levels). Hər an yalnız o ana qədər bağlanmış barlar istifadə olunur:
swing yalnız sağındakı 3 bar bağlanandan sonra səviyyəyə düşür.

Giriş üsulları (səviyyə TF-i M15, H1, H4):
  limit   — qiymət yuxarıdan ən yaxın dəstəyə (aşağıdan ən yaxın müqavimətə) toxunanda səviyyədə giriş
            (limit order); stop səviyyədən 0.5·ATR və ya 1·ATR o tərəfdə.
  rədd    — səviyyə TF-in şamı səviyyəyə toxunub o biri tərəfdə bağlananda, bağlanışda giriş; stop şamın
            ucundan 0.2·ATR o tərəfdə.
Hədəflər: 1.5R/3R (botun qaydası: TP1-də yarısı bağlanır, stop girişə), 1R/2R və növbəti əks səviyyə.
Nəticə M15 şamları ilə izlənir (journal.advance); eyni şamda həm stop, həm hədəf varsa stop sayılır;
limit girişdə giriş şamının özündə yalnız stop yoxlanılır. Hər ideyadan alətin xərci çıxılır.

Nəzarət qrupu: hər ideya üçün eyni istiqamət və eyni risk (ATR ilə), amma təsadüfi M15 şamında giriş.
Səviyyənin öz təsiri = ideyaların xalis R-i − nəzarətin xalis R-i. Dövr iki yarıya bölünür (A, B):
nəticə hər iki yarıda müsbət və nəzarətdən yaxşı olmalıdır, yoxsa təsadüf ola bilər.

Çıxış yalnız yekun rəqəmlərdir; qiymət datası çap olunmur.
"""

from __future__ import annotations

import dataclasses
import logging
import time

import numpy as np
import pandas as pd

from goldbt import instrument
from goldbt.backtest import bar_ends, load_frames
from goldbt.data.candles import TF_PERIOD
from goldbt.journal import _close, advance, iso
from goldbt.technical import indicators as ind
from goldbt.technical.scoring import SR_LOOKBACK
from goldbt.technical.structure import cluster_levels, find_swings

log = logging.getLogger(__name__)

LEVEL_TFS = ("M15", "H1", "H4")
SWING_K = 3                                   # analyze_tf: M15–H4 üçün k=3
MAX_HOURS = {"M15": 24, "H1": 72, "H4": 240}  # jurnaldakı scalp / intraday / swing müddətləri
TRACK_TF = "M15"
REJECT_PAD = 0.2                              # rədd: stop şamın ucundan bu qədər ATR o tərəfdə
RISK_ATR = (0.25, 3.0)                        # rədd: bundan kiçik/böyük risk atılır (ATR ilə)
GEOMETRY = {"1.5R/3R": (1.5, 3.0), "1R/2R": (1.0, 2.0), "növbəti səviyyə": None}
CONTROL_DRAWS = 3
SEED = 11
SESSION_BANDS = [("Asiya", 21, 7), ("London", 7, 12), ("London+NY", 12, 17), ("Nyu-York axşam", 17, 21)]
RR_BUCKETS = [("<1.5R", 0.0, 1.5), ("1.5–3R", 1.5, 3.0), ("≥3R", 3.0, np.inf)]


@dataclasses.dataclass
class Method:
    key: str
    name: str
    kind: str        # limit | reject
    sl_atr: float    # limit: səviyyədən stopa qədər ATR


METHODS = [
    Method("limit05", "Limit, stop 0.5 ATR", "limit", 0.5),
    Method("limit10", "Limit, stop 1 ATR", "limit", 1.0),
    Method("reject", "Rədd şamı", "reject", 0.0),
]


# ---------- səviyyələr ----------
@dataclasses.dataclass
class LevelSet:
    """Səviyyə TF-in hər bağlanmış barından sonra mövcud olan səviyyələr (yalnız keçmiş data ilə)."""
    ends: pd.DatetimeIndex
    prices: list[np.ndarray]      # artan sırada
    touches: list[np.ndarray]
    atr: np.ndarray

    def at(self, t: pd.Timestamp) -> int:
        """t anında bilinən son set (bar t-dən əvvəl və ya t-də bağlanıb); yoxdursa -1."""
        return int(self.ends.searchsorted(t, side="right") - 1)


def build_levels(df: pd.DataFrame, tf: str, lookback: int = SR_LOOKBACK, k: int = SWING_K) -> LevelSet:
    swings = find_swings(df, k)
    pos = np.array([s.pos for s in swings], dtype=int)
    price = np.array([s.price for s in swings], dtype=float)
    atr = ind.atr(df).to_numpy(dtype=float)
    prices, touches = [], []
    for i in range(len(df)):
        # i-ci bar bağlananda: sağında k bar bağlanmış swing-lər (pos ≤ i-k), son `lookback` bar.
        lo, hi = np.searchsorted(pos, i + 1 - lookback, "left"), np.searchsorted(pos, i - k, "right")
        lv = cluster_levels(price[lo:hi], atr[i]) if hi > lo else []
        prices.append(np.array([p for p, _ in lv], dtype=float))
        touches.append(np.array([n for _, n in lv], dtype=int))
    return LevelSet(bar_ends(df, tf), prices, touches, atr)


def nearest(levels: np.ndarray, ref: float, long: bool) -> int | None:
    """Alış: ref-dən aşağı ən yaxın səviyyə (dəstək); satış: yuxarı ən yaxın (müqavimət)."""
    if long:
        p = int(np.searchsorted(levels, ref, "left")) - 1
        return p if p >= 0 else None
    q = int(np.searchsorted(levels, ref, "right"))
    return q if q < len(levels) else None


# ---------- ideya ----------
def make_entry(long: bool, opened: pd.Timestamp, entry: float, sl: float, tp1: float, tp2: float,
               max_hours: float, checked: pd.Timestamp, **feat) -> dict:
    return {"direction": "ALIŞ" if long else "SATIŞ", "opened": iso(opened),
            "expires": iso(opened + pd.Timedelta(hours=max_hours)), "checked": iso(checked),
            "entry": float(entry), "sl": float(sl), "tp1": float(tp1), "tp2": float(tp2),
            "risk": float(abs(entry - sl)), "status": "open", "outcome": None, "tp1_hit": False, "tp1_at": None,
            "closed_at": None, "exit": None, "result_r": None, "best_r": 0.0, "worst_r": 0.0, **feat}


def targets(long: bool, entry: float, risk: float, geom, next_level: float | None) -> tuple[float, float] | None:
    sign = 1.0 if long else -1.0
    if geom is None:  # növbəti əks səviyyə: bütün mövqe orada bağlanır; ən azı 1R olmalıdır
        if next_level is None or sign * (next_level - entry) < risk:
            return None
        return next_level, next_level
    return entry + sign * geom[0] * risk, entry + sign * geom[1] * risk


class Tracker:
    """İdeyanı M15 şamları ilə sonuna qədər aparır."""

    def __init__(self, track: pd.DataFrame):
        self.track = track
        self.ends = bar_ends(track, TRACK_TF)
        self.period = TF_PERIOD[TRACK_TF]

    def run(self, e: dict, fill_bar: int | None = None) -> dict:
        """fill_bar: limit girişin şamı (orada yalnız stop yoxlanılır, hədəf yox: şamın içində sıra bilinmir)."""
        tr = self.track
        if fill_bar is not None:
            long = e["direction"] == "ALIŞ"
            lo, hi = tr["low"].iat[fill_bar], tr["high"].iat[fill_bar]
            if (lo <= e["sl"]) if long else (hi >= e["sl"]):
                e["worst_r"] = -1.0
                _close(e, "sl", tr.index[fill_bar], e["sl"])
                return e
        i0 = tr.index.searchsorted(pd.Timestamp(e["checked"]))
        i1 = tr.index.searchsorted(pd.Timestamp(e["expires"])) + 1
        advance(e, tr.iloc[i0:i1], self.period)
        return e


# ---------- hadisələr ----------
def trend_side(d1: pd.DataFrame) -> tuple[pd.DatetimeIndex, np.ndarray]:
    """D1 bağlanışı EMA50-dən yuxarıdırsa +1, aşağıdırsa -1 (bağlanmış günlərlə)."""
    ema = ind.ema(d1["close"], 50)
    side = np.sign((d1["close"] - ema).to_numpy(dtype=float))
    side[~np.isfinite(side)] = 0
    return bar_ends(d1, "D1"), side


def session_of(t: pd.Timestamp) -> str:
    h = t.hour
    for name, lo, hi in SESSION_BANDS:
        if (lo <= h < hi) if lo < hi else (h >= lo or h < hi):
            return name
    return "—"


def find_events(frames: dict[str, pd.DataFrame], tf: str, lv: LevelSet, method: Method,
                trend: tuple[pd.DatetimeIndex, np.ndarray]) -> list[dict]:
    """Səviyyəyə toxunuşlar: hər biri giriş, stop və xüsusiyyətlərlə (hələ izlənməyib)."""
    m15 = frames["M15"]
    out: list[dict] = []
    d1_ends, d1_side = trend

    def feat(long, t, k, idx, entry, risk):
        levels, touches = lv.prices[k], lv.touches[k]
        nxt_i = nearest(levels, entry, not long)
        nxt = float(levels[nxt_i]) if nxt_i is not None else None
        di = d1_ends.searchsorted(t, side="right") - 1
        side = d1_side[di] if di >= 0 else 0
        return {"level": float(levels[idx]), "touches": int(touches[idx]), "atr": float(lv.atr[k]),
                "next_level": nxt, "rr_next": (abs(nxt - entry) / risk) if nxt is not None else None,
                "trend": None if side == 0 else ("trend üzrə" if (side > 0) == long else "trendə qarşı"),
                "session": session_of(t)}

    if method.kind == "limit":
        o, h, l, c = (m15[x].to_numpy(dtype=float) for x in ("open", "high", "low", "close"))
        ks = lv.ends.searchsorted(m15.index, side="right") - 1  # M15 şamı açılanda bilinən səviyyələr
        for j in range(1, len(m15)):
            k = int(ks[j])
            if k < 0 or not len(lv.prices[k]) or not np.isfinite(lv.atr[k]):
                continue
            levels, a = lv.prices[k], lv.atr[k]
            for long in (True, False):
                idx = nearest(levels, c[j - 1], long)
                if idx is None:
                    continue
                L = float(levels[idx])
                touched = (o[j] > L and l[j] <= L) if long else (o[j] < L and h[j] >= L)
                if not touched:
                    continue
                sl = L - method.sl_atr * a if long else L + method.sl_atr * a
                ev = {"long": long, "t": m15.index[j], "entry": L, "sl": sl, "fill_bar": j,
                      "checked": m15.index[j] + TF_PERIOD["M15"]}
                ev.update(feat(long, m15.index[j], k, idx, L, abs(L - sl)))
                out.append(ev)
    else:
        df = frames[tf]
        o, h, l, c = (df[x].to_numpy(dtype=float) for x in ("open", "high", "low", "close"))
        for i in range(1, len(df)):
            k = i - 1  # şam açılanda bilinən səviyyələr (əvvəlki şam bağlananda)
            levels, a = lv.prices[k], lv.atr[k]
            if not len(levels) or not np.isfinite(a):
                continue
            for long in (True, False):
                idx = nearest(levels, c[i - 1], long)
                if idx is None:
                    continue
                L = float(levels[idx])
                ok = (o[i] > L and l[i] <= L and c[i] > L) if long else (o[i] < L and h[i] >= L and c[i] < L)
                if not ok:
                    continue
                sl = l[i] - REJECT_PAD * a if long else h[i] + REJECT_PAD * a
                risk = abs(c[i] - sl)
                if not RISK_ATR[0] * a <= risk <= RISK_ATR[1] * a:
                    continue
                t = lv.ends[i]
                ev = {"long": long, "t": t, "entry": float(c[i]), "sl": float(sl), "fill_bar": None, "checked": t}
                ev.update(feat(long, t, k, idx, float(c[i]), risk))
                out.append(ev)
    out.sort(key=lambda e: e["t"])
    return out


def simulate_events(events: list[dict], tracker: Tracker, max_hours: float) -> dict[str, list[dict]]:
    """Eyni istiqamətdə eyni anda bir ideya (bot kimi): əvvəlki bağlanana qədər yeni toxunuş atılır.
    Hansı toxunuşların götürüldüyünü əsas hədəf (1.5R/3R) müəyyən edir; digər hədəflər eyni girişlərlə ölçülür."""
    start = pd.Timestamp("1970-01-01", tz="UTC")
    busy = {True: start, False: start}
    out: dict[str, list[dict]] = {g: [] for g in GEOMETRY}
    for ev in events:
        long = ev["long"]
        if ev["t"] < busy[long]:
            continue
        risk = abs(ev["entry"] - ev["sl"])
        if risk <= 0:
            continue
        feat = {k: ev[k] for k in ("level", "touches", "atr", "next_level", "rr_next", "trend", "session")}
        for g, geom in GEOMETRY.items():
            tg = targets(long, ev["entry"], risk, geom, ev["next_level"])
            if tg is None:
                continue
            e = make_entry(long, ev["t"], ev["entry"], ev["sl"], tg[0], tg[1], max_hours, ev["checked"], **feat)
            tracker.run(e, ev["fill_bar"])
            out[g].append(e)
            if g == "1.5R/3R":
                busy[long] = pd.Timestamp(e["closed_at"]) if e["closed_at"] else pd.Timestamp(e["expires"])
    return out


def control(entries: list[dict], tracker: Tracker, lv: LevelSet, max_hours: float,
            rng: np.random.Generator, draws: int = CONTROL_DRAWS) -> list[dict]:
    """Hər ideya üçün təsadüfi M15 şamında eyni istiqamət və eyni risk (ATR ilə) ilə giriş, 1.5R/3R."""
    m15 = tracker.track
    c = m15["close"].to_numpy(dtype=float)
    ends = tracker.ends
    lo = int(m15.index.searchsorted(pd.Timestamp(entries[0]["opened"]))) if entries else 0
    out = []
    for e in entries:
        r_atr = e["risk"] / e["atr"]
        long = e["direction"] == "ALIŞ"
        for j in rng.integers(lo, len(m15) - 1, size=draws):
            t = ends[j]
            k = lv.at(t)
            if k < 0 or not np.isfinite(lv.atr[k]):
                continue
            risk = r_atr * lv.atr[k]
            sign = 1.0 if long else -1.0
            x = make_entry(long, t, c[j], c[j] - sign * risk, c[j] + sign * 1.5 * risk, c[j] + sign * 3.0 * risk,
                           max_hours, t)
            out.append(tracker.run(x))
    return out


# ---------- ölçü ----------
def stats(entries: list[dict], split: pd.Timestamp, months: float, cost: float | None = None) -> dict:
    from goldbt.research import measure

    m = measure(entries, split, months, cost)
    closed = [e for e in entries if e["status"] == "closed" and e.get("result_r") is not None]
    m["react"] = round(float(np.mean([e["best_r"] >= 1.0 for e in closed])), 3) if closed else None
    return m


def rr_profile(entries: list[dict]) -> dict:
    rr = np.array([e["rr_next"] for e in entries if e.get("rr_next") is not None], dtype=float)
    n = len(entries)
    return {"n": n, "none": round(1 - len(rr) / n, 3) if n else None,
            "median": round(float(np.median(rr)), 2) if len(rr) else None,
            "ge15": round(float(np.mean(rr >= 1.5)), 3) if len(rr) else None,
            "ge3": round(float(np.mean(rr >= 3.0)), 3) if len(rr) else None}


def breakdown(entries: list[dict], split, months, factor: str) -> list[dict]:
    if factor == "touches":
        key = lambda e: "3+" if e["touches"] >= 3 else str(e["touches"])  # noqa: E731
    elif factor == "rr_next":
        def key(e):
            r = e.get("rr_next")
            if r is None:
                return "əks səviyyə yoxdur"
            return next(name for name, lo, hi in RR_BUCKETS if lo <= r < hi)
    elif factor == "direction":
        key = lambda e: e["direction"]  # noqa: E731
    else:
        key = lambda e: e.get(factor) or "—"  # noqa: E731
    groups: dict[str, list[dict]] = {}
    for e in entries:
        groups.setdefault(key(e), []).append(e)
    order = {"touches": ["1", "2", "3+"], "session": [b[0] for b in SESSION_BANDS],
             "rr_next": [b[0] for b in RR_BUCKETS] + ["əks səviyyə yoxdur"],
             "trend": ["trend üzrə", "trendə qarşı", "—"], "direction": ["ALIŞ", "SATIŞ"]}.get(factor, sorted(groups))
    return [{"value": v, **stats(groups[v], split, months)} for v in order if v in groups]


FACTORS = {"direction": "İstiqamət", "touches": "Səviyyədə swing sayı (toxunuş)",
           "trend": "D1 trendi (bağlanış EMA50-yə görə)", "session": "Sessiya (giriş saatı, UTC)",
           "rr_next": "Növbəti əks səviyyəyə qədər məsafə (R ilə)"}


def run_levels(cfg, raw: dict[str, pd.DataFrame], now: pd.Timestamp, seed: int = SEED) -> dict:
    started = time.monotonic()
    frames = load_frames(raw, now)
    m15 = frames["M15"]
    tracker = Tracker(m15)
    trend = trend_side(frames["D1"])
    rng = np.random.default_rng(seed)
    t0, t1 = m15.index[0], m15.index[-1]
    split = t0 + (t1 - t0) / 2
    months = round((t1 - t0) / pd.Timedelta(days=30.44), 1)
    out = {"generated_utc": iso(now), "study": "levels", "cost": instrument.COST,
           "period": {"from": iso(t0), "to": iso(t1), "split": iso(split), "months": months},
           "data": {tf: {"from": iso(df.index[0]), "to": iso(df.index[-1]), "bars": int(len(df))}
                    for tf, df in frames.items() if len(df)},
           "tfs": []}
    for tf in LEVEL_TFS:
        df = frames[tf]
        # Səviyyə tarixçəsi M15 dövründən əvvəl başlayır (H1/H4 üçün daha uzun data var).
        df = df[df.index >= t0 - TF_PERIOD[tf] * (SR_LOOKBACK + 50)]
        log.info("Səviyyələr: %s (%d bar)", tf, len(df))
        lv = build_levels(df, tf)
        sub = {**frames, tf: df}
        res = {"tf": tf, "methods": []}
        for method in METHODS:
            events = find_events(sub, tf, lv, method, trend)
            events = [e for e in events if e["t"] >= t0 + pd.Timedelta(days=1)]
            sims = simulate_events(events, tracker, MAX_HOURS[tf])
            main = sims["1.5R/3R"]
            ctrl = control(main, tracker, lv, MAX_HOURS[tf], rng)
            row = {"key": method.key, "name": method.name, "touches_seen": len(events),
                   "main": stats(main, split, months), "control": stats(ctrl, split, months),
                   "geometry": {g: stats(v, split, months) for g, v in sims.items()},
                   "rr": rr_profile(main),
                   "risk_atr": round(float(np.median([e["risk"] / e["atr"] for e in main])), 2) if main else None,
                   "risk_usd": round(float(np.median([e["risk"] for e in main])), 2) if main else None,
                   "factors": {f: breakdown(main, split, months, f) for f in FACTORS}}
            log.info("%s %s: %d toxunuş, %d ideya, xalis %s, nəzarət %s", tf, method.key, len(events),
                     row["main"]["n"], row["main"]["net"], row["control"]["net"])
            res["methods"].append(row)
        out["tfs"].append(res)
    log.info("Səviyyə araşdırması bitdi: %.0f san", time.monotonic() - started)
    return out


# ---------- hesabat ----------
def _f(x, nd=3):
    return "—" if x is None else f"{x:+.{nd}f}" if isinstance(x, float) else str(x)


def _p(x):
    return "—" if x is None else f"{100 * x:.0f}%"


def verdict(row: dict) -> str:
    m, c = row["main"], row["control"]
    if m["n"] < 40 or None in (m["net_a"], m["net_b"], c["net_a"], c["net_b"]):
        return "data azdır"
    pos = m["net_a"] > 0 and m["net_b"] > 0
    better = m["net_a"] - c["net_a"] >= 0.05 and m["net_b"] - c["net_b"] >= 0.05
    if pos and better:
        return "✓ A və B-də müsbət, nəzarətdən yaxşı"
    if better:
        return "nəzarətdən yaxşı, amma xərcdən sonra müsbət deyil"
    if pos:
        return "müsbət, amma təsadüfi girişdən fərqlənmir"
    return "üstünlük yoxdur"


def markdown_levels(res: dict) -> str:
    from goldbt.research import cost_text

    p = res["period"]
    lines = [f"# Dəstək/müqavimət səviyyələrində giriş ({res['generated_utc']})", "",
             f"Dövr: {p['from'][:10]} … {p['to'][:10]} ({p['months']} ay), A/B bölgüsü {p['split'][:10]}. "
             f"Xərc: hər ideyadan {cost_text(res['cost'])}. Nəticə M15 şamları ilə izlənir; eyni şamda stop və hədəf "
             "varsa stop sayılır. Hədəf 1.5R/3R: TP1-də yarısı bağlanır, stop girişə keçir (botun qaydası).", "",
             "Reaksiya: qiymət stopdan əvvəl ən azı 1R xeyrə gedib. Nəzarət: eyni istiqamət və risk, təsadüfi vaxtda "
             "giriş. Fərq = səviyyənin öz təsiri. Üstünlük sayılır: xalis R A-da və B-də müsbət, hər ikisində nəzarətdən "
             "ən azı 0.05R yaxşı.", "",
             "Data: " + ", ".join(f"{tf} {d['from'][:10]}…{d['to'][:10]} ({d['bars']})" for tf, d in res["data"].items()),
             "", "## Əsas nəticə (hədəf 1.5R/3R)", "",
             "| Səviyyə TF | Üsul | Toxunuş | İdeya | Ayda | Stop (ATR / $) | TP1 % | Reaksiya ≥1R | Orta R | Xalis R | "
             "A: n / xalis | B: n / xalis | Nəzarət A / B | Fərq A / B | Alış | Satış | Qərar |",
             "|" + "---|" * 17]
    for t in res["tfs"]:
        for r in t["methods"]:
            m, c = r["main"], r["control"]
            da = None if None in (m["net_a"], c["net_a"]) else m["net_a"] - c["net_a"]
            db = None if None in (m["net_b"], c["net_b"]) else m["net_b"] - c["net_b"]
            lines.append(
                f"| {t['tf']} | {r['name']} | {r['touches_seen']} | {m['n']} | {m['per_month']} | "
                f"{r['risk_atr'] if r['risk_atr'] is not None else '—'} / {r['risk_usd'] if r['risk_usd'] is not None else '—'} | "
                f"{_p(m['win'])} | {_p(m['react'])} | {_f(m['avg'])} | {_f(m['net'])} | {m['n_a']} / {_f(m['net_a'])} | "
                f"{m['n_b']} / {_f(m['net_b'])} | {_f(c['net_a'])} / {_f(c['net_b'])} | {_f(da)} / {_f(db)} | "
                f"{_f(m['long_net'])} | {_f(m['short_net'])} | {verdict(r)} |")
    lines += ["", "## Hədəflərin müqayisəsi (eyni girişlər)", "",
              "Növbəti səviyyə: bütün mövqe növbəti əks səviyyədə bağlanır; o, ən azı 1R uzaqda deyilsə ideya götürülmür.", "",
              "| Səviyyə TF | Üsul | Hədəf | İdeya | TP1 % | Xalis R | A | B | Cəmi xalis | Maks. geriləmə |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for t in res["tfs"]:
        for r in t["methods"]:
            for g, m in r["geometry"].items():
                lines.append(f"| {t['tf']} | {r['name']} | {g} | {m['n']} | {_p(m['win'])} | {_f(m['net'])} | "
                             f"{_f(m['net_a'])} | {_f(m['net_b'])} | {m['total']:+.1f} | {m['dd']:.1f} |")
    lines += ["", "## Növbəti əks səviyyəyə qədər məsafə (təbii RR)", "",
              "| Səviyyə TF | Üsul | İdeya | Median RR | ≥1.5R | ≥3R | Əks səviyyə yoxdur |", "|---|---|---|---|---|---|---|"]
    for t in res["tfs"]:
        for r in t["methods"]:
            q = r["rr"]
            lines.append(f"| {t['tf']} | {r['name']} | {q['n']} | {q['median'] if q['median'] is not None else '—'} | "
                         f"{_p(q['ge15'])} | {_p(q['ge3'])} | {_p(q['none'])} |")
    for f, title in FACTORS.items():
        lines += ["", f"## {title}", "",
                  "| Səviyyə TF | Üsul | Dəyər | İdeya | TP1 % | Reaksiya ≥1R | Xalis R | A: n / xalis | B: n / xalis |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for t in res["tfs"]:
            for r in t["methods"]:
                for b in r["factors"][f]:
                    lines.append(f"| {t['tf']} | {r['name']} | {b['value']} | {b['n']} | {_p(b['win'])} | "
                                 f"{_p(b['react'])} | {_f(b['net'])} | {b['n_a']} / {_f(b['net_a'])} | "
                                 f"{b['n_b']} / {_f(b['net_b'])} |")
    lines.append("")
    return "\n".join(lines)
