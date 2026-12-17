"""Bir sayt, bir neçə alət: hər alətin datası data/<açar>/ qovluğundadır, siyahısı data/instruments.json-dadır.

Hər analiz yalnız öz alətinin datasını yenidən qurur. Sayt bütövlükdə yerləşdirildiyi üçün digər alətlərin
son datası canlı saytdan dəyişmədən götürülür. Biri alınmasa (şəbəkə, səhv cavab, başqa alətin datası)
CarryError qaldırılır və sayt yerləşdirilmir: canlı saytdakı köhnə versiya qalır, heç bir alətin datası itmir.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from goldbt.config import PAIRS, load_config

log = logging.getLogger(__name__)

INDEX = "instruments.json"
DATA_FILES = ("latest.json", "candles.json", "history.json", "journal.json")
OPTIONAL_FILES = ("backtest.json",)
STATUS_FIELDS = ("generated_utc", "price", "market_open", "bias")


class CarryError(RuntimeError):
    """Digər alətin datası canlı saytdan alınmadı: sayt yerləşdirilməməlidir."""


def registry(config_dir: str | Path = ".") -> list[dict]:
    """Bütün alətlərin sayta gedən parametrləri (PAIRS sırası ilə)."""
    out = []
    for key, name in PAIRS.items():
        cfg = load_config(Path(config_dir) / name)
        if cfg.instrument.key != key:
            raise ValueError(f"{name}: instrument.key {cfg.instrument.key} olmalıdır {key}")
        out.append({**cfg.instrument.public(), "symbol": cfg.symbol})
    return out


def status_of(latest: dict) -> dict:
    """latest.json-dan alət siyahısına düşən qısa vəziyyət."""
    return {k: latest.get(k) for k in STATUS_FIELDS}


def _get(session, url: str, timeout: float):
    try:
        return session.get(url, timeout=timeout, headers={"Cache-Control": "no-cache"})
    except Exception as exc:  # requests.RequestException və s.
        raise CarryError(f"{url}: {exc}") from exc


def carry_over(site_url: str, data_dir: str | Path, current: str, symbols: dict[str, str],
               session=None, timeout: float = 30) -> dict[str, dict]:
    """Digər alətlərin datasını canlı saytdan data_dir/<açar>/ qovluğuna köçürür.

    Nəticə: {açar: vəziyyət} — köçürülən alətlər. Canlı saytda siyahı yoxdursa (köhnə quruluş, 404),
    köçürüləcək heç nə yoxdur. symbols: {açar: Twelve Data simvolu} — latest.json-un düz alətə aid
    olduğu yoxlanılır."""
    if session is None:
        import requests

        session = requests.Session()
    base = site_url.rstrip("/")
    resp = _get(session, f"{base}/data/{INDEX}", timeout)
    if resp.status_code == 404:
        log.info("Canlı saytda %s yoxdur: köçürüləcək başqa alət yoxdur", INDEX)
        return {}
    if resp.status_code != 200:
        raise CarryError(f"{INDEX}: HTTP {resp.status_code}")
    try:
        index = resp.json()
        pairs = index["pairs"]
    except (ValueError, KeyError, TypeError) as exc:
        raise CarryError(f"{INDEX} oxunmadı: {exc}") from exc

    carried: dict[str, dict] = {}
    for entry in pairs:
        key = entry.get("key") if isinstance(entry, dict) else None
        if key == current or key not in symbols or not entry.get("generated_utc"):
            continue
        dest = Path(data_dir) / key
        dest.mkdir(parents=True, exist_ok=True)
        latest = None
        for name in DATA_FILES + OPTIONAL_FILES:
            r = _get(session, f"{base}/data/{key}/{name}", timeout)
            if r.status_code == 404 and name in OPTIONAL_FILES:
                continue
            if r.status_code != 200:
                raise CarryError(f"{key}/{name}: HTTP {r.status_code}")
            try:
                data = json.loads(r.content)
            except ValueError as exc:
                raise CarryError(f"{key}/{name} JSON deyil: {exc}") from exc
            if name == "latest.json":
                if not isinstance(data, dict) or data.get("symbol") != symbols[key]:
                    raise CarryError(f"{key}/latest.json başqa alətə aiddir: {data.get('symbol') if isinstance(data, dict) else '?'}")
                latest = data
            (dest / name).write_bytes(r.content)
        carried[key] = status_of(latest)
        log.info("%s datası canlı saytdan dəyişmədən götürüldü (%s)", key, carried[key].get("generated_utc"))
    return carried


def write_index(data_dir: str | Path, current: str, latest: dict, carried: dict[str, dict],
                pairs: list[dict]) -> dict:
    """data/instruments.json: bütün alətlər, hər birinin son analiz vəziyyəti (analiz olunmayıbsa boş)."""
    out = []
    for p in pairs:
        status = status_of(latest) if p["key"] == current else carried.get(p["key"]) or {}
        out.append({**p, **{k: status.get(k) for k in STATUS_FIELDS}})
    index = {"version": 1, "default": next(iter(PAIRS)), "pairs": out}
    path = Path(data_dir) / INDEX
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    return index
