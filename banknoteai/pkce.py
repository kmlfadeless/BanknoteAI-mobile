"""PKCE (RFC 7636) for the sign-in: a random verifier stays in the app; only its S256 challenge goes to the browser."""

import base64
import hashlib
import secrets
from urllib.parse import parse_qs, urlparse

from banknoteai.config import APP_LINK


def new_verifier() -> str:
    return secrets.token_urlsafe(48)  # 64 characters of [A-Za-z0-9_-]


def challenge_of(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def code_from_link(link: str) -> str | None:
    """The one-time code in banknoteai://signed-in?code=...; None for any other link."""
    link = (link or "").strip()
    if not link.startswith(APP_LINK + "?"):
        return None
    codes = parse_qs(urlparse(link).query).get("code") or []
    return codes[0] if len(codes) == 1 and codes[0] else None
