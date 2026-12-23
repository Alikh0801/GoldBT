"""İdeya jurnalı: botun verdiyi hər ideyanı qeyd edir və sonrakı şamlarla nəticəsini izləyir.

Hesab qaydası (sadə və hamı üçün eyni):
- Giriş ideyanın verildiyi andakı qiymətdir (giriş zonası bu qiyməti əhatə edir).
- TP1-dən əvvəl SL: −1R (R = giriş ilə SL arasındakı məsafə).
- TP1 alınanda mövqenin yarısı bağlanır, stop girişə çəkilir.
  Sonra TP2: yarısı TP1-də, yarısı TP2-də. Qiymət girişə qayıdarsa: yalnız TP1-in yarısı.
- Eyni şamda həm SL, həm TP1 olarsa SL sayılır (ehtiyatlı fərziyyə).
- Vaxt bitəndə açıq hissə o andakı qiymətlə bağlanır.
Səviyyələr ideya ilk göründüyü andakı kimi saxlanır; sonrakı saatlarda yenidən hesablanan
səviyyələr jurnala təsir etmir.

Gözləyən ideya (status: pending) — giriş cari qiymətdə yox, dəstək/müqavimət zonasındadır (limit order):
- qiymət girişə çatanda açılır (open); giriş şamının özündə yalnız stop yoxlanılır, çünki şamın içində
  hansının əvvəl baş verdiyi bilinmir;
- girişə çatmamış TP1-ə gedərsə (missed) və ya vaxtı keçərsə (unfilled) nəticəsiz bağlanır: R hesablanmır.
"""

from __future__ import annotations

import math
from collections import Counter

import pandas as pd

from goldbt.data.candles import TF_PERIOD
from goldbt.instrument import fmt, px

MAX_HOURS = {"scalp": 24, "intraday": 72, "swing": 240, "position": 960}
JOURNAL_LIMIT = 300
TRACK_TFS = ("M1", "M5", "M15", "H1", "H4", "D1")
OUTCOME_TEXT = {
    "tp2": "TP2-yə çatdı",
    "be": "TP1-dən sonra girişə qayıtdı",
    "sl": "stop oldu",
    "expired": "vaxtı bitdi",
    "missed": "girişə çatmadan hədəfə getdi",
    "unfilled": "girişə çatmadı, vaxtı keçdi",
}
NO_ENTRY = ("missed", "unfilled")  # giriş olmayıb: nəticə R ilə hesablanmır


def iso(ts: pd.Timestamp) -> str:
    return pd.Timestamp(ts).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def ts(value: str) -> pd.Timestamp:
    t = pd.Timestamp(value)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def entry_key(e: dict) -> str:
    return f"{e['horizon']}:{e['direction']}"


def new_entry(setup, opened: pd.Timestamp, price: float, max_hours: float) -> dict:
    entry = px(float(price))
    return {
        "id": f"{setup.horizon_key}:{setup.direction}:{opened.strftime('%Y%m%dT%H%M')}",
        "horizon": setup.horizon_key,
        "horizon_name": setup.horizon_name,
        "tf": setup.tf,
        "direction": setup.direction,
        "confidence": setup.confidence,
        "opened": iso(opened),
        "expires": iso(opened + pd.Timedelta(hours=float(max_hours))),
        "checked": iso(opened),
        "entry": entry,
        "sl": setup.stop_loss,
        "tp1": setup.tp1,
        "tp2": setup.tp2,
        "risk": px(abs(entry - setup.stop_loss)),
        "status": "open",       # open -> tp1 (yarısı bağlanıb) -> closed
        "outcome": None,        # tp2 | be | sl | expired
        "tp1_hit": False,
        "tp1_at": None,
        "closed_at": None,
        "exit": None,
        "result_r": None,
        "best_r": 0.0,          # ən yaxşı və ən pis an, R ilə
        "worst_r": 0.0,
        "warned": getattr(setup, "paused_until", None) is not None,  # stopdan sonrakı fasilədə verilib
    }


