"""Keçidlər arası yaddaş: son bias, aktiv ideyalar, son tam hesabat vaxtı."""

from __future__ import annotations

import json
from pathlib import Path

STATE_DIR = Path("state")
LEGACY_STATE = STATE_DIR / "state.json"   # yalnız qızıl olanda vəziyyət bu faylda idi


def state_path(pair: str, state_dir: str | Path = STATE_DIR) -> Path:
    """Hər alətin öz vəziyyəti: state/<açar>.json."""
    return Path(state_dir) / f"{pair}.json"


def load_pair_state(pair: str, path: str | Path | None = None) -> tuple[dict, Path]:
    """Alətin vəziyyəti və yazılacağı fayl. Qızılın köhnə state/state.json faylı bir dəfə köçürülür."""
    p = Path(path) if path else state_path(pair)
    if path is None and pair == "xauusd" and not p.exists() and LEGACY_STATE.exists():
        return load_state(LEGACY_STATE), p
    return load_state(p), p


def save_pair_state(pair: str, path: Path, state: dict) -> None:
    save_state(path, state)
    if pair == "xauusd" and path == state_path(pair) and LEGACY_STATE.exists():
        LEGACY_STATE.unlink()  # köçürmə bitdi: köhnə fayl keşdə qalmasın


def load_state(path: str | Path) -> dict:
    p = Path(path)
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def save_state(path: str | Path, state: dict) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def setup_keys(setups) -> set[str]:
    return {f"{s.horizon_key}:{s.direction}" for s in setups}


def alert_reasons(prev: dict, bias_label: str, keys: set[str], cfg_alerts: dict,
                  names: dict[str, str] | None = None) -> tuple[list[str], set[str]]:
    """Əvvəlki vəziyyətlə müqayisə: nə dəyişib?"""
    reasons: list[str] = []
    new_keys: set[str] = set()
    if not prev or not prev.get("bias_label"):
        return reasons, new_keys  # ilk keçid (və ya vəziyyət itib): baza yaradılır, bildiriş yoxdur
    if cfg_alerts.get("on_bias_change", True) and prev.get("bias_label") and prev["bias_label"] != bias_label:
        reasons.append(f"Ümumi bias dəyişdi: {prev['bias_label']} → {bias_label}")
    if cfg_alerts.get("on_new_setup", True):
        new_keys = keys - set(prev.get("setups", []))
        for k in sorted(new_keys):
            horizon, direction = k.split(":")
            reasons.append(f"Yeni ticarət ideyası: {(names or {}).get(horizon, horizon)} — {direction}")
    return reasons, new_keys


def restore_from_site(prev: dict, site_url: str | None, pair: str = "xauusd", timeout: float = 15) -> dict:
    """Keşdə vəziyyət itibsə (GitHub keşi 7 gün istifadə olunmayanda silinir), jurnal, tarixçə
    və backtest canlı saytdakı son nüsxədən (data/<açar>/) bərpa olunur. Qızıl üçün köhnə quruluş
    (data/*.json) da yoxlanılır."""
    wanted = {"journal": "journal.json", "history": "history.json", "backtest": "backtest.json"}
    missing = {k: f for k, f in wanted.items() if k not in prev}
    if not site_url or not missing:
        return prev
    import logging

    import requests

    log = logging.getLogger(__name__)
    out = dict(prev)
    paths = [f"data/{pair}/"] + (["data/"] if pair == "xauusd" else [])
    for key, name in missing.items():
        try:
            for prefix in paths:
                resp = requests.get(f"{site_url}/{prefix}{name}", timeout=timeout)
                if resp.status_code != 404:
                    break
            if resp.status_code != 200:
                continue
            data = resp.json()
        except (requests.RequestException, ValueError) as exc:
            log.warning("Saytdan %s bərpa olunmadı: %s", name, exc)
            continue
        if key == "journal" and isinstance(data, dict) and isinstance(data.get("entries"), list):
            out[key] = data["entries"]
        elif key == "history" and isinstance(data, list):
            out[key] = data
        elif key == "backtest" and isinstance(data, dict) and data.get("generated_utc"):
            out[key] = data
        else:
            continue
        log.info("Vəziyyət saytdan bərpa olundu: %s", name)
    return out
