"""What the chat screen shows for a phase and a reply, as the website's chat page decides it (app/static/chat.js).
No Kivy here: the tests check it directly."""

from __future__ import annotations

from dataclasses import dataclass

AFTER_RESULTS = ("results", "selected")
KINDS = (("banknote", "Banknote"), ("coin", "Coin"))
PERIODS = (("modern", "Modern (last 25 years)"), ("historical", "Historical"), ("unknown", "Unknown"))
# The choices ticked above Banknote / Coin (both off): More details opened, where to buy shown, without a tap.
WANTS = (("history", "Tell me about its history"), ("buy", "I want to buy one: show where"))


@dataclass(frozen=True)
class Controls:
    kind: bool  # Banknote / Coin
    method: bool  # By photo / By description
    period: bool  # Modern / Historical / Unknown
    photo_panel: bool  # the upload step: take or choose one or two photos
    composer: bool  # the text box and Send are shown
    composer_enabled: bool  # the text box takes text (off in the upload step: Send sends the photos then)


def controls(phase: str | None, photo_offered: bool) -> Controls:
    """Kind: only its buttons. Period: its buttons and the text box (for typing the years). Before the first
    description: By photo / By description, and the text box. The upload step: the photo panel, the text box off and
    Send as "Send photo" (send_label)."""
    method = phase == "choose_method" or (phase == "describe" and photo_offered)
    awaiting = phase == "await_photos"
    return Controls(kind=phase == "choose_kind", method=method, period=phase in ("choose_period", "choose_era"),
                    photo_panel=awaiting, composer=phase not in ("choose_kind", "choose_method"),
                    composer_enabled=not awaiting)


def active_picker(message: dict, phase: str | None) -> bool:
    """The latest list takes clicks while the chat is still about it."""
    return bool(message.get("picker")) and phase in AFTER_RESULTS


def last_list_index(messages: list[dict]) -> int:
    """The latest message with a list or cards (-1: none)."""
    marks = [bool(m.get("picker") or m.get("card")) for m in messages]
    return len(marks) - 1 - marks[::-1].index(True) if True in marks else -1


def plain(text: str | None) -> str:
    return " ".join(str(text or "").split())


def customer_messages(messages: list[dict]) -> list[str]:
    """What the customer said, in order. The server adds exactly one such message for every action it carries out."""
    return [plain(m.get("text")) for m in messages if m.get("role") == "user"]


def turn_outcome(view: dict, asked: list[str], phase: str | None, text: str = "") -> str:
    """What became of an action whose answer was lost, from the chat as the server has it now. asked and phase: the
    customer's messages and the step before it; text: the typed message, if it was one. "answered"; "taken": the
    server has it but gave no answer (it failed, or is still at it); "missing": it never arrived."""
    messages = view.get("messages") or []
    now = customer_messages(messages)
    if text:
        taken = now.count(plain(text)) > asked.count(plain(text))
    else:
        taken = len(now) > len(asked) or view.get("phase") != phase
    if not taken:
        return "missing"
    return "taken" if messages and messages[-1].get("role") == "user" else "answered"


def price_text(usage: dict) -> str:
    """"about": estimated, not reported by the provider for every call."""
    if usage.get("cost_usd") is None:
        return "price unknown"
    exact = usage.get("cost_source") == "provider" and usage.get("cost_complete")
    return f"{'' if exact else 'about '}${usage['cost_usd']:.4f}"


def usage_line(usage: dict | None) -> str:
    """What a reply cost: model calls, tokens, price ("about" for an estimate), catalog requests."""
    if not usage:
        return ""
    parts = []
    calls = usage.get("model_calls") or 0
    if calls:
        parts.append(f"{calls} AI call{'s' if calls > 1 else ''}")
    tokens = (usage.get("tokens_in") or 0) + (usage.get("tokens_out") or 0)
    if tokens:
        parts.append(f"{tokens:,} tokens")
    if usage.get("cost_usd") is not None or calls:
        parts.append(price_text(usage))
    requests = usage.get("catalog_requests") or 0
    if requests:
        parts.append(f"{requests} catalog request{'s' if requests > 1 else ''}")
    return " · ".join(parts)


def facts(item: dict) -> str:
    return " · ".join(str(v) for v in (item.get("country"), item.get("years"), item.get("ids")) if v)


def mine_text(picker: dict, number: int, kind: str | None) -> tuple[str, bool]:
    """The customer's line for "Confirm match" (or "Save to Found" in a thematic list), and whether it is saving.
    The server says which (`saving`); an older server: any label other than the confirmation's."""
    saving = picker.get("saving")
    if saving is None:
        saving = (picker.get("mine_label") or "Confirm match") not in ("Confirm match", "This is mine")
    text = f"Save number {number} to Found" if saving else f"Number {number} is my {kind or 'item'}"
    return text, saving


def send_label(photos: int) -> str:
    """Send in the upload step: what it sends ("Send photo" also while none is chosen yet, and then off)."""
    return f"Send {photos} photos" if photos > 1 else "Send photo"


def entry_items(entry: dict) -> int:
    """All of a Found entry's items (also those on other pages): "total_items", or the items shown (older server)."""
    return entry.get("total_items") or len(entry.get("items") or [])


def found_tag(entry: dict) -> str:
    count, kind = entry_items(entry), entry.get("kind") or "item"
    return f"{count} {kind}s" if count > 1 else kind


def near_end(scroll_y: float, content: float, viewport: float, margin: float) -> bool:
    """Whether a list scrolled this far is within margin (pixels) of its end: the next page is then loaded. A list
    shorter than its window cannot be scrolled (its Load more button does it)."""
    if content <= viewport:
        return False
    return scroll_y * (content - viewport) <= margin


def delete_choices(found_count: int) -> list[tuple[str, str]]:
    """The delete dialog's buttons: (value, label). Keeping in Found only when the chat has items there."""
    if not found_count:
        return [("cancel", "Cancel"), ("all", "Delete chat")]
    return [("cancel", "Cancel"), ("all", "Delete chat and Found items"), ("keep", "Delete chat, keep in Found")]
