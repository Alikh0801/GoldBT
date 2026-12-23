import numpy as np
import pandas as pd
import pytest

from goldbt import research_entries as re_
from goldbt.journal import advance, event_text, iso, summarize
from goldbt.research import Point
from goldbt.technical.scoring import TFAnalysis
from goldbt.technical.setup import Setup

T0 = pd.Timestamp("2026-12-01T10:00Z")
P = {"tp1_r": 1.5, "tp2_r": 3.0}


def bars(rows, start=T0, freq="15min"):
    idx = pd.date_range(start, periods=len(rows), freq=freq)
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx, dtype=float)


def tfa(support=(), resistance=(), atr=10.0):
    lv = lambda xs: [{"price": p, "touches": t} for p, t in xs]  # noqa: E731
    return TFAnalysis("H1", True, score=-50, close=100.0, metrics={"atr": atr},
                      levels={"support": lv(support), "resistance": lv(resistance)})


def idea(direction="SATIŞ", sl=115.0):
    return Setup("intraday", "Intraday", "H1", direction, 100, 103, sl, 80, 60, 15, "Yüksək", 0.8)


def market(closes, high=None, low=None):
    c = np.asarray(closes, dtype=float)
    end = pd.date_range(end=T0, periods=len(c), freq="1h")
    return re_.Market(end, np.asarray(high if high is not None else c + 1.0), np.asarray(low if low is not None else c - 1.0), c)


def point(r, higher=None):
    return Point(T0, {"H1": r, **({"H4": higher} if higher else {})}, -50, 1.0, 100.0)


def rule(code):
    return next(r for r in re_.RULES if r.code == code)


def test_sell_just_above_support_is_filtered():
    pt = point(tfa(support=[(96, 1), (70, 2)], resistance=[(108, 2)]))  # dəstək 0.4 ATR aşağıda
    mk = market([100.0] * 40)
    assert re_.apply_rule(rule("filtrsiz"), idea(), pt, P, mk, 72)["entry"] == 100.0
    for code in ("F0.5", "F1", "F1.5"):
        assert re_.apply_rule(rule(code), idea(), pt, P, mk, 72) is None
    assert re_.apply_rule(rule("F1-güclü"), idea(), pt, P, mk, 72) is not None  # yaxın dəstək 1 toxunuşludur
    e = re_.apply_rule(rule("Qarışıq"), idea(), pt, P, mk, 72)  # ideya atılmır, müqavimətdən limit olur
    assert (e["status"], e["entry"], e["sl"], e["tp1"], e["tp2"]) == ("pending", 108.0, 118.0, 93.0, 78.0)


def test_higher_tf_support_counts():
    pt = point(tfa(support=[(80, 1)], resistance=[(108, 2)]), higher=tfa(support=[(95, 1)], atr=20))
    mk = market([100.0] * 40)
    assert re_.apply_rule(rule("F1"), idea(), pt, P, mk, 72) is not None
    assert re_.apply_rule(rule("F1-böyük"), idea(), pt, P, mk, 72) is None


def test_zone_entry_for_buy_is_at_support():
    pt = point(tfa(support=[(94, 3)], resistance=[(130, 1)]))
    e = re_.apply_rule(rule("Zona"), idea("ALIŞ", 85.0), pt, P, market([100.0] * 40), 72)
    assert (e["entry"], e["sl"], e["tp1"]) == (94.0, 84.0, 109.0)
    far = point(tfa(support=[(70, 3)], resistance=[(130, 1)]))
    assert re_.apply_rule(rule("Zona"), idea("ALIŞ", 85.0), far, P, market([100.0] * 40), 72) is None


def test_retest_needs_a_held_then_broken_zone():
    held = [115.0] * 30 + [104.0, 102.0, 100.0]          # 108 dəstək kimi saxlayıb, sonra 0.8 ATR aşağıda bağlanıb
    assert re_.flipped(np.array(held), 108.0, False, 10.0)
    assert not re_.flipped(np.array([100.0] * 33), 108.0, False, 10.0)                  # heç vaxt üstündə olmayıb
    assert not re_.flipped(np.array([115.0] * 30 + [107.0, 106.0, 105.0]), 108.0, False, 10.0)  # aydın qırılma yoxdur
    assert not re_.flipped(np.array([115.0] * 15 + [100.0] * 20), 108.0, False, 10.0)   # çoxdan qırılıb
    assert re_.flipped(np.array([85.0] * 30 + [97.0, 100.0]), 92.0, True, 10.0)         # alış: qırılmış müqavimət
    pt = point(tfa(resistance=[(108, 2)]))
    assert re_.apply_rule(rule("Geri test"), idea(), pt, P, market(held), 72)["entry"] == 108.0
    assert re_.apply_rule(rule("Geri test"), idea(), pt, P, market([100.0] * 33), 72) is None


def pending(direction="SATIŞ", entry=108.0, sl=118.0, tp1=93.0, tp2=78.0, valid=12):
    return {"id": "x", "horizon": "intraday", "horizon_name": "Intraday", "direction": direction, "opened": iso(T0), "checked": iso(T0),
            "expires": iso(T0), "max_hours": 72, "valid_until": iso(T0 + pd.Timedelta(hours=valid)), "entry": entry, "sl": sl,
            "tp1": tp1, "tp2": tp2, "risk": abs(entry - sl), "status": "pending", "outcome": None, "tp1_hit": False,
            "tp1_at": None, "closed_at": None, "exit": None, "result_r": None, "best_r": 0.0, "worst_r": 0.0}


Q = pd.Timedelta(minutes=15)


def test_pending_fills_then_plays_out():
    e = pending()
    ev = advance(e, bars([(100, 104, 99, 103), (103, 109, 90, 100), (100, 101, 92, 93), (93, 95, 77, 78)]), Q)
    # Giriş şamında TP1 (93) də görünür, amma sıra bilinmədiyi üçün orada sayılmır.
    assert ev == ["filled", "tp1", "tp2"] and e["result_r"] == 2.25
    assert e["filled_at"] == iso(T0 + Q) and e["expires"] == iso(T0 + Q + pd.Timedelta(hours=72))


@pytest.mark.parametrize("rows, outcome", [
    ([(100, 120, 99, 119)], "sl"),                         # eyni şamda giriş və stop: stop sayılır
    ([(100, 104, 92, 95), (95, 110, 94, 100)], "missed"),  # girişə çatmadan hədəf
    ([(100, 104, 96, 100)] * 60, "unfilled"),              # 12 saat gözləyib
])
def test_pending_other_outcomes(rows, outcome):
    e = pending()
    ev = advance(e, bars(rows), Q)
    assert ev[-1] == outcome and e["outcome"] == outcome and e["status"] == "closed"
    if outcome != "sl":
        assert e["result_r"] is None and "açılmadı" in event_text(e, outcome)
        assert summarize([e])["closed"] == 0  # nəticə sayılmır


def test_pending_buy_is_a_mirror():
    e = pending("ALIŞ", 92.0, 82.0, 107.0, 122.0)
    assert advance(e, bars([(100, 101, 96, 97), (97, 98, 91, 95), (95, 96, 81, 82)]), Q) == ["filled", "sl"]
