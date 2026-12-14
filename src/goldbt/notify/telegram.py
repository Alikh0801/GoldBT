"""Telegram Bot API ilə göndərmə."""

from __future__ import annotations

import logging
import time

import requests

log = logging.getLogger(__name__)


class TelegramError(RuntimeError):
    pass


class Telegram:
    def __init__(self, token: str, chat_id: str, session: requests.Session | None = None):
        self._base = f"https://api.telegram.org/bot{token}"
        self.chat_id = chat_id
        self.session = session or requests.Session()

    def _post(self, method: str, **kwargs) -> dict:
        for attempt in range(3):
            try:
                resp = self.session.post(f"{self._base}/{method}", timeout=60, **kwargs)
            except requests.RequestException as exc:
                # Tokeni loga yazmamaq üçün URL göstərilmir.
                raise TelegramError(f"{method}: şəbəkə xətası ({type(exc).__name__})") from None
            data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
            if resp.status_code == 429 and attempt < 2:
                time.sleep(int(data.get("parameters", {}).get("retry_after", 5)))
                continue
            if not data.get("ok"):
                raise TelegramError(f"{method}: {resp.status_code} {data.get('description', '')}")
            return data
        raise TelegramError(f"{method}: limit")

    def send_message(self, text: str) -> None:
        self._post("sendMessage", data={
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": "true",
        })

    def send_photo(self, png: bytes, caption: str | None = None) -> None:
        data = {"chat_id": self.chat_id}
        if caption:
            data.update(caption=caption[:1024], parse_mode="HTML")
        self._post("sendPhoto", data=data, files={"photo": ("chart.png", png, "image/png")})
