import pandas as pd

from goldbt.fundamental.macro import build_result, calendar_events, score_cot, score_fred


def series(start, end, n=40):
    idx = pd.bdate_range("2026-10-01", periods=n)
    return pd.Series([start + (end - start) * i / (n - 1) for i in range(n)], index=idx)


def test_bullish_macro_backdrop():
    fred = {
        "DFII10": series(2.3, 1.9),      # real gəlirlik düşür
        "DTWEXBGS": series(125, 120),    # dollar zəifləyir
        "DGS2": series(4.2, 3.8),        # FED yumşalma
        "T10YIE": series(2.2, 2.4),      # inflyasiya gözləntisi artır
        "VIXCLS": series(20, 28),
    }
    comps = score_fred(fred)
    assert {c.key for c in comps} == {"real_yield", "dollar", "fed", "breakeven", "vix"}
    assert all(c.score > 0 for c in comps)
    res = build_result(comps, [], [], None, [], [])
    assert res.score > 40 and res.label == "Güclü alış"


def test_bearish_macro_backdrop():
    fred = {"DFII10": series(1.8, 2.3), "DTWEXBGS": series(118, 124)}
    res = build_result(score_fred(fred), [], [], None, [], [])
    assert res.score < -40


def test_no_data():
    res = build_result([], [], [], None, [], ["x"])
    assert res.score is None and res.label == "Data yoxdur"


def test_cot_crowded_long_is_contrarian():
    idx = pd.date_range("2024-01-02", periods=100, freq="W-TUE")
    net = pd.Series(range(100), index=idx, dtype=float) * 1000
    cot = pd.DataFrame({"open_interest_all": 500_000.0, "mm_net": net})
    cot["mm_net_pct_oi"] = 100 * cot["mm_net"] / cot["open_interest_all"]
    c = score_cot(cot)
    assert c.score == 0.0  # həftəlik axın + (alış) +0.5, həddən artıq mövqe -0.5
    assert "həddən artıq" in c.note


def test_calendar_filters_usd_high():
    now = pd.Timestamp("2026-12-14 10:00", tz="UTC")
    cal = pd.DataFrame([
        {"title": "CPI m/m", "country": "USD", "impact": "High", "time": now + pd.Timedelta(hours=2), "forecast": "0.3%", "previous": "0.2%"},
        {"title": "ECB Rate", "country": "EUR", "impact": "High", "time": now + pd.Timedelta(hours=3), "forecast": "", "previous": ""},
        {"title": "NFP", "country": "USD", "impact": "High", "time": now - pd.Timedelta(hours=5), "forecast": "150K", "previous": "120K"},
        {"title": "Retail", "country": "USD", "impact": "Medium", "time": now + pd.Timedelta(hours=1), "forecast": "", "previous": ""},
        {"title": "FOMC", "country": "USD", "impact": "High", "time": now + pd.Timedelta(days=3), "forecast": "", "previous": ""},
    ])
    upcoming, recent, risk = calendar_events(cal, now)
    assert [e["title"] for e in upcoming] == ["CPI m/m"]
    assert [e["title"] for e in recent] == ["NFP"]
    assert risk and "CPI" in risk and "120 dəq" in risk


def test_headlines_strip_source_and_unsafe_links():
    from goldbt.data.macro_sources import fetch_headlines

    rss = b"""<?xml version="1.0"?><rss><channel>
    <item><title>Gold steadies ahead of PPI - Reuters</title><source>Reuters</source>
      <link>https://news.google.com/rss/articles/abc</link><pubDate>Mon, 14 Dec 2026 06:00:00 GMT</pubDate></item>
    <item><title>XAUUSD chart image</title><source>TradingView</source><link>https://x</link></item>
    <item><title>Gold falls</title><source>Blog</source><link>javascript:alert(1)</link>
      <pubDate>Mon, 14 Dec 2026 05:00:00 GMT</pubDate></item>
    </channel></rss>"""

    class Resp:
        content = rss

        def raise_for_status(self):
            pass

    class Session:
        def get(self, *a, **k):
            return Resp()

    items = fetch_headlines(session=Session())
    assert [i["title"] for i in items] == ["Gold steadies ahead of PPI", "Gold falls"]
    assert items[0]["link"] == "https://news.google.com/rss/articles/abc"
    assert items[1]["link"] is None
