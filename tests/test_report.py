import pandas as pd

from goldbt.analysis import ai_payload, run_analysis
from goldbt.config import load_config
from goldbt.report import telegram_msg as tm


def test_split_respects_limit_and_blocks():
    blocks = [("<b>bölmə</b> " + "x" * 900) for _ in range(12)]
    parts = tm.split_message("\n\n".join(blocks), limit=4096)
    assert len(parts) > 1
    assert all(len(p) <= 4096 for p in parts)
    assert all(p.count("<b>") == p.count("</b>") for p in parts)


def test_escape():
    assert tm.e("a<b>&c") == "a&lt;b&gt;&amp;c"


def test_full_report_offline():
    cfg = load_config()
    ctx = run_analysis(cfg, now=pd.Timestamp("2026-12-14 10:07", tz="UTC"), offline=True)
    ctx.commentary = "Test <şərh> & mətn"
    msgs = tm.full_report(ctx)
    assert all(len(m) <= tm.TG_LIMIT for m in msgs)
    joined = "\n".join(msgs)
    assert "XAUUSD" in joined and "Taymfreymlər" in joined
    assert "Test &lt;şərh&gt; &amp; mətn" in joined
    for tf in cfg.timeframes:
        assert f"\n{tf} " in joined
    md = tm.to_markdown(msgs)
    assert "<b>" not in md
    payload = ai_payload(ctx)
    assert set(payload["timeframes"]) == set(cfg.timeframes)
