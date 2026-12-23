import pandas as pd

from goldbt.config import load_config
from goldbt.technical.mtf import HorizonView, MTFResult, combine
from goldbt.technical.scoring import analyze_tf, atr_rank_of, label_for
from goldbt.technical.setup import build_setups, horizon_params, is_quiet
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
    # Ümumi qaydalardan başla; qarşı səviyyə filtri ayrıca yoxlanılır (aşağıda).
    cfg.setup = {**{k: v for k, v in cfg.setup.items() if k != "by_horizon"}, "min_room_atr": 0}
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


# ---------- qarşı səviyyə filtri (min_room_atr) ----------
def _tfa(tf, support=(), resistance=(), atr=26.0, close=3597.59, score=-60):
    from goldbt.technical.scoring import TFAnalysis

    lv = lambda xs: [{"price": p, "touches": 1} for p in xs]  # noqa: E731
    return TFAnalysis(tf, True, score=score, close=close, metrics={"atr": atr, "rsi": 45.0},
                      levels={"support": lv(support), "resistance": lv(resistance)})


def _ideas(results, price=3597.59, score=-60, key="swing", tfs=("H4", "D1", "W1"), setup_tf="H4", **rules):
    cfg = load_config()
    cfg.setup = {**cfg.setup, "by_horizon": {key: {"min_room_atr": 1.0, **rules}}}
    h = HorizonView(key, key, list(tfs), setup_tf, score, "", 1.0)
    waiting = []
    return build_setups(results, MTFResult(score, "", 1.0, [h]), price, cfg, None, waiting=waiting), waiting


def test_no_sell_idea_right_above_support():
    # 23 dek 2026-nın canlı halı: satış ideyası 3597.59-dan verilmişdi, H4 dəstəyi isə 9$ aşağıda idi.
    h4 = _tfa("H4", support=(3588.60, 3571.30, 3561.82), resistance=(3610.18, 3629.81))
    ideas, wait = _ideas({"H4": h4})
    assert ideas == [] and len(wait) == 1
    w = wait[0]
    assert (w.direction, w.level, w.level_tf, w.gap, w.min_gap) == ("SATIŞ", 3588.60, "H4", 8.99, 26.0)
    # 3610.18 və 3629.81 dəstəkdən və bir-birindən 26$-dan yaxındır: geri çəkilmədə də satış üçün yer yoxdur.
    assert w.free_from is None and w.zone is None
    assert w.break_level == 3561.82                       # aradakı dəstəklər bir-birinə 1 ATR-dən yaxındır
    # Filtr sönülü olanda köhnə davranış: ideya cari qiymətdən verilirdi.
    ideas, wait = _ideas({"H4": h4}, min_room_atr=0)
    assert [i.entry_low for i in ideas] == [3597.59] and wait == []


def test_pullback_zone_really_opens_the_idea():
    # Geri çəkilmə zonası söz verdiyi kimi olmalıdır: içində ideya verilir, ondan əvvəl və ondan sonra yox.
    lv = {"support": (3588.60, 3520.0), "resistance": (3605.0, 3650.0)}
    _, (w,) = _ideas({"H4": _tfa("H4", **lv)})
    assert (w.free_from, w.zone, w.break_level) == (3631.0, 3650.0, 3588.60)
    for price, allowed in ((3600.0, False), (3606.0, False), (3630.9, False), (3631.1, True), (3649.9, True), (3650.5, False)):
        ideas, wait = _ideas({"H4": _tfa("H4", close=price, **lv)}, price=price)
        assert (len(ideas) == 1, len(wait) == 1) == (allowed, not allowed), price
    # Qırılma: H4 şamı 3588.60-dan aşağı bağlananda da yol açılır.
    assert len(_ideas({"H4": _tfa("H4", close=3588.0, **lv)}, price=3588.0)[0]) == 1


def test_sell_allowed_with_room_and_reports_support():
    h4 = _tfa("H4", support=(3560.0,), resistance=(3610.18,))
    (idea,), wait = _ideas({"H4": h4})
    assert wait == [] and idea.opposite == 3560.0 and idea.room_atr == round(37.59 / 26, 2)
    (idea,), _ = _ideas({"H4": _tfa("H4", resistance=(3610.18,))})
    assert idea.opposite is None and idea.room_atr is None


def test_no_buy_idea_right_below_resistance():
    h4 = _tfa("H4", support=(3570.0,), resistance=(3605.0, 3660.0), score=60)
    ideas, (w,) = _ideas({"H4": h4}, score=60)
    assert ideas == [] and (w.direction, w.level, w.zone, w.break_level, w.free_from) == ("ALIŞ", 3605.0, 3570.0, 3605.0, 3579.0)  # 3579–3570 zonası


def test_level_breaks_only_on_close():
    # Canlı qiymət dəstəyi keçib (3585 < 3588.60), amma H4 şamı onun üstündə bağlanmışdı: hələ qırılma deyil.
    lv = {"support": (3540.0,), "resistance": (3588.60, 3610.18)}
    ideas, (w,) = _ideas({"H4": _tfa("H4", close=3595.0, **lv)}, price=3585.0)
    assert ideas == [] and w.level == 3588.60 and w.gap == 0 and w.zone is None
    # Şam aşağıda bağlanıb: qırılma təsdiqlənib, növbəti dəstəyə yer var.
    ideas, wait = _ideas({"H4": _tfa("H4", close=3584.0, **lv)}, price=3585.0)
    assert len(ideas) == 1 and wait == []


def test_position_counts_weekly_levels():
    d1 = _tfa("D1", support=(3400.0,), resistance=(3700.0,), atr=98.0)
    w1 = _tfa("W1", support=(3550.0,), resistance=(3800.0,), atr=250.0)
    kw = dict(key="position", tfs=("D1", "W1", "MN"), setup_tf="D1")
    assert len(_ideas({"D1": d1, "W1": w1}, **kw)[0]) == 1
    ideas, (w,) = _ideas({"D1": d1, "W1": w1}, room_tf="W1", **kw)
    assert ideas == [] and (w.level, w.level_tf) == (3550.0, "W1")


def test_config_has_room_rules_for_every_style():
    cfg = load_config()
    got = {h.key: (horizon_params(cfg, h.key)["min_room_atr"], horizon_params(cfg, h.key).get("room_tf")) for h in cfg.horizons}
    assert got == {"scalp": (0.5, None), "intraday": (0.5, None), "swing": (1.0, None), "position": (1.0, "W1")}
