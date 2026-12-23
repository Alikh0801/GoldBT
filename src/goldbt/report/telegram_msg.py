"""Telegram üçün HTML mesajlar (limit: 4096 simvol)."""

from __future__ import annotations

import html
import re

import pandas as pd

from goldbt.fundamental.macro import FundamentalResult
from goldbt import instrument
from goldbt.technical.mtf import MTFResult
from goldbt.technical.scoring import TFAnalysis
from goldbt.technical.setup import Setup, Wait

TG_LIMIT = 4096
EMOJI = {"Güclü alış": "🟢🟢", "Alış": "🟢", "Neytral": "⚪", "Satış": "🔴", "Güclü satış": "🔴🔴", "Data yoxdur": "❔"}
DISCLAIMER = "<i>Bu, avtomatik analizdir, maliyyə məsləhəti deyil. Qərar və risk sizindir.</i>"


def e(text: object) -> str:
    return html.escape(str(text), quote=False)


def fmt(x: float | None, nd: int | None = None) -> str:
    """Qiymət: nd verilməsə alətin rəqəm sayı (qızıl 2)."""
    nd = instrument.DIGITS if nd is None else nd
    return "—" if x is None or pd.isna(x) else f"{x:.{nd}f}"


def header(price: float, now: pd.Timestamp, bias_label: str, bias_score: float, tech: MTFResult,
           fund: FundamentalResult, name: str = "XAUUSD") -> str:
    fund_txt = "—" if fund.score is None else f"{fund.score:+.0f}"
    lines = [
        f"🟡 <b>{e(name)} — analiz</b>",
        f"🕐 {now.strftime('%d.%m.%Y %H:%M')} UTC | Qiymət: <b>{fmt(price)}</b>",
        "",
        f"<b>Ümumi bias:</b> {EMOJI.get(bias_label, '')} <b>{e(bias_label)}</b> ({bias_score:+.0f})",
        f"Texniki: {tech.score:+.0f} (TF uyğunluğu {tech.alignment:.0%}) | Fundamental: {fund_txt}",
    ]
    if fund.event_risk:
        lines.append(f"⚠️ {e(fund.event_risk)}")
    return "\n".join(lines)


def horizons_block(tech: MTFResult) -> str:
    lines = ["<b>Ticarət üslubları üzrə</b>"]
    for h in tech.horizons:
        lines.append(f"{EMOJI.get(h.label, '')} {e(h.name)} ({'/'.join(h.tfs)}): "
                     f"<b>{e(h.label)}</b> {h.score:+.0f} · uyğunluq {h.alignment:.0%}")
    return "\n".join(lines)


def tf_table(results: dict[str, TFAnalysis]) -> str:
    rows = ["TF   Bal  Siqnal       RSI ADX"]
    for tf, r in results.items():
        if not r.ok:
            rows.append(f"{tf:<4} —    data azdır")
            continue
        adx = "—" if r.metrics.get("adx") is None else f"{r.metrics['adx']:.0f}"
        rows.append(f"{tf:<4} {r.score:+4.0f} {r.label:<12} {r.metrics['rsi']:3.0f} {adx:>3}")
    return "<b>Taymfreymlər</b>\n<pre>" + e("\n".join(rows)) + "</pre>"


def waiting_block(waiting: list[Wait]) -> str | None:
    """Qarşı səviyyəyə görə verilməyən ideyalar: nəyi gözləmək lazımdır."""
    if not waiting:
        return None
    lines = ["<b>Gözləmə</b> (qiymət qarşı səviyyənin yanındadır, ideya verilmir)"]
    for w in waiting:
        name = "müqavimətin" if w.is_long else "dəstəyin"
        back = None if w.free_from is None else (f"qiymət {fmt(min(w.free_from, w.zone))}–{fmt(max(w.free_from, w.zone))} "
                                                 f"zonasına {'ensin' if w.is_long else 'qalxsın'} və ya ")
        lines += [
            f"⏳ <b>{e(w.horizon_name)} · {w.tf} · {w.direction}</b>: qiymət {name} ({fmt(w.level)}) yanındadır",
            f"• Gözlənilir: {back or ''}{w.tf} şamı "
            f"{fmt(w.break_level)} səviyyəsindən {'yuxarı' if w.is_long else 'aşağı'} bağlansın",
        ]
    return "\n".join(lines)


