import numpy as np
import pandas as pd
import pytest

from goldbt import research_levels as rl
from goldbt.config import load_config
from goldbt.research import markdown
from goldbt.technical import indicators as ind
from goldbt.technical.scoring import SR_LOOKBACK
from goldbt.technical.structure import cluster_levels, find_swings

NOW = pd.Timestamp("2026-12-19 12:00", tz="UTC")


def rw_raw(n: int = 2600, seed: int = 3, vol: float = 0.0012) -> dict[str, pd.DataFrame]:
    """Bir-biri ilə uyğun təsadüfi gəzinti: H1 və D1 M15-dən yığılır (real data kimi)."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range(end=pd.Timestamp("2026-12-18 21:00", tz="UTC"), periods=n, freq="15min")
    rets = rng.normal(0, vol, n)
    close = 2600 * np.exp(np.cumsum(rets) - rets.sum())
    open_ = np.concatenate([[close[0]], close[:-1]])
    sp = np.abs(rng.normal(0, vol, n)) * close
    m15 = pd.DataFrame({"open": open_, "high": np.maximum(open_, close) + sp * 0.6,
                        "low": np.minimum(open_, close) - sp * 0.6, "close": close}, index=idx)
    agg = {"open": "first", "high": "max", "low": "min", "close": "last"}
    return {"15min": m15, "1h": m15.resample("1h").agg(agg).dropna(), "1day": m15.resample("1D").agg(agg).dropna()}


@pytest.fixture(scope="module")
def frames():
    from goldbt.backtest import load_frames

    return load_frames(rw_raw(), NOW)


def test_levels_use_only_closed_bars(frames):
    df = frames["H1"]
    lv = rl.build_levels(df, "H1")
    for i in (40, 150, 333, len(df) - 1):
        part = df.iloc[: i + 1]
        swings = [s for s in find_swings(part, rl.SWING_K) if s.pos >= len(part) - SR_LOOKBACK]
        want = cluster_levels([s.price for s in swings], float(ind.atr(part).iloc[-1]))
        assert np.allclose(lv.prices[i], [p for p, _ in want])
        assert list(lv.touches[i]) == [n for _, n in want]
    # Səviyyə seti bar bağlananda yaranır: bağlanışdan əvvəlki an əvvəlki seti görür.
    t = lv.ends[200]
    assert lv.at(t) == 200 and lv.at(t - pd.Timedelta(seconds=1)) == 199


def test_nearest_picks_level_on_the_right_side():
    levels = np.array([10.0, 20.0, 30.0])
    assert rl.nearest(levels, 25.0, True) == 1 and rl.nearest(levels, 25.0, False) == 2
    assert rl.nearest(levels, 5.0, True) is None and rl.nearest(levels, 35.0, False) is None


def test_limit_entry_is_at_level_with_fixed_stop(frames):
    lv = rl.build_levels(frames["M15"], "M15")
    trend = rl.trend_side(frames["D1"])
    method = next(m for m in rl.METHODS if m.key == "limit05")
    events = rl.find_events(frames, "M15", lv, method, trend)
    assert events
    m15 = frames["M15"]
    for ev in events[:200]:
        j = ev["fill_bar"]
        assert ev["entry"] == ev["level"]
        assert abs(ev["entry"] - ev["sl"]) == pytest.approx(method.sl_atr * ev["atr"])
        if ev["long"]:
            assert m15["open"].iat[j] > ev["entry"] >= m15["low"].iat[j] and ev["sl"] < ev["entry"]
        else:
            assert m15["open"].iat[j] < ev["entry"] <= m15["high"].iat[j] and ev["sl"] > ev["entry"]
        assert ev["checked"] == m15.index[j] + pd.Timedelta(minutes=15)


def test_reject_entry_closes_back_beyond_level(frames):
    df = frames["H1"]
    lv = rl.build_levels(df, "H1")
    method = next(m for m in rl.METHODS if m.kind == "reject")
    events = rl.find_events(frames, "H1", lv, method, rl.trend_side(frames["D1"]))
    assert events
    for ev in events:
        risk = abs(ev["entry"] - ev["sl"])
        assert rl.RISK_ATR[0] * ev["atr"] <= risk <= rl.RISK_ATR[1] * ev["atr"]
        assert (ev["entry"] > ev["level"]) if ev["long"] else (ev["entry"] < ev["level"])
        assert ev["fill_bar"] is None and ev["checked"] == ev["t"]  # bağlanışdan sonra izlənir


def test_stop_on_fill_bar_counts_as_loss(frames):
    m15 = frames["M15"]
    tracker = rl.Tracker(m15)
    j = 500
    lo = float(m15["low"].iat[j])
    e = rl.make_entry(True, m15.index[j], lo + 1.0, lo - 0.01 + 0.5, lo + 5, lo + 9, 24,
                      m15.index[j] + pd.Timedelta(minutes=15))
    tracker.run(e, j)
    assert e["outcome"] == "sl" and e["result_r"] == -1.0


def test_one_open_idea_per_direction(frames):
    lv = rl.build_levels(frames["M15"], "M15")
    method = next(m for m in rl.METHODS if m.key == "limit10")
    events = rl.find_events(frames, "M15", lv, method, rl.trend_side(frames["D1"]))
    sims = rl.simulate_events(events, rl.Tracker(frames["M15"]), rl.MAX_HOURS["M15"])
    main = sims["1.5R/3R"]
    assert main and len(sims["1R/2R"]) == len(main)
    for d in ("ALIŞ", "SATIŞ"):
        side = [e for e in main if e["direction"] == d]
        for a, b in zip(side, side[1:]):
            assert pd.Timestamp(b["opened"]) >= pd.Timestamp(a["closed_at"] or a["expires"])
    for g in ("1R/2R", "növbəti səviyyə"):  # digər hədəflər eyni girişlərdən götürülür
        assert {(e["opened"], e["direction"]) for e in sims[g]} <= {(e["opened"], e["direction"]) for e in main}


def test_control_is_reproducible(frames):
    lv = rl.build_levels(frames["M15"], "M15")
    method = next(m for m in rl.METHODS if m.key == "limit10")
    events = rl.find_events(frames, "M15", lv, method, rl.trend_side(frames["D1"]))
    tracker = rl.Tracker(frames["M15"])
    main = rl.simulate_events(events, tracker, 24)["1.5R/3R"]
    a = rl.control(main, tracker, lv, 24, np.random.default_rng(5))
    b = rl.control(main, tracker, lv, 24, np.random.default_rng(5))
    assert len(a) == len(b) > 0
    assert [(x["opened"], x["result_r"]) for x in a] == [(x["opened"], x["result_r"]) for x in b]
    assert rl.control([], tracker, lv, 24, np.random.default_rng(5)) == []


def test_run_levels_report_has_only_aggregates():
    raw = rw_raw()
    res = rl.run_levels(load_config(), raw, NOW)
    assert res["study"] == "levels" and [t["tf"] for t in res["tfs"]] == list(rl.LEVEL_TFS)
    row = res["tfs"][0]["methods"][0]
    assert set(row["geometry"]) == set(rl.GEOMETRY) and set(row["factors"]) == set(rl.FACTORS)
    md = markdown(res)
    assert "## Əsas nəticə" in md and "Nəzarət" in md and "| H4 |" in md
    # Qiymət datası (bağlanışlar) hesabata düşmür.
    closes = {f"{c:.2f}" for c in raw["15min"]["close"].iloc[-50:]}
    assert not any(c in md for c in closes)
