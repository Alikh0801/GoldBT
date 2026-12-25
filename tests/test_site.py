import json
import re
from pathlib import Path

import pandas as pd

from goldbt.analysis import run_analysis
from goldbt.cli import main, telegram_messages
from goldbt.config import load_config
from goldbt.site.build import append_history, build_site, candles_payload, clean, history_point, latest_payload
from goldbt.technical import indicators as ind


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

    for name in ("index.html", "style.css", "app.js", "vercel.json", "api/live.js", "api/analyze.js",
                 "api/sync.js", "api/_sync.js", "api/_code.js", "package.json", "package-lock.json",
                 "vendor/lightweight-charts.standalone.production.js"):
        assert (site / name).exists(), name
    html = (site / "index.html").read_text(encoding="utf-8")
    assert 'id="run-btn"' in html and 'id="run-code"' in html  # qrafikin altındakı analiz düyməsi
    assert 'id="mytrade"' in html and 'id="mt-entry"' in html and 'id="mt-sl"' in html and 'id="mt-tp"' in html
    assert 'id="mt-style"' in html  # izləyici üçün üslub seçimi
    # Bir neçə əməliyyat: "Əməliyyat əlavə et" düyməsi, açıq əməliyyatlar siyahısı və bağlanmışların tarixçəsi.
    assert 'id="mt-add"' in html and 'id="mt-open"' in html and 'id="mt-history"' in html
    # Cihazlar arası eyniləşdirmə: vəziyyət sətri və kod forması; server funksiyası Blob SDK ilə.
    assert 'id="mt-sync"' in html and 'id="mt-sync-form"' in html and 'id="mt-sync-code"' in html
    assert "heç yerə göndərilmir" not in html
    assert not (site / "node_modules").exists()
    pkg = json.loads((site / "package.json").read_text(encoding="utf-8"))
    assert "@vercel/blob" in pkg["dependencies"]
    assert 'id="mt-clear"' not in html
    assert 'id="riskcalc"' not in html  # lot hesabı silinib
    # Bölmələr: tablar qrafikin üstündədir (başlıqda yox); ümumi qiymətləndirmə və üslublar tablardan yuxarıda qalır.
    assert 'role="tablist"' in html
    assert 'id="t-jurnal"' not in html and 'id="p-jurnal"' not in html  # ideya jurnalı bölməsi silinib
    # Botun qrafiki: qat düymələri və xətlərin izahı; seçim brauzerdə saxlanır, həftə sonu barları göstərilmir.
    assert 'id="chart-legend"' in html and 'id="chart-key"' in html
    app = (tmp_path / "site" / "app.js").read_text(encoding="utf-8")
    assert 'LAYERS_KEY = "goldbt.layers"' in app and "function marketShut" in app and "attachPrimitive" in app
    # RSI ayrıca paneldə, öz qatı ilə; seçim cihazlar arasında da eynidir.
    assert "rsi: true" in app and "function syncRsi" in app and "function rsiTail" in app
    # Əlaqə bir anlıq itəndə sayt özü yenidən cəhd edir və internet qayıdanda dərhal göndərir.
    assert "SYNC_RETRY_MS" in app and 'addEventListener("online"' in app and "function syncWhy" in app
    assert '"rsi"' in (site / "api" / "_sync.js").read_text(encoding="utf-8")
    assert "RSI 14</dt>" in html
    assert re.search(r'<section[^>]*id="ai-block"[^>]*hidden', html)
    # Hesab 1:300: leverec yalnız marjanı dəyişir. Zərər/mənfəət və marja əməliyyatın öz lotu ilədir
    # (lotdakı vahid alətdən gəlir); lotsuz köhnə əməliyyat 0.01 sayılır.
    assert "const LEVERAGE = 300;" in app and "margin: (T.entry * T.lot * INST.lot_size) / LEVERAGE" in app and "Hesab 1:300" in html
    assert "UNIT = INST.lot_size / 100;" in app
    assert 'id="mt-lot"' in html and 'step="0.01"' in html
    assert "const lotOf = (t) => (t && lotOk(t.lot) ? t.lot : LOT_MIN);" in app
    assert "lot: roundLot(D.lot)" in app and "money: move * lot * INST.lot_size" in app
    # Analiz yalnız qızıldadır: başqa alət üçün tövsiyə olunan lot yoxdur, seçici və forma 0.01-dən başlayır.
    assert "ideaLot(s)," in app and "S.draft.lot = t ? lotOf(t) : seedLot || LOT_MIN;" in app
    for gone in ("BASE_PAIR", "function recLot", "function loadBase", "renderLotHint", "mt-lot-hint", "lotAuto"):
        assert gone not in app and gone not in html, gone
    assert "Qızılda standart lot 0.01-dir." in app
    # eurusd yalnız silinən alətlər siyahısındadır (onun əməliyyatları silinir).
    assert "EUR/USD" not in html and "ECB" not in html and "EUR/USD" not in app
    assert app.count("eurusd") == 1 and 'const REMOVED_PAIRS = ["eurusd"];' in app
    # İdeya kartında lot seçici: − / + və xana; lot dəyişdikcə stop, TP və marja yenilənir, seçim formaya keçir.
    assert 'class: "lotpick"' in app and '"aria-label": "Lotu 0.01 artır"' in app and '"aria-label": "Lotu 0.01 azalt"' in app
    assert "S.draftSeed = { style: s.horizon_key, lot: ideaLotOf(s) }" in app and ".lotpick__in" in (site / "style.css").read_text(encoding="utf-8")
    assert "lot: lot(t.lot)" in (site / "api" / "_sync.js").read_text(encoding="utf-8")
    # Alət mexanizmi (bir alətlə seçim gizlidir): data alətin qovluğundan, başqa alətin datası göstərilmir.
    assert 'id="pairs"' in html and "function renderPairs" in app and 'getJSON("data/instruments.json")' in app
    assert "`data/${inst.key}/`" in app and "function dataProblem" in app and "api/live?pair=${PAIR}" in app
    assert "JSON.stringify({ code, pair: PAIR })" in app
    # Əməliyyat alətini daşıyır və yalnız öz alətinin səhifəsində görünür.
    assert "pair: PAIR, entry: D.entry" in app and "S.trades.filter((t) => t.pair === PAIR)" in app
    # Stopdan sonrakı fasilə: ideya gizlədilmir, kartda xəbərdarlıq və yoxlama siyahısında şərt olur.
    assert "function pauseNote" in app and "s.paused_until ? pauseNote(s)" in app and "Stopdan sonrakı fasilədədir" in app
    # Bazar sakitdirsə (min_atr_rank) Intraday ideyası verilmir: səbəbi İdeyalar bölməsində yazılır.
    assert "function quietStyles" in app and "bazar sakitdir" in app and "Bazar sakit deyil" in app
    # Qiymət qarşı səviyyənin yanındadırsa (min_room_atr) ideya əvəzinə "Gözləyin" kartı çıxır.
    assert "function waitCard" in app and "ideyası verilmir" in app and "renderWaitsLive(p);" in app
    for name in ("qrafik", "ideyalar", "fundamental", "yoxlama"):
        assert f'id="t-{name}"' in html and f'id="p-{name}"' in html and f'aria-controls="p-{name}"' in html
    assert 'id="t-umumi"' not in html and 'id="quote-price"' not in html
    assert html.index('id="h-horizons"') < html.index('role="tablist"') < html.index('id="h-chart"')
    assert html.index("<header") < html.index("</header>") < html.index('role="tablist"')
    assert 'id="chart-ideas"' in html and 'id="ideas-count"' in html
    data = json.loads((site / "data" / "xauusd" / "latest.json").read_text(encoding="utf-8"))
    assert data["bias"]["label"] == ctx.bias_label
    assert [t["tf"] for t in data["timeframes"]] == list(cfg.timeframes)
    assert data["setup_rules"]["by_horizon"]["intraday"]["min_atr_rank"] == 0.3
    assert all("atr_rank" in t["metrics"] for t in data["timeframes"] if t["ok"])
    ok = [t for t in data["timeframes"] if t["ok"]]
    # Sayt siqnalları qrup-qrup göstərir: töhfələr, çəkilər və hər siqnalın izahı.
    assert all(set(t["parts"]) <= set(t["weights"]) and t["signals"][0]["detail"] for t in ok)
    assert all({"prev_high", "prev_low"} <= set(t["structure"]) for t in ok)
    assert data["commentary"]["text"] == "şərh"
    # İzləyici üslubun öz filtrlərini (məs. trend TF-i) oxuyur.
    assert data["setup_rules"]["by_horizon"] == (cfg.setup.get("by_horizon") or {})
    assert data["setup_rules"]["min_room_atr"] == cfg.setup["min_room_atr"] > 0
    assert len(data["waiting"]) == len(ctx.waiting)
    for w in data["waiting"]:
        assert {"horizon_key", "tf", "direction", "level", "level_tf", "gap", "min_gap", "free_from", "zone", "break_level"} <= set(w)
    # Kartdakı yoxlama siyahısı bu sahələri oxuyur.
    for s in data["setups"]:
        assert isinstance(s["tf_confirms"], bool) and s["fund_agrees"] in (True, False, None)

    c = json.loads((site / "data" / "xauusd" / "candles.json").read_text(encoding="utf-8"))
    h4 = c["H4"]
    assert len(h4["t"]) == len(h4["c"]) == len(h4["ema200"]) <= 300
    assert h4["t"] == sorted(set(h4["t"]))  # qrafik üçün artan və təkrarsız
    # Hər bar ya yüksəliş, ya eniş Supertrend xəttindədir.
    assert all((u is None) != (d is None) for u, d in zip(h4["st_up"][-50:], h4["st_dn"][-50:]))
    # RSI qrafikin altındakı paneldədir: analizdəki RSI ilə eynidir və 0–100 arasındadır.
    assert len(h4["rsi"]) == len(h4["t"])
    assert all(0 <= v <= 100 for v in h4["rsi"] if v is not None)
    assert h4["rsi"][-1] == round(ind.rsi(ctx.frames["H4"]["close"]).iloc[-1], 1)
    # Formalaşan şam üçün Wilder ortalamaları: bir bar irəli hesablanan RSI serverdəki düsturla eynidir.
    ag, al = h4["rsi_avg"]
    assert ag >= 0 and al >= 0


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
    assert (tmp_path / "out" / "site" / "data" / "xauusd" / "latest.json").exists()
    assert (tmp_path / "out" / "deploy.flag").exists()


