"""The real screens with a fake server: every page opens, a chat shows its messages, lists and buttons, and the
buttons send the right calls. Needs a display (xvfb in Docker or CI); skipped without Kivy."""

import os

import pytest

os.environ.setdefault("KIVY_NO_ARGS", "1")
os.environ.setdefault("KIVY_NO_CONSOLELOG", "1")
kivy = pytest.importorskip("kivy")

from banknoteai.api import ApiError  # noqa: E402
from banknoteai.ui.widgets import run as real_run  # noqa: E402  (the fixture replaces it with a synchronous one)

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
    assert buttons(screen, "Confirm match") and buttons(screen, "Check in catalog") and buttons(screen, "One more")
    assert ("pictures", ("c1", 3), {}) in app.api.calls  # Commons pictures asked after the list is shown
    press(screen, "Confirm match")
    assert ("mark_mine", ("c1", 1, 3), {}) in app.api.calls
    assert "Number 1 is my banknote" in texts(screen) and "OK" in texts(screen) and "1 AI call" in texts(screen)
    assert not buttons(screen, "Confirm match")  # the list is locked: the chat moved on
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
    assert ("choose_kind", ("c1", "coin", {"history": False, "buy": False}), {}) in app.api.calls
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
    assert screen.input.disabled and buttons(screen, "Choose photos") and screen.send_button.disabled
    photo = io.BytesIO()
    Image.new("RGB", (4000, 3000)).save(photo, "JPEG")
    screen.received_photos([photo.getvalue()], None)
    from kivy.clock import Clock
    Clock.tick()
    assert len(screen.photos) == 1 and not screen.send_button.disabled
    screen.received_photos([b"not a photo"], None)
    Clock.tick()
    assert "Please choose JPEG, PNG or WebP photos." in texts(screen)
    press(screen, "Send photo")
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


# --- Slow answers: a reply must reach only the chat, the opening and the account it was asked for ---------------------
@pytest.fixture
def later(app, monkeypatch):
    """The calls are made at once, but their answers come only when the test delivers them, in any order (a slow
    network). deliver(name, *args) hands over the first held answer of that call."""
    from banknoteai.ui import chat_screen, pages, widgets

    held = []

    def run_later(work, done=None, failed=None):
        before = len(app.api.calls)
        try:
            result, error = work(), None
        except Exception as problem:
            result, error = None, problem
        call = app.api.calls[before][:2] if len(app.api.calls) > before else (None, ())
        held.append((call, result, error, done, failed))

    def deliver(name, *args):
        entry = next(e for e in held if e[0][0] == name and e[0][1][:len(args)] == args)
        held.remove(entry)
        _call, result, error, done, failed = entry
        if error is not None:
            widgets._failed(error, failed)
        elif done is not None:
            done(result)
    for module in (widgets, pages, chat_screen):
        monkeypatch.setattr(module, "run", run_later)
    return deliver


def test_a_slow_answer_for_one_chat_never_shows_in_another(app, later):
    screen = app.screens.get_screen("chat")
    app.go("chat", chat_id="a")  # chat A: its list (and its pictures) answer late
    app.api.view = dict(VIEW, id="b", title="Chat B", phase="describe",
                        messages=[{"role": "assistant", "text": "Only in chat B"}])
    app.go("chat", chat_id="b")
    later("chat", "b")
    later("chat", "a")  # A's answer comes after B is on the screen
    assert screen.chat_id == "b" and screen.title.text == "Chat B"
    assert "Only in chat B" in texts(screen) and "Red note" not in texts(screen) and not screen.pickers


def test_a_reply_after_the_chat_was_left_is_not_drawn_and_reopening_waits_for_it(app, later):
    from banknoteai.ui.chat_screen import Working

    screen = app.screens.get_screen("chat")
    app.api.view = dict(VIEW, phase="describe", messages=[])
    app.go("chat", chat_id="a")
    later("chat", "a")
    screen.input.text = "a red note"
    screen.send()
    asking = screen.working
    app.go("chat", chat_id="b")  # another chat while A's answer is on its way
    assert asking.stopped  # its progress is no longer asked about
    later("chat", "b")
    later("send", "a")
    assert screen.chat_id == "b" and "OK" not in texts(screen) and not screen.waiting

    app.go("chat", chat_id="a")
    later("chat", "a")
    screen.input.text = "a second note"
    screen.send()
    app.go("chats")
    app.go("chat", chat_id="a")  # the same chat again, its answer still on its way
    later("chat", "a")
    assert screen.waiting and screen.composer.disabled and isinstance(screen.working, Working)
    loads = len([c for c in app.api.calls if c[0] == "chat"])
    later("send", "a", "a second note")
    assert len([c for c in app.api.calls if c[0] == "chat"]) == loads + 1  # loaded again: it shows the answer
    later("chat", "a")
    assert not screen.waiting and screen.working is None


def test_photos_taken_for_one_chat_are_not_offered_in_another(app):
    import io

    from kivy.clock import Clock
    from PIL import Image

    screen = app.screens.get_screen("chat")
    app.api.view = dict(VIEW, phase="await_photos", messages=[])
    app.go("chat", chat_id="a")
    hand_back = screen.photos_for_now()  # the camera is open for chat A
    app.go("chat", chat_id="b")
    photo = io.BytesIO()
    Image.new("RGB", (40, 30)).save(photo, "JPEG")
    hand_back([photo.getvalue()], None)
    Clock.tick()
    assert screen.chat_id == "b" and screen.photos == []


