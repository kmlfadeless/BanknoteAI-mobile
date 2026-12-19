"""The website's message text for Kivy labels: **bold**, [label](https://...) links and line breaks, as the website's
chat page shows them (app/static/chat.js). Everything else is shown as plain text, never as markup."""

from __future__ import annotations

import re

LINK_COLOR = "2c6650"
_PATTERN = re.compile(r"\*\*(.+?)\*\*|\[([^\]]+)\]\((https://[^)\s]+)\)")


def escape(text: str) -> str:
    """Kivy's markup escapes (kivy.utils.escape_markup), without importing Kivy."""
    return text.replace("&", "&amp;").replace("[", "&bl;").replace("]", "&br;")


def to_markup(text: str, links: list[str] | None = None) -> tuple[str, list[str]]:
    """Kivy markup and the links it refers to: [ref=N] is links[N] (the URL never goes inside the markup)."""
    links = [] if links is None else links
    out, pos = [], 0
    for match in _PATTERN.finditer(text or ""):
        out.append(escape(text[pos:match.start()]))
        if match.group(1) is not None:
            inner, _ = to_markup(match.group(1), links)
            out.append(f"[b]{inner}[/b]")
        else:
            links.append(match.group(3))
            out.append(f"[ref={len(links) - 1}][color={LINK_COLOR}][u]{escape(match.group(2))}[/u][/color][/ref]")
        pos = match.end()
    out.append(escape((text or "")[pos:]))
    return "".join(out), links


def link(label: str, url: str | None, links: list[str]) -> str:
    """A link in markup built by the app itself (a source line, a museum record)."""
    if not url or not url.startswith("https://"):
        return escape(label)
    links.append(url)
    return f"[ref={len(links) - 1}][color={LINK_COLOR}][u]{escape(label)}[/u][/color][/ref]"