def test_forming_bars_and_journal_files(tmp_path):
    from goldbt.site.build import forming_bars, journal_payload

    cfg, ctx = _ctx()
    forming = forming_bars(ctx.raw, list(cfg.timeframes), ctx.now)
    candles = candles_payload(ctx.frames, list(cfg.timeframes), ctx.raw, ctx.now)
    for tf in ("M15", "H1", "H4", "D1"):
        f = candles[tf]["forming"]
        assert f is not None and f == forming[tf]
        assert f["t"] > candles[tf]["t"][-1]  # bağlanmış barlardan sonra
        assert f["l"] <= min(f["o"], f["c"]) and f["h"] >= max(f["o"], f["c"])
    latest = latest_payload(ctx, cfg, None, None)
    site = build_site(tmp_path / "site", latest, candles, [], journal=journal_payload([], cfg),
                      backtest={"generated_utc": "2026-12-14T08:00:00Z", "calibration": [], "simulation": []})
    j = json.loads((site / "data" / "xauusd" / "journal.json").read_text(encoding="utf-8"))
    assert j["entries"] == [] and j["stats"]["all"]["closed"] == 0
    assert json.loads((site / "data" / "xauusd" / "backtest.json").read_text(encoding="utf-8"))["simulation"] == []
    assert (site / "api" / "live.js").exists()