def _move_r(e: dict, price: float) -> float:
    sign = 1.0 if e["direction"] == "ALIŞ" else -1.0
    return sign * (price - e["entry"]) / e["risk"]


def result_r(e: dict, exit_price: float) -> float:
    """Yuxarıdakı qaydaya görə nəticə (R ilə)."""
    move = _move_r(e, exit_price)
    if e["tp1_hit"]:
        return 0.5 * _move_r(e, e["tp1"]) + 0.5 * move
    return move


def _close(e: dict, outcome: str, when: pd.Timestamp, exit_price: float) -> None:
    e.update(status="closed", outcome=outcome, closed_at=iso(when), exit=px(float(exit_price)),
             result_r=round(result_r(e, exit_price), 2))


def _cancel(e: dict, outcome: str, when: pd.Timestamp) -> None:
    e.update(status="closed", outcome=outcome, closed_at=iso(when))


def advance(e: dict, bars: pd.DataFrame, period) -> list[str]:
    """Bağlanmış şamlarla ideyanı irəli aparır. bars: indeks = barın açılış vaxtı.
    Qayıdır: baş vermiş hadisələr (filled, missed, unfilled, tp1, tp2, be, sl, expired)."""
    if e["status"] == "closed" or bars is None or bars.empty or not e.get("risk"):
        return []
    events: list[str] = []
    long = e["direction"] == "ALIŞ"
    expires = ts(e["expires"])
    sub = bars[bars.index >= ts(e["checked"])]
    for t, o, hi, lo in zip(sub.index, sub["open"], sub["high"], sub["low"]):
        if e["status"] == "pending":
            e["checked"] = iso(t + period)
            if t >= ts(e["valid_until"]):
                _cancel(e, "unfilled", t)
                events.append("unfilled")
                break
            if (lo > e["entry"]) if long else (hi < e["entry"]):  # girişə hələ toxunmayıb
                if (hi >= e["tp1"]) if long else (lo <= e["tp1"]):
                    _cancel(e, "missed", t)
                    events.append("missed")
                    break
                continue
            expires = t + pd.Timedelta(hours=float(e["max_hours"]))
            e.update(status="open", filled_at=iso(t), expires=iso(expires))
            events.append("filled")
            adv = (lo - e["entry"]) / e["risk"] if long else (e["entry"] - hi) / e["risk"]
            e["worst_r"] = round(min(e["worst_r"], adv), 2)
            if (lo <= e["sl"]) if long else (hi >= e["sl"]):
                _close(e, "sl", t, e["sl"])
                events.append("sl")
                break
            continue
        if t >= expires:
            _close(e, "expired", t, o)
            events.append("expired")
            break
        fav = (hi - e["entry"]) / e["risk"] if long else (e["entry"] - lo) / e["risk"]
        adv = (lo - e["entry"]) / e["risk"] if long else (e["entry"] - hi) / e["risk"]
        e["best_r"] = round(max(e["best_r"], fav), 2)
        e["worst_r"] = round(min(e["worst_r"], adv), 2)
        e["checked"] = iso(t + period)
        hit = (lambda level: hi >= level) if long else (lambda level: lo <= level)
        back = (lambda level: lo <= level) if long else (lambda level: hi >= level)
        if e["status"] == "open":
            if back(e["sl"]):
                _close(e, "sl", t, e["sl"])
                events.append("sl")
                break
            if hit(e["tp1"]):
                e.update(status="tp1", tp1_hit=True, tp1_at=iso(t))
                events.append("tp1")
                if hit(e["tp2"]):
                    _close(e, "tp2", t, e["tp2"])
                    events.append("tp2")
                    break
        elif e["status"] == "tp1":
            if back(e["entry"]):
                _close(e, "be", t, e["entry"])
                events.append("be")
                break
            if hit(e["tp2"]):
                _close(e, "tp2", t, e["tp2"])
                events.append("tp2")
                break
    return events


