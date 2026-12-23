"""The real screens' fake server and what the tests do with a screen: read its texts, press its buttons (the fixtures
that open the app are in conftest.py)."""

import io
import sys

from PIL import Image

PICKER = {
    "intro": "I found **2** banknotes:", "footer": "Is one of them yours?", "revision": 3, "mine_buttons": True,
    "more_search": True,
    "items": [
        {"number": 1, "title": "10 Dollars", "country": "Demo Republic", "years": "1990", "ids": "P#12",
         "numista_id": "N#100", "url": "https://en.numista.com/100", "images": ["https://img.example/1.jpg"],
         "links": ["https://img.example/1"], "museum": [{"source": "Smithsonian", "url": "https://si.example/1"}]},
        {"number": 2, "title": "20 Dollars", "numista_id": "", "source": "Source: our AI's suggestion",
         "status": "AI suggestion, not verified in the catalog", "images": [], "checkable": True},
    ],
}
VIEW = {
    "id": "c1", "title": "Demo dollars", "phase": "results", "kind": "banknote", "found_count": 2, "mine": [],
    "photo_offered": False, "photos": True, "store_photos": False,
    "messages": [
        {"role": "user", "text": "Banknote"},
        {"role": "user", "text": "Red note", "photos": ["/api/chat/c1/photos/p1"]},
        {"role": "assistant", "text": "Old card", "card": {"cards": [
            {"number": 1, "title": "Old", "images": [], "rows": [["Country", "Demo"]], "more": [["Year", "1990"]],
             "numista_id": "N#1", "url": "https://en.numista.com/1"}], "footer": "Done."}},
        {"role": "assistant", "text": "", "picker": PICKER},
    ],
}


class FakeApi:
    def __init__(self):
        self.calls = []
        self.view = dict(VIEW)
        self.zone = "Europe/Berlin"  # the server's timezone setting
        self.replies = {}  # name: a function of the call's arguments, for answers that depend on them (pages)

    @staticmethod
    def login_url(challenge):
        return f"https://example.test/app/login?challenge={challenge}"

    def __getattr__(self, name):
        def call(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            if name == "set_timezone":
                self.zone = args[0]
            if name in self.replies:
                return self.replies[name](*args, **kwargs)
            return self.answers(name)
        return call

    def answers(self, name):
        return {
            "chats": {"chats": [{"id": "c1", "title": "Demo dollars", "updated_at": "2026-12-19T21:00:00+00:00",
                                 "found_count": 2}], "next": None},
            "new_chat": "c2",
            "chat": self.view,
            "found": {"page": 1, "pages": 1, "per_page": 20, "total": 2, "entries": [
                      {"chat_id": "c1", "kind": "banknote", "title": "Demo dollars", "chat_deleted": False,
                       "items": [{"numista_id": "N#100", "item_id": "i1", "url": "https://en.numista.com/100",
                                  "title": "10 Dollars", "years": "1990", "pictures": [
                                      {"image": "https://img.example/c.jpg", "page": "https://commons.example/c",
                                       "author": "Ann", "licence": "CC BY", "source_name": "Wikimedia Commons"}],
                                  "open_sources": [{"source": "Europeana", "url": "https://eu.example/1"}]},
                                 {"numista_id": "", "item_id": "i2", "title": None}], "total_items": 2}]},
            "photos": {"page": 1, "pages": 1, "per_page": 20, "total": 1, "photos": [
                {"id": "p1", "chat_id": "c1", "chat_title": "Demo dollars", "url": "/api/chat/c1/photos/p1",
                 "thumb_url": "/api/chat/c1/photos/p1/thumb", "created_at": "2026-12-19T21:00:00+00:00"}]},
            "settings": {"models": {"choices": [{"id": "m1", "label": "Model one"}, {"id": "m2", "label": "Two"}],
                                    "chosen": "m1", "default": "m1"}, "store_photos": True, "photos": True,
                         "has_photos": True, "timezone": self.zone},
            "set_timezone": self.zone,
            "google_nonce": "nonce-1",
            "google_sign_in": {"name": "Ann", "email": "ann@example.org"},
            "details": {"more": [["Country", "Demo Republic"]], "figures_label": "Printing figures",
                        "figures": None, "about": "A red note."},
            "figures": {"figures": "1,000,000"},
            "pictures": {"revision": 3, "items": {"1": {"images": ["https://commons.example/1.jpg"],
                                                        "links": ["https://commons.example/1"],
                                                        "credits": [{"author": "Ann", "licence": "CC0",
                                                                     "page": "https://commons.example/1"}]}}},
            "progress": {"running": True, "steps": ["Reading", "Searching"]},
            "image": b"not a picture",
        }.get(name, {"messages": [{"role": "assistant", "text": "OK"}], "phase": "describe", "kind": "banknote",
                     "found_count": 1, "mine": [1], "more_search": False, "photo_offered": True,
                     "chat_title": "New title", "usage": {"message": {"model_calls": 1}}})


def use_run(monkeypatch, replacement):
    """Every screen's calls go through replacement instead of a background thread."""
    for name, module in list(sys.modules.items()):
        if name.startswith("banknoteai.ui.") and hasattr(module, "run"):
            monkeypatch.setattr(module, "run", replacement)


def buttons(widget, text=None):
    from kivy.uix.button import Button

    found = [w for w in widget.walk() if isinstance(w, Button)]
    return [b for b in found if text is None or getattr(b, "label", b.text).startswith(text)]


def press(widget, text):
    matching = buttons(widget, text)
    assert matching, f"no button {text!r} in {[getattr(b, 'label', b.text) for b in buttons(widget)]}"
    matching[0].dispatch("on_release")


def texts(widget):
    from kivy.uix.label import Label
    from kivy.uix.button import Button

    return " ".join(w.text for w in widget.walk() if isinstance(w, Label) and not isinstance(w, Button))


def a_photo():
    data = io.BytesIO()
    Image.new("RGB", (40, 30)).save(data, "JPEG")
    return data.getvalue()
