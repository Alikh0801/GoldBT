"""Keçidlər arası yaddaş: son bias, aktiv ideyalar, son tam hesabat vaxtı."""

from __future__ import annotations

import json
from pathlib import Path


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
    if not prev:
        return reasons, new_keys  # ilk keçid: baza yaradılır, bildiriş yoxdur
    if cfg_alerts.get("on_bias_change", True) and prev.get("bias_label") and prev["bias_label"] != bias_label:
        reasons.append(f"Ümumi bias dəyişdi: {prev['bias_label']} → {bias_label}")
    if cfg_alerts.get("on_new_setup", True):
        new_keys = keys - set(prev.get("setups", []))
        for k in sorted(new_keys):
            horizon, direction = k.split(":")
            reasons.append(f"Yeni ticarət ideyası: {(names or {}).get(horizon, horizon)} — {direction}")
    return reasons, new_keys