def pick_bars(frames: dict[str, pd.DataFrame], since: pd.Timestamp):
    """`since` anından bəri datanı əhatə edən ən kiçik taymfreym."""
    fallback = None
    for tf in TRACK_TFS:
        df = frames.get(tf)
        if df is None or df.empty:
            continue
        if df.index[0] <= since:
            return df, TF_PERIOD[tf]
        fallback = fallback or (df, TF_PERIOD[tf])
    return fallback if fallback else (None, None)


def event_text(e: dict, event: str) -> str:
    head = f"{e['horizon_name']} {e['direction']} ideyası"
    if event == "tp1":
        return f"{head} TP1-ə çatdı ({fmt(e['tp1'])}), yarısı bağlanır, stop girişə çəkilir"
    if event == "filled":
        return f"{head}: qiymət giriş zonasına çatdı ({fmt(e['entry'])})"
    if event in NO_ENTRY:
        return f"{head} açılmadı: {OUTCOME_TEXT[event]}"
    return f"{head} {OUTCOME_TEXT[event]}: nəticə {e['result_r']:+.2f}R"


def update_journal(journal: list[dict], frames: dict[str, pd.DataFrame], setups, now: pd.Timestamp,
                   price: float, max_hours: dict | None = None, record: bool = True,
                   limit: int = JOURNAL_LIMIT) -> tuple[list[dict], list[str]]:
    """Açıq ideyaları yeni şamlarla yoxlayır, yeni ideyaları jurnala əlavə edir."""
    hours = {**MAX_HOURS, **(max_hours or {})}
    entries = [dict(e) for e in journal if isinstance(e, dict) and e.get("id") and e.get("risk")]
    texts: list[str] = []
    for e in entries:
        if e["status"] == "closed":
            continue
        bars, period = pick_bars(frames, ts(e["checked"]))
        for ev in advance(e, bars, period):
            texts.append(event_text(e, ev))
    if record and math.isfinite(price):
        open_keys = {entry_key(e) for e in entries if e["status"] != "closed"}
        for s in setups:
            if f"{s.horizon_key}:{s.direction}" in open_keys:
                continue
            entries.append(new_entry(s, now, price, hours.get(s.horizon_key, 72)))
    return entries[-limit:], texts


def paused_keys(entries: list[dict], now: pd.Timestamp, pauses: dict[str, pd.Timedelta]) -> dict[str, pd.Timestamp]:
    """Stopdan sonrakı fasilə: "üslub:istiqamət" -> fasilənin bitdiyi an (yalnız hələ bitməyənlər)."""
    out: dict[str, pd.Timestamp] = {}
    for e in entries:
        pause = pauses.get(e.get("horizon"))
        if not pause or e.get("status") != "closed" or e.get("outcome") != "sl" or not e.get("closed_at"):
            continue
        until = ts(e["closed_at"]) + pause
        key = entry_key(e)
        if until > now and (key not in out or until > out[key]):
            out[key] = until
    return out


def summarize(entries: list[dict]) -> dict:
    closed = [e for e in entries if e.get("status") == "closed" and e.get("result_r") is not None]
    n = len(closed)
    wins = sum(1 for e in closed if e.get("tp1_hit"))
    total = round(sum(e["result_r"] for e in closed), 2)
    return {
        "closed": n,
        "open": sum(1 for e in entries if e.get("status") in ("open", "tp1")),
        "wins": wins,
        "win_rate": round(wins / n, 3) if n else None,
        "avg_r": round(total / n, 2) if n else None,
        "total_r": total,
        "outcomes": dict(Counter(e["outcome"] for e in closed)),
    }


def stats(entries: list[dict], horizons: list[tuple[str, str]]) -> dict:
    """horizons: [(key, ad)] — ardıcıllıq üçün."""
    return {
        "all": summarize(entries),
        "by_horizon": [{"key": k, "name": name, **summarize([e for e in entries if e.get("horizon") == k])}
                       for k, name in horizons],
    }
