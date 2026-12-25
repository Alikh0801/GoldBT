"""Bayram təqvimi: tarixlər və saatlar Twelve Data-nın real şamları ilə yoxlanmış cədvəldir (Nyu-York vaxtı)."""

import pandas as pd
import pytest

from goldbt.analysis import run_analysis
from goldbt.config import load_config
from goldbt.data.candles import TF_PERIOD, drop_closed, market_closed, merge_short_daily
from goldbt.data.market_hours import MARKET_TZ, easter, holidays, shut_at
from goldbt.site.build import latest_payload

NY = lambda s: pd.Timestamp(s, tz=MARKET_TZ)  # noqa: E731


@pytest.mark.parametrize("start,end,name", [
    # Real datada donmuş / boş aralıqlar
    ("2021-12-23 17:00", "2021-12-26 18:00", "Milad bayramı"),             # 25 dekabr şənbə: cümə bağlıdır
    ("2023-01-01 17:00", "2023-01-02 18:00", "Yeni il"),                   # 1 yanvar bazar: bazar ertəsi bağlıdır
    ("2023-04-06 17:00", "2023-04-09 18:00", "Müqəddəs Cümə"),
    ("2023-07-04 14:30", "2023-07-04 18:00", "ABŞ Müstəqillik günü"),
    ("2024-06-19 14:30", "2024-06-19 18:00", "Juneteenth bayramı"),
    ("2025-12-24 13:45", "2025-12-25 18:00", "Milad bayramı"),
    ("2025-12-31 17:00", "2026-01-01 18:00", "Yeni il"),
    ("2026-01-19 14:30", "2026-01-19 18:00", "Martin Lüter Kinq günü"),
    ("2026-02-16 14:30", "2026-02-16 18:00", "ABŞ Prezidentlər günü"),
    ("2026-04-02 17:00", "2026-04-05 18:00", "Müqəddəs Cümə"),
    ("2026-05-25 14:30", "2026-05-25 18:00", "ABŞ Xatirə günü"),
    ("2026-06-19 14:30", "2026-06-21 18:00", "Juneteenth bayramı"),
    ("2026-07-03 13:00", "2026-07-05 18:00", "ABŞ Müstəqillik günü"),      # 4 iyul şənbə: cümə, 13:00
    ("2026-09-07 14:30", "2026-09-07 18:00", "ABŞ Əmək günü"),
    ("2026-11-26 14:30", "2026-11-26 18:00", "Şükranlıq günü"),
    ("2026-11-27 15:00", "2026-11-29 18:00", "Şükranlıq gününün ertəsi"),
    ("2026-12-24 13:45", "2026-12-27 18:00", "Milad bayramı"),
    ("2026-12-31 17:00", "2027-01-03 18:00", "Yeni il"),                   # növbəti həftə
])
def test_holiday_windows(start, end, name):
    a, b = NY(start), NY(end)
    assert (a, b, name) in [(x.tz_convert(MARKET_TZ), y.tz_convert(MARKET_TZ), n) for x, y, n in holidays(a, b)]
    minute = pd.Timedelta(minutes=1)
    assert not shut_at(b)
    assert shut_at(a) and shut_at(b - minute)
    if a.dayofweek != 6:  # bazar günü 17:00 onsuz da həftə sonudur
        assert not shut_at(a - minute)


def test_ordinary_days_stay_open():
    for day in ("2022-01-03", "2021-12-31", "2026-10-12", "2026-11-11", "2025-12-26", "2026-01-02", "2026-12-23", "2026-12-28"):
        assert not shut_at(NY(f"{day} 11:00")), day
    assert [easter(y).isoformat() for y in (2024, 2025, 2026, 2027)] == ["2024-03-31", "2025-04-20", "2026-04-05", "2027-03-28"]
    # Aralıqdan kənar bayram qayıtmır, siyahı vaxta görə düzülüb və üst-üstə düşmür.
    rows = holidays(pd.Timestamp("2020-01-01", tz="UTC"), pd.Timestamp("2030-12-31", tz="UTC"))
    assert all(x[1] <= y[0] for x, y in zip(rows, rows[1:]))
    assert holidays(pd.Timestamp("2026-10-01", tz="UTC"), pd.Timestamp("2026-11-01", tz="UTC")) == []


def _flat(index):
    return pd.DataFrame({"open": 1.0, "high": 2.0, "low": 0.5, "close": 1.0}, index=index)


def test_christmas_bars_dropped_and_daily_merged():
    m15 = pd.date_range("2026-12-24 18:00", "2026-12-28 00:00", freq="15min", tz="UTC")
    kept = drop_closed({"15min": _flat(m15)})["15min"].index
    assert list(kept.strftime("%d %H:%M")) == ["24 18:00", "24 18:15", "24 18:30", "27 23:00", "27 23:15", "27 23:30", "27 23:45", "28 00:00"]
    # D1: bütöv bağlı günlər atılır; bazar axşamı bazar ertəsinə birləşir.
    d1 = pd.date_range("2026-12-23", "2026-12-28", freq="1D", tz="UTC")
    out = merge_short_daily(drop_closed({"1day": _flat(d1)})["1day"])
    assert [d.day for d in out.index] == [23, 24, 28]


def test_holiday_evening_session_belongs_to_next_day():
    idx = pd.to_datetime(["2025-12-31", "2026-01-01", "2026-01-02"], utc=True)  # 1 yanvar: yalnız 23:00–24:00 UTC
    df = pd.DataFrame({"open": [10.0, 20, 21], "high": [12.0, 22, 30], "low": [9.0, 19, 18], "close": [11.0, 21, 25]}, index=idx)
    out = merge_short_daily(drop_closed({"1day": df})["1day"])
    assert [(d.month, d.day) for d in out.index] == [(12, 31), (1, 2)]
    last = out.iloc[1]
    assert (last["open"], last["high"], last["low"], last["close"]) == (20, 30, 18, 25)


def test_analysis_on_christmas_sees_closed_market():
    cfg = load_config()
    ctx = run_analysis(cfg, now=pd.Timestamp("2026-12-25 04:45Z"), offline=True, fundamentals=False)
    assert not ctx.market_open
    assert ctx.raw["1min"].index[-1] == pd.Timestamp("2026-12-24 18:44Z")  # qiymət son real ticarət dəqiqəsindəndir
    for tf in ("M1", "M5", "M15", "M30", "H1", "H4"):
        assert ctx.results[tf].ok, tf
        assert not market_closed(ctx.frames[tf].index, TF_PERIOD[tf]).any(), tf
    rows = latest_payload(ctx, cfg, None, None)["holidays"]
    xmas = next(r for r in rows if r["from"] == int(pd.Timestamp("2026-12-24 18:45Z").timestamp()))
    assert xmas == {"from": xmas["from"], "to": int(pd.Timestamp("2026-12-27 23:00Z").timestamp()), "name": "Milad bayramı"}
    assert any(r["name"] == "Yeni il" and r["from"] > xmas["to"] for r in rows)
    # Açılışdan sonra: bazar açıqdır, M1-də göstəricilər üçün kifayət qədər bar var.
    mon = run_analysis(cfg, now=pd.Timestamp("2026-12-28 00:30Z"), offline=True, fundamentals=False)
    assert mon.market_open and all(mon.results[tf].ok for tf in ("M1", "M5", "M15", "H1", "H4"))
