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


# ---------- təqvimin ehtiyat nüsxəsi ----------
def _calendar_frame(now):
    return pd.DataFrame([
        {"title": "CPI m/m", "country": "USD", "impact": "High", "time": now + pd.Timedelta(hours=2), "forecast": "0.3%", "previous": "0.2%", "actual": ""},
        {"title": "ECB Rate", "country": "EUR", "impact": "High", "time": now + pd.Timedelta(hours=3), "forecast": "", "previous": "", "actual": ""},
        {"title": "Retail", "country": "USD", "impact": "Medium", "time": now + pd.Timedelta(hours=1), "forecast": "", "previous": "", "actual": ""},
        {"title": "NFP", "country": "USD", "impact": "High", "time": now - pd.Timedelta(hours=5), "forecast": "150K", "previous": "120K", "actual": "180K"},
    ])


def _offline_sources(monkeypatch, calendar):
    """FRED/COT/xəbər sorğularını söndürür; təqvim sorğusunun neçə dəfə çağırıldığını sayır."""
    from goldbt.data import macro_sources as ms

    calls = {"n": 0}

    def fake_calendar(*a, **k):
        calls["n"] += 1
        if isinstance(calendar, Exception):
            raise calendar
        return calendar

    monkeypatch.setattr(ms, "fetch_all_fred", lambda start: {})
    monkeypatch.setattr(ms, "fetch_cot", lambda *a, **k: pd.DataFrame())
    monkeypatch.setattr(ms, "fetch_calendar", fake_calendar)
    return calls


def test_calendar_cache_keeps_usd_high_and_roundtrips():
    from goldbt.fundamental.macro import calendar_from_cache, calendar_to_cache, week_key

    now = pd.Timestamp("2026-12-14 10:00", tz="UTC")
    cache = calendar_to_cache(_calendar_frame(now), now)
    assert cache["week"] == week_key(now) == "2026-12-13"
    assert [e["title"] for e in cache["events"]] == ["NFP", "CPI m/m"]
    assert cache["events"][1]["actual"] is None
    up, recent, risk = calendar_events(calendar_from_cache(cache), now)
    assert [e["title"] for e in up] == ["CPI m/m"] and [e["title"] for e in recent] == ["NFP"] and "CPI" in risk


def test_fundamentals_fetch_saves_cache(monkeypatch):
    from goldbt.fundamental.macro import analyze_fundamentals

    now = pd.Timestamp("2026-12-14 10:00", tz="UTC")
    calls = _offline_sources(monkeypatch, _calendar_frame(now))
    res = analyze_fundamentals(now, fetch_news=False)
    assert calls["n"] == 1
    assert [e["title"] for e in res.upcoming] == ["CPI m/m"]
    assert res.calendar_cache["fetched_utc"] == "2026-12-14T10:00:00Z" and res.calendar_note is None
    assert not any("təqvim" in e for e in res.errors)


def test_fundamentals_use_cache_when_source_fails(monkeypatch):
    from goldbt.fundamental.macro import analyze_fundamentals, calendar_to_cache

    fetched = pd.Timestamp("2026-12-14 07:20", tz="UTC")
    cache = calendar_to_cache(_calendar_frame(pd.Timestamp("2026-12-14 10:00", tz="UTC")), fetched)
    now = pd.Timestamp("2026-12-14 10:00", tz="UTC")
    calls = _offline_sources(monkeypatch, RuntimeError("429 Client Error: Too Many Requests"))
    res = analyze_fundamentals(now, fetch_news=False, calendar_cache=cache)
    assert calls["n"] == 1
    assert [e["title"] for e in res.upcoming] == ["CPI m/m"] and res.event_risk
    assert res.calendar_cache is cache
    assert res.calendar_note and "14.12 07:20" in res.calendar_note
    # Yoxlama siyahısı "təqvim" sözünü səhv kimi oxuyur: nüsxə varsa səhv yazılmır.
    assert not any("təqvim" in e for e in res.errors)