def test_a_button_of_a_replaced_list_loads_the_chat_again_with_the_servers_reason(app):
    screen = app.screens.get_screen("chat")
    app.go("chat", chat_id="c1")

    def replaced(*_args):
        raise ApiError("This list has been replaced by a newer one. Please use the latest list.", 409)
    app.api.mark_mine = replaced
    loads = len([c for c in app.api.calls if c[0] == "chat"])
    press(screen, "Confirm match")
    assert len([c for c in app.api.calls if c[0] == "chat"]) == loads + 1
    assert "replaced by a newer one" in texts(screen) and "Something went wrong" not in texts(screen)


def test_a_message_that_could_not_be_sent_stays_in_the_text_box(app):
    screen = app.screens.get_screen("chat")
    app.api.view = dict(VIEW, phase="describe", messages=[])
    app.go("chat", chat_id="c1")

    def offline(*_args):
        raise ApiError("No connection to the server. Check the internet connection and try again.")
    app.api.send = offline
    screen.input.text = "a red note with a bridge"
    screen.send()
    assert screen.input.text == "a red note with a bridge" and "No connection" in texts(screen)


def test_an_old_accounts_late_answer_never_reaches_the_next_one(app):
    import threading
    import time

    from kivy.clock import Clock

    from banknoteai.api import SignedOut

    release, shown = threading.Event(), []

    def old_accounts_call():  # its token is refused only after the next account signed in
        release.wait(5)
        raise SignedOut("Please sign in again.", 401)
    real_run(old_accounts_call, shown.append, shown.append)
    app.storage.set("new-token")
    app.signed_in()
    release.set()
    for _ in range(50):
        time.sleep(.02)
        Clock.tick()
    assert shown == [] and app.screens.current == "chats" and app.storage.get() == "new-token"


def test_signing_out_forgets_the_account_at_once(app):
    from kivy.clock import Clock

    from banknoteai.ui import widgets

    app.storage.set("tok")
    app.go("chat", chat_id="c1")
    app.screens.get_screen("chat").input.text = "half typed"
    widgets._cache["/api/chat/c1/photos/p1"] = b"the customer's photo"
    app.go("settings")
    press(app.screens.get_screen("settings"), "Sign out")
    Clock.tick()
    assert app.screens.current == "signin" and app.storage.get() is None and not widgets._cache
    assert "Please sign in again" not in texts(app.screens.get_screen("signin"))  # signed out on purpose
    assert ("sign_out", ("tok",), {}) in app.api.calls  # the server ends the token too
    chat = app.screens.get_screen("chat")
    assert "Red note" not in texts(chat) and chat.input.text == "" and not chat.drafts
    assert "Demo dollars" not in texts(app.screens.get_screen("chats"))


def test_the_sign_in_screen_names_the_author_the_notices_and_the_legal_pages(app):
    from banknoteai.config import LEGAL_NOTICE_URL, PRIVACY_URL, TERMS_URL

    app.go("signin")
    screen = app.screens.get_screen("signin")
    shown = texts(screen)
    assert "An educational AI project by" in shown and "Kostiantyn Lozhkin" in shown
    assert "Turing College" in shown and "can be wrong" in shown and "By signing in, you accept the" in shown
    assert shown.index("An educational AI project") < shown.index("Take a photo")  # above the introduction
    for label, url in (("Privacy Policy", PRIVACY_URL), ("Terms of Service", TERMS_URL),
                       ("Legal Notice", LEGAL_NOTICE_URL)):
        press(screen, label)
        assert app.opened[-1] == url


def test_please_sign_in_again_only_when_the_server_refuses_the_sign_in(app):
    from kivy.clock import Clock
    from kivy.core.window import Window
    from kivy.uix.modalview import ModalView

    from banknoteai.api import SignedOut
    from banknoteai.ui import widgets
    from banknoteai.ui.app import EXPIRED

    signin = app.screens.get_screen("signin")

    def refused(*_args):
        raise SignedOut("Please sign in again.", 401, by_server=True)
    app.api.found = refused  # an expired or revoked sign-in
    app.go("found")
    Clock.tick()
    assert app.screens.current == "signin" and EXPIRED in texts(signin)

    del app.api.found
    app.storage.set("tok")
    app.go("settings")

    def remove_account():  # the server ends the sign-in; another call is refused before the answer comes
        widgets._failed(SignedOut("Please sign in again.", 401, by_server=True), None)
    app.api.remove_account = remove_account
    press(app.screens.get_screen("settings"), "Remove my account")
    press(next(w for w in Window.children if isinstance(w, ModalView)), "Remove my account")
    Clock.tick()
    assert app.screens.current == "signin" and EXPIRED not in texts(signin) and not app.removing_account


