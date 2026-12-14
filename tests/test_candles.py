import pandas as pd

from goldbt.config import load_config
from goldbt.data.candles import build_timeframes, drop_incomplete, resample_ohlc, synthetic_raw


def test_resample_h4():
    idx = pd.date_range("2026-01-05 00:00", periods=8, freq="1h", tz="UTC")
    df = pd.DataFrame({"open": range(8), "high": [x + 10 for x in range(8)],
                       "low": [x - 10 for x in range(8)], "close": [x + 0.5 for x in range(8)]}, index=idx, dtype=float)
    h4 = resample_ohlc(df, "H4")
    assert list(h4.index.hour) == [0, 4]
    first = h4.iloc[0]
    assert (first["open"], first["high"], first["low"], first["close"]) == (0, 13, -10, 3.5)


def test_weekly_includes_sunday_open():
    idx = pd.to_datetime(["2026-01-04", "2026-01-05", "2026-01-09", "2026-01-11"], utc=True)  # Bazar, B.e., Cümə, Bazar
    df = pd.DataFrame({"open": [1.0, 2, 3, 4], "high": [5.0, 6, 7, 8], "low": [0.0, 1, 2, 3], "close": [1.5, 2.5, 3.5, 4.5]}, index=idx)
    w = resample_ohlc(df, "W1")
    assert len(w) == 2
    assert w.iloc[0]["open"] == 1.0 and w.iloc[0]["close"] == 3.5


def test_drop_incomplete():
    idx = pd.date_range("2026-01-05 00:00", periods=3, freq="1h", tz="UTC")
    df = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0}, index=idx)
    assert len(drop_incomplete(df, "H1", pd.Timestamp("2026-01-05 02:30", tz="UTC"))) == 2
    assert len(drop_incomplete(df, "H1", pd.Timestamp("2026-01-05 03:00", tz="UTC"))) == 3


def test_build_all_timeframes():
    cfg = load_config()
    now = pd.Timestamp("2026-12-14 10:07", tz="UTC")
    frames = build_timeframes(synthetic_raw(cfg, now), cfg, now)
    assert set(frames) == set(cfg.timeframes)
    for tf, df in frames.items():
        assert len(df) > 60, tf
        assert (df["high"] >= df[["open", "close"]].max(axis=1) - 1e-9).all()


def test_sunday_daily_bar_merges_into_monday():
    from goldbt.data.candles import merge_weekend_daily

    idx = pd.to_datetime(["2026-12-11", "2026-12-13", "2026-12-14"], utc=True)  # Cümə, Bazar, B.e.
    df = pd.DataFrame({"open": [10.0, 20, 21], "high": [12.0, 22, 30], "low": [9.0, 19, 18], "close": [11.0, 21, 25]}, index=idx)
    out = merge_weekend_daily(df)
    assert [d.day for d in out.index] == [11, 14]
    mon = out.iloc[1]
    assert (mon["open"], mon["high"], mon["low"], mon["close"]) == (20, 30, 18, 25)


# ---------- həftə sonu: bazar bağlı olan barlar ----------
from goldbt.analysis import run_analysis  # noqa: E402
from goldbt.data.candles import TF_PERIOD, drop_closed, market_closed  # noqa: E402


def _closed(ts: str, period: str) -> bool:
    return bool(market_closed(pd.DatetimeIndex([pd.Timestamp(ts)]), pd.Timedelta(period))[0])


def test_market_closed_winter_and_summer():
    # Qış (EST): bağlanış cümə 22:00 UTC, açılış bazar 23:00 UTC.
    assert not _closed("2026-12-11 21:00Z", "1h")
    assert _closed("2026-12-11 22:00Z", "1h")
    assert _closed("2026-12-12 12:00Z", "1h")
    assert _closed("2026-12-13 22:45Z", "15min")
    assert not _closed("2026-12-13 23:00Z", "15min")
    # Yay (EDT): bağlanış cümə 21:00 UTC, açılış bazar 22:00 UTC.
    assert _closed("2026-07-10 21:00Z", "1h")
    assert not _closed("2026-07-12 22:00Z", "1h")
    # Açılışı tutan H4 şamı qalır, iş günləri heç vaxt atılmır.
    assert not _closed("2026-12-13 20:00Z", "4h")
    assert _closed("2026-12-13 16:00Z", "4h")
    assert not _closed("2026-12-16 22:00Z", "1h")


def test_drop_closed_removes_weekend_and_saturday_daily():
    idx = pd.date_range("2026-12-11 20:00", "2026-12-14 02:00", freq="1h", tz="UTC")
    df = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0}, index=idx)
    days = pd.date_range("2026-12-10", "2026-12-14", freq="1D", tz="UTC")
    d1 = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0}, index=days)
    out = drop_closed({"1h": df, "1day": d1})
    kept = out["1h"].index
    assert list(kept[:2]) == [pd.Timestamp("2026-12-11 20:00Z"), pd.Timestamp("2026-12-11 21:00Z")]
    assert kept[2] == pd.Timestamp("2026-12-13 23:00Z")  # bazar axşamı açılış
    assert len(kept) == 2 + 4  # cümə 20–21, bazar 23 – bazar ertəsi 02
    # D1: şənbə atılır, bazar (axşamkı sessiya) qalır və sonra bazar ertəsinə birləşir.
    assert pd.Timestamp("2026-12-12", tz="UTC") not in out["1day"].index
    assert pd.Timestamp("2026-12-13", tz="UTC") in out["1day"].index


def test_weekend_analysis_market_closed_and_monday_has_enough_bars():
    cfg = load_config()
    sat = run_analysis(cfg, now=pd.Timestamp("2026-12-12 15:00Z"), offline=True, fundamentals=False)
    assert not sat.market_open  # şənbə: canlı qiymət sorğusu getmir
    assert sat.raw["1min"].index[-1] < pd.Timestamp("2026-12-11 22:00Z")
    mon = run_analysis(cfg, now=pd.Timestamp("2026-12-14 00:30Z"), offline=True, fundamentals=False)
    assert mon.market_open
    for tf in ("M1", "M5", "M15", "H1", "H4"):
        f = mon.frames[tf]
        assert not market_closed(f.index, TF_PERIOD[tf]).any(), tf
        assert mon.results[tf].ok, f"{tf}: bazar ertəsi səhər bar azdır ({len(f)})"
