"""Aktiv alətin prosesdə paylaşılan parametrləri: qiymətin rəqəm sayı və bazarın açılış saatı.

Bir proses (analiz, backtest, araşdırma) yalnız bir alətlə işləyir: CLI konfiqurasiyanı oxuyanda
activate(cfg.instrument) çağırılır. Standart dəyərlər qızıldır (2 rəqəm: 3612.45), EUR/USD 5 rəqəmdir
(1.08345). Qiymətlər, səviyyələr və ATR bu modul vasitəsilə yuvarlaqlaşdırılır.
"""

from __future__ import annotations

DIGITS = 2          # qiymətin onluq rəqəm sayı
WEEK_OPEN_NY = 18   # bazar günü bazarın açıldığı saat (Nyu-York vaxtı)
COST = 0.40         # araşdırma: bir ideya üçün spred + komissiya (qiymət vahidi ilə)


def activate(inst) -> None:
    global DIGITS, WEEK_OPEN_NY, COST
    DIGITS = int(inst.digits)
    WEEK_OPEN_NY = int(inst.week_open_ny)
    COST = float(inst.cost)


def reset() -> None:
    """Qızılın standart dəyərləri (testlər üçün)."""
    global DIGITS, WEEK_OPEN_NY, COST
    DIGITS, WEEK_OPEN_NY, COST = 2, 18, 0.40


def px(value):
    """Qiyməti alətin rəqəm sayına yuvarlaqlaşdırır (tip dəyişmir: numpy dəyəri numpy qalır)."""
    return round(value, DIGITS)


def fmt(value) -> str:
    return f"{value:.{DIGITS}f}"
