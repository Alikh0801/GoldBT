"""Komanda sətri: python -m goldbt analyze --pair xauusd --mode auto|full|print"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

import pandas as pd

from goldbt import instrument
from goldbt.analysis import ai_payload, run_analysis
from goldbt.config import DEFAULT_PAIR, PAIRS, load_config
from goldbt.journal import paused_keys, update_journal
from goldbt.technical.setup import cooldown_blocks, cooldowns
from goldbt.report import telegram_msg as tm
from goldbt.site.build import (HISTORY_POINTS, append_history, build_site, candles_payload, history_point,
                               journal_payload, latest_payload)
from goldbt.site.pairs import CarryError, carry_over, registry, write_index
from goldbt.state import alert_reasons, load_pair_state, restore_from_site, save_pair_state, setup_keys

log = logging.getLogger("goldbt")


def pair_config(args: argparse.Namespace):
    """Alətin konfiqurasiyası: --config verilməyibsə PAIRS-dən. Alət açarı uyğun gəlməlidir ki,
    bir alətin datası və vəziyyəti başqasınınkına qarışmasın."""
    cfg = load_config(args.config or PAIRS[args.pair])
    if cfg.instrument.key != args.pair:
        raise SystemExit(f"{args.config}: instrument.key {cfg.instrument.key}, --pair isə {args.pair}")
    instrument.activate(cfg.instrument)
    return cfg


def decide(mode: str, ctx, cfg, prev: dict, extra: list[str] | None = None) -> tuple[str, list[str]]:
    """Nə göndərilməli: 'full', 'alert' və ya 'none'. extra: jurnal hadisələri."""
    names = {h.key: h.name for h in cfg.horizons}
    reasons, new_keys = alert_reasons(prev, ctx.bias_label, setup_keys(ctx.setups), cfg.alerts, names)
    ctx.new_setup_keys = new_keys
    if extra and cfg.alerts.get("on_idea_result", True):
        reasons = reasons + list(extra)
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
            tg.send_photo(chart_png, caption=f"{tm.e(ctx.name)} {cfg.chart_tf} — {tm.e(ctx.bias_label)} ({ctx.bias_score:+.0f})")
        for m in messages:
            tg.send_message(m)
    except TelegramError as exc:
        log.error("Telegram göndərilmədi: %s", exc)
        return False
    log.info("Telegram-a %d mesaj göndərildi", len(messages))
    return True


def cmd_analyze(args: argparse.Namespace) -> int:
    cfg = pair_config(args)
    pair = cfg.instrument.key
    now = pd.Timestamp.now(tz="UTC")
    prev, state_file = load_pair_state(pair, args.state)
    if not args.offline:
        prev = restore_from_site(prev, cfg.site_url, pair)
    ctx = run_analysis(cfg, now=now, offline=args.offline, fundamentals=not args.no_fundamentals,
                       calendar_cache=prev.get("calendar"), macro_cache=prev.get("macro"))

    # ---------- ideya jurnalı ----------
    record = not args.offline and (ctx.market_open or args.mode == "full")
    # Əvvəlcə açıq ideyalar yeni şamlarla yoxlanılır; sonra stopdan sonra fasilədə olan
    # üslub/istiqamət ideyaları ya çıxarılır (cooldown_mode: block), ya da xəbərdarlıqla qalır (warn).
    # config.yaml: setup.cooldown_mode, setup.by_horizon.*.cooldown_bars.
    journal, journal_events = update_journal(
        prev.get("journal", []), ctx.frames, [], now, ctx.price, cfg.journal.get("max_hours"), record=False)
    paused = paused_keys(journal, now, cooldowns(cfg))
    if paused:
        block = cooldown_blocks(cfg)
        names = {h.key: h.name for h in cfg.horizons}
        ctx.paused = [{"horizon_key": k.split(":")[0], "horizon_name": names.get(k.split(":")[0], k),
                       "direction": k.split(":")[1], "until": until, "blocks": block}
                      for k, until in sorted(paused.items())]
        hit = [s for s in ctx.setups if f"{s.horizon_key}:{s.direction}" in paused]
        if block:
            ctx.setups = [s for s in ctx.setups if s not in hit]
        for s in hit:
            if not block:
                s.paused_until = paused[f"{s.horizon_key}:{s.direction}"]
            log.info("İdeya stopdan sonrakı fasilədədir (%s): %s %s",
                     "gizlədildi" if block else "xəbərdarlıqla göstərilir", s.horizon_name, s.direction)
    journal, _ = update_journal(journal, ctx.frames, ctx.setups, now, ctx.price,
                                cfg.journal.get("max_hours"), record=record and args.mode != "print")
    if args.offline:  # sintetik data ilə jurnal saxlanmır
        journal, journal_events = [], []
    action, reasons = decide(args.mode, ctx, cfg, prev, journal_events)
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
            chart_png = render_chart(ctx.frames[tf], ctx.results[tf], tf, name=ctx.name)
            (out / "chart.png").write_bytes(chart_png)
    (out / "report.html").write_text("\n\n=====\n\n".join(messages), encoding="utf-8")
    (out / "summary.md").write_text(tm.to_markdown(tm.full_report(ctx)), encoding="utf-8")

    # ---------- sayt ----------
    history = prev.get("history", [])
    if record or args.offline:
        history = append_history(history, history_point(ctx), int(cfg.site.get("history_points", HISTORY_POINTS)))
    latest = latest_payload(ctx, cfg, commentary, cfg.site_url)
    build_site(out / "site", latest, candles_payload(ctx.frames, list(cfg.timeframes), ctx.raw, ctx.now), history,
               journal=journal_payload(journal, cfg), backtest=prev.get("backtest"), key=pair)
    # Sayt bütövlükdə yerləşdirilir: digər alətlərin datası canlı saytdan dəyişmədən götürülür.
    pairs = registry()
    carried, carry_failed = {}, None
    if not args.offline and cfg.site_url:
        try:
            carried = carry_over(cfg.site_url, out / "site" / "data", pair, {p["key"]: p["symbol"] for p in pairs})
        except CarryError as exc:
            carry_failed = str(exc)
            log.error("Digər alətin datası canlı saytdan alınmadı (%s): sayt yerləşdirilmir, köhnəsi qalır", exc)
    write_index(out / "site" / "data", pair, latest, carried, pairs)
    flag = out / "deploy.flag"
    deploy = carry_failed is None and (ctx.market_open or action == "full" or prev.get("market_open") != ctx.market_open)
    if deploy:
        flag.write_text(now.isoformat(), encoding="utf-8")
    elif flag.exists():
        flag.unlink()
    log.info("Sayt hazırdır: %s (yerləşdirmə: %s)", out / "site", "bəli" if deploy else "yox")

    # ---------- vəziyyət ----------
    sent = action != "print" and not args.no_send and bool(messages)
    if not args.offline:
        state = dict(prev)
        state.update(market_open=ctx.market_open, commentary=commentary, history=history)
        if ctx.fund.calendar_cache:
            state["calendar"] = ctx.fund.calendar_cache
        if ctx.fund.macro_cache is not None:
            state["macro"] = ctx.fund.macro_cache
        if args.mode != "print":
            state["journal"] = journal
        # Bias və ideyalar yalnız bazar açıq olanda və ya tam keçiddə yenilənir.
        if record:
            state.update(bias_label=ctx.bias_label, bias_score=ctx.bias_score,
                         setups=sorted(setup_keys(ctx.setups)), updated=now.isoformat())
        if action == "full" and not args.no_send:
            state["last_full_hour"] = now.strftime("%Y-%m-%dT%H")
        save_pair_state(pair, state_file, state)

    # ---------- Telegram ----------
    if action == "print" or args.no_send:
        print(tm.to_markdown(messages) if messages else f"Telegram-a göndəriləcək mesaj yoxdur ({', '.join(reasons) or 'dəyişiklik yoxdur'}).")
        return 4 if carry_failed else 0
    if sent and not send_telegram(cfg, messages, chart_png, ctx):
        return 3
    return 4 if carry_failed else 0


def cmd_backtest(args: argparse.Namespace) -> int:
    from goldbt.backtest import fetch_history, is_stale, run_backtest
    from goldbt.data.candles import synthetic_raw

    cfg = pair_config(args)
    pair = cfg.instrument.key
    now = pd.Timestamp.now(tz="UTC")
    state, state_file = load_pair_state(pair, args.state)
    if not args.offline:
        state = restore_from_site(state, cfg.site_url, pair)
    if not is_stale(state.get("backtest"), now, args.max_age_days):
        log.info("Backtest təzədir (%s), keçilir", state["backtest"]["generated_utc"])
        return 0
    if args.offline:
        sizes = {"15min": 1500, "1h": 1500, "1day": 2500}
        cfg.fetch = {k: v for k, v in sizes.items()}
        raw = synthetic_raw(cfg, now)
        result = run_backtest(cfg, raw, now, window=300, warmup=200)
    else:
        result = run_backtest(cfg, fetch_history(cfg), now)
    for c in result["calibration"]:
        s = c["summary"]
        log.info("%s, %s sonra: alış balından sonra qalxma %s (n=%d), satış balından sonra düşmə %s (n=%d), ümumi qalxma %s",
                 c["tf"], s["step"], s["buy_up"], s["buy_n"], s["sell_down"], s["sell_n"], s["base_up"])
    for sim in result["simulation"]:
        st = sim["stats"]
        log.info("%s: %d ideya, TP1 payı %s, orta %sR, cəmi %sR", sim["name"], st["closed"], st["win_rate"],
                 st["avg_r"], st["total_r"])
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    if not args.offline:
        state["backtest"] = result
        save_pair_state(pair, state_file, state)
    return 0


def cmd_research(args: argparse.Namespace) -> int:
    from goldbt.data.candles import synthetic_raw
    from goldbt.research import load_fine, load_raw, markdown, run_research
    from goldbt.research_entries import FINE_PAGES

    cfg = pair_config(args)
    now = pd.Timestamp.now(tz="UTC")
    if args.offline:
        cfg.fetch = {"15min": 2500, "1h": 2500, "1day": 2500}
        if args.study == "entries":
            cfg.fetch |= {"1min": 5000, "5min": 3000}
        result = run_research(cfg, synthetic_raw(cfg, now), now, window=300, warmup=200, study=args.study)
    else:
        cache = Path(args.cache) if args.cache else None
        raw = load_raw(cfg, cache)
        if args.study == "entries":  # Scalping üçün M1/M5 tarixçəsi
            raw = {**raw, **load_fine(cfg, cache, FINE_PAGES)}
        result = run_research(cfg, raw, now, study=args.study)
    text = markdown(result)
    print(text)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="goldbt", description="XAUUSD (qızıl) texniki + fundamental analiz botu")
    sub = parser.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--pair", choices=list(PAIRS), default=DEFAULT_PAIR,
                        help="alət: konfiqurasiya (PAIRS), vəziyyət (state/<pair>.json) və saytdakı data qovluğu")
    common.add_argument("--config", default=None, help="konfiqurasiya faylı (standart: alətin öz faylı)")
    a = sub.add_parser("analyze", parents=[common], help="analiz et, saytı qur və (lazım olsa) Telegram-a bildiriş göndər")
    a.add_argument("--mode", choices=["auto", "full", "print"], default="auto",
                   help="auto: cədvəl/dəyişiklik əsasında; full: tam keçid (AI şərhi + sayt); print: yalnız ekrana çap")
    a.add_argument("--state", default=None, help="vəziyyət faylı (standart: state/<pair>.json)")
    a.add_argument("--out", default="out")
    a.add_argument("--offline", action="store_true", help="sintetik data (şəbəkəsiz test)")
    a.add_argument("--no-ai", action="store_true")
    a.add_argument("--no-fundamentals", action="store_true")
    a.add_argument("--no-send", action="store_true", help="Telegram-a göndərmə, ekrana çap et")
    b = sub.add_parser("backtest", parents=[common], help="keçmiş data üzərində bal və ideya qaydalarını yoxla")
    b.add_argument("--state", default=None, help="vəziyyət faylı (standart: state/<pair>.json)")
    b.add_argument("--max-age-days", type=float, default=7, help="son yoxlama bundan təzədirsə keç (0 = həmişə)")
    b.add_argument("--out", default=None, help="nəticəni bu JSON faylına da yaz")
    b.add_argument("--offline", action="store_true", help="sintetik data (şəbəkəsiz test)")
    r = sub.add_parser("research", parents=[common],
                       help="Intraday/Swing ideya qaydalarının variantlarını keçmiş datada müqayisə et")
    r.add_argument("--cache", default=None, help="xam datanı bu faylda saxla/oradan götür (72 saatdan təzədirsə)")
    r.add_argument("--out", default=None, help="hesabatı bu markdown faylına da yaz")
    r.add_argument("--offline", action="store_true", help="sintetik data (şəbəkəsiz test)")
    r.add_argument("--study", choices=["rules", "filters", "levels", "entries"], default="rules",
                   help="rules: üslub qaydalarının variantları; filters: sessiya və volatillik filtrləri; "
                        "levels: dəstək/müqavimət səviyyələrində giriş; entries: botun ideyasının giriş yeri")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if args.cmd == "analyze":
        return cmd_analyze(args)
    if args.cmd == "backtest":
        return cmd_backtest(args)
    if args.cmd == "research":
        return cmd_research(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
