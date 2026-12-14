"""Komanda sətri: python -m goldbt analyze --mode auto|full|print"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd

from goldbt.analysis import ai_payload, run_analysis
from goldbt.config import load_config
from goldbt.report import telegram_msg as tm
from goldbt.state import alert_reasons, load_state, save_state, setup_keys

log = logging.getLogger("goldbt")


def decide(mode: str, ctx, cfg, prev: dict) -> tuple[str, list[str]]:
    """Nə göndərilməli: 'full', 'alert' və ya 'none'."""
    names = {h.key: h.name for h in cfg.horizons}
    reasons, new_keys = alert_reasons(prev, ctx.bias_label, setup_keys(ctx.setups), cfg.alerts, names)
    ctx.new_setup_keys = new_keys
    if mode == "full":
        return "full", reasons
    if mode == "print":
        return "print", reasons
    if not ctx.market_open:
        return "none", ["bazar bağlıdır"]
    hour_key = ctx.now.strftime("%Y-%m-%dT%H")
    if ctx.now.hour in cfg.alerts.get("full_report_hours_utc", []) and prev.get("last_full_hour") != hour_key:
        return "full", reasons
    if reasons:
        return "alert", reasons
    return "none", reasons


def cmd_analyze(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    now = pd.Timestamp.now(tz="UTC")
    ctx = run_analysis(cfg, now=now, offline=args.offline, fundamentals=not args.no_fundamentals)
    prev = load_state(args.state)
    action, reasons = decide(args.mode, ctx, cfg, prev)
    log.info("Bias: %s (%+.1f) | texniki %+.1f | fundamental %s | qərar: %s %s",
             ctx.bias_label, ctx.bias_score, ctx.tech.score, ctx.fund.score, action, reasons)

    want_ai = action in ("full", "print") and cfg.ai.get("enabled", True) and not args.no_ai
    if want_ai:
        if cfg.anthropic_key:
            from goldbt.ai.commentary import write_commentary

            ctx.commentary = write_commentary(ai_payload(ctx), ctx.fund.headlines, cfg.anthropic_key,
                                              cfg.ai.get("model", "claude-opus-5-5"), cfg.ai.get("effort", "medium"))
        else:
            log.info("ANTHROPIC_API_KEY yoxdur — AI şərhi atlanır")

    messages: list[str] = []
    if action in ("full", "print"):
        messages = tm.full_report(ctx)
    elif action == "alert":
        messages = tm.alert_message(ctx, reasons)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    chart_png = None
    if action in ("full", "print"):
        from goldbt.report.chart import render_chart

        tf = cfg.chart_tf
        if tf in ctx.frames and ctx.results[tf].ok:
            chart_png = render_chart(ctx.frames[tf], ctx.results[tf], tf)
            (out / "chart.png").write_bytes(chart_png)
    (out / "report.html").write_text("\n\n=====\n\n".join(messages), encoding="utf-8")
    summary = tm.to_markdown(messages) if messages else f"Göndəriləcək dəyişiklik yoxdur ({', '.join(reasons) or 'sabit'})."
    (out / "summary.md").write_text(summary, encoding="utf-8")

    if action == "print" or args.no_send:
        print(tm.to_markdown(messages) if messages else summary)
    elif messages:
        if not (cfg.telegram_token and cfg.telegram_chat_id):
            log.error("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID təyin edilməyib")
            return 2
        from goldbt.notify.telegram import Telegram

        tg = Telegram(cfg.telegram_token, cfg.telegram_chat_id)
        if chart_png:
            tg.send_photo(chart_png, caption=f"XAUUSD {cfg.chart_tf} — {tm.e(ctx.bias_label)} ({ctx.bias_score:+.0f})")
        for m in messages:
            tg.send_message(m)
        log.info("Telegram-a %d mesaj göndərildi", len(messages))

    # Vəziyyət yalnız bazar açıq olanda və ya tam hesabatdan sonra yenilənir.
    if not args.offline and (ctx.market_open or action == "full"):
        state = dict(prev)
        state.update(bias_label=ctx.bias_label, bias_score=ctx.bias_score, setups=sorted(setup_keys(ctx.setups)),
                     updated=now.isoformat())
        if action == "full" and not args.no_send:
            state["last_full_hour"] = now.strftime("%Y-%m-%dT%H")
        save_state(args.state, state)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="goldbt", description="XAUUSD texniki + fundamental analiz botu")
    sub = parser.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("analyze", help="analiz et və (lazım olsa) Telegram-a göndər")
    a.add_argument("--mode", choices=["auto", "full", "print"], default="auto",
                   help="auto: cədvəl/dəyişiklik əsasında; full: tam hesabat; print: yalnız ekrana çap")
    a.add_argument("--config", default="config.yaml")
    a.add_argument("--state", default="state/state.json")
    a.add_argument("--out", default="out")
    a.add_argument("--offline", action="store_true", help="sintetik data (şəbəkəsiz test)")
    a.add_argument("--no-ai", action="store_true")
    a.add_argument("--no-fundamentals", action="store_true")
    a.add_argument("--no-send", action="store_true", help="Telegram-a göndərmə, ekrana çap et")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if args.cmd == "analyze":
        return cmd_analyze(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
