import pandas as pd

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
