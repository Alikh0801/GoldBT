import dataclasses

import pandas as pd
import pytest

from goldbt.backtest import load_frames, simulate
from goldbt.config import load_config
from goldbt.data.candles import synthetic_raw
from goldbt.data.twelvedata import TwelveDataError
from goldbt.journal import summarize
from goldbt.research import (build_rolls, decision_points, fetch_long, markdown, measure, run_research,
                             run_variant, variants)

NOW = pd.Timestamp("2026-12-11 20:00", tz="UTC")


@pytest.fixture(scope="module")
def setup_data():
    cfg = load_config()
    cfg.fetch = {"15min": 900, "1h": 900, "1day": 2500}
    frames = load_frames(synthetic_raw(cfg, NOW), NOW)
    return cfg, frames, build_rolls(frames, window=150, warmup=120)


def test_base_variant_matches_backtest(setup_data):
    cfg, frames, rolls = setup_data
    for key, track_tf in (("intraday", "M15"), ("swing", "H1")):
        h = next(h for h in cfg.horizons if h.key == key)
        track = frames[track_tf]
        points = decision_points(rolls, cfg, h, track)
        # config.yaml-dakı üslub qaydaları backtest-dəki ilə eyni nəticə verir.
        own = cfg.setup["by_horizon"][key]
        assert own.get("cooldown_bars")
        # block: fasilə ideyanı gizlədir — araşdırmanın F (fasilə) variantı ilə eynidir.
        blk = dataclasses.replace(cfg, setup={**cfg.setup, "cooldown_mode": "block"})
        ref = simulate(rolls, blk, h, track, track_tf, 72)["stats"]
        got = summarize(run_variant(points, blk, h, track, track_tf, 72, own))
        assert (got["closed"], got["total_r"], got["wins"]) == (ref["closed"], ref["total_r"], ref["wins"])
        # warn (config.yaml): bütün ideyalar göstərilir — fasiləsiz variantla eynidir; fasilədə verilənlər ayrıca sayılır.
        sim = simulate(rolls, cfg, h, track, track_tf, 72)
        free = {k: v for k, v in own.items() if k != "cooldown_bars"}
        got = summarize(run_variant(points, cfg, h, track, track_tf, 72, free))
        assert (got["closed"], got["total_r"], got["wins"]) == (sim["stats"]["closed"], sim["stats"]["total_r"], sim["stats"]["wins"])
        assert sim["warned"]["closed"] + sim["clean"]["closed"] == sim["stats"]["closed"]
        assert ref["closed"] <= sim["stats"]["closed"]
        # filtrsiz variant ümumi qaydalarla backtest-ə bərabərdir
        plain = dataclasses.replace(cfg, setup={k: v for k, v in cfg.setup.items() if k != "by_horizon"})
        ref = simulate(rolls, plain, h, track, track_tf, 72)["stats"]
        got = summarize(run_variant(points, cfg, h, track, track_tf, 72, {}))
        assert (got["closed"], got["total_r"], got["wins"]) == (ref["closed"], ref["total_r"], ref["wins"])


def test_filters_only_remove_ideas_and_cooldown_reduces(setup_data):
    cfg, frames, rolls = setup_data
    h = next(h for h in cfg.horizons if h.key == "intraday")
    track = frames["M15"]
    points = decision_points(rolls, cfg, h, track)
    base = run_variant(points, cfg, h, track, "M15", 72, {})
    strict = run_variant(points, cfg, h, track, "M15", 72, {"min_score": 45, "min_alignment": 0.75})
    paused = run_variant(points, cfg, h, track, "M15", 72, {"cooldown_bars": 6})
    assert len(strict) <= len(base) and len(paused) <= len(base)


def test_variant_grid_codes_unique():
    for key, n in (("intraday", 128), ("swing", 160)):
        rows = list(variants(key))
        assert len(rows) == n
        assert len({code for code, *_ in rows}) == n
        assert rows[0][0] == "—" and rows[0][1] == {}
        assert all(("F" in code.split("+")) == ("cooldown_bars" in o) for code, o, _ in rows)


