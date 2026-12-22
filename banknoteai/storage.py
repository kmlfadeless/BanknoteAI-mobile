"""What the app keeps on the phone, in its private storage: the sign-in token, the customer's timezone (to show times
right away) and, during a sign-in, the verifier (the browser may take long enough for Android to close the app; it is
of no use once the website no longer accepts that sign-in: VERIFIER_LIFETIME)."""

from __future__ import annotations

import json
import os
import threading
import time

VERIFIER_LIFETIME = 15 * 60  # seconds: the website gives a sign-in 10 minutes in the browser, then its code 2


class Storage:
    def __init__(self, directory: str):
        self._path = os.path.join(directory, "account.json")
        self._lock = threading.Lock()

    def _read(self) -> dict:
        try:
            with open(self._path, encoding="utf-8") as file:
                data = json.load(file)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, **values) -> None:
        with self._lock:
            data = self._read()
            for key, value in values.items():
                if value is None:
                    data.pop(key, None)
                else:
                    data[key] = value
            os.makedirs(os.path.dirname(self._path), exist_ok=True)
            temporary = self._path + ".tmp"
            with open(temporary, "w", encoding="utf-8") as file:
                json.dump(data, file)
            os.replace(temporary, self._path)

    # The token store of banknoteai/api.py
    def get(self) -> str | None:
        return self._read().get("token")

    def set(self, token: str | None) -> None:
        self._write(token=token)

    @property
    def verifier(self) -> str | None:
        """The verifier of the browser sign-in under way; None when there is none or it has run out."""
        data = self._read()
        started = data.get("verifier_at")
        if not isinstance(started, (int, float)) or not 0 <= time.time() - started < VERIFIER_LIFETIME:
            return None
        return data.get("verifier")

    @verifier.setter
    def verifier(self, value: str | None) -> None:
        self._write(verifier=value, verifier_at=None if value is None else time.time())

    @property
    def timezone(self) -> str | None:
        return self._read().get("timezone")

    @timezone.setter
    def timezone(self, value: str | None) -> None:
        self._write(timezone=value)