def test_a_catalog_record_opens_with_a_button_and_its_source_stays_as_text(app):
    from banknoteai.ui.chat_screen import ItemCard

    app.go("chat", chat_id="c1")
    card = next(w for w in app.screens.get_screen("chat").walk() if isinstance(w, ItemCard)
                and w.item.get("url") == "https://en.numista.com/100")
    assert "Source: Numista · N#100" in card.about.text and "[u]Numista" not in card.about.text  # text, not a link
    assert len([b for b in card.walk(restrict=True) if getattr(b, "text", "") == "Open on Numista"]) == 1
    press(card, "Open on Numista")
    assert app.opened[-1] == "https://en.numista.com/100"
    app.go("found")
    found = app.screens.get_screen("found")
    press(found, "Open on Numista")
    assert app.opened[-1] == "https://en.numista.com/100"


def test_the_only_result_offers_not_this_one_without_confirm_match_and_the_card_then_says_not_yours(app):
    from banknoteai.ui.chat_screen import ItemCard

    one = {**PICKER, "mine_buttons": False, "not_mine_button": True,
           "not_mine_label": "Not this one",
           "items": PICKER["items"][:1]}
    app.api.view = {**VIEW, "messages": [*VIEW["messages"][:-1], {"role": "assistant", "text": "", "picker": one}]}
    reply = {"messages": [{"role": "assistant", "text": "Noted: it is not yours."}], "phase": "results",
             "kind": "banknote", "found_count": 0, "mine": [], "not_mine": [1], "more_search": False}
    answers = app.api.answers
    app.api.answers = lambda name: reply if name == "not_mine" else answers(name)
    app.go("chat", chat_id="c1")
    screen = app.screens.get_screen("chat")
    [card] = [w for w in screen.walk() if isinstance(w, ItemCard)]
    assert buttons(card, "Not this one") and not buttons(card, "Confirm match")
    press(card, "Not this one")
    assert app.api.calls[-1][0] == "not_mine" and app.api.calls[-1][1][1:] == (1, 3)
    assert "This is not my banknote" in texts(screen)
    assert card.not_mine and "Not yours" in card.about.text and not buttons(card, "Not this one")
    assert buttons(card, "More details") and buttons(card, "Open on Numista")


def test_a_chat_loaded_again_shows_the_rejected_only_result_as_not_yours(app):
    from banknoteai.ui.chat_screen import ItemCard

    one = {**PICKER, "mine_buttons": False, "not_mine_button": True, "items": PICKER["items"][:1]}
    app.api.view = {**VIEW, "not_mine": [1],
                    "messages": [*VIEW["messages"][:-1], {"role": "assistant", "text": "", "picker": one}]}
    app.go("chat", chat_id="c1")
    [card] = [w for w in app.screens.get_screen("chat").walk() if isinstance(w, ItemCard)]
    assert card.not_mine and not buttons(card, "Not this one")


def test_the_start_choices_go_with_banknote_or_coin(app):
    from kivy.uix.checkbox import CheckBox

    screen = app.screens.get_screen("chat")
    app.api.view = dict(VIEW, phase="choose_kind", messages=[])
    app.go("chat", chat_id="c1")
    assert "Tell me about its history" in texts(screen.buttons)
    boxes = [w for w in screen.buttons.walk(restrict=True) if isinstance(w, CheckBox)]
    assert len(boxes) == 2 and not any(b.active for b in boxes)
    boxes[1].active = True  # "I want to buy one"
    press(screen, "Banknote")
    assert ("choose_kind", ("c1", "banknote", {"history": False, "buy": True}), {}) in app.api.calls


def test_what_the_assistant_wrote_and_found_is_shown_and_more_details_stay_closed(app):
    from banknoteai.ui.chat_screen import Details, ItemCard

    picker = {**PICKER, "items": [{**PICKER["items"][0], "buyable": True, "history_available": True},
                                  PICKER["items"][1]]}
    goals = {"history": {"1": {"intro": "Issued after the reform."}}, "offers": {"1": {
        "country": "Czechia", "provider": "tavily", "outcome": "success", "offers": [
            {"title": "10 Dollars UNC", "url": "https://shop.example.cz/10", "site": "shop.example.cz",
             "price": "450 Kč", "completed": False}]}}}
    reply = {"messages": [{"role": "assistant", "text": "", "picker": picker}], "phase": "results",
             "kind": "banknote", "found_count": 0, "mine": [], "more_search": False,
             "wants": {"history": True, "buy": True}, "goals": goals}
    answers = app.api.answers
    app.api.answers = lambda name: reply if name == "send" else answers(name)
    app.api.view = dict(VIEW, phase="describe", messages=[])
    app.go("chat", chat_id="c1")
    screen = app.screens.get_screen("chat")
    screen.input.text = "red ten"
    screen.send()
    first, second = [w for w in screen.walk() if isinstance(w, ItemCard)]
    assert not any(c[0] == "details" for c in app.api.calls)  # More details only on the customer's tap
    assert not next(w for w in first.actions if isinstance(w, Details)).open
    assert "Issued after the reform." in texts(first.history_box) and "450 Kč" in texts(first.offers)
    assert not any(c[0] in ("offers", "where_to_buy", "item_history") for c in app.api.calls)  # nothing asked again
    # An introduction is shown: "Full history"; offers are shown: no Where to buy (nothing asked twice).
    assert buttons(first, "Full history") and not buttons(first, "History") and not buttons(first, "Where to buy")
    assert not buttons(second, "Where to buy")
    assert "see listing" not in texts(first.offers) and "Open listing" in texts(first.offers)
    press(first, "Full history")
    assert app.api.calls[-1] == ("item_history", ("c1", 1, 3), {})
    first.apply_goals({"intro": "Issued after the reform.", "detail": "The full story."}, None)
    assert not buttons(first, "Full history")  # the full story is in the chat: no button writes it again