def setups_block(setups: list[Setup]) -> str:
    if not setups:
        return "<b>Ticarət ideyaları</b>\nHazırda şərtlərə uyğun güclü ideya yoxdur (konfluens zəifdir)."
    lines = ["<b>Ticarət ideyaları</b>"]
    for s in setups:
        icon = "🟢" if s.is_long else "🔴"
        lines += [
            f"{icon} <b>{e(s.horizon_name)} · {s.tf} · {s.direction}</b> (etibar: {s.confidence})",
            f"Giriş: {fmt(s.entry_low)}–{fmt(s.entry_high)}",
            f"SL: {fmt(s.stop_loss)} | TP1: {fmt(s.tp1)} | TP2: {fmt(s.tp2)}",
        ]
        lines += [f"• {e(n)}" for n in s.notes]
    return "\n".join(lines)


def levels_block(results: dict[str, TFAnalysis], tech: MTFResult, tfs: tuple[str, ...] = ("H1", "H4", "D1", "W1")) -> str:
    lines = ["<b>Açar səviyyələr</b>"]
    for tf in tfs:
        r = results.get(tf)
        if r is None or not r.ok:
            continue
        res = ", ".join(fmt(lv['price']) for lv in r.levels.get("resistance", [])) or "—"
        sup = ", ".join(fmt(lv['price']) for lv in r.levels.get("support", [])) or "—"
        lines.append(f"{tf}: müqavimət {res} | dəstək {sup}")
    for name, p in tech.pivots.items():
        lines.append(f"{name} pivot: P {fmt(p['P'])} · R1 {fmt(p['R1'])} · S1 {fmt(p['S1'])} · R2 {fmt(p['R2'])} · S2 {fmt(p['S2'])}")
    fib_tf = results.get("D1")
    if fib_tf and fib_tf.ok and fib_tf.fib:
        f = fib_tf.fib
        lv = " · ".join(f"{k[:5]}: {fmt(v)}" for k, v in f["levels"].items())
        lines.append(f"D1 Fibonacci ({e(f['direction'])} {fmt(f['swing_low'])}–{fmt(f['swing_high'])}): {lv}")
    return "\n".join(lines)


def warnings_block(results: dict[str, TFAnalysis]) -> str | None:
    items = []
    for tf, r in results.items():
        if r.ok:
            items += [f"{tf}: {w}" for w in r.warnings]
            if r.divergence.get("type"):
                items.append(f"{tf}: {r.divergence['type']} RSI divergensiyası")
    if not items:
        return None
    return "<b>Diqqət</b>\n" + "\n".join(f"• {e(x)}" for x in items[:10])


def fundamental_block(fund: FundamentalResult) -> str:
    title = "—" if fund.score is None else f"{EMOJI.get(fund.label, '')} {e(fund.label)} ({fund.score:+.0f})"
    lines = [f"🏦 <b>Fundamental fon</b>: {title}"]
    for c in fund.components:
        icon = "🟢" if c.score >= 0.25 else "🔴" if c.score <= -0.25 else "⚪"
        lines.append(f"{icon} <b>{e(c.name)}</b>: {e(c.value)}\n   ↳ {e(c.note)}")
    if fund.note:
        lines.append("<i>" + e(fund.note) + "</i>")
    if fund.errors:
        lines.append("<i>" + e("; ".join(fund.errors)) + "</i>")
    return "\n".join(lines)


def _event_line(ev: dict) -> str:
    t = pd.Timestamp(ev["time"]).tz_convert("UTC").strftime("%d.%m %H:%M")
    extra = []
    for key, name in (("actual", "faktiki"), ("forecast", "proqnoz"), ("previous", "əvvəlki")):
        if ev.get(key):
            extra.append(f"{name} {ev[key]}")
    title = ev["title"] if ev.get("country") in (None, "USD") else f"{ev['country']} {ev['title']}"
    return f"• {t} — {e(title)}" + (f" ({e(', '.join(extra))})" if extra else "")


