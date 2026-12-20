"""The real screens with a fake server: every page opens, a chat shows its messages, lists and buttons, and the
buttons send the right calls. Needs a display (xvfb in Docker or CI); skipped without Kivy."""

import os

import pytest

os.environ.setdefault("KIVY_NO_ARGS", "1")
os.environ.setdefault("KIVY_NO_CONSOLELOG", "1")
kivy = pytest.importorskip("kivy")

from banknoteai.api import ApiError  # noqa: E402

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

    @staticmethod
    def login_url(challenge):
        return f"https://example.test/app/login?challenge={challenge}"

    def __getattr__(self, name):
        def call(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            if name == "set_timezone":
                self.zone = args[0]
            return self.answers(name)
        return call

    def answers(self, name):
        return {
            "chats": [{"id": "c1", "title": "Demo dollars", "updated_at": "2026-12-19T21:00:00+00:00",
                       "found_count": 2}],
            "new_chat": "c2",
            "chat": self.view,
            "found": [{"chat_id": "c1", "kind": "banknote", "title": "Demo dollars", "chat_deleted": False,
                       "items": [{"numista_id": "N#100", "item_id": "i1", "url": "https://en.numista.com/100",
                                  "title": "10 Dollars", "years": "1990", "pictures": [
                                      {"image": "https://img.example/c.jpg", "page": "https://commons.example/c",
                                       "author": "Ann", "licence": "CC BY", "source_name": "Wikimedia Commons"}],
                                  "open_sources": [{"source": "Europeana", "url": "https://eu.example/1"}]},
                                 {"numista_id": "", "item_id": "i2", "title": None}]}],
            "photos": [{"id": "p1", "chat_id": "c1", "chat_title": "Demo dollars", "url": "/api/chat/c1/photos/p1",
                        "created_at": "2026-12-19T21:00:00+00:00"}],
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


@pytest.fixture
def app(monkeypatch, tmp_path):
    from kivy.app import App
    from kivy.base import EventLoop

    from banknoteai.ui import app as app_module, chat_screen, pages, widgets

    def run_now(work, done=None, failed=None):
        try:
            result = work()
        except Exception as error:
            widgets._failed(error, failed)
            return
        if done is not None:
            done(result)
    for module in (widgets, pages, chat_screen):
        monkeypatch.setattr(module, "run", run_now)
    monkeypatch.setattr(app_module.BanknoteApp, "user_data_dir", str(tmp_path))
    opened = []
    monkeypatch.setattr("banknoteai.android_bridge.open_url", opened.append)
    EventLoop.ensure_window()
    application = app_module.BanknoteApp()
    App._running_app = application
    application.root = application.build()
    application.api = FakeApi()
    application.opened = opened
    yield application
    App._running_app = None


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


def test_every_page_opens(app):
    for name in ("signin", "chats", "found", "photos", "settings"):
        app.go(name)
        screen = app.screens.get_screen(name)
        assert texts(screen)
    assert "Demo dollars" in texts(app.screens.get_screen("chats"))
    found = texts(app.screens.get_screen("found"))
    assert "10 Dollars" in found and "Europeana" in found and "our AI's suggestion" in found


def test_a_chat_shows_its_messages_lists_and_buttons(app):
    app.go("chat", chat_id="c1")
    screen = app.screens.get_screen("chat")
    shown = texts(screen)
    assert "Red note" in shown and "10 Dollars" in shown and "Smithsonian" in shown and "Old" in shown
    assert buttons(screen, "This is mine") and buttons(screen, "Check in catalog") and buttons(screen, "One more")
    assert ("pictures", ("c1", 3), {}) in app.api.calls  # Commons pictures asked after the list is shown
    press(screen, "This is mine")
    assert ("mark_mine", ("c1", 1, 3), {}) in app.api.calls
    assert "Number 1 is my banknote" in texts(screen) and "OK" in texts(screen) and "1 AI call" in texts(screen)
    assert not buttons(screen, "This is mine")  # the list is locked: the chat moved on
    assert screen.title.text == "New title" and buttons(screen, "By photo")


def test_details_and_printing_figures_are_asked_only_on_a_tap(app):
    app.go("chat", chat_id="c1")
    screen = app.screens.get_screen("chat")
    assert not [c for c in app.api.calls if c[0] == "details"]
    press(screen.pickers[-1], "More details")
    assert ("details", ("c1", 1, 3), {}) in app.api.calls and "A red note." in texts(screen)
    press(screen, "Show printing figures")
    assert "1,000,000" in texts(screen)


def test_the_steps_buttons(app):
    screen = app.screens.get_screen("chat")
    app.api.view = dict(VIEW, phase="choose_kind", messages=[])
    app.go("chat", chat_id="c1")
    assert screen.composer.disabled and buttons(screen, "Coin")
    press(screen, "Coin")
    assert ("choose_kind", ("c1", "coin"), {}) in app.api.calls
    app.api.view = dict(VIEW, phase="choose_era", messages=[])
    app.go("chat", chat_id="c1")
    press(screen, "Historical")
    assert ("choose_period", ("c1", "historical"), {}) in app.api.calls
    screen.input.text = "  a red note  "
    app.api.view = dict(VIEW, phase="describe", messages=[])
    app.go("chat", chat_id="c1")
    screen.input.text = "  a red note  "
    screen.send()
    assert ("send", ("c1", "a red note"), {}) in app.api.calls


def test_the_photo_step_sends_prepared_photos(app):
    import io

    from PIL import Image

    screen = app.screens.get_screen("chat")
    app.api.view = dict(VIEW, phase="await_photos", messages=[])
    app.go("chat", chat_id="c1")
    assert screen.composer.disabled and buttons(screen, "Choose photos") and buttons(screen, "Search")[0].disabled
    photo = io.BytesIO()
    Image.new("RGB", (4000, 3000)).save(photo, "JPEG")
    screen.received_photos([photo.getvalue()], None)
    from kivy.clock import Clock
    Clock.tick()
    assert len(screen.photos) == 1 and not buttons(screen, "Search")[0].disabled
    screen.received_photos([b"not a photo"], None)
    Clock.tick()
    assert "Please choose JPEG, PNG or WebP photos." in texts(screen)
    press(screen, "Search")
    name, (chat_id, sent), _ = [c for c in app.api.calls if c[0] == "submit_photos"][0]
    assert chat_id == "c1" and len(sent) == 1 and Image.open(io.BytesIO(sent[0])).size == (2048, 1536)
    assert screen.photos == []


def test_a_failed_answer_is_shown_and_the_buttons_come_back(app):
    screen = app.screens.get_screen("chat")
    app.api.view = dict(VIEW, phase="choose_kind", messages=[])
    app.go("chat", chat_id="c1")

    def refuse(*_args):
        raise ApiError("Banknote or coin was already chosen in this chat.")
    app.api.choose_kind = refuse
    press(screen, "Banknote")
    assert "Something went wrong: Banknote or coin was already chosen" in texts(screen)
    assert buttons(screen, "Coin")


def test_settings_change_the_model_and_the_photo_setting(app):
    app.go("settings")
    screen = app.screens.get_screen("settings")
    from kivy.uix.checkbox import CheckBox

    boxes = [w for w in screen.walk() if isinstance(w, CheckBox)]
    boxes[1].active = True  # the second model
    assert ("choose_model", ("m2",), {}) in app.api.calls
    boxes[2].active = False  # Save my photos
    assert ("store_photos", (False,), {}) in app.api.calls


def test_a_signed_out_token_leads_to_the_sign_in_screen(app):
    from banknoteai.api import SignedOut
    from kivy.clock import Clock

    def signed_out(*_args):
        raise SignedOut("Please sign in again.", 401)
    app.api.found = signed_out
    app.go("found")
    Clock.tick()
    assert app.screens.current == "signin"


def test_sign_in_opens_the_browser_with_the_challenge_and_keeps_the_verifier(app):
    from banknoteai.pkce import challenge_of

    app.go("signin")
    press(app.screens.get_screen("signin"), "Sign in with Google")  # on a computer: the browser sign-in
    verifier = app.storage.verifier
    assert verifier and app.opened[-1] == app.api.login_url(challenge_of(verifier))


# --- Icons, cards and the timezone -----------------------------------------------------------------------------------
def test_the_menu_and_the_card_actions_are_icons_with_their_names(app):
    from banknoteai.ui.widgets import ICONS, IconButton

    assert [b.label for b in app.menu_buttons.values()] == ["Chats", "Found", "My photos", "Settings"]
    assert all(isinstance(b, IconButton) and "[font=Icons]" in b.text for b in app.menu_buttons.values())
    app.go("found")
    assert app.menu_buttons["found"].fill[:3] != app.menu_buttons["chats"].fill[:3]
    found = app.screens.get_screen("found")
    assert ICONS["unfound"] in buttons(found, "Remove all")[0].text and len(buttons(found, "Remove")) == 3
    press(found, "Chat")
    assert app.screens.current == "chat"
    app.go("photos")
    photos = app.screens.get_screen("photos")
    assert buttons(photos, "Chat") and buttons(photos, "Remove") and not buttons(photos, "Open the chat")


def test_each_chat_card_has_its_own_delete_button_inside_it(app):
    from banknoteai.ui.pages import Tappable

    app.go("chats")
    screen = app.screens.get_screen("chats")
    card = next(w for w in screen.walk() if isinstance(w, Tappable))
    delete = buttons(card, "Delete")
    assert len(delete) == 1 and buttons(screen, "New chat")
    delete[0].dispatch("on_release")
    assert app.screens.current == "chats"  # a question first, the chat is not opened


def test_times_are_shown_in_the_customers_timezone(app):
    app.go("chats")
    assert "19 Dec 2026, 22:00 CET" in texts(app.screens.get_screen("chats"))  # 21:00 UTC, Berlin by default
    app.storage.timezone = "America/New_York"
    app.go("photos")
    assert "19 Dec 2026, 16:00 EST" in texts(app.screens.get_screen("photos"))


def test_the_timezone_is_chosen_in_settings_and_saved_on_the_server(app):
    from kivy.uix.modalview import ModalView
    from kivy.uix.textinput import TextInput
    from kivy.core.window import Window

    from banknoteai import __version__

    app.go("settings")
    screen = app.screens.get_screen("settings")
    assert "Timezone" in texts(screen) and app.storage.timezone == "Europe/Berlin"
    assert f"BanknoteAI {__version__}" in texts(screen) and "Kostiantyn Lozhkin" in texts(screen)
    assert "https://lozhkin.dev" in [url for w in screen.walk() for url in getattr(w, "links", [])]
    press(screen, "[font=Icons]")  # the button with the current zone
    view = next(w for w in Window.children if isinstance(w, ModalView))
    search = next(w for w in view.walk() if isinstance(w, TextInput))
    assert [b.text for b in buttons(view)][:3] == ["Europe/Berlin", "UTC", "Africa/Abidjan"]
    search.text = "tokyo"
    assert [b.text for b in buttons(view)] == ["Asia/Tokyo"]
    press(view, "Asia/Tokyo")
    assert ("set_timezone", ("Asia/Tokyo",), {}) in app.api.calls and app.storage.timezone == "Asia/Tokyo"


# --- One-tap sign-in with the phone's Google accounts ------------------------------------------------------------------
@pytest.fixture
def phone(app, monkeypatch):
    """The account sheet as on a phone with Google Play services: answer is what the customer does there."""
    from banknoteai import android_bridge

    sheet = {"answer": ("id-token", "", ""), "shown": []}

    def show(client_id, nonce, done):
        sheet["shown"].append((client_id, nonce))
        done(*sheet["answer"])
    monkeypatch.setattr(android_bridge, "google_sign_in_available", lambda: True)
    monkeypatch.setattr(android_bridge, "google_id_token", show)
    app.go("signin")
    return sheet


def test_one_tap_sign_in_sends_googles_id_token_and_opens_the_chats(app, phone):
    from kivy.clock import Clock

    from banknoteai.config import GOOGLE_WEB_CLIENT_ID

    screen = app.screens.get_screen("signin")
    assert buttons(screen, "Sign in in a browser tab")
    press(screen, "Sign in with Google")
    Clock.tick()
    assert phone["shown"] == [(GOOGLE_WEB_CLIENT_ID, "nonce-1")]
    assert ("google_sign_in", ("id-token",), {}) in app.api.calls and app.screens.current == "chats"
    assert not app.opened  # no browser


def test_a_closed_account_sheet_stays_and_a_missing_one_falls_back_to_the_tab(app, phone):
    from kivy.clock import Clock

    screen = app.screens.get_screen("signin")
    phone["answer"] = (None, "cancelled", "GetCredentialCancellationException: closed")
    press(screen, "Sign in with Google")
    Clock.tick()
    assert app.screens.current == "signin" and not app.opened
    phone["answer"] = (None, "unavailable", "GetCredentialUnknownException: [28444] Developer console is not set up")
    press(screen, "Sign in with Google")
    Clock.tick()
    from kivy.core.window import Window
    from kivy.uix.modalview import ModalView

    view = [w for w in Window.children if isinstance(w, ModalView)][0]
    assert "28444" in texts(view) and "Developer console" in texts(view) and not app.opened
    press(view, "Sign in in a browser tab")
    assert app.opened and "/app/login?challenge=" in app.opened[-1] and app.storage.verifier


def test_a_result_without_a_picture_shows_one_no_image_never_the_customers_photo(app):
    from banknoteai.ui.chat_screen import ItemCard, pictures_row
    from banknoteai.ui.widgets import Picture

    app.go("chat", chat_id="c1")  # every download fails here ("not a picture"); a saved photo is before the list
    cards = [w for w in app.screens.get_screen("chat").walk() if isinstance(w, ItemCard)]
    assert len(cards) == 2
    for card in cards:  # one with a picture that failed, one without any
        [only] = card.pictures.children
        assert isinstance(only, Picture) and not only.sources and "Your photo" not in texts(card.pictures)
    row = pictures_row(["https://img.example/a.jpg", "https://img.example/b.jpg"], None, None)
    [only] = row.children  # front and back both failed: ONE "No image", not two
    assert isinstance(only, Picture) and not only.sources