def test_fresh_cache_skips_request(monkeypatch):
    from goldbt.fundamental.macro import analyze_fundamentals, calendar_to_cache

    now = pd.Timestamp("2026-12-14 10:00", tz="UTC")
    cache = calendar_to_cache(_calendar_frame(now), now - pd.Timedelta(minutes=20))
    calls = _offline_sources(monkeypatch, RuntimeError("çağırılmamalı idi"))
    res = analyze_fundamentals(now, fetch_news=False, calendar_cache=cache)
    assert calls["n"] == 0
    assert [e["title"] for e in res.upcoming] == ["CPI m/m"] and res.calendar_note is None


def test_last_week_cache_is_not_used(monkeypatch):
    from goldbt.fundamental.macro import analyze_fundamentals, calendar_to_cache

    old = pd.Timestamp("2026-12-11 15:00", tz="UTC")  # keçən həftə (cümə)
    cache = calendar_to_cache(_calendar_frame(old), old)
    now = pd.Timestamp("2026-12-14 10:00", tz="UTC")
    calls = _offline_sources(monkeypatch, RuntimeError("429"))
    res = analyze_fundamentals(now, fetch_news=False, calendar_cache=cache)
    assert calls["n"] == 1
    assert res.upcoming == [] and res.calendar_cache is None and res.calendar_note is None
    assert "iqtisadi təqvim alınmadı" in res.errors


def test_eurusd_calendar_only_no_score(monkeypatch):
    """EUR/USD: FRED və COT sorğusu getmir, bal yoxdur; təqvim ABŞ və Avrozona xəbərlərini göstərir."""
    from goldbt.config import load_config
    from goldbt.data import macro_sources as ms
    from goldbt.fundamental.macro import analyze_fundamentals, calendar_to_cache

    inst = load_config("config.eurusd.yaml").instrument
    now = pd.Timestamp("2026-12-14 10:00", tz="UTC")
    cal = pd.concat([_calendar_frame(now), pd.DataFrame([
        {"title": "ECB Press Conference", "country": "EUR", "impact": "High", "time": now + pd.Timedelta(hours=1),
         "forecast": "", "previous": "", "actual": ""},
        {"title": "BoE Rate", "country": "GBP", "impact": "High", "time": now + pd.Timedelta(hours=2),
         "forecast": "", "previous": "", "actual": ""},
    ])], ignore_index=True)
    calls = _offline_sources(monkeypatch, cal)
    monkeypatch.setattr(ms, "fetch_all_fred", lambda start: (_ for _ in ()).throw(AssertionError("FRED çağırılmamalı")))
    monkeypatch.setattr(ms, "fetch_cot", lambda *a, **k: (_ for _ in ()).throw(AssertionError("COT çağırılmamalı")))
    seen = {}
    monkeypatch.setattr(ms, "fetch_headlines", lambda **k: seen.update(k) or [])
    res = analyze_fundamentals(now, calendar_cache=None, inst=inst)
    assert calls["n"] == 1 and seen["query"] == inst.news_query
    assert res.score is None and res.components == [] and res.errors == []
    assert res.label == "Hesablanmır" and "EURUSD" in res.note
    assert [e["title"] for e in res.upcoming] == ["ECB Press Conference", "CPI m/m", "ECB Rate"]  # GBP yoxdur
    assert res.event_risk.startswith("60 dəq sonra") and "EUR ECB" in res.event_risk
    assert res.calendar_cache["countries"] == ["EUR", "USD"]
    # Qızılın (yalnız USD) nüsxəsi EUR/USD üçün yaramır və əksinə.
    gold_cache = calendar_to_cache(cal, now - pd.Timedelta(minutes=5))
    calls["n"] = 0
    analyze_fundamentals(now, fetch_news=False, calendar_cache=gold_cache, inst=inst)
    assert calls["n"] == 1
    calls["n"] = 0
    monkeypatch.setattr(ms, "fetch_all_fred", lambda start: {})
    monkeypatch.setattr(ms, "fetch_cot", lambda *a, **k: pd.DataFrame())
    gold = analyze_fundamentals(now, fetch_news=False, calendar_cache=res.calendar_cache)
    assert calls["n"] == 1 and [e["title"] for e in gold.upcoming] == ["CPI m/m"]
