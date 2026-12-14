import numpy as np
import pandas as pd

from goldbt.technical import indicators as ind


def test_ema_matches_manual():
    s = pd.Series([1.0, 2, 3, 4, 5, 6])
    out = ind.ema(s, 3)
    alpha = 2 / 4
    manual = [1.0]
    for x in s[1:]:
        manual.append(alpha * x + (1 - alpha) * manual[-1])
    assert np.isnan(out.iloc[0]) and np.isnan(out.iloc[1])  # min_periods
    assert np.allclose(out.iloc[2:], manual[2:])


def test_rsi_extremes():
    up = pd.Series(np.arange(1, 60, dtype=float))
    down = up[::-1].reset_index(drop=True)
    assert ind.rsi(up).iloc[-1] == 100
    assert ind.rsi(down).iloc[-1] < 1


def test_atr_constant_range():
    n = 50
    df = pd.DataFrame({"open": [10.0] * n, "high": [11.0] * n, "low": [9.0] * n, "close": [10.0] * n})
    assert abs(ind.atr(df, 14).iloc[-1] - 2.0) < 1e-9


def test_trend_indicators_agree(uptrend, downtrend):
    for df, sign in ((uptrend, 1), (downtrend, -1)):
        st = ind.supertrend(df)
        assert st["dir"].iloc[-1] == sign
        d = ind.adx(df)
        assert d["adx"].iloc[-1] > 25
        assert np.sign(d["plus_di"].iloc[-1] - d["minus_di"].iloc[-1]) == sign
        assert np.sign(ind.macd(df["close"])["macd"].iloc[-1]) == sign
        ich = ind.ichimoku(df)
        cloud_top = max(ich["span_a"].iloc[-1], ich["span_b"].iloc[-1])
        cloud_bot = min(ich["span_a"].iloc[-1], ich["span_b"].iloc[-1])
        c = df["close"].iloc[-1]
        assert (c > cloud_top) if sign > 0 else (c < cloud_bot)


def test_bollinger_symmetric(uptrend):
    bb = ind.bollinger(uptrend["close"])
    assert np.allclose((bb["upper"] - bb["mid"]).dropna(), (bb["mid"] - bb["lower"]).dropna())


def test_classic_pivots():
    p = ind.classic_pivots(pd.Series({"high": 110.0, "low": 90.0, "close": 100.0}))
    assert p["P"] == 100 and p["R1"] == 110 and p["S1"] == 90 and p["R2"] == 120 and p["S2"] == 80
