"""The times the app shows, in the customer's timezone (Settings: the same setting as on the website, Europe/Berlin
by default). The server sends UTC; the zone data comes with the app (the tzdata package), not from the phone."""

from __future__ import annotations

from datetime import UTC, datetime
from functools import cache
from zoneinfo import ZoneInfo, available_timezones

DEFAULT = "Europe/Berlin"
_REGIONS = ("Africa", "America", "Antarctica", "Asia", "Atlantic", "Australia", "Europe", "Indian", "Pacific")


@cache
def names() -> tuple[str, ...]:
    """The zones offered, as on the website: "UTC" and the Region/City ones, sorted."""
    try:
        zones = {z for z in available_timezones() if "/" in z and z.split("/")[0] in _REGIONS}
    except Exception:  # no zone data: only what the server accepts and the app can show without it
        zones = set()
    return ("UTC", *sorted(zones))


def matching(text: str, limit: int = 60) -> list[str]:
    """The zones whose name contains every word typed ("berlin", "new york"), at most limit of them."""
    words = text.lower().replace("_", " ").split()
    found = [z for z in names() if all(w in z.lower().replace("_", " ") for w in words)]
    return found[:limit]


def show(value: str | None, zone: str | None) -> str:
    """"19 Dec 2026, 19:05 CET" from the server's ISO time; in UTC if the zone cannot be read."""
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return ""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    try:
        local = moment.astimezone(ZoneInfo(zone or DEFAULT))
    except Exception:  # an unknown zone, or no zone data on this phone
        local = moment.astimezone(UTC)
    return f"{local:%d %b %Y, %H:%M} {local.tzname()}"