def test_restore_from_site(monkeypatch):
    import requests

    from goldbt.state import restore_from_site

    payloads = {
        "journal.json": {"entries": [{"id": "x"}]},
        "history.json": [{"t": "2026-12-14T08:00:00Z"}],
        "backtest.json": {"generated_utc": "2026-12-14T08:00:00Z"},
    }

    class Resp:
        def __init__(self, data):
            self.status_code, self._data = 200, data

        def json(self):
            return self._data

    calls = []

    def fake_get(url, timeout):
        calls.append(url)
        return Resp(payloads[url.rsplit("/", 1)[1]])

    monkeypatch.setattr(requests, "get", fake_get)
    out = restore_from_site({"history": []}, "https://goldbt.vercel.app")
    assert out["journal"] == [{"id": "x"}] and out["backtest"]["generated_utc"]
    assert out["history"] == []  # mövcud olan üzərinə yazılmır
    assert len(calls) == 2
    assert restore_from_site({"x": 1}, None) == {"x": 1}


def test_live_price_every_30_seconds():
    # Canlı qiymət 30 saniyədə bir: sayt 30 saniyədən bir soruşur, CDN cavabı bir az az saxlayır ki,
    # bir neçə baxan olsa da Twelve Data-ya hər sorğu dövründə ən çox 1 sorğu (1 kredit) getsin.
    static = Path(__file__).resolve().parents[1] / "src" / "goldbt" / "site" / "static"
    app = (static / "app.js").read_text(encoding="utf-8")
    live = (static / "api" / "live.js").read_text(encoding="utf-8")
    assert "const LIVE_MS = 30 * 1000;" in app
    fresh = int(re.search(r"const FRESH_S = (\d+);", live).group(1))
    assert 20 <= fresh < 30


