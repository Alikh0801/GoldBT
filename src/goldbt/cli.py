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
from goldbt.site.build import HISTORY_POINTS, append_history, build_site, candles_payload, history_point, latest_payload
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


def telegram_messages(action: str, run_mode: str, ctx, cfg, reasons: list[str]) -> list[str]:
    """Telegram rejiminə görə göndəriləcək mesajlar."""
    mode = cfg.telegram_mode
    if action == "print":
        return tm.full_report(ctx)
    if mode == "off":
        return []
    if mode == "full":
        if action == "full":
            return tm.full_report(ctx)
        return tm.alert_message(ctx, reasons, cfg.site_url) if action == "alert" else []
    # alerts: yalnız dəyişiklik olanda qısa bildiriş; əl ilə tam keçiddə qısa xülasə.
    if action in ("full", "alert") and reasons:
        return tm.alert_message(ctx, reasons, cfg.site_url)
    if run_mode == "full":
        return tm.alert_message(ctx, [], cfg.site_url)
    return []


def refresh_commentary(action: str, args, cfg, ctx, prev: dict) -> dict | None:
    """AI şərhi yalnız tam keçiddə yazılır; digər vaxt əvvəlki şərh saytda qalır."""
    saved = prev.get("commentary")
    if action not in ("full", "print") or args.no_ai or not cfg.ai.get("enabled", True):
        return saved
    if not cfg.anthropic_key:
        log.info("ANTHROPIC_API_KEY yoxdur — AI şərhi atlanır")
        return saved
    from goldbt.ai.commentary import write_commentary

    model = cfg.ai.get("model", "claude-opus-5-5")
    text = write_commentary(ai_payload(ctx), ctx.fund.headlines, cfg.anthropic_key, model, cfg.ai.get("effort", "medium"))
    if not text:
        return saved
    ctx.commentary = text
    return {"text": text, "generated_utc": ctx.now.strftime("%Y-%m-%dT%H:%M:%SZ"), "model": model}


def send_telegram(cfg, messages: list[str], chart_png: bytes | None, ctx) -> bool:
    if not (cfg.telegram_token and cfg.telegram_chat_id):
        log.warning("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID yoxdur — Telegram atlanır (sayt yenə yenilənir)")
        return True
    from goldbt.notify.telegram import Telegram, TelegramError

    tg = Telegram(cfg.telegram_token, cfg.telegram_chat_id)
    try:
        if chart_png:
            tg.send_photo(chart_png, caption=f"XAUUSD {cfg.chart_tf} — {tm.e(ctx.bias_label)} ({ctx.bias_score:+.0f})")
        for m in messages:
            tg.send_message(m)
    except TelegramError as exc:
        log.error("Telegram göndərilmədi: %s", exc)
        return False
    log.info("Telegram-a %d mesaj göndərildi", len(messages))
    return True


def cmd_analyze(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    now = pd.Timestamp.now(tz="UTC")
    ctx = run_analysis(cfg, now=now, offline=args.offline, fundamentals=not args.no_fundamentals)
    prev = load_state(args.state)
    action, reasons = decide(args.mode, ctx, cfg, prev)
    log.info("Bias: %s (%+.1f) | texniki %+.1f | fundamental %s | qərar: %s %s",
             ctx.bias_label, ctx.bias_score, ctx.tech.score, ctx.fund.score, action, reasons)

    commentary = refresh_commentary(action, args, cfg, ctx, prev)
    messages = telegram_messages(action, args.mode, ctx, cfg, reasons)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    chart_png = None
    if action == "print" or (action == "full" and cfg.telegram_mode == "full"):
        from goldbt.report.chart import render_chart

        tf = cfg.chart_tf
        if tf in ctx.frames and ctx.results[tf].ok:
            chart_png = render_chart(ctx.frames[tf], ctx.results[tf], tf)
            (out / "chart.png").write_bytes(chart_png)
    (out / "report.html").write_text("\n\n=====\n\n".join(messages), encoding="utf-8")
    (out / "summary.md").write_text(tm.to_markdown(tm.full_report(ctx)), encoding="utf-8")

    # ---------- sayt ----------
    record = not args.offline and (ctx.market_open or action == "full")
    history = prev.get("history", [])
    if record or args.offline:
        history = append_history(history, history_point(ctx), int(cfg.site.get("history_points", HISTORY_POINTS)))
    build_site(out / "site", latest_payload(ctx, cfg, commentary, cfg.site_url),
               candles_payload(ctx.frames, list(cfg.timeframes)), history)
    flag = out / "deploy.flag"
    deploy = ctx.market_open or action == "full" or prev.get("market_open") != ctx.market_open
    if deploy:
        flag.write_text(now.isoformat(), encoding="utf-8")
    elif flag.exists():
        flag.unlink()
    log.info("Sayt hazırdır: %s (yerləşdirmə: %s)", out / "site", "bəli" if deploy else "lazım deyil")

    # ---------- vəziyyət ----------
    sent = action != "print" and not args.no_send and bool(messages)
    if not args.offline:
        state = dict(prev)
        state.update(market_open=ctx.market_open, commentary=commentary, history=history)
        # Bias və ideyalar yalnız bazar açıq olanda və ya tam keçiddə yenilənir.
        if record:
            state.update(bias_label=ctx.bias_label, bias_score=ctx.bias_score,
                         setups=sorted(setup_keys(ctx.setups)), updated=now.isoformat())
        if action == "full" and not args.no_send:
            state["last_full_hour"] = now.strftime("%Y-%m-%dT%H")
        save_state(args.state, state)

    # ---------- Telegram ----------
    if action == "print" or args.no_send:
        print(tm.to_markdown(messages) if messages else f"Telegram-a göndəriləcək mesaj yoxdur ({', '.join(reasons) or 'dəyişiklik yoxdur'}).")
        return 0
    if sent and not send_telegram(cfg, messages, chart_png, ctx):
        return 3
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="goldbt", description="XAUUSD texniki + fundamental analiz botu")
    sub = parser.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("analyze", help="analiz et, saytı qur və (lazım olsa) Telegram-a bildiriş göndər")
    a.add_argument("--mode", choices=["auto", "full", "print"], default="auto",
                   help="auto: cədvəl/dəyişiklik əsasında; full: tam keçid (AI şərhi + sayt); print: yalnız ekrana çap")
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
