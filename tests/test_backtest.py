import math

import pandas as pd

from goldbt.backtest import calibration, is_stale, rolling, run_backtest
from goldbt.config import load_config
from goldbt.data.candles import synthetic_raw
from tests.conftest import make_trend


def test_rolling_uses_only_past_data():
    df = make_trend(n=320, slope=1.0)
    roll = rolling(df, "H1", window=120, warmup=100)
    first = roll.index[0]
    assert first == df.index[99] + pd.Timedelta(hours=1)  # bağlanma vaxtı
    # sonrakı barları dəyişmək əvvəlki analizə təsir etməməlidir
    df2 = df.copy()
    df2.iloc[150:, :] *= 1.5
    roll2 = rolling(df2, "H1", window=120, warmup=100)
    assert roll.iloc[10].score == roll2.iloc[10].score


def test_calibration_buckets_and_summary():
    df = make_trend(n=260, slope=1.0)
    roll = rolling(df, "H1", window=150, warmup=120)
    c = calibration(roll, df, "H1", [(4, "4 saat"), (24, "1 gün")])
    labels = [r["label"] for r in c["rows"]]
    assert labels == ["Güclü satış", "Satış", "Neytral", "Alış", "Güclü alış", "Hamısı"]
    assert c["rows"][-1]["n"] == sum(r["n"] for r in c["rows"][:-1]) == len(roll)
    # düz yüksəliş trendində alış balı üstünlük təşkil edir və qiymət qalxır
    assert c["rows"][4]["n"] > 0 and c["summary"]["buy_up"] > 0.9
    assert all(v is None or 0 <= v <= 1 for r in c["rows"] for v in r["up"])


def test_run_backtest_small_synthetic():
    cfg = load_config()
    now = pd.Timestamp("2026-12-11 20:00", tz="UTC")
    cfg.fetch = {"15min": 700, "1h": 700, "1day": 2500}
    raw = synthetic_raw(cfg, now)
    out = run_backtest(cfg, raw, now, window=150, warmup=120)
    assert {c["tf"] for c in out["calibration"]} == {"H1", "H4", "D1"}
    names = [s["key"] for s in out["simulation"]]
    assert "intraday" in names and "position" in names
    for s in out["simulation"]:
        st = s["stats"]
        assert st["closed"] == st["wins"] + (st["closed"] - st["wins"])
        if st["closed"]:
            assert -1.0 <= st["avg_r"] <= 3.0 and math.isfinite(st["total_r"])
            assert sum(st["outcomes"].values()) == st["closed"]


def test_is_stale():
    now = pd.Timestamp("2026-12-14 08:00", tz="UTC")
    assert is_stale(None, now, 7)
    assert not is_stale({"generated_utc": "2026-12-10T08:00:00Z"}, now, 7)
    assert is_stale({"generated_utc": "2026-12-01T08:00:00Z"}, now, 7)
    assert is_stale({"generated_utc": "2026-12-14T07:00:00Z"}, now, 0)
