import json

import pandas as pd

from goldbt.analysis import run_analysis
from goldbt.cli import main, telegram_messages
from goldbt.config import load_config
from goldbt.site.build import append_history, build_site, candles_payload, clean, history_point, latest_payload


def _ctx():
    cfg = load_config()
    ctx = run_analysis(cfg, now=pd.Timestamp("2026-12-14 12:03", tz="UTC"), offline=True)
    return cfg, ctx


def test_clean_handles_nan_and_time():
    out = clean({"a": float("nan"), "b": pd.Timestamp("2026-12-14 12:00", tz="UTC"), "c": [1.5, float("inf")]})
    assert out == {"a": None, "b": "2026-12-14T12:00:00Z", "c": [1.5, None]}


def test_build_site_writes_valid_json(tmp_path):
    cfg, ctx = _ctx()
    latest = latest_payload(ctx, cfg, {"text": "şərh", "generated_utc": "2026-12-14T12:00:00Z", "model": "m"}, None)
    candles = candles_payload(ctx.frames, list(cfg.timeframes))
    site = build_site(tmp_path / "site", latest, candles, [history_point(ctx)])

    for name in ("index.html", "style.css", "app.js", "vercel.json", "vendor/lightweight-charts.standalone.production.js"):
        assert (site / name).exists(), name
    data = json.loads((site / "data" / "latest.json").read_text(encoding="utf-8"))
    assert data["bias"]["label"] == ctx.bias_label
    assert [t["tf"] for t in data["timeframes"]] == list(cfg.timeframes)
    assert data["commentary"]["text"] == "şərh"

    c = json.loads((site / "data" / "candles.json").read_text(encoding="utf-8"))
    h4 = c["H4"]
    assert len(h4["t"]) == len(h4["c"]) == len(h4["ema200"]) <= 300
    assert h4["t"] == sorted(set(h4["t"]))  # qrafik üçün artan və təkrarsız
    # Hər bar ya yüksəliş, ya eniş Supertrend xəttindədir.
    assert all((u is None) != (d is None) for u, d in zip(h4["st_up"][-50:], h4["st_dn"][-50:]))


def test_history_same_hour_replaced_and_capped():
    hist = []
    for h in range(5):
        hist = append_history(hist, {"t": f"2026-12-14T{h:02d}:00:00Z", "bias": h}, limit=3)
    assert [p["bias"] for p in hist] == [2, 3, 4]
    hist = append_history(hist, {"t": "2026-12-14T04:00:00Z", "bias": 9}, limit=3)
    assert [p["bias"] for p in hist] == [2, 3, 9]


def test_telegram_modes():
    cfg, ctx = _ctx()
    cfg.site["url"] = "https://goldbt.vercel.app"
    # alerts: dəyişiklik yoxdursa avtomatik keçiddə heç nə getmir
    assert telegram_messages("full", "auto", ctx, cfg, []) == []
    msgs = telegram_messages("alert", "auto", ctx, cfg, ["Ümumi bias dəyişdi: Alış → Satış"])
    assert len(msgs) == 1 and "goldbt.vercel.app" in msgs[0] and "Satış" in msgs[0]
    # əl ilə tam keçid: qısa xülasə + link
    assert "qısa xülasə" in telegram_messages("full", "full", ctx, cfg, [])[0]
    cfg.telegram["mode"] = "off"
    assert telegram_messages("alert", "auto", ctx, cfg, ["x"]) == []
    cfg.telegram["mode"] = "full"
    assert len(telegram_messages("full", "auto", ctx, cfg, [])) >= 2


def test_full_run_without_telegram_secrets_does_not_fail(tmp_path, monkeypatch):
    for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    rc = main(["analyze", "--mode", "full", "--offline", "--no-ai",
               "--out", str(tmp_path / "out"), "--state", str(tmp_path / "s.json")])
    assert rc == 0
    assert (tmp_path / "out" / "site" / "data" / "latest.json").exists()
    assert (tmp_path / "out" / "deploy.flag").exists()