def test_results_held_behind_a_question_can_be_shown_now(app):
    reply = {"messages": [{"role": "assistant", "text": "What is on the back?"}], "phase": "describe",
             "kind": "banknote", "found_count": 0, "mine": [], "more_search": False, "held": True,
             "held_label": "Skip this question and show results"}
    answers = app.api.answers
    app.api.answers = lambda name: reply if name == "send" else answers(name)
    app.api.view = dict(VIEW, phase="describe", messages=[])
    app.go("chat", chat_id="c1")
    screen = app.screens.get_screen("chat")
    screen.input.text = "a 5 dollar note"
    screen.send()
    press(screen, "Skip this question and show results")
    assert app.api.calls[-1] == ("show_held", ("c1",), {})
    assert "Skip this question and show results" in texts(screen.messages)  # what the customer chose, in the chat


def test_a_question_for_another_photo_can_be_skipped_with_its_own_words(app):
    app.api.view = dict(VIEW, phase="await_photos", held=True, held_label="Continue without another photo",
                        messages=[{"role": "assistant", "text": "Could you share a photo of the back?"}])
    app.go("chat", chat_id="c1")
    screen = app.screens.get_screen("chat")
    assert not buttons(screen, "Skip this question and show results")
    press(screen, "Continue without another photo")
    assert app.api.calls[-1] == ("show_held", ("c1",), {})


def test_where_to_buy_answers_with_a_new_message_and_the_card_stays_as_it_was(app):
    offers = {"number": 2, "replaced": False, "provider": "tavily", "country": "Germany", "outcome": "success",
              "offers": [{"title": "Ukraine 10 Hryven 2005 P-119b", "url": "https://shop.example.de/119b",
                          "site": "shop.example.de", "price": "4,50 €", "market": "local"},
                         {"title": "10 Hryven 2005 UNC", "url": "https://dealer.example.com/10",
                          "site": "dealer.example.com", "price": None, "market": "unknown"}]}
    reply = {"messages": [{"role": "assistant", "offers": offers,
                           "text": "**Where to buy number 2: 10 Hryven, Ukraine** (2004-2016 · Numista N#202679)"}],
             "phase": "results", "kind": "banknote", "found_count": 0, "mine": [], "more_search": False,
             "goals": {"history": {}, "offers": {"2": {**offers, "in_chat": True}}}}
    answers = app.api.answers
    app.api.answers = lambda name: reply if name == "where_to_buy" else answers(name)
    app.go("chat", chat_id="c1")
    screen = app.screens.get_screen("chat")
    before = len(screen.messages.children)
    screen.post(lambda chat_id: app.api.where_to_buy(chat_id, 2, 3), "Where can I buy number 2?")
    message = screen.messages.children[0]  # the newest message, at the end of the chat
    assert len(screen.messages.children) > before and "Where to buy number 2" in texts(message)
    assert "shop.example.de" in texts(message) and "location not confirmed" in texts(message)
    assert all(card.offers is None for picker in screen.pickers for card in picker.cards)  # not inside a card


def test_a_newer_search_marks_the_older_offers_message(app):
    from banknoteai.ui.chat_screen import offers_column

    assert "replaced these offers" in texts(offers_column({"number": 1, "replaced": True}, in_message=True))


def test_the_profile_country_is_a_setting(app):
    answers = app.api.answers
    app.api.answers = lambda name: {**answers(name), "country": "DE", "countries": [
        {"code": "AT", "name": "Austria"}, {"code": "DE", "name": "Germany"}]} if name == "settings" \
        else "AT" if name == "set_country" else answers(name)
    app.go("settings")
    page = app.screens.get_screen("settings")
    press(page, "Germany")
    from kivy.base import EventLoop
    modal = EventLoop.window.children[0]
    press(modal, "Austria")
    assert ("set_country", ("AT",), {}) in app.api.calls


# --- The chat list in pages of 10, Found and My photos in pages of 20 -------------------------------------------------
def chat_rows(numbers):
    return [{"id": f"c{n}", "title": f"Chat {n}", "updated_at": "2026-12-19T21:00:00+00:00", "found_count": 0}
            for n in numbers]


def chat_pages(limit=None, before=None):
    """Two pages; chat 9 became active meanwhile and comes again at the start of the second one."""
    assert limit == 10
    if before is None:
        return {"chats": chat_rows(range(10)), "next": "after-9"}
    assert before == "after-9"
    return {"chats": chat_rows(range(9, 14)), "next": None}


def chat_cards(screen):
    from banknoteai.ui.pages import Tappable

    return [w for w in screen.walk() if isinstance(w, Tappable)]


