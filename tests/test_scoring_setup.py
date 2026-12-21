import pandas as pd

from goldbt.config import load_config
from goldbt.technical.mtf import combine
from goldbt.technical.scoring import analyze_tf, atr_rank_of, label_for
from goldbt.technical.setup import build_setups, is_quiet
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
    # Fasilə: cooldown_bars × giriş TF-in müddəti; ideyanı gizlətmir, yalnız xəbərdarlıqdır (warn).
    from goldbt.technical.setup import cooldown_blocks
    assert not cooldown_blocks(cfg)
    cd = cooldowns(cfg)
    assert cd["intraday"] == pd.Timedelta(hours=6) and cd["swing"] == pd.Timedelta(hours=24)
    # Intraday: bazar sakitdirsə (ATR son 500 barın ən aşağı 30%-ində) ideya yoxdur; Swing-də bu filtr yoxdur.
    assert horizon_params(cfg, "intraday")["min_atr_rank"] == 0.3
    assert "min_atr_rank" not in horizon_params(cfg, "swing")
    assert "position" not in cd


def test_atr_rank_uses_only_past_bars():
    import numpy as np

    calm_then_wild = pd.Series(np.r_[np.full(300, 0.2), [0.9]])
    assert atr_rank_of(calm_then_wild) == 1.0
    wild_then_calm = pd.Series(np.r_[np.full(300, 0.9), [0.2]])
    assert atr_rank_of(wild_then_calm) == 0.0
    # yalnız son 500 bar sayılır; tarixçə azdırsa və ya son dəyər yoxdursa None
    assert atr_rank_of(pd.Series(np.r_[np.full(300, 0.1), np.full(500, 0.5), [0.3]])) == 0.0
    assert atr_rank_of(pd.Series(np.r_[np.full(50, 0.2), [0.5]])) is None
    assert atr_rank_of(pd.Series([0.2] * 200 + [float("nan")])) is None
    # analizdə: metrics-də var və 0..1 arasındadır
    r = analyze_tf(make_trend(n=400), "H1")
    assert 0 <= r.metrics["atr_rank"] <= 1
    assert analyze_tf(make_trend(n=80), "H1").metrics["atr_rank"] is None


def test_quiet_market_blocks_only_styles_with_rule():
    cfg = load_config()
    frames = {tf: make_trend(n=300, slope=1.0, seed=i) for i, tf in enumerate(cfg.timeframes)}
    results = {tf: analyze_tf(df, tf) for tf, df in frames.items()}
    mtf = combine(results, cfg, frames)
    price = float(frames["H1"]["close"].iloc[-1])
    cfg.setup = {**cfg.setup, "by_horizon": {"intraday": {"min_atr_rank": 0.3}}}
    for rank, blocked in ((0.1, True), (0.3, True), (0.31, False), (None, False)):
        results["H1"].metrics["atr_rank"] = rank
        assert is_quiet(results["H1"], {"min_atr_rank": 0.3}) is blocked
        keys = {s.horizon_key for s in build_setups(results, mtf, price, cfg, None)}
        assert ("intraday" not in keys) == blocked
        assert "scalp" in keys  # qaydası olmayan üslublara təsir etmir
    assert not is_quiet(results["H1"], {})


def test_signals_explain_themselves(uptrend, downtrend):
    for df in (uptrend, downtrend):
        r = analyze_tf(df, "H1")
        assert all(s.note and s.detail for s in r.signals)
        # bal = qrupların töhfələrinin cəmi (yuvarlaqlaşdırma fərqi ilə)
        assert set(r.parts) == {"trend", "momentum", "structure"}
        assert abs(sum(r.parts.values()) - r.score) <= 0.2
        assert r.structure["prev_high"] is not None and r.structure["prev_low"] is not None
    up = {s.name: s for s in analyze_tf(uptrend, "H1").signals}
    assert up["EMA 20/50/200"].note.startswith("yüksəliş sırası")
    assert "EMA200-dən" in up["EMA200"].note and "%" in up["EMA200"].note


def test_mixed_ema_says_which_horizon_disagrees():
    from goldbt.technical.scoring import _ema_text

    note, detail = _ema_text(99, 100, 98, 95)  # yüksəliş trendində qiymət EMA20-nin altına düşüb
    assert note == "qarışıq: qiymət < EMA20, EMA20 > EMA50, EMA50 > EMA200"
    assert "qısa müddət aşağı" in detail.lower() and "geri çəkilmə" in detail
    note, detail = _ema_text(101, 100, 99, 105)  # qısa+orta yuxarı, uzun aşağı
    assert "uzun müddətli eniş trendinə qarşıdır" in detail
    note, detail = _ema_text(99, 100, 98, float("nan"))
    assert note == "qarışıq: qiymət < EMA20, EMA20 > EMA50" and "trend aydın deyil" in detail
