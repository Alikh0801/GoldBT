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


def _down_setup_inputs():
    cfg = load_config()
    cfg.setup = {k: v for k, v in cfg.setup.items() if k != "by_horizon"}  # ümumi qaydalardan başla
    frames = {tf: make_trend(n=300, slope=-1.0, seed=i) for i, tf in enumerate(cfg.timeframes)}
    results = {tf: analyze_tf(df, tf) for tf, df in frames.items()}
    return cfg, results, combine(results, cfg, frames), float(frames["H1"]["close"].iloc[-1])


def test_horizon_rules_override_only_own_style():
    cfg, results, mtf, price = _down_setup_inputs()
    base = build_setups(results, mtf, price, cfg, None)
    cfg.setup = {**cfg.setup, "by_horizon": {"intraday": {"tp1_r": 1.0, "tp2_r": 2.0}}}
    tuned = build_setups(results, mtf, price, cfg, None)
    assert [s.horizon_key for s in base] == [s.horizon_key for s in tuned]
    for a, b in zip(base, tuned):
        if a.horizon_key == "intraday":
            assert b.tp1 == round(price - 1.0 * b.risk, 2) or abs(b.tp1 - (price - b.risk)) < 0.02
        else:
            assert (a.tp1, a.tp2, a.stop_loss) == (b.tp1, b.tp2, b.stop_loss)


def test_horizon_filters_trend_confirm_rsi():
    from goldbt.technical.setup import trend_agrees

    cfg, results, mtf, price = _down_setup_inputs()
    keys = {s.horizon_key for s in build_setups(results, mtf, price, cfg, None)}
    assert "swing" in keys
    # Eniş trendində D1 satışla razıdır: filtr ideyanı saxlayır.
    cfg.setup = {**cfg.setup, "by_horizon": {"swing": {"trend_tf": "D1", "trend_mode": "score"}}}
    assert "swing" in {s.horizon_key for s in build_setups(results, mtf, price, cfg, None)}
    # D1 alış göstərsə, swing satışı düşür, digər üslublar qalır.
    flipped = dict(results)
    flipped["D1"] = analyze_tf(make_trend(n=300, slope=1.0, seed=9), "D1")
    got = {s.horizon_key for s in build_setups(flipped, mtf, price, cfg, None)}
    assert "swing" not in got and got == keys - {"swing"}
    for mode in ("score", "not_against", "ema"):
        assert trend_agrees(flipped, {"trend_tf": "D1", "trend_mode": mode}, long=False) is False
        assert trend_agrees(flipped, {"trend_tf": "D1", "trend_mode": mode}, long=True) is True
    assert trend_agrees(flipped, {}, long=True) is None
    # Giriş TF-i təsdiqləmirsə require_confirm ideyanı keçir.
    weak = dict(results)
    weak["H4"] = analyze_tf(make_trend(n=300, slope=1.0, seed=3), "H4")
    cfg.setup = {**cfg.setup, "by_horizon": {"swing": {"require_confirm": True}}}
    assert "swing" not in {s.horizon_key for s in build_setups(weak, mtf, price, cfg, None)}
    # RSI həddən aşağıdırsa (satış üçün <30) avoid_extreme satışı keçir.
    rsi = results["H4"].metrics["rsi"]
    cfg.setup = {**cfg.setup, "by_horizon": {"swing": {"avoid_extreme": True}}}
    has = "swing" in {s.horizon_key for s in build_setups(results, mtf, price, cfg, None)}
    assert has == (rsi >= 30)


def test_config_horizon_rules_and_cooldowns():
    from goldbt.technical.setup import cooldowns, horizon_params

    cfg = load_config()
    sw = horizon_params(cfg, "swing")
    assert sw["min_score"] == 45 and sw["avoid_extreme"] and "by_horizon" not in sw
    assert horizon_params(cfg, "position")["min_score"] == cfg.setup["min_score"]  # mövqe dəyişməyib
    assert cooldowns(cfg) == {}  # stopdan sonrakı fasilə söndürülüb (17 dek 2026)
    # Fasilə yenidən yazılsa: cooldown_bars × giriş TF-in müddəti.
    cfg.setup = {**cfg.setup, "by_horizon": {k: {**v, "cooldown_bars": 6} for k, v in cfg.setup["by_horizon"].items()}}
    cd = cooldowns(cfg)
    assert cd["intraday"] == pd.Timedelta(hours=6) and cd["swing"] == pd.Timedelta(hours=24)
    assert "position" not in cd