def test_the_chat_list_shows_ten_then_adds_the_next_ones_without_doubles(app):
    app.api.replies["chats"] = chat_pages
    app.go("chats")
    screen = app.screens.get_screen("chats")
    assert app.api.calls[-1] == ("chats", (), {"limit": 10})
    assert len(chat_cards(screen)) == 10 and buttons(screen, "Load more")
    press(screen, "Load more")
    assert app.api.calls[-1] == ("chats", (), {"limit": 10, "before": "after-9"})
    assert "Chat 13" in texts(screen)
    assert len(chat_cards(screen)) == 14 and texts(screen).count("Chat 9") == 1  # dedupe by id
    assert not buttons(screen, "Load more") and screen.next is None  # the end: nothing more is asked for
    calls = len(app.api.calls)
    screen.load_more()
    screen.scrolled()
    assert len(app.api.calls) == calls


def test_scrolling_near_the_end_asks_for_the_next_page_once(app, later, monkeypatch):
    from banknoteai.ui import pages

    app.api.replies["chats"] = chat_pages
    app.go("chats")
    later("chats")
    screen = app.screens.get_screen("chats")
    monkeypatch.setattr(pages, "near_end", lambda *_args: True)
    screen.scrolled()
    screen.scrolled()  # still scrolling while the page is on its way
    screen.load_more()
    asked = [c for c in app.api.calls if c[0] == "chats" and c[2].get("before")]
    assert len(asked) == 1 and "Loading…" in texts(screen.footer) and not buttons(screen, "Load more")
    later("chats")
    assert "Loading…" not in texts(screen.footer) and len(chat_cards(screen)) == 14


def test_a_failed_next_page_can_be_asked_for_again(app):
    def pages_then_offline(limit=None, before=None):
        if before:
            raise ApiError("No connection to the server. Check the internet connection and try again.")
        return chat_pages(limit)
    app.api.replies["chats"] = pages_then_offline
    app.go("chats")
    screen = app.screens.get_screen("chats")
    press(screen, "Load more")
    assert "No connection" in texts(screen.footer) and buttons(screen, "Load more") and len(chat_cards(screen)) == 10
    app.api.replies["chats"] = chat_pages
    press(screen, "Load more")
    assert len(chat_cards(screen)) == 14


def test_a_deleted_chat_reloads_the_list_from_its_first_page(app):
    from kivy.core.window import Window
    from kivy.uix.modalview import ModalView

    app.api.replies["chats"] = chat_pages
    app.go("chats")
    screen = app.screens.get_screen("chats")
    press(screen, "Load more")
    press(chat_cards(screen)[3], "Delete")
    press(next(w for w in Window.children if isinstance(w, ModalView)), "Delete chat")
    assert app.api.calls[-2][0] == "delete_chat" and app.api.calls[-2][2] == {"keep_found": False}
    assert app.api.calls[-1] == ("chats", (), {"limit": 10}) and len(chat_cards(screen)) == 10


def found_entry(chat, items, total=None):
    return {"chat_id": chat, "kind": "banknote", "title": f"Chat {chat}", "chat_deleted": False,
            "total_items": total or len(items),
            "items": [{"numista_id": f"N#{i}", "item_id": f"i{i}", "title": f"Note {i}", "pictures": []}
                      for i in items]}


def test_found_with_nothing_or_one_page_has_no_page_buttons(app):
    app.api.replies["found"] = lambda page=None: {"entries": [], "page": 1, "pages": 1, "per_page": 20, "total": 0}
    app.go("found")
    screen = app.screens.get_screen("found")
    assert "Nothing yet" in texts(screen) and not buttons(screen, "Next") and not buttons(screen, "Previous")
    assert app.api.calls[-1] == ("found", (1,), {})
    app.api.replies["found"] = lambda page=None: {"entries": [found_entry("c1", [1])], "page": 1, "pages": 1,
                                                  "per_page": 20, "total": 1}
    app.go("found")
    assert "Note 1" in texts(screen) and not buttons(screen, "Next") and "Page 1 of 1" not in texts(screen)
    assert buttons(screen, "Remove") and not buttons(screen, "Remove all")


def test_found_pages_go_back_and_forth_and_ask_only_for_the_page_shown(app):
    total = {"pages": 3}

    def found(page=None):
        page = min(page, total["pages"])  # the server shows the last page for one past the end
        entries = [found_entry("c1", [1, 2], total=5)] if page < 3 else [found_entry("c9", [41])]
        return {"entries": entries, "page": page, "pages": total["pages"], "per_page": 20, "total": 41}
    app.api.replies["found"] = found
    app.go("found")
    screen = app.screens.get_screen("found")
    assert "Page 1 of 3" in texts(screen) and buttons(screen, "Previous")[0].disabled
    assert "5 banknotes" in texts(screen) and buttons(screen, "Remove all")  # all of the chat's items, on any page
    press(screen, "Next")
    press(screen, "Next")
    assert "Page 3 of 3" in texts(screen) and buttons(screen, "Next")[0].disabled
    assert not buttons(screen, "Previous")[0].disabled
    total["pages"] = 2  # the only item of the last page is removed
    press(screen, "Remove")
    from kivy.core.window import Window
    from kivy.uix.modalview import ModalView
    press(next(w for w in Window.children if isinstance(w, ModalView)), "Remove")
    assert app.api.calls[-2] == ("remove_from_found", ("c9", "", ""), {})
    assert app.api.calls[-1] == ("found", (3,), {})  # the same page again: the server answers with page 2
    assert screen.page == 2 and "Page 2 of 2" in texts(screen) and buttons(screen, "Next")[0].disabled
    assert [c[1] for c in app.api.calls if c[0] == "found"] == [(1,), (2,), (3,), (3,)]
    press(screen, "Previous")
    assert app.api.calls[-1] == ("found", (1,), {})


