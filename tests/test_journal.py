import pandas as pd
import pytest

from goldbt.journal import advance, new_entry, pick_bars, result_r, stats, update_journal
from goldbt.technical.setup import Setup

T0 = pd.Timestamp("2026-12-14 10:00", tz="UTC")
M15 = pd.Timedelta(minutes=15)


def _setup(direction="ALIŞ", key="intraday"):
    if direction == "ALIŞ":
        sl, tp1, tp2 = 1990.0, 2015.0, 2030.0
    else:
        sl, tp1, tp2 = 2010.0, 1985.0, 1970.0
    return Setup(horizon_key=key, horizon_name="Intraday", tf="H1", direction=direction,
                 entry_low=1997.0, entry_high=2000.0, stop_loss=sl, tp1=tp1, tp2=tp2, risk=10.0,
                 confidence="Orta", confidence_value=0.6)


def _bars(rows, start=T0, freq="15min"):
    """rows: [(high, low)] — open/close ortada."""
    idx = pd.date_range(start, periods=len(rows), freq=freq, tz="UTC")
    return pd.DataFrame({"open": [(h + l) / 2 for h, l in rows], "high": [h for h, _ in rows],
                         "low": [l for _, l in rows], "close": [(h + l) / 2 for h, l in rows]}, index=idx)


def test_stop_before_tp1_is_minus_one():
    e = new_entry(_setup(), T0, 2000.0, 72)
    assert e["risk"] == 10.0
    ev = advance(e, _bars([(2005, 1996), (2002, 1989)]), M15)
    assert ev == ["sl"] and e["outcome"] == "sl" and e["result_r"] == -1.0
    assert e["closed_at"] == "2026-12-14T10:15:00Z" and e["worst_r"] <= -1.0


def test_tp1_then_tp2_and_breakeven():
    e = new_entry(_setup(), T0, 2000.0, 72)
    assert advance(e, _bars([(2016, 1999)]), M15) == ["tp1"]
    assert e["status"] == "tp1" and e["tp1_hit"]
    # sonrakı çağırış yalnız yeni barları oxuyur
    assert advance(e, _bars([(2031, 2010)], start=T0 + M15), M15) == ["tp2"]
    assert e["result_r"] == pytest.approx(0.5 * 1.5 + 0.5 * 3.0)

    e = new_entry(_setup(), T0, 2000.0, 72)
    assert advance(e, _bars([(2016, 2001), (2012, 1999.5)]), M15) == ["tp1", "be"]
    assert e["outcome"] == "be" and e["result_r"] == pytest.approx(0.75)


def test_same_bar_stop_and_tp1_counts_as_stop():
    e = new_entry(_setup("SATIŞ"), T0, 2000.0, 72)
    assert advance(e, _bars([(2011, 1984)]), M15) == ["sl"]
    assert e["result_r"] == -1.0


def test_expiry_closes_at_bar_open():
    e = new_entry(_setup("SATIŞ"), T0, 2000.0, 1)  # 1 saat
    ev = advance(e, _bars([(2003, 1997)] * 6), M15)
    assert ev == ["expired"] and e["closed_at"] == "2026-12-14T11:00:00Z"
    assert e["result_r"] == pytest.approx(0.0)
    assert result_r({**e, "tp1_hit": False}, 1995.0) == pytest.approx(0.5)


def test_bars_before_open_are_ignored():
    e = new_entry(_setup(), T0 + pd.Timedelta(minutes=7), 2000.0, 72)
    # 10:00 barı ideyadan əvvəl açılıb, onun dibi stopu keçsə də sayılmır
    assert advance(e, _bars([(2001, 1985), (2004, 1998)]), M15) == []
    assert e["status"] == "open" and e["checked"] == "2026-12-14T10:30:00Z"


def test_pick_bars_prefers_finest_covering_frame():
    frames = {"M1": _bars([(1, 0)] * 10, start=T0, freq="1min"), "H1": _bars([(1, 0)] * 10, start=T0 - pd.Timedelta(hours=5), freq="1h")}
    df, period = pick_bars(frames, T0 + pd.Timedelta(minutes=3))
    assert period == pd.Timedelta(minutes=1) and df is frames["M1"]
    df, period = pick_bars(frames, T0 - pd.Timedelta(hours=2))
    assert period == pd.Timedelta(hours=1)


def test_update_journal_opens_once_tracks_and_reports():
    s = _setup()
    journal, texts = update_journal([], {}, [s], T0, 2000.0)
    assert len(journal) == 1 and texts == []
    # eyni ideya hələ açıqdır: təkrar yazılmır
    frames = {"M15": _bars([(2016, 1999)], start=T0)}
    journal, texts = update_journal(journal, frames, [s], T0 + pd.Timedelta(hours=1), 2010.0)
    assert len(journal) == 1 and journal[0]["status"] == "tp1"
    assert "TP1-ə çatdı" in texts[0]
    # bağlanandan sonra eyni ideya yenidən görünsə, yeni qeyd açılır
    frames = {"M15": _bars([(2031, 2010)], start=T0 + M15)}
    journal, texts = update_journal(journal, frames, [s], T0 + pd.Timedelta(hours=2), 2025.0)
    assert [e["status"] for e in journal] == ["closed", "open"]
    assert "TP2-yə çatdı" in texts[0] and "+2.25R" in texts[0]
    # record=False: yalnız izləmə, yeni qeyd yoxdur
    journal2, _ = update_journal(journal, {}, [_setup("SATIŞ")], T0 + pd.Timedelta(hours=3), 2025.0, record=False)
    assert len(journal2) == 2

    st = stats(journal, [("intraday", "Intraday"), ("swing", "Swing")])
    assert st["all"]["closed"] == 1 and st["all"]["open"] == 1 and st["all"]["win_rate"] == 1.0
    assert st["all"]["avg_r"] == 2.25 and st["by_horizon"][1]["closed"] == 0


def test_paused_keys_after_stop_only():
    from goldbt.journal import paused_keys

    now = pd.Timestamp("2026-12-14 12:00", tz="UTC")
    base = {"status": "closed", "direction": "SATIŞ"}
    entries = [
        {**base, "horizon": "swing", "outcome": "sl", "closed_at": "2026-12-14T02:00:00Z"},
        {**base, "horizon": "swing", "outcome": "tp2", "closed_at": "2026-12-14T03:00:00Z", "direction": "ALIŞ"},
        {**base, "horizon": "intraday", "outcome": "sl", "closed_at": "2026-12-14T02:00:00Z"},   # fasilə bitib
        {**base, "horizon": "position", "outcome": "sl", "closed_at": "2026-12-14T11:00:00Z"},   # fasiləsiz üslub
        {"status": "open", "horizon": "swing", "direction": "ALIŞ", "outcome": None, "closed_at": None},
    ]
    pauses = {"swing": pd.Timedelta(hours=24), "intraday": pd.Timedelta(hours=6)}
    got = paused_keys(entries, now, pauses)
    assert got == {"swing:SATIŞ": pd.Timestamp("2026-12-15 02:00", tz="UTC")}


def test_entry_marks_idea_given_during_pause():
    """cooldown_mode: warn — stopdan sonrakı fasilədə verilən ideya jurnalda "warned" kimi qeyd olunur."""
    assert new_entry(_setup(), T0, 2000.0, 72)["warned"] is False
    s = _setup()
    s.paused_until = T0 + pd.Timedelta(hours=6)
    assert new_entry(s, T0, 2000.0, 72)["warned"] is True
