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


# ---------- FRED cavab verməyəndə: nüsxə və mənbələrin payı ----------
def _bull_fred():
    return {"DFII10": series(2.3, 1.9), "DTWEXBGS": series(125, 120), "DGS2": series(4.2, 3.8),
            "T10YIE": series(2.2, 2.4), "VIXCLS": series(20, 28)}


def _cot_bearish():
    """Həftəlik axın satışa, mövqe normal diapazonda: COT -0.5."""
    idx = pd.date_range("2024-01-02", periods=100, freq="W-TUE")
    net = pd.Series([50_000.0 + (i % 7) * 1000 for i in range(98)] + [55_000.0, 53_000.0], index=idx)
    cot = pd.DataFrame({"open_interest_all": 500_000.0, "mm_net": net})
    cot["mm_net_pct_oi"] = 100 * cot["mm_net"] / cot["open_interest_all"]
    return cot


def _macro_sources(monkeypatch, fred):
    from goldbt.data import macro_sources as ms

    monkeypatch.setattr(ms, "fetch_all_fred", lambda start: dict(fred))
    monkeypatch.setattr(ms, "fetch_cot", lambda *a, **k: _cot_bearish())
    monkeypatch.setattr(ms, "fetch_calendar", lambda *a, **k: pd.DataFrame(columns=["title", "country", "impact", "time"]))


def test_cot_alone_does_not_make_a_score():
    """21.12-dəki hal: FRED alınmadı, yalnız COT (çəki 0.10) qaldı. Əvvəl bu, -50 'Güclü satış' verirdi."""
    c = score_cot(_cot_bearish())
    assert c.score == -0.5
    res = build_result([c], [], [], None, [], ["FRED: ... alınmadı"])
    assert res.score is None and res.label == "Data yarımçıqdır"
    assert res.coverage == 0.1 and "10%" in res.note and "real gəlirlik" in res.note


def test_partial_data_scores_with_coverage_note():
    fred = _bull_fred()
    del fred["VIXCLS"]
    res = build_result(score_fred(fred), [], [], None, [], [])
    assert res.score is not None and res.coverage == 0.8
    assert "80%" in res.note and "VIX" in res.note and "COT" in res.note


def test_full_data_has_no_note():
    from goldbt.fundamental.macro import score_cot as sc

    res = build_result(score_fred(_bull_fred()) + [sc(_cot_bearish())], [], [], None, [], [])
    assert res.coverage == 1.0 and res.note is None


def test_fred_failure_uses_recent_cache(monkeypatch):
    from goldbt.fundamental.macro import analyze_fundamentals

    t1 = pd.Timestamp("2026-12-18 09:00", tz="UTC")
    _macro_sources(monkeypatch, _bull_fred())
    ok = analyze_fundamentals(t1, fetch_news=False)
    assert ok.coverage == 1.0 and ok.note is None
    assert set(ok.macro_cache["items"]) == {"real_yield", "dollar", "fed", "breakeven", "vix", "cot"}
    assert ok.macro_cache["items"]["dollar"]["fetched_utc"] == "2026-12-18T09:00:00Z"

    t2 = pd.Timestamp("2026-12-21 03:54", tz="UTC")
    _macro_sources(monkeypatch, {})  # FRED 403
    res = analyze_fundamentals(t2, fetch_news=False, macro_cache=ok.macro_cache)
    assert res.coverage == 1.0 and res.score == ok.score
    assert "FRED: DFII10, DGS10, DGS2, T10YIE, DTWEXBGS, VIXCLS alınmadı" in res.errors
    assert res.note and "18.12 09:00" in res.note and "real gəlirlik" in res.note
    dollar = next(c for c in res.components if c.key == "dollar")
    assert "18.12-də alınıb" in dollar.note
    # Nüsxə yenilənmir: köhnə FRED dəyərləri öz vaxtı ilə qalır, COT bu dəfə alındığı üçün yenilənir.
    items = res.macro_cache["items"]
    assert items["dollar"]["fetched_utc"] == "2026-12-18T09:00:00Z" and "alınıb" not in items["dollar"]["note"]
    assert items["cot"]["fetched_utc"] == "2026-12-21T03:54:00Z"


