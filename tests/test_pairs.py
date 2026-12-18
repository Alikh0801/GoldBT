"""Alət reyestri (yalnız qızıl), data qovluqları, vəziyyət və rəqəm sayı."""

import json

import pandas as pd
import pytest

from goldbt import instrument
from goldbt.cli import main
from goldbt.config import PAIRS, load_config
from goldbt.site.pairs import CarryError, carry_over, registry, write_index
from goldbt.technical.setup import horizon_params


def _decimals(x: float) -> int:
    s = repr(float(x))
    return len(s.split(".")[1]) if "." in s else 0


def test_registry_gold_only():
    """Analiz yalnız qızıl üzərindədir: reyestrdə bir alət var."""
    from goldbt.config import DEFAULT_PAIR

    reg = {p["key"]: p for p in registry()}
    assert list(reg) == list(PAIRS) == ["xauusd"] and DEFAULT_PAIR == "xauusd"
    assert reg["xauusd"]["symbol"] == "XAU/USD" and reg["xauusd"]["digits"] == 2 and reg["xauusd"]["lot_size"] == 100
    assert reg["xauusd"]["fundamentals"] == "gold" and reg["xauusd"]["calendar_countries"] == ["USD"]
    assert horizon_params(load_config("config.yaml"), "intraday")["tp1_r"] == 1.5


def test_pair_and_config_must_match(tmp_path):
    cfg = tmp_path / "other.yaml"
    cfg.write_text(open("config.yaml", encoding="utf-8").read().replace("key: xauusd", "key: other", 1), encoding="utf-8")
    with pytest.raises(ValueError, match="instrument.key naməlumdur"):  # reyestrdə olmayan alət
        main(["analyze", "--pair", "xauusd", "--config", str(cfg), "--offline", "--mode", "print",
              "--no-ai", "--out", str(tmp_path / "out"), "--state", str(tmp_path / "s.json")])
    with pytest.raises(SystemExit):  # başqa alət seçilə bilməz
        main(["analyze", "--pair", "eurusd", "--offline", "--mode", "print", "--no-ai"])


def test_precision_follows_instrument():
    from goldbt.config import Instrument

    assert instrument.px(1.234567) == 1.23 and instrument.fmt(3612.4) == "3612.40"
    instrument.activate(Instrument(digits=5, week_open_ny=17, cost=0.00012))
    assert instrument.px(1.234567) == 1.23457 and instrument.fmt(1.0834) == "1.08340"
    assert instrument.WEEK_OPEN_NY == 17 and instrument.COST == 0.00012


def test_gold_offline_run_writes_own_folder_only(tmp_path):
    out = tmp_path / "out"
    rc = main(["analyze", "--pair", "xauusd", "--mode", "full", "--offline", "--no-ai",
               "--out", str(out), "--state", str(tmp_path / "s.json")])
    assert rc == 0
    data = out / "site" / "data"
    assert sorted(p.name for p in data.iterdir()) == ["instruments.json", "xauusd"]
    latest = json.loads((data / "xauusd" / "latest.json").read_text(encoding="utf-8"))
    assert latest["symbol"] == "XAU/USD" and latest["instrument"]["key"] == "xauusd"
    assert _decimals(latest["price"]) <= 2
    index = json.loads((data / "instruments.json").read_text(encoding="utf-8"))
    assert index["default"] == "xauusd" and [p["key"] for p in index["pairs"]] == ["xauusd"]
    assert index["pairs"][0]["generated_utc"] == latest["generated_utc"]
    assert (out / "deploy.flag").exists()


class _Resp:
    def __init__(self, status, data=None):
        self.status_code = status
        self.content = json.dumps(data).encode() if data is not None else b""

    def json(self):
        return json.loads(self.content)


class _Session:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url, timeout=None, headers=None):
        self.calls.append(url)
        r = self.routes.get(url.split("/data/", 1)[1], 404)
        return r if isinstance(r, _Resp) else _Resp(r)


# Köçürmə ümumi mexanizmdir: testdə ikinci alət şərtidir (xagusd).
SYMBOLS = {"xauusd": "XAU/USD", "xagusd": "XAG/USD"}
GOLD_FILES = {
    "xauusd/latest.json": _Resp(200, {"symbol": "XAU/USD", "generated_utc": "2026-12-17T08:00:00Z", "price": 3600.5,
                                      "market_open": True, "bias": {"score": 20, "label": "Alış"}}),
    "xauusd/candles.json": _Resp(200, {"H1": {"c": [3600.5]}}),
    "xauusd/history.json": _Resp(200, []),
    "xauusd/journal.json": _Resp(200, {"entries": []}),
}
INDEX = _Resp(200, {"pairs": [{"key": "xauusd", "generated_utc": "2026-12-17T08:00:00Z"},
                              {"key": "xagusd", "generated_utc": None}]})