def test_measure_cost_split_and_drawdown():
    def e(opened, r, risk=10.0, d="ALIŞ"):
        return {"status": "closed", "result_r": r, "risk": risk, "opened": opened, "closed_at": opened,
                "tp1_hit": r > 0, "direction": d}

    entries = [e("2026-01-01T00:00:00Z", 1.0), e("2026-01-02T00:00:00Z", -1.0, d="SATIŞ"),
               e("2026-03-01T00:00:00Z", -1.0), e("2026-03-02T00:00:00Z", 2.0)]
    m = measure(entries, pd.Timestamp("2026-02-01", tz="UTC"), months=2.0, cost=0.4)
    assert m["n"] == 4 and m["n_a"] == 2 and m["n_b"] == 2
    assert m["avg"] == 0.25 and m["net"] == pytest.approx(0.25 - 0.04)
    assert m["total"] == pytest.approx(0.8, abs=0.05)
    assert m["dd"] == 2.1   # +0.96 -> -1.12: zirvədən 2.08R geriləmə (1 rəqəmə yuvarlaqlaşdırılır)
    assert m["per_month"] == 2.0 and m["win"] == 0.5


class PagedClient:
    def __init__(self, df, page=5000, fail_after=None):
        self.df, self.page, self.calls, self.fail_after = df, page, [], fail_after

    def time_series(self, symbol, interval, outputsize, end_date=None):
        self.calls.append(end_date)
        if self.fail_after is not None and len(self.calls) > self.fail_after:
            raise TwelveDataError("limit")
        df = self.df if end_date is None else self.df[self.df.index <= pd.Timestamp(end_date, tz="UTC")]
        return df.iloc[-min(outputsize, self.page):]


def test_fetch_long_pages_back_and_dedupes():
    idx = pd.date_range("2024-01-01", periods=12000, freq="1h", tz="UTC")
    df = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": range(12000)}, index=idx, dtype=float)
    client = PagedClient(df)
    out = fetch_long(client, "XAU/USD", "1h", pages=4)
    assert len(out) == 12000 and out.index.is_monotonic_increasing and not out.index.duplicated().any()
    assert len(client.calls) == 3 and client.calls[0] is None
    # limit səhifə sayından azdırsa, ən yeni hissə qalır
    assert len(fetch_long(PagedClient(df), "XAU/USD", "1h", pages=2)) == 9999
    # köhnə səhifə alınmasa, alınanla davam edir; ilk səhifə alınmasa, xəta
    assert len(fetch_long(PagedClient(df, fail_after=1), "XAU/USD", "1h", pages=3)) == 5000
    with pytest.raises(TwelveDataError):
        fetch_long(PagedClient(df, fail_after=0), "XAU/USD", "1h", pages=3)


def test_run_research_small_synthetic(setup_data, monkeypatch):
    import goldbt.research as R

    cfg, _, _ = setup_data
    # sürət üçün kiçik şəbəkə
    monkeypatch.setattr(R, "TRENDS", {"intraday": [None, ("D1", "score")], "swing": [None, ("W1", "ema")]})
    monkeypatch.setattr(R, "MIN_TRADES", (1, 1))
    res = run_research(cfg, synthetic_raw(cfg, NOW), NOW, window=150, warmup=120)
    assert [h["key"] for h in res["horizons"]] == ["intraday", "swing"]
    for h in res["horizons"]:
        assert len(h["rows"]) == 2 * 2 * 2 * 2 * 2 * 2
        assert h["rows"][0]["code"] == "—" and h["current"]["code"] == "config.yaml"
        assert {e["factor"] for e in h["effects"]} <= {"confirm", "trend", "rsi", "strict", "geometry", "cooldown"}
    text = markdown(res)
    assert "## Intraday" in text and "| config.yaml |" in text and "Amillərin təsiri" in text
