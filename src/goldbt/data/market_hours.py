"""Qızıl bazarının bağlı olduğu saatlar: həftə sonu və bayramlar (Nyu-York vaxtı ilə).

Twelve Data bağlı saatlarda da düz (hərəkətsiz) barlar verir: onlar EMA, ATR, ADX, strukturu və
dəstək/müqavimət səviyyələrini təhrif edir. Qayda ABŞ metal bazarının (COMEX) cədvəlidir; bağlanış
saatları real 30 dəqiqəlik data ilə yoxlanıb (2021–2024: bağlı saatda bar yoxdur; 2025–2026: qiymət donur).

Hər il dəyişən qeyri-adi hallar (məs. milli matəm günü) burada yoxdur.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from functools import lru_cache

import numpy as np
import pandas as pd

from goldbt import instrument

MARKET_TZ = "America/New_York"
FRIDAY = 4
CLOSE = (17, 0)          # adi günün (və həftənin) bağlanışı
HALF_DAY = (14, 30)      # ABŞ bayramlarında erkən bağlanış, axşam yenidən açılır


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """Ayın n-ci (n < 0 isə axırdan) həftə günü; bazar ertəsi = 0."""
    if n > 0:
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))
    last = date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7 + 7 * (-n - 1))


def _observed(day: date) -> date:
    """Bayram şənbəyə düşəndə cümə, bazara düşəndə bazar ertəsi qeyd olunur."""
    return day + timedelta(days={5: -1, 6: 1}.get(day.weekday(), 0))


def easter(year: int) -> date:
    """Qərb Pasxası (Qriqori təqvimi, Meeus/Jones/Butcher)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)


@lru_cache(maxsize=256)
def _year(year: int, reopen: int) -> tuple[tuple[pd.Timestamp, pd.Timestamp, str], ...]:
    """Bir ilin bayram bağlanışları: (başlanğıc, açılış, ad), UTC. Açılış həftə sonuna düşürsə bazar axşamıdır."""
    def at(day: date, hm: tuple[int, int]) -> datetime:
        return datetime(day.year, day.month, day.day, *hm)

    def half(day: date, name: str, hm: tuple[int, int] = HALF_DAY) -> tuple[datetime, date, str]:
        return at(day, hm), day, name

    def full(day: date, name: str) -> tuple[datetime, date, str]:
        return at(day - timedelta(days=1), CLOSE), day, name

    out = []
    new_year = date(year, 1, 1)
    if new_year.weekday() != 5:  # şənbəyə düşəndə cümə adi iş günüdür
        out.append(full(_observed(new_year), "Yeni il"))
    out.append(half(_nth_weekday(year, 1, 0, 3), "Martin Lüter Kinq günü"))
    out.append(half(_nth_weekday(year, 2, 0, 3), "ABŞ Prezidentlər günü"))
    out.append(full(easter(year) - timedelta(days=2), "Müqəddəs Cümə"))
    out.append(half(_nth_weekday(year, 5, 0, -1), "ABŞ Xatirə günü"))
    if year >= 2022:
        out.append(half(_observed(date(year, 6, 19)), "Juneteenth bayramı"))
    july4 = _observed(date(year, 7, 4))
    out.append(half(july4, "ABŞ Müstəqillik günü", (13, 0) if july4.weekday() == FRIDAY else HALF_DAY))
    out.append(half(_nth_weekday(year, 9, 0, 1), "ABŞ Əmək günü"))
    thanks = _nth_weekday(year, 11, 3, 4)
    out.append(half(thanks, "Şükranlıq günü"))
    out.append(half(thanks + timedelta(days=1), "Şükranlıq gününün ertəsi", (15, 0)))
    xmas = date(year, 12, 25)
    if 1 <= xmas.weekday() <= FRIDAY:  # Milad gecəsi iş günüdür: 13:45-də bağlanır
        out.append((at(xmas - timedelta(days=1), (13, 45)), xmas, "Milad bayramı"))
    else:
        out.append(full(_observed(xmas), "Milad bayramı"))

    rows = []
    for start, day, name in out:
        back = day + timedelta(days=2) if day.weekday() == FRIDAY else day  # cümə: bazar axşamı açılır
        rows.append((pd.Timestamp(start, tz=MARKET_TZ).tz_convert("UTC"),
                     pd.Timestamp(at(back, (reopen, 0)), tz=MARKET_TZ).tz_convert("UTC"), name))
    return tuple(rows)


def holidays(start: pd.Timestamp, end: pd.Timestamp) -> list[tuple[pd.Timestamp, pd.Timestamp, str]]:
    """start–end aralığına toxunan bayram bağlanışları, vaxta görə düzülmüş: (bağlanış, açılış, ad), UTC."""
    rows = [r for y in range(start.year - 1, end.year + 2) for r in _year(y, int(instrument.WEEK_OPEN_NY))]
    return sorted(r for r in rows if r[1] > start and r[0] <= end)


def shut(index: pd.DatetimeIndex) -> np.ndarray:
    """Hər an üçün: bazar bağlıdırmı (cümə 17:00 – bazar 18:00 və bayramlar). Gündəlik fasilə saatı sayılmır."""
    if len(index) == 0:
        return np.zeros(0, dtype=bool)
    if index.tz is None:
        index = index.tz_localize("UTC")
    ny = index.tz_convert(MARKET_TZ)
    wd = ny.dayofweek  # bazar ertəsi = 0
    minute = ny.hour * 60 + ny.minute
    out = np.asarray(((wd == FRIDAY) & (minute >= 17 * 60)) | (wd == 5)
                     | ((wd == 6) & (minute < instrument.WEEK_OPEN_NY * 60)))
    for a, b, _ in holidays(index.min(), index.max()):
        out = out | np.asarray((index >= a) & (index < b))
    return out


def shut_at(ts: pd.Timestamp) -> bool:
    return bool(shut(pd.DatetimeIndex([ts]))[0])