def test_carry_over_copies_other_pair_unchanged(tmp_path):
    session = _Session({"instruments.json": INDEX, **GOLD_FILES})
    carried = carry_over("https://x.app", tmp_path, "xagusd", SYMBOLS, session=session)
    assert carried == {"xauusd": {"generated_utc": "2026-12-17T08:00:00Z", "price": 3600.5, "market_open": True,
                                  "bias": {"score": 20, "label": "Alış"}}}
    for name, resp in GOLD_FILES.items():
        assert (tmp_path / name).read_bytes() == resp.content
    assert not (tmp_path / "xauusd" / "backtest.json").exists()  # yoxdursa (404) problem deyil
    assert not any("xagusd/" in c for c in session.calls)  # öz datası köçürülmür


def test_carry_over_first_new_layout_and_never_analyzed(tmp_path):
    assert carry_over("https://x.app", tmp_path, "xauusd", SYMBOLS, session=_Session({})) == {}
    idx = _Resp(200, {"pairs": [{"key": "xauusd", "generated_utc": None}, {"key": "xagusd", "generated_utc": None}]})
    assert carry_over("https://x.app", tmp_path, "xagusd", SYMBOLS, session=_Session({"instruments.json": idx})) == {}


def test_removed_pair_is_not_carried(tmp_path):
    """Canlı saytda köhnə EUR/USD datası olsa da, reyestrdə olmayan alət köçürülmür (növbəti yerləşdirmədə silinir)."""
    idx = _Resp(200, {"pairs": [{"key": "xauusd", "generated_utc": "2026-12-17T08:00:00Z"},
                                {"key": "eurusd", "generated_utc": "2026-12-17T09:00:00Z"}]})
    session = _Session({"instruments.json": idx})
    assert carry_over("https://x.app", tmp_path, "xauusd", {"xauusd": "XAU/USD"}, session=session) == {}
    assert session.calls == ["https://x.app/data/instruments.json"] and not list(tmp_path.iterdir())


@pytest.mark.parametrize("routes, msg", [
    ({"instruments.json": 500}, "HTTP 500"),
    ({"instruments.json": INDEX, **{k: v for k, v in GOLD_FILES.items() if "candles" not in k}}, "candles.json: HTTP 404"),
    ({"instruments.json": INDEX, **GOLD_FILES, "xauusd/latest.json": _Resp(200, {"symbol": "XAG/USD"})}, "başqa alətə"),
])
def test_carry_over_failure_stops_deploy(tmp_path, routes, msg):
    with pytest.raises(CarryError, match=msg):
        carry_over("https://x.app", tmp_path, "xagusd", SYMBOLS, session=_Session(routes))


def test_carry_failure_in_cli_keeps_live_site(tmp_path, monkeypatch):
    """Digər alətin datası alınmasa: sayt yerləşdirilmir (deploy.flag yoxdur), vəziyyət yenə saxlanır, kod 4."""
    import goldbt.cli as cli
    from goldbt.analysis import run_analysis

    cfg = load_config("config.yaml")
    now = pd.Timestamp("2026-12-14 10:03", tz="UTC")
    monkeypatch.setattr(cli, "run_analysis", lambda *a, **k: run_analysis(cfg, now=now, offline=True))
    monkeypatch.setattr(cli, "restore_from_site", lambda prev, url, pair: prev)

    def boom(*a, **k):
        raise CarryError("instruments.json: HTTP 500")

    monkeypatch.setattr(cli, "carry_over", boom)
    state = tmp_path / "s.json"
    rc = main(["analyze", "--pair", "xauusd", "--mode", "full", "--no-ai", "--no-send",
               "--out", str(tmp_path / "out"), "--state", str(state)])
    assert rc == 4
    assert not (tmp_path / "out" / "deploy.flag").exists()
    assert json.loads(state.read_text(encoding="utf-8"))["bias_label"]