def test_old_cache_is_dropped(monkeypatch):
    from goldbt.fundamental.macro import analyze_fundamentals

    t1 = pd.Timestamp("2026-12-10 09:00", tz="UTC")
    _macro_sources(monkeypatch, _bull_fred())
    ok = analyze_fundamentals(t1, fetch_news=False)

    _macro_sources(monkeypatch, {})
    res = analyze_fundamentals(pd.Timestamp("2026-12-21 03:54", tz="UTC"), fetch_news=False, macro_cache=ok.macro_cache)
    assert res.score is None and res.label == "Data yarımçıqdır" and res.coverage == 0.1
    assert [c.key for c in res.components] == ["cot"]
    assert set(res.macro_cache["items"]) == {"cot"}  # vaxtı keçmiş FRED dəyərləri nüsxədən silinir


def test_broken_cache_is_ignored(monkeypatch):
    from goldbt.fundamental.macro import analyze_fundamentals

    _macro_sources(monkeypatch, {})
    bad = {"items": {"dollar": {"name": "x", "score": "abc", "fetched_utc": "2026-12-20T00:00:00Z"},
                     "vix": {"name": "VIX", "value": "1", "score": 9, "note": "", "fetched_utc": "2026-12-20T00:00:00Z"},
                     "fed": "pozuq"}}
    res = analyze_fundamentals(pd.Timestamp("2026-12-21 03:54", tz="UTC"), fetch_news=False, macro_cache=bad)
    assert [c.key for c in res.components] == ["cot"] and res.score is None


def test_blend_weight_follows_coverage():
    from goldbt.analysis import blend_weights
    from goldbt.config import load_config
    from goldbt.fundamental.macro import FundamentalResult

    cfg = load_config()
    full = FundamentalResult(score=40.0, label="", coverage=1.0)
    part = FundamentalResult(score=40.0, label="", coverage=0.6)
    none = FundamentalResult(score=None, label="Data yarımçıqdır", coverage=0.1)
    assert blend_weights(cfg, full) == (cfg.blend_technical, cfg.blend_fundamental)
    wt, wf = blend_weights(cfg, part)
    assert abs(wf - cfg.blend_fundamental * 0.6) < 1e-9 and abs(wt + wf - 1.0) < 1e-9
    assert blend_weights(cfg, none)[1] == 0.0


def test_partial_fund_weakens_confidence():
    from goldbt.technical.setup import _confidence

    full = _confidence(50, 0.8, -50, long=False)[1]
    part = _confidence(50, 0.8, -50, long=False, fund_weight=0.1)[1]
    unknown = _confidence(50, 0.8, None, long=False)[1]
    assert full > part and abs(part - unknown) < 0.02


def test_fred_api_key_is_not_leaked(monkeypatch, caplog):
    """FRED_API_KEY varsa rəsmi API istifadə olunur; xəta mesajında və logda açar görünmür."""
    import logging

    import requests

    from goldbt.data import macro_sources as ms

    secret = "k" * 32
    monkeypatch.setenv("FRED_API_KEY", secret)

    class Resp:
        def __init__(self, code, data=None):
            self.status_code, self._data = code, data

        def json(self):
            return self._data

    def fake_get(url, params=None, timeout=None):
        if url == ms.FRED_API:
            assert params["api_key"] == secret and params["file_type"] == "json"
            if params["series_id"] == "VIXCLS":
                raise requests.ConnectionError(f"Max retries exceeded with url: {url}?api_key={secret}")
            if params["series_id"] == "DGS2":
                return Resp(403)
            return Resp(200, {"observations": [{"date": "2026-12-17", "value": "1.80"},
                                               {"date": "2026-12-18", "value": "."}]})
        raise requests.HTTPError("403 Client Error: Forbidden")

    monkeypatch.setattr(ms.requests, "get", fake_get)
    with caplog.at_level(logging.WARNING):
        fred = ms.fetch_all_fred("2026-06-01")
    assert set(fred) == {"DFII10", "DGS10", "T10YIE", "DTWEXBGS"}
    assert fred["DFII10"].tolist() == [1.8]
    assert secret not in caplog.text and "HTTP 403" in caplog.text and "ConnectionError" in caplog.text