def test_my_photos_come_in_pages_with_their_small_copies(app):
    from banknoteai.ui.widgets import Picture

    def photos(page=None):
        page = min(page, 2)
        rows = [{"id": f"p{page}", "chat_id": "c1", "chat_title": "Demo", "url": f"/api/photo/{page}",
                 "thumb_url": f"/api/photo/{page}/thumb", "created_at": "2026-12-19T21:00:00+00:00"}]
        return {"photos": rows, "page": page, "pages": 2, "per_page": 20, "total": 21}
    app.api.replies["photos"] = photos
    app.go("photos")
    screen = app.screens.get_screen("photos")
    assert [p.sources for p in screen.walk() if isinstance(p, Picture)] == [["/api/photo/1/thumb"]]
    assert "Page 1 of 2" in texts(screen)
    press(screen, "Next")
    assert [c for c in app.api.calls if c[0] == "photos"][-1] == ("photos", (2,), {})
    press(screen, "Remove")
    from kivy.core.window import Window
    from kivy.uix.modalview import ModalView
    press(next(w for w in Window.children if isinstance(w, ModalView)), "Remove photo")
    asked = [c for c in app.api.calls if c[0] in ("photos", "remove_photo")]
    assert asked[-2:] == [("remove_photo", ("p2",), {}), ("photos", (2,), {})]
    assert not [c for c in app.api.calls if c[0] == "image" and "/thumb" not in c[1][0]]  # never the full photo


# --- Send is the one button that sends the photos ---------------------------------------------------------------------
def a_photo():
    import io

    from PIL import Image

    data = io.BytesIO()
    Image.new("RGB", (40, 30)).save(data, "JPEG")
    return data.getvalue()


def test_send_turns_into_send_photo_in_the_upload_step(app):
    from kivy.clock import Clock

    from banknoteai.ui.widgets import AppButton

    screen = app.screens.get_screen("chat")
    app.api.view = dict(VIEW, phase="await_photos", messages=[])
    app.go("chat", chat_id="c1")
    send = screen.send_button
    assert send.disabled and send.text == "Send photo" and screen.input.disabled
    assert not buttons(screen, "Search") and buttons(screen, "Describe instead")
    assert "Ctrl" not in screen.input.hint_text
    screen.received_photos([a_photo()], None)
    Clock.tick()
    assert not send.disabled and send.text == "Send photo"
    assert list(send.fill) == list(AppButton.COLOURS["confirm"][0])  # the green of the confirm buttons
    screen.received_photos([a_photo()], None)
    Clock.tick()
    assert send.text == "Send 2 photos" and not send.disabled
    screen.remove_photo(0)
    assert send.text == "Send photo" and not send.disabled
    screen.remove_photo(0)
    assert send.disabled and send.text == "Send photo"
    screen.received_photos([a_photo()], None)
    Clock.tick()
    while_sent = []
    answer = app.api.answers("submit_photos")

    def submit_photos(chat_id, photos):
        while_sent.append((send.disabled, send.text))
        send.dispatch("on_release")  # a second tap while the photos are on their way
        return answer
    app.api.replies["submit_photos"] = submit_photos
    send.dispatch("on_release")
    assert while_sent == [(True, "Sending…")]  # one request only
    assert send.text == "Send" and not send.disabled and not screen.input.disabled  # the text box again
    assert list(send.fill) == list(AppButton.COLOURS["primary"][0])


def test_a_later_question_for_another_photo_uses_send_photo_too(app):
    from kivy.clock import Clock

    reply = {"messages": [{"role": "assistant", "text": "Could you share a photo of the back?"}],
             "phase": "await_photos", "kind": "banknote", "found_count": 0, "mine": [], "more_search": False,
             "held": True, "held_label": "Continue without another photo"}
    answers = app.api.answers
    app.api.answers = lambda name: reply if name == "send" else answers(name)
    app.api.view = dict(VIEW, phase="describe", messages=[])
    app.go("chat", chat_id="c1")
    screen = app.screens.get_screen("chat")
    assert screen.send_button.text == "Send" and not screen.input.disabled  # a typed answer works here
    screen.input.text = "a red note"
    screen.send_button.dispatch("on_release")
    assert ("send", ("c1", "a red note"), {}) in app.api.calls
    assert screen.send_button.text == "Send photo" and screen.send_button.disabled
    assert buttons(screen, "Continue without another photo") and buttons(screen, "Describe instead")
    screen.received_photos([a_photo()], None)
    Clock.tick()
    screen.send_button.dispatch("on_release")
    name, (chat_id, sent), _ = app.api.calls[-1]
    assert name == "submit_photos" and chat_id == "c1" and len(sent) == 1