def test_write_index_keeps_registry_fields(tmp_path):
    latest = {"generated_utc": "2026-12-17T09:00:00Z", "price": 3600.5, "market_open": True,
              "bias": {"score": 20.0, "label": "Alış"}, "symbol": "XAU/USD"}
    index = write_index(tmp_path, "xauusd", latest, {}, registry())
    saved = json.loads((tmp_path / "instruments.json").read_text(encoding="utf-8"))
    assert saved == index and saved["default"] == "xauusd"
    (gold,) = saved["pairs"]
    assert gold["digits"] == 2 and gold["price"] == 3600.5 and gold["tradingview"] == "OANDA:XAUUSD"
    assert gold["bias"] == {"score": 20.0, "label": "Alış"} and "symbol" in gold and "news_query" not in gold


def test_gold_state_migrates_from_legacy_file(tmp_path, monkeypatch):
    from goldbt.state import load_pair_state, save_pair_state

    monkeypatch.chdir(tmp_path)
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "state.json").write_text(json.dumps({"bias_label": "Alış"}), encoding="utf-8")
    state, path = load_pair_state("xauusd")
    assert state == {"bias_label": "Alış"} and str(path) == "state/xauusd.json"
    assert load_pair_state("xagusd")[0] == {}  # köhnə fayl yalnız qızılındır
    save_pair_state("xauusd", path, state)
    assert not (tmp_path / "state" / "state.json").exists()
    assert load_pair_state("xauusd")[0] == {"bias_label": "Alış"}


def test_restore_from_site_per_pair(monkeypatch):
    import requests

    from goldbt.state import restore_from_site

    calls = []

    class Resp:
        def __init__(self, status, data=None):
            self.status_code, self._data = status, data

        def json(self):
            return self._data

    def fake_get(url, timeout):
        calls.append(url)
        if url.endswith("/data/history.json"):  # köhnə quruluş (yalnız qızıl)
            return Resp(200, [{"t": "old"}])
        return Resp(404)

    monkeypatch.setattr(requests, "get", fake_get)
    out = restore_from_site({"journal": [], "backtest": {}}, "https://x.app", "xauusd")
    assert out["history"] == [{"t": "old"}]
    assert calls == ["https://x.app/data/xauusd/history.json", "https://x.app/data/history.json"]
    calls.clear()
    out = restore_from_site({"journal": [], "backtest": {}}, "https://x.app", "xagusd")
    assert "history" not in out and calls == ["https://x.app/data/xagusd/history.json"]


def test_site_functions_know_the_same_pairs():
    """Saytın server funksiyalarındakı alət siyahısı config.PAIRS ilə eynidir (simvol və rəqəm sayı da)."""
    import re
    from pathlib import Path

    api = Path(__file__).resolve().parents[1] / "src" / "goldbt" / "site" / "static" / "api"
    analyze = (api / "analyze.js").read_text(encoding="utf-8")
    assert re.search(r"export const PAIRS = \[(.*?)\];", analyze).group(1) == ", ".join(f'"{k}"' for k in PAIRS)
    live = (api / "live.js").read_text(encoding="utf-8")
    found = dict((k, (sym, int(d))) for k, sym, d in re.findall(
        r'(\w+): \{ symbol: "([A-Z/]+)", digits: (\d) \}', live))
    assert found == {p["key"]: (p["symbol"], p["digits"]) for p in registry()}
    # Alətsiz köhnə əməliyyatlar standart alətə (qızıl) aiddir: server və sayt eyni fikirdədir.
    from goldbt.config import DEFAULT_PAIR

    sync = (api / "_sync.js").read_text(encoding="utf-8")
    assert f'export const LEGACY_PAIR = "{DEFAULT_PAIR}";' in sync
    app = (api.parent / "app.js").read_text(encoding="utf-8")
    assert f'const LEGACY_PAIR = "{DEFAULT_PAIR}";' in app
    # Saytdan çıxarılmış alətlər (əməliyyatları silinir): server və sayt eyni siyahını işlədir, qızıl orada yoxdur.
    removed = re.search(r'export const REMOVED_PAIRS = \[(.*?)\];', sync).group(1)
    assert removed == '"eurusd"' and f'const REMOVED_PAIRS = [{removed}];' in app
    assert not set(re.findall(r'"(\w+)"', removed)) & set(PAIRS)
    gold = next(p for p in registry() if p["key"] == DEFAULT_PAIR)
    fallback = re.search(r"const FALLBACK = \{(.*?)\};", app, re.S).group(1)
    assert f'key: "{gold["key"]}"' in fallback and f'digits: {gold["digits"]}' in fallback
    assert f'symbol: "{gold["symbol"]}"' in fallback and f'tradingview: "{gold["tradingview"]}"' in fallback
