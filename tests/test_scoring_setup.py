import pandas as pd

from goldbt.config import load_config
from goldbt.technical.mtf import combine
from goldbt.technical.scoring import analyze_tf, label_for
from goldbt.technical.setup import build_setups
from tests.conftest import make_trend


def test_labels():
    assert label_for(50) == "Güclü alış"
    assert label_for(20) == "Alış"
    assert label_for(0) == "Neytral"
    assert label_for(-20) == "Satış"
    assert label_for(-50) == "Güclü satış"


def test_trend_scores(uptrend, downtrend):
    up, down = analyze_tf(uptrend, "H1"), analyze_tf(downtrend, "H1")
    assert up.ok and up.score > 40
    assert down.ok and down.score < -40


def test_too_few_bars():
    assert not analyze_tf(make_trend(n=30), "H1").ok


def test_mtf_and_setups_follow_trend():
    cfg = load_config()
    frames = {tf: make_trend(n=300, slope=1.0, seed=i) for i, tf in enumerate(cfg.timeframes)}
    results = {tf: analyze_tf(df, tf) for tf, df in frames.items()}
    mtf = combine(results, cfg, frames)
    assert mtf.score > 40 and mtf.alignment == 1.0
    price = float(frames["H1"]["close"].iloc[-1])
    setups = build_setups(results, mtf, price, cfg, fund_score=None)
    assert setups and all(s.direction == "ALIŞ" for s in setups)
    for s in setups:
        assert s.stop_loss < s.entry_low <= s.entry_high < s.tp1 < s.tp2
        atr = results[s.tf].metrics["atr"]
        assert cfg.setup["sl_atr_min"] * atr - 0.02 <= s.risk <= cfg.setup["sl_atr_max"] * atr + 0.02


def test_fundamental_conflict_lowers_confidence():
    cfg = load_config()
    frames = {tf: make_trend(n=300, slope=-1.0, seed=i) for i, tf in enumerate(cfg.timeframes)}
    results = {tf: analyze_tf(df, tf) for tf, df in frames.items()}
    mtf = combine(results, cfg, frames)
    price = float(frames["H1"]["close"].iloc[-1])
    agree = build_setups(results, mtf, price, cfg, fund_score=-50)
    conflict = build_setups(results, mtf, price, cfg, fund_score=+50)
    assert all(s.direction == "SATIŞ" for s in agree)
    assert agree[0].confidence_value > conflict[0].confidence_value
    assert any("əks istiqamət" in n for n in conflict[0].notes)


def test_setup_checklist_fields():
    cfg = load_config()
    frames = {tf: make_trend(n=300, slope=-1.0, seed=i) for i, tf in enumerate(cfg.timeframes)}
    results = {tf: analyze_tf(df, tf) for tf, df in frames.items()}
    mtf = combine(results, cfg, frames)
    price = float(frames["H1"]["close"].iloc[-1])
    agree = build_setups(results, mtf, price, cfg, fund_score=-50)
    conflict = build_setups(results, mtf, price, cfg, fund_score=+50)
    neutral = build_setups(results, mtf, price, cfg, fund_score=5)
    missing = build_setups(results, mtf, price, cfg, fund_score=None)
    assert all(s.fund_agrees is True for s in agree)
    assert all(s.fund_agrees is False for s in conflict)
    assert all(s.fund_agrees is None for s in neutral + missing)
    for s in agree:
        # Güclü eniş trendində giriş TF-i də satışı təsdiqləyir; qeydlə sahə bir-birinə uyğundur.
        assert s.tf_confirms is (results[s.tf].score <= -10)
        assert s.tf_confirms == (not any("təsdiqləmir" in n for n in s.notes))
