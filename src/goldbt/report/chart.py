"""Şam qrafiki (PNG): EMA 20/50/200, Supertrend, dəstək/müqavimət."""

from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from goldbt.technical import indicators as ind  # noqa: E402
from goldbt.instrument import fmt  # noqa: E402
from goldbt.technical.scoring import TFAnalysis  # noqa: E402


def render_chart(df: pd.DataFrame, analysis: TFAnalysis, tf: str, bars: int = 120, name: str = "XAUUSD") -> bytes:
    full = df.copy()
    full["ema20"] = ind.ema(full["close"], 20)
    full["ema50"] = ind.ema(full["close"], 50)
    full["ema200"] = ind.ema(full["close"], 200)
    stt = ind.supertrend(full)
    full["st"], full["st_dir"] = stt["line"], stt["dir"]
    d = full.iloc[-bars:]
    x = np.arange(len(d))

    fig, ax = plt.subplots(figsize=(11, 5.5), dpi=110)
    fig.patch.set_facecolor("#111418")
    ax.set_facecolor("#111418")
    up = d["close"] >= d["open"]
    colors = np.where(up, "#26a69a", "#ef5350")
    ax.vlines(x, d["low"], d["high"], colors=colors, linewidth=0.8)
    body_lo = np.minimum(d["open"], d["close"])
    body_h = np.maximum((d["close"] - d["open"]).abs(), 1e-6)
    ax.bar(x, body_h, bottom=body_lo, color=colors, width=0.6)

    for col, color, label in (("ema20", "#f0b90b", "EMA20"), ("ema50", "#42a5f5", "EMA50"), ("ema200", "#ab47bc", "EMA200")):
        if d[col].notna().any():
            ax.plot(x, d[col], color=color, linewidth=1.1, label=label)
    for direction, color in ((1, "#26a69a"), (-1, "#ef5350")):
        st = d["st"].where(d["st_dir"] == direction)
        ax.plot(x, st, color=color, linewidth=1.0, linestyle=":")

    for lv in analysis.levels.get("resistance", []):
        ax.axhline(lv["price"], color="#ef5350", alpha=0.45, linewidth=0.9, linestyle="--")
        ax.text(len(d) + 0.5, lv["price"], fmt(lv['price']), color="#ef5350", fontsize=8, va="center")
    for lv in analysis.levels.get("support", []):
        ax.axhline(lv["price"], color="#26a69a", alpha=0.45, linewidth=0.9, linestyle="--")
        ax.text(len(d) + 0.5, lv["price"], fmt(lv['price']), color="#26a69a", fontsize=8, va="center")

    step = max(1, len(d) // 8)
    date_fmt = "%d.%m" if tf in ("D1", "W1", "MN") else "%d.%m %H:%M"
    ax.set_xticks(x[::step])
    ax.set_xticklabels([t.strftime(date_fmt) for t in d.index[::step]], rotation=0, fontsize=8, color="#c9d1d9")
    ax.tick_params(axis="y", colors="#c9d1d9", labelsize=8)
    for spine in ax.spines.values():
        spine.set_color("#30363d")
    ax.grid(color="#30363d", linewidth=0.4, alpha=0.6)
    ax.set_xlim(-1, len(d) + 6)
    ax.set_title(f"{name} {tf} — bal {analysis.score:+.0f} ({analysis.label})", color="#e6edf3", fontsize=11)
    ax.legend(loc="upper left", fontsize=8, facecolor="#161b22", edgecolor="#30363d", labelcolor="#c9d1d9")
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=fig.get_facecolor())
    plt.close(fig)
    return buf.getvalue()
