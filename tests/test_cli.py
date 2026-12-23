import pandas as pd
import pytest

from goldbt.analysis import run_analysis
from goldbt.cli import decide, main
from goldbt.config import load_config
from goldbt.state import alert_reasons


def test_offline_print_runs(tmp_path, capsys):
    rc = main(["analyze", "--mode", "print", "--offline", "--no-ai",
               "--out", str(tmp_path / "out"), "--state", str(tmp_path / "s.json")])
    assert rc == 0
    assert "XAUUSD" in capsys.readouterr().out
    assert (tmp_path / "out" / "chart.png").stat().st_size > 10_000
    assert not (tmp_path / "s.json").exists()  # offline vəziyyəti yazmır


def test_alert_reasons():
    assert alert_reasons({}, "Alış", {"intraday:ALIŞ"}, {}) == ([], set())
    reasons, new = alert_reasons({"bias_label": "Neytral", "setups": ["swing:ALIŞ"]}, "Alış",
                                 {"swing:ALIŞ", "intraday:ALIŞ"}, {}, {"intraday": "Intraday"})
    assert new == {"intraday:ALIŞ"}
    assert "Neytral → Alış" in reasons[0] and "Intraday" in reasons[1]


def test_decide_full_hour_once():
    cfg = load_config()
    now = pd.Timestamp("2026-12-14 12:03", tz="UTC")
    ctx = run_analysis(cfg, now=now, offline=True)
    assert ctx.market_open
    prev = {"bias_label": ctx.bias_label, "setups": sorted(f"{s.horizon_key}:{s.direction}" for s in ctx.setups)}
    assert decide("auto", ctx, cfg, prev)[0] == "full"
    prev["last_full_hour"] = "2026-12-14T12"
    assert decide("auto", ctx, cfg, prev)[0] == "none"
    ctx.market_open = False
    assert decide("auto", ctx, cfg, {"bias_label": "x"})[0] == "none"
    assert decide("full", ctx, cfg, prev)[0] == "full"


def test_calendar_cache_passes_through_state(tmp_path, monkeypatch):
    """Vəziyyətdəki təqvim və makro nüsxələri analizə ötürülür, yeniləri vəziyyətə yazılır, saytda qeyd görünür."""
    import json

    import goldbt.cli as cli

    cfg = load_config()
    old = {"fetched_utc": "2026-12-14T07:20:00Z", "week": "2026-12-13", "events": []}
    new = {"fetched_utc": "2026-12-14T07:20:00Z", "week": "2026-12-13", "events": [{"title": "CPI m/m"}]}
    macro_old = {"items": {}}
    macro_new = {"items": {"vix": {"name": "VIX", "value": "16.0", "score": -0.17, "note": "x",
                                   "fetched_utc": "2026-12-14T10:03:00Z"}}}
    state_path = tmp_path / "s.json"
    state_path.write_text(json.dumps({"calendar": old, "macro": macro_old}), encoding="utf-8")
    seen = {}

    def fake_run(cfg_, now=None, offline=False, fundamentals=True, calendar_cache=None, macro_cache=None):
        seen["cache"], seen["macro"] = calendar_cache, macro_cache
        ctx = run_analysis(cfg_, now=pd.Timestamp("2026-12-14 10:03", tz="UTC"), offline=True)
        ctx.fund.calendar_cache, ctx.fund.calendar_note = new, "nüsxə göstərilir"
        ctx.fund.macro_cache = macro_new
        return ctx

    monkeypatch.setattr(cli, "run_analysis", fake_run)
    monkeypatch.setattr(cli, "restore_from_site", lambda prev, url, pair: prev)
    monkeypatch.setattr(cli, "carry_over", lambda *a, **k: {})
    rc = main(["analyze", "--mode", "print", "--no-ai", "--no-send",
               "--out", str(tmp_path / "out"), "--state", str(state_path)])
    assert rc == 0
    assert seen["cache"] == old and seen["macro"] == macro_old
    saved = json.loads(state_path.read_text(encoding="utf-8"))
    assert saved["calendar"] == new and saved["macro"] == macro_new
    latest = json.loads((tmp_path / "out" / "site" / "data" / "xauusd" / "latest.json").read_text(encoding="utf-8"))
    assert latest["fundamental"]["calendar_note"] == "nüsxə göstərilir"


@pytest.mark.parametrize("mode", ["warn", "block"])
def test_idea_after_stop(tmp_path, monkeypatch, mode):
    """Stopdan sonrakı fasilə. warn (config.yaml): ideya göstərilir, üzərində fasilənin bitmə vaxtı olur.
    block (əvvəlki rejim): həmin üslub/istiqamət ideyası göstərilmir. Hər ikisində fasilə qeyd olunur."""
    import json

    import goldbt.cli as cli
    from goldbt.technical.setup import cooldown_blocks, cooldowns

    base = load_config()
    assert not cooldown_blocks(base) and cooldowns(base)["swing"] == pd.Timedelta(hours=24)  # config.yaml: warn, 6 bar
    cfg = load_config()
    # Sintetik datada ideya olsun deyə: üslub filtrləri və qarşı səviyyə filtri söndürülür (onların öz testləri var).
    cfg.setup = {**{k: v for k, v in cfg.setup.items() if k != "by_horizon"}, "min_room_atr": 0}
    ctx0 = run_analysis(cfg, now=pd.Timestamp("2026-12-14 10:03", tz="UTC"), offline=True)
    paused = [s for s in ctx0.setups if s.horizon_key in ("intraday", "swing")]
    assert paused, "sintetik datada intraday/swing ideyası olmalıdır"
    s = paused[0]
    closed = (pd.Timestamp.now(tz="UTC") - pd.Timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    journal = [{"id": "x", "horizon": s.horizon_key, "direction": s.direction, "status": "closed", "outcome": "sl",
                "closed_at": closed, "risk": 5.0, "opened": closed, "checked": closed, "result_r": -1.0}]
    state_path = tmp_path / "s.json"
    state_path.write_text(json.dumps({"journal": journal}), encoding="utf-8")
    monkeypatch.setattr(cli, "run_analysis", lambda *a, **k: run_analysis(
        cfg, now=pd.Timestamp("2026-12-14 10:03", tz="UTC"), offline=True))
    monkeypatch.setattr(cli, "restore_from_site", lambda prev, url, pair: prev)
    monkeypatch.setattr(cli, "carry_over", lambda *a, **k: {})
    monkeypatch.setattr(cli, "cooldown_blocks", lambda c: mode == "block")
    assert main(["analyze", "--mode", "print", "--no-ai", "--no-send",
                 "--out", str(tmp_path / "out"), "--state", str(state_path)]) == 0
    latest = json.loads((tmp_path / "out" / "site" / "data" / "xauusd" / "latest.json").read_text(encoding="utf-8"))
    key = f"{s.horizon_key}:{s.direction}"
    shown = {f"{x['horizon_key']}:{x['direction']}": x for x in latest["setups"]}
    assert [(p["horizon_key"], p["direction"], p["blocks"]) for p in latest["paused"]] == [
        (s.horizon_key, s.direction, mode == "block")]
    assert latest["paused"][0]["until"] > closed
    if mode == "block":
        assert key not in shown
        return
    assert key in shown and shown[key]["paused_until"] == latest["paused"][0]["until"]
    # fasilədə olmayan ideyalarda xəbərdarlıq yoxdur
    assert all(x["paused_until"] is None for k, x in shown.items() if k != key)
    assert latest["setup_rules"]["cooldown_mode"] == "warn"
