import numpy as np
import pandas as pd

from goldbt.technical import structure as st


def zigzag(points, bars_per_leg=6):
    closes = []
    for a, b in zip(points[:-1], points[1:]):
        closes.extend(np.linspace(a, b, bars_per_leg, endpoint=False))
    closes.append(points[-1])
    closes = np.array(closes, dtype=float)
    idx = pd.date_range("2026-01-01", periods=len(closes), freq="1h", tz="UTC")
    return pd.DataFrame({"open": closes, "high": closes + 0.1, "low": closes - 0.1, "close": closes}, index=idx)


def test_swings_and_uptrend_structure():
    df = zigzag([100, 110, 104, 116, 108, 122, 115, 119])
    swings = st.find_swings(df, k=2)
    highs = [s.price for s in swings if s.kind == "H"]
    lows = [s.price for s in swings if s.kind == "L"]
    assert highs[:3] == [110.1, 116.1, 122.1]
    assert lows[:2] == [103.9, 107.9]
    ms = st.market_structure(df, swings)
    assert ms["pattern"] == "HH/HL" and ms["score"] == 1.0


def test_downtrend_structure_and_bos():
    df = zigzag([130, 120, 126, 114, 121, 108, 116, 100])
    swings = st.find_swings(df, k=2)
    ms = st.market_structure(df, swings)
    assert ms["score"] == -1.0
    assert ms["bos"] == "aşağı"  # son bağlanış son swing low-dan aşağıdır


def test_sr_levels_cluster():
    swings = [st.Swing(1, 100.0, "L"), st.Swing(5, 100.3, "L"), st.Swing(9, 110.0, "H"), st.Swing(12, 120.0, "H")]
    lv = st.sr_levels(swings, price=105.0, atr_value=1.0)
    assert lv["support"][0]["touches"] == 2
    assert abs(lv["support"][0]["price"] - 100.15) < 1e-6
    assert [x["price"] for x in lv["resistance"]] == [110.0, 120.0]


def test_fibonacci_up_leg():
    swings = [st.Swing(0, 100.0, "L"), st.Swing(10, 200.0, "H")]
    fib = st.fibonacci(swings, price=150.0)
    assert fib["levels"]["0.500"] == 150.0
    assert fib["depth"] == 0.5


def test_bearish_divergence():
    df = zigzag([100, 110, 104, 112, 108])
    swings = st.find_swings(df, k=2)
    rsi = pd.Series(50.0, index=df.index)
    sh = [s for s in swings if s.kind == "H"]
    rsi.iloc[sh[-2].pos] = 75
    rsi.iloc[sh[-1].pos] = 65
    div = st.rsi_divergence(df, rsi, swings, recent_bars=20)
    assert div["type"] == "bearish"


def test_sr_levels_do_not_chain():
    # 100..110 hər 1 vahiddən bir swing: zəncirvari birləşmə olsaydı, hamısı bir zona olardı.
    swings = [st.Swing(i, 100.0 + i, "H") for i in range(11)]
    lv = st.sr_levels(swings, price=99.0, atr_value=2.0, max_levels=10)
    assert len(lv["resistance"]) >= 5
    assert lv["resistance"][0]["price"] < 101.5