# --- A saved photo full size; Back to the page a chat was opened from -------------------------------------------------
def a_png():
    import io

    from PIL import Image

    data = io.BytesIO()
    Image.new("RGB", (64, 48), "red").save(data, "PNG")
    return data.getvalue()


def test_a_saved_photo_opens_full_size_in_the_app_only_when_tapped(app):
    from kivy.core.window import Window

    from banknoteai.ui import widgets
    from banknoteai.ui.widgets import Picture, PhotoViewer

    full = "/api/chat/c1/photos/p1"
    app.api.replies["image"] = lambda url: a_png() if url == full else b"not a picture"
    app.go("photos")
    screen = app.screens.get_screen("photos")
    [thumb] = [p for p in screen.walk() if isinstance(p, Picture)]
    assert ("image", (full,), {}) not in app.api.calls  # the list asks for the small copy only
    thumb.on_tap()
    viewer = PhotoViewer.current
    assert viewer is not None and viewer in Window.children
    assert app.api.calls[-1] == ("image", (full,), {})  # with the token, through the app's own call
    assert viewer.zoom.image.texture is not None and not app.opened  # shown here, never in a browser
    assert full not in widgets._cache  # not kept once the viewer closes
    assert Window.dispatch("on_keyboard", 27, 0, "", []) is True  # Android's Back closes the photo first
    assert PhotoViewer.current is None and viewer.zoom.image.texture is None
    assert app.screens.current == "photos"


def test_a_photo_in_a_chat_opens_full_size_too(app):
    from banknoteai.ui.chat_screen import own_photos_row
    from banknoteai.ui.widgets import PhotoViewer

    row = own_photos_row(["/api/chat/c1/photos/p1"])
    [picture] = row.children
    assert picture.sources == ["/api/chat/c1/photos/p1?size=thumb", "/api/chat/c1/photos/p1"]
    picture.on_tap()
    assert PhotoViewer.current.url == "/api/chat/c1/photos/p1"
    PhotoViewer.current.dismiss(animation=False)


def test_a_removed_photo_or_a_failed_download_is_said_in_the_viewer(app):
    from banknoteai.ui.widgets import PhotoViewer, open_photo

    app.api.replies["image"] = lambda url: (_ for _ in ()).throw(ApiError("Not found", 404))
    open_photo("/api/chat/c1/photos/gone")
    viewer = PhotoViewer.current
    assert "no longer available" in texts(viewer) and not buttons(viewer, "Try again")
    app.api.replies["image"] = lambda url: (_ for _ in ()).throw(ApiError("No connection"))
    open_photo("/api/chat/c1/photos/p1")
    viewer = PhotoViewer.current
    assert "could not be loaded" in texts(viewer)
    app.api.replies["image"] = lambda url: a_png()
    press(viewer, "Try again")
    assert viewer.zoom.image.texture is not None and "could not be loaded" not in texts(viewer)
    press(viewer, "Close")
    assert PhotoViewer.current is None


def test_a_closed_viewer_or_another_account_never_gets_the_late_photo(app, later):
    from kivy.clock import Clock

    from banknoteai.api import SignedOut
    from banknoteai.ui.widgets import PhotoViewer, open_photo

    app.api.replies["image"] = lambda url: a_png()
    open_photo("/api/chat/c1/photos/p1")
    viewer = PhotoViewer.current
    press(viewer, "Close")
    later("image", "/api/chat/c1/photos/p1")  # the photo arrives after the viewer was closed
    assert viewer.zoom.image.texture is None
    open_photo("/api/chat/c1/photos/p1")
    viewer = PhotoViewer.current
    app.signed_out()  # signing out closes the photo
    assert PhotoViewer.current is None
    later("image", "/api/chat/c1/photos/p1")
    assert viewer.zoom.image.texture is None
    app.storage.set("tok")
    app.signed_in()
    app.api.replies["image"] = lambda url: (_ for _ in ()).throw(SignedOut("Please sign in again.", by_server=True))
    open_photo("/api/chat/c1/photos/p1")
    later("image", "/api/chat/c1/photos/p1")  # the server refused the sign-in: as any other call
    Clock.tick()
    assert PhotoViewer.current is None and app.screens.current == "signin"
    assert "Please sign in again" in texts(app.screens.get_screen("signin"))


def three_pages_of_found(app):
    def found(page=None):
        page = min(page or 1, 3)
        return {"entries": [found_entry(f"c{page}", [page])], "page": page, "pages": 3, "per_page": 20,
                "total": 41}
    app.api.replies["found"] = found


def test_back_from_a_chat_returns_to_the_page_it_was_opened_from(app):
    from kivy.core.window import Window

    three_pages_of_found(app)
    app.go("found")
    found = app.screens.get_screen("found")
    press(found, "Next")
    press(found, "Next")
    assert "Page 3 of 3" in texts(found)
    press(found, "Chat")
    chat = app.screens.get_screen("chat")
    assert app.screens.current == "chat" and chat.back_button.label == "Found"
    assert app.menu_buttons["found"].fill[:3] != app.menu_buttons["chats"].fill[:3]
    chat.back_button.dispatch("on_release")
    assert app.screens.current == "found" and app.api.calls[-1] == ("found", (3,), {})
    assert "Page 3 of 3" in texts(found)
    press(found, "Chat")
    assert Window.dispatch("on_keyboard", 27, 0, "", []) is True  # Android's Back: the same
    assert app.screens.current == "found" and app.api.calls[-1] == ("found", (3,), {})
    app.go("found")  # the menu opens the first page, as the website's menu
    assert app.api.calls[-1] == ("found", (1,), {})
    app.go("chats")
    app.go("chat", chat_id="c1")  # opened from the chat list
    assert chat.back_button.label == "Chats"
    chat.back_button.dispatch("on_release")
    assert app.screens.current == "chats"