def calendar_block(fund: FundamentalResult) -> str | None:
    if not fund.upcoming and not fund.recent:
        return "📅 Yaxın 48 saatda yüksək təsirli xəbər yoxdur."
    lines = []
    if fund.upcoming:
        lines.append("📅 <b>Yaxın 48 saat (yüksək təsir)</b>")
        lines += [_event_line(ev) for ev in fund.upcoming[:8]]
    if fund.recent:
        lines.append("🗞 <b>Son 24 saat</b>")
        lines += [_event_line(ev) for ev in fund.recent[:6]]
    return "\n".join(lines)


def split_message(text: str, limit: int = TG_LIMIT) -> list[str]:
    """Bölmələr (boş sətir) üzrə bölür ki, HTML teqləri qırılmasın."""
    parts, cur = [], ""
    for block in text.split("\n\n"):
        cand = block if not cur else cur + "\n\n" + block
        if len(cand) <= limit:
            cur = cand
            continue
        if cur:
            parts.append(cur)
        while len(block) > limit:  # tək bölmə çox uzundursa, sətirlərə görə kəs
            cut = block.rfind("\n", 0, limit)
            cut = cut if cut > 0 else limit
            parts.append(block[:cut])
            block = block[cut:].lstrip("\n")
        cur = block
    if cur:
        parts.append(cur)
    return parts


def full_report(ctx) -> list[str]:
    tech_part = "\n\n".join(x for x in [
        header(ctx.price, ctx.now, ctx.bias_label, ctx.bias_score, ctx.tech, ctx.fund, ctx.name),
        horizons_block(ctx.tech),
        tf_table(ctx.results),
        setups_block(ctx.setups),
        waiting_block(ctx.waiting),
        levels_block(ctx.results, ctx.tech),
        warnings_block(ctx.results),
    ] if x)
    fund_part = "\n\n".join(x for x in [
        fundamental_block(ctx.fund),
        calendar_block(ctx.fund),
        ("🤖 <b>AI şərhi</b>\n" + e(ctx.commentary)) if ctx.commentary else None,
        DISCLAIMER,
    ] if x)
    return split_message(tech_part) + split_message(fund_part)


def alert_message(ctx, reasons: list[str], site_url: str | None = None) -> list[str]:
    """Qısa bildiriş: nə dəyişib + üslublar + sayta link. reasons boşdursa qısa xülasədir."""
    name = e(ctx.name)
    title = f"🔔 <b>{name} — siqnal yeniləməsi</b>" if reasons else f"🟡 <b>{name} — qısa xülasə</b>"
    lines = [
        title,
        f"Qiymət: <b>{fmt(ctx.price)}</b> | {ctx.now.strftime('%d.%m %H:%M')} UTC",
        f"Ümumi bias: {EMOJI.get(ctx.bias_label, '')} <b>{e(ctx.bias_label)}</b> ({ctx.bias_score:+.0f})",
        "",
    ]
    lines += [f"• {e(r)}" for r in reasons]
    body = "\n".join(lines).rstrip() + "\n\n" + horizons_block(ctx.tech)
    new = [s for s in ctx.setups if f"{s.horizon_key}:{s.direction}" in ctx.new_setup_keys]
    if new:
        body += "\n\n" + setups_block(new)
    if ctx.fund.event_risk:
        body += f"\n\n⚠️ {e(ctx.fund.event_risk)}"
    if site_url:
        body += f'\n\n📊 <a href="{html.escape(site_url, quote=True)}">Tam analiz saytda</a>'
    body += "\n\n" + DISCLAIMER
    return split_message(body)


def to_markdown(messages: list[str]) -> str:
    """GitHub Actions 'Job summary' üçün sadə markdown versiya."""
    out = []
    for m in messages:
        m = m.replace("<pre>", "\n```\n").replace("</pre>", "\n```\n")
        m = re.sub(r"</?b>", "**", m)
        m = re.sub(r"</?i>", "_", m)
        m = re.sub(r"<[^>]+>", "", m)
        out.append(html.unescape(m))
    return "\n\n---\n\n".join(out).replace("\n", "  \n")