def test_online_offline_watch_modes():
    # Bir anda bir alət online: ideyalar, 30 saniyəlik canlı qiymət və analiz düyməsi yalnız onun üçündür.
    # Offline alət canlı qiymət soruşmur; açıq əməliyyatı olan offline alət izləmədədir (qiymət 15 dəqiqədən bir).
    static = Path(__file__).resolve().parents[1] / "src" / "goldbt" / "site" / "static"
    app = (static / "app.js").read_text(encoding="utf-8")
    html = (static / "index.html").read_text(encoding="utf-8")
    sync = (static / "api" / "_sync.js").read_text(encoding="utf-8")
    assert 'id="modebar"' in html and 'id="watchbar"' in html
    assert "const WATCH_MS = 15 * 60 * 1000;" in app
    assert 'const ONLINE_KEY = "goldbt.online";' in app
    assert 'return openOf(key).length ? "watch" : "offline";' in app
    assert 'if (m === "offline" || (m === "online" && !marketOpen() && !lastPriceDue())) return;' in app
    assert "const showIdeas = () => MODE() === \"online\";" in app
    # Qrafikdəki ideya qutuları (tarixçədən bağlanmış əməliyyat göstərilərkən gizlənir).
    assert "(showIdeas() && !viewing ? S.latest.setups : [])" in app
    assert "btn.disabled = busy || S.runConfigured === false || off;" in app
    assert "prefs: { layers: S.layers, view: S.view, online: S.online, upd: S.prefsUpd }" in app
    assert "fetch(`api/live?pair=${key}`)" in app and "if (b.pair !== key)" in app  # izləmə zolağı öz alətini yoxlayır
    assert "const online = typeof p.online === \"string\" && PAIR_RE.test(p.online) ? p.online : null;" in sync


def test_trades_kept_in_browser_and_old_trade_migrated():
    app = (Path(__file__).resolve().parents[1] / "src" / "goldbt" / "site" / "static" / "app.js").read_text(encoding="utf-8")
    # Əməliyyatlar siyahı kimi saxlanır; köhnə formada yazılmış tək əməliyyat itmir, siyahıya köçürülür.
    assert 'const TRADES_KEY = "goldbt.trades";' in app
    assert 'const OLD_TRADE_KEY = "goldbt.trade";' in app and "migrateOldTrade();" in app
    # Əməliyyatlar yalnız saytın öz serverinə (api/sync, kodla) gedir, başqa heç yerə.
    section = app.split("// ---------- mənim əməliyyatlarım")[1].split("// ---------- ümumi köməkçilər")[0]
    assert re.findall(r"fetch\(([^,]+),", section) == ['"api/sync"']


def test_closed_trade_shown_on_chart():
    # Tarixçədəki sətir düymədir: basanda giriş və çıxış qrafikdə, üstündə xülasə zolağı, "Qrafikdən götür" ilə bağlanır.
    static = Path(__file__).resolve().parents[1] / "src" / "goldbt" / "site" / "static"
    app = (static / "app.js").read_text(encoding="utf-8")
    html = (static / "index.html").read_text(encoding="utf-8")
    assert 'id="trade-view"' in html and "sw--path" in html
    assert 'class: "mthist__show", "aria-pressed": String(on)' in app and "onclick: () => showClosed(t.id)" in app
    assert "S.overlay.setTrade(closedGeom());" in app and "focusTrade();" in app
    assert '"Qrafikdən götür"' in app
    # Göstərmə bağlananda əvvəlki taymfreym və görünüş qayıdır.
    assert "if (!S.viewTrade) S.viewFrom = { tf: S.tf, view: S.view };" in app
    # Səviyyələr göstərilir: giriş anına qədərki şamlarla (indiki analizin səviyyələri deyil).
    assert "const at = viewing ? tradeLevels() : null;" in app
    assert "levelsAt(barsFor(S.tf), sp.i0 ?? sp.i1," in app
