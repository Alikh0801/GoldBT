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
    """Vəziyyətdəki təqvim nüsxəsi analizə ötürülür, yenisi vəziyyətə yazılır və saytda qeyd görünür."""
    import json

    import goldbt.cli as cli

    cfg = load_config()
    old = {"fetched_utc": "2026-12-14T07:20:00Z", "week": "2026-12-13", "events": []}
    new = {"fetched_utc": "2026-12-14T07:20:00Z", "week": "2026-12-13", "events": [{"title": "CPI m/m"}]}
    state_path = tmp_path / "s.json"
    state_path.write_text(json.dumps({"calendar": old}), encoding="utf-8")
    seen = {}

    def fake_run(cfg_, now=None, offline=False, fundamentals=True, calendar_cache=None):
        seen["cache"] = calendar_cache
        ctx = run_analysis(cfg_, now=pd.Timestamp("2026-12-14 10:03", tz="UTC"), offline=True)
        ctx.fund.calendar_cache, ctx.fund.calendar_note = new, "nüsxə göstərilir"
        return ctx

    monkeypatch.setattr(cli, "run_analysis", fake_run)
    monkeypatch.setattr(cli, "restore_from_site", lambda prev, url: prev)
    rc = main(["analyze", "--mode", "print", "--no-ai", "--no-send",
               "--out", str(tmp_path / "out"), "--state", str(state_path)])
    assert rc == 0
    assert seen["cache"] == old
    assert json.loads(state_path.read_text(encoding="utf-8"))["calendar"] == new
    latest = json.loads((tmp_path / "out" / "site" / "data" / "latest.json").read_text(encoding="utf-8"))
    assert latest["fundamental"]["calendar_note"] == "nüsxə göstərilir"


@pytest.mark.parametrize("pause", [False, True])
def test_idea_after_stop(tmp_path, monkeypatch, pause):
    """Fasilə söndürülüb: stopdan sonra da ideya göstərilir. Fasilə yenidən yazılsa (pause=True),
    həmin üslub/istiqamət ideyası göstərilmir, fasilə qeyd olunur."""
    import json

    import goldbt.cli as cli
    from goldbt.technical.setup import cooldowns

    cfg = load_config()
    cfg.setup = {k: v for k, v in cfg.setup.items() if k != "by_horizon"}  # sintetik datada ideya olsun deyə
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
    monkeypatch.setattr(cli, "restore_from_site", lambda prev, url: prev)
    assert cooldowns(load_config()) == {}  # config.yaml: fasilə yoxdur
    if pause:
        monkeypatch.setattr(cli, "cooldowns", lambda c: {s.horizon_key: pd.Timedelta(hours=6)})
    assert main(["analyze", "--mode", "print", "--no-ai", "--no-send",
                 "--out", str(tmp_path / "out"), "--state", str(state_path)]) == 0
    latest = json.loads((tmp_path / "out" / "site" / "data" / "latest.json").read_text(encoding="utf-8"))
    keys = {f"{x['horizon_key']}:{x['direction']}" for x in latest["setups"]}
    if not pause:
        assert f"{s.horizon_key}:{s.direction}" in keys and not latest.get("paused")
        return
    assert f"{s.horizon_key}:{s.direction}" not in keys
    assert [(p["horizon_key"], p["direction"]) for p in latest["paused"]] == [(s.horizon_key, s.direction)]
    assert latest["paused"][0]["until"] > closed