def test_back_to_my_photos_keeps_its_page_and_another_account_starts_on_page_one(app):
    def photos(page=None):
        page = min(page or 1, 2)
        return {"photos": [{"id": f"p{page}", "chat_id": "c1", "chat_title": "Demo", "url": f"/api/photo/{page}",
                            "thumb_url": f"/api/photo/{page}/thumb", "created_at": "2026-12-19T21:00:00+00:00"}],
                "page": page, "pages": 2, "per_page": 20, "total": 21}
    app.api.replies["photos"] = photos
    app.go("photos")
    screen = app.screens.get_screen("photos")
    press(screen, "Next")
    press(screen, "Chat")
    assert app.screens.get_screen("chat").back_button.label == "Photos"
    app.back()
    assert app.screens.current == "photos"
    assert [c for c in app.api.calls if c[0] == "photos"][-1] == ("photos", (2,), {})
    three_pages_of_found(app)
    app.go("found")
    press(app.screens.get_screen("found"), "Next")
    press(app.screens.get_screen("found"), "Chat")
    app.signed_out()  # another account: nothing of the earlier navigation stays
    app.storage.set("tok2")
    app.signed_in()
    assert app.back_to == "chats" and screen.page == 1 and app.screens.get_screen("found").page == 1
    app.go("chat", chat_id="c1")
    app.back()
    assert app.screens.current == "chats"


# --- Differences from the website found in the final check -----------------------------------------------------------
def test_a_credit_goes_when_the_catalogs_picture_replaces_the_credited_one(app):
    from banknoteai.ui.chat_screen import ItemCard

    item = dict(PICKER["items"][0], images=["https://commons.example/1.jpg"], links=["https://commons.example/1"],
                fallbacks=["https://img.example/credited-1.jpg"], credits=[{"author": "Ann", "licence": "CC0",
                                                                    "page": "https://commons.example/1"}])
    app.api.view = dict(VIEW, messages=[{"role": "assistant", "text": "", "picker": dict(PICKER, items=[item])}])

    def image(url):
        if "commons" in url:
            raise ApiError("The picture could not be loaded.", 404)
        return a_png()
    app.api.replies["image"] = image
    app.api.replies["pictures"] = lambda *a: {"revision": 3, "items": {}}  # no other pictures found meanwhile
    app.go("chat", chat_id="c1")
    [card] = [w for w in app.screens.get_screen("chat").walk() if isinstance(w, ItemCard)]
    [picture] = card.pictures.children
    assert picture.page == "https://img.example/credited-1.jpg" and picture.texture is not None
    assert "Ann" not in texts(card) and "Picture" not in card.about.text  # not credited to the Commons author
    app.api.replies["image"] = lambda url: (_ for _ in ()).throw(ApiError("x", 404))
    app.go("chat", chat_id="c1")  # neither loads: "No image" and no credit either
    [card] = [w for w in app.screens.get_screen("chat").walk() if isinstance(w, ItemCard)]
    assert "Ann" not in texts(card)


def test_an_older_lists_opened_details_lose_their_printing_figures_button(app):
    from banknoteai.ui.chat_screen import Details, ItemCard

    app.api.replies["details"] = lambda *a: {"more": [["Country", "Demo Republic"]], "figures": None}
    app.go("chat", chat_id="c1")
    card = [w for w in app.screens.get_screen("chat").walk() if isinstance(w, ItemCard)][-1]
    details = next(w for w in card.actions if isinstance(w, Details))
    details.flip()
    assert buttons(card, "Show printing figures")
    card.lock()  # a newer list came: this one's numbers mean the new one
    assert not buttons(card, "Show printing figures") and "Demo Republic" in texts(card)


def test_found_shows_a_museum_records_years_material_and_size(app):
    entry = found_entry("c1", [1])
    entry["items"][0]["open_sources"] = [{"source": "Europeana", "url": "https://eu.example/1", "years": "1990",
                                          "material": "Paper", "dimensions": "150 × 70 mm"},
                                         {"source": "Smithsonian", "url": "https://si.example/2"}]
    app.api.replies["found"] = lambda page=None: {"entries": [entry], "page": 1, "pages": 1, "per_page": 20,
                                                  "total": 1}
    app.go("found")
    shown = texts(app.screens.get_screen("found"))
    assert "Europeana" in shown and "(1990; Paper; 150 × 70 mm)" in shown and "Smithsonian" in shown


def test_settings_have_no_link_to_the_websites_sign_in_only_help(app):
    app.go("settings")
    screen = app.screens.get_screen("settings")
    assert "How the search works" not in texts(screen) and buttons(screen, "Privacy Policy")
