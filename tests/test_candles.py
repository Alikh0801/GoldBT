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
