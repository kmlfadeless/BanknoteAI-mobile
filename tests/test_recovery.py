"""Lost answers, late answers and unfinished steps on the real screens: the app must end up where the server is, and
never send anything twice."""

import pytest

pytest.importorskip("kivy")

from banknoteai.api import NO_CONNECTION, ApiError
from tests.screens import VIEW, a_photo, buttons, press, texts

LOST = {"message": NO_CONNECTION, "unsure": True}
GREETING = {"role": "assistant", "text": "Hello"}


class Server:
    """A chat on the server. It carries an action out even when its answer is lost on the way (lose)."""

    def __init__(self, app, phase, monkeypatch):
        from banknoteai.ui import recovery

        self.app, self.phase, self.messages = app, phase, [GREETING]
        self.lose, self.arrives, self.running, self.offline, self.sent = False, True, 0, False, []
        monkeypatch.setattr(recovery, "LOOK_EVERY", 0)
        app.api.replies |= {
            "chat": self.view, "progress": self.progress,
            "send": lambda _c, text: self.turn(text, "describe"),
            "choose_kind": lambda _c, kind, _w: self.turn(kind.capitalize(), "choose_era"),
            "submit_photos": lambda _c, photos, text: self.turn("Photo: a red note", "describe", text)}

    def view(self, chat_id):
        if self.offline:
            raise ApiError(NO_CONNECTION)
        return dict(VIEW, id=chat_id, phase=self.phase, messages=list(self.messages))

    def progress(self, _chat_id):
        if self.offline:
            raise ApiError(NO_CONNECTION)
        self.running = max(self.running - 1, 0)
        return {"running": self.running > 0, "steps": ["Searching the Numista catalog"]}

    def turn(self, text, phase, words=""):
        """words: written with photos, a message of their own."""
        self.sent.append(text)
        if self.arrives:
            self.messages += [{"role": "user", "text": said} for said in (text, words) if said]
            self.messages.append({"role": "assistant", "text": f"Answer to {text}"})
            self.phase = phase
        if self.lose:
            self.lose = False
            raise ApiError(**LOST)
        return {"messages": self.messages[-1:], "phase": self.phase, "kind": "banknote"}

    def asked(self, name):
        return len([c for c in self.app.api.calls if c[0] == name])


def ticks(count=1):
    from kivy.clock import Clock

    for _ in range(count):
        Clock.tick()


@pytest.fixture
def chat(app, monkeypatch):
    def opened(phase):
        server = Server(app, phase, monkeypatch)
        app.go("chat", chat_id="c1")
        return app.screens.get_screen("chat"), server
    yield opened
    app.screens.get_screen("chat").leave()  # ends a check still under way


def write(screen, text):
    screen.input.text = text
    screen.send_button.dispatch("on_release")


# --- A1: the answer was lost ----------------------------------------------------------------------------------------
def test_a_button_whose_answer_was_lost_leads_to_the_next_step(chat):
    screen, server = chat("choose_kind")
    server.lose = True
    press(screen, "Banknote")
    assert screen.waiting and not buttons(screen, "Banknote")  # not offered again before the outcome is known
    ticks(3)
    assert buttons(screen, "Historical") and not buttons(screen, "Coin") and not screen.waiting
    assert server.sent == ["Banknote"] and "Something went wrong" not in texts(screen)


def test_a_text_the_server_has_is_not_put_back_or_sent_again(chat):
    screen, server = chat("describe")
    server.lose = True
    write(screen, "a red note")
    ticks(3)
    assert screen.input.text == "" and not screen.composer.disabled
    assert texts(screen).count("Answer to a red note") == 1 and server.sent == ["a red note"]


def test_the_same_text_sent_before_does_not_count_as_received(chat):
    screen, server = chat("describe")
    write(screen, "a red note")
    server.lose, server.arrives = True, False
    write(screen, "a red note")
    ticks(4)
    assert screen.input.text == "a red note" and "Something went wrong" in texts(screen)


def test_while_the_server_is_still_at_it_nothing_can_be_sent(chat):
    screen, server = chat("describe")
    server.lose, server.running = True, 4
    write(screen, "a red note")
    for _ in range(3):
        ticks()
        assert screen.waiting and screen.composer.disabled
        write(screen, "again")  # neither the button nor the text box does anything
        screen.input.text = ""
    assert "Searching the Numista catalog" in texts(screen)
    ticks(3)
    assert not screen.waiting and "Answer to a red note" in texts(screen) and server.sent == ["a red note"]


def test_a_text_that_never_arrived_comes_back_after_a_second_look(chat):
    screen, server = chat("describe")
    server.lose, server.arrives = True, False
    write(screen, "a red note")
    ticks(1)
    assert screen.waiting  # once is not enough: a request that has just arrived shows no progress yet
    ticks(3)
    assert screen.input.text == "a red note" and not screen.waiting and "No connection" in texts(screen)
    assert server.sent == ["a red note"] and server.asked("progress") == 2


def test_a_text_without_an_answer_is_said_and_not_put_back(chat):
    screen, server = chat("describe")

    def breaks_off(_chat_id, text):
        server.messages.append({"role": "user", "text": text})
        raise ApiError(**LOST)
    server.app.api.replies["send"] = breaks_off
    write(screen, "a red note")
    ticks(4)
    assert "did not answer your last message" in texts(screen) and screen.input.text == "" and not screen.waiting


@pytest.mark.parametrize("arrives, kept", [(True, 0), (False, 1)])
def test_photos_stay_chosen_only_while_the_server_waits_for_them(chat, arrives, kept):
    screen, server = chat("await_photos")
    screen.photo_step.received([a_photo()], None)
    ticks()
    server.lose, server.arrives = True, arrives
    press(screen, "Send photo")
    ticks(4)
    assert len(screen.photo_step.photos) == kept and len(server.sent) == 1 and not screen.waiting
    assert bool(buttons(screen, "Send photo")) is not arrives


@pytest.mark.parametrize("phase", ["describe", "await_photos"])
@pytest.mark.parametrize("arrives", [True, False])
def test_photos_with_words_come_back_together_or_not_at_all(chat, phase, arrives):
    screen, server = chat(phase)
    for _ in range(2):  # the same words once more: the second time they count as received only if they were
        screen.photo_step.received([a_photo()], None)
        ticks()
        screen.input.text = "with a red seal"
        server.lose, server.arrives = True, arrives
        screen.send_button.dispatch("on_release")
        assert screen.waiting and screen.send_button.text == "Sending…"
        ticks(4)
        assert not screen.waiting and len(screen.photo_step.photos) == (0 if arrives else 1)
        assert screen.input.text == ("" if arrives else "with a red seal")
        screen.photo_step.clear()
    assert len(server.sent) == 2 and server.asked("submit_photos") == 2
    assert texts(screen).count("with a red seal") == (2 if arrives else 0)


def test_photos_are_kept_through_leaving_the_chat_with_a_lost_answer(chat):
    screen, server = chat("describe")
    screen.photo_step.received([a_photo()], None)
    ticks()
    screen.input.text = "with a red seal"
    server.lose, server.arrives = True, False
    screen.send_button.dispatch("on_release")
    server.app.go("chats")
    server.app.go("chat", chat_id="c1")
    ticks(4)
    assert len(screen.photo_step.photos) == 1 and screen.input.text == "with a red seal" and len(server.sent) == 1


def test_a_lost_answer_about_photo_and_words_brings_the_question_back(chat):
    screen, server = chat("describe")
    view = server.view
    server.app.api.replies["chat"] = lambda chat_id: dict(view(chat_id), photo_question=len(server.sent) == 1)
    server.lose = True
    write(screen, "20 dollars")
    ticks(4)
    server.lose = True
    press(screen, "My description is right")
    ticks(4)
    assert server.sent == ["20 dollars", "My description is right"] and not screen.waiting
    assert not buttons(screen, "My description is right") and screen.input.text == ""


def test_without_a_connection_the_customer_can_check_again_and_loses_nothing(chat):
    screen, server = chat("await_photos")
    screen.photo_step.received([a_photo()], None)
    ticks()
    server.lose, server.arrives, server.offline = True, False, True
    press(screen, "Send photo")
    ticks(8)
    assert server.asked("progress") == 3  # three tries, then only when asked to
    assert screen.waiting and "What you wrote or chose is kept" in texts(screen)
    server.offline = False
    press(screen, "Check again")
    ticks(4)
    assert len(screen.photo_step.photos) == 1 and not screen.send_button.disabled and not buttons(screen, "Check again")
    assert len(server.sent) == 1


def test_a_server_that_never_finishes_is_not_asked_for_ever(chat, monkeypatch):
    from banknoteai.ui import recovery

    screen, server = chat("describe")
    monkeypatch.setattr(recovery, "LOOK_FOR", 0)
    server.lose, server.running = True, 10 ** 6
    write(screen, "a red note")
    ticks(10)
    assert server.asked("progress") == 1 and buttons(screen, "Check again") and "still working" in texts(screen)


def test_the_check_is_the_only_one_that_asks_for_the_progress(chat):
    screen, server = chat("describe")
    server.lose, server.running = True, 10 ** 6
    write(screen, "a red note")
    ticks(2)
    asked = server.asked("progress")
    screen.working.update(1)  # its clock: every second
    assert server.asked("progress") == asked and "Searching the Numista catalog" in texts(screen)


def test_a_chat_left_during_the_check_goes_on_with_it_when_opened_again(app, chat):
    screen, server = chat("describe")
    server.lose, server.arrives = True, False
    write(screen, "a red note")
    app.go("chats")
    asked = server.asked("progress")
    ticks(4)
    assert server.asked("progress") == asked  # nothing is asked for a chat that is not shown
    app.go("chat", chat_id="c2")
    assert screen.input.text == "" and not screen.waiting  # another chat is not concerned
    app.go("chat", chat_id="c1")
    assert screen.waiting
    ticks(4)
    assert screen.input.text == "a red note" and not screen.waiting and server.sent == ["a red note"]


def test_another_account_never_sees_the_check_of_the_last_one(app, chat):
    screen, server = chat("await_photos")
    screen.photo_step.received([a_photo()], None)
    ticks()
    server.lose, server.arrives = True, False
    press(screen, "Send photo")
    app.signed_in()  # another account
    asked = server.asked("progress"), server.asked("chat")
    ticks(5)
    assert (server.asked("progress"), server.asked("chat")) == asked
    assert not screen.recovery.unresolved and not screen.photo_step.photos and app.screens.current == "chats"


def test_a_chat_deleted_meanwhile_ends_the_check(chat):
    screen, server = chat("describe")
    server.lose = True
    write(screen, "a red note")

    def gone(_chat_id):
        raise ApiError("This was not found. It may have been deleted.", 404)
    server.app.api.replies["progress"] = gone
    ticks(3)
    assert "may have been deleted" in texts(screen) and not screen.recovery.unresolved and not screen.waiting


def test_a_request_that_was_never_sent_needs_no_check(chat):
    screen, server = chat("choose_kind")

    def offline(*_args):
        raise ApiError(NO_CONNECTION)
    server.app.api.replies["choose_kind"] = offline
    loads = server.asked("chat")
    press(screen, "Banknote")
    ticks(3)
    assert buttons(screen, "Coin") and server.asked("progress") == 0 and server.asked("chat") == loads


@pytest.mark.parametrize("button, call", [("History", "item_history"), ("Where to buy", "where_to_buy")])
def test_history_and_where_to_buy_of_an_older_list_load_the_chat_again(app, button, call):
    from tests.test_screens import PICKER

    item = dict(PICKER["items"][0], history_available=True, buyable=True)
    app.api.view = dict(VIEW, messages=[{"role": "assistant", "text": "", "picker": dict(PICKER, items=[item])}])
    app.go("chat", chat_id="c1")
    screen = app.screens.get_screen("chat")

    def replaced(*_args):
        raise ApiError("This list has been replaced by a newer one.", 409)
    app.api.replies[call] = replaced
    loads = len([c for c in app.api.calls if c[0] == "chat"])
    press(screen, button)
    assert len([c for c in app.api.calls if c[0] == "chat"]) == loads + 1
    assert "replaced by a newer one" in texts(screen) and not screen.waiting


def test_a_refused_step_keeps_the_photos_and_the_text(chat):
    def busy(*_args):
        raise ApiError("Your other answers are still being prepared.", 409)
    screen, server = chat("await_photos")
    screen.photo_step.received([a_photo()], None)
    ticks()
    server.app.api.replies |= {"submit_photos": busy, "send": busy}
    screen.input.text = "with a red seal"
    screen.send_button.dispatch("on_release")
    assert len(screen.photo_step.photos) == 1 and not screen.send_button.disabled
    assert screen.input.text == "with a red seal" and texts(screen).count("with a red seal") == 0
    assert "still being prepared" in texts(screen)
    server.phase = "describe"
    server.app.go("chat", chat_id="c1")
    write(screen, "a red note")
    assert screen.input.text == "a red note" and not screen.waiting


def test_a_text_answered_after_the_chat_was_left_is_not_kept_as_a_draft(app, later):
    screen = app.screens.get_screen("chat")
    app.api.view = dict(VIEW, phase="describe", messages=[])
    app.go("chat", chat_id="a")
    later("chat", "a")
    write(screen, "a red note")
    app.go("chats")
    later("send", "a")
    assert not screen.drafts.get("a")


# --- A2: printing figures -------------------------------------------------------------------------------------------
def test_late_printing_figures_of_an_older_list_are_dropped(app, later):
    app.go("chat", chat_id="c1")
    later("chat")
    screen = app.screens.get_screen("chat")
    press(screen.pickers[-1], "More details")
    later("details")
    press(screen, "Show printing figures")
    screen.lock_pickers()  # a newer list came first
    later("figures")
    assert "1,000,000" not in texts(screen) and "Demo Republic" in texts(screen)
    assert not buttons(screen, "Show printing figures")


def test_a_failed_request_for_printing_figures_is_text_under_the_button(app):
    def refused(*_args):
        raise ApiError("The catalog is not reachable right now.", 409)
    app.api.replies["figures"] = refused
    app.go("chat", chat_id="c1")
    screen = app.screens.get_screen("chat")
    press(screen.pickers[-1], "More details")
    press(screen, "Show printing figures")
    [button] = buttons(screen, "Show printing figures")
    assert button.text == "Show printing figures" and not button.disabled and "not reachable" in texts(screen)
    column = button.parent.children
    assert "not reachable" in column[column.index(button) - 1].text  # right below it
    del app.api.replies["figures"]
    press(screen, "Show printing figures")
    assert "1,000,000" in texts(screen) and "not reachable" not in texts(screen)


# --- A3: a chat that is not loaded ----------------------------------------------------------------------------------
def test_nothing_can_be_sent_until_the_chat_is_loaded(app, later):
    screen = app.screens.get_screen("chat")
    app.api.view = dict(VIEW, phase="describe", messages=[])
    app.go("chat", chat_id="c1")
    assert screen.composer.disabled and screen.input.disabled and screen.send_button.disabled
    screen.input.text = "a red note"
    screen.send()
    assert not [c for c in app.api.calls if c[0] == "send"] and screen.input.text == "a red note"
    assert screen.working is None
    later("chat")
    assert not screen.composer.disabled and not screen.send_button.disabled
    screen.send()
    assert [c for c in app.api.calls if c[0] == "send"]


def test_a_chat_that_could_not_be_loaded_takes_no_text_until_it_is(app):
    def offline(*_args):
        raise ApiError(NO_CONNECTION)
    screen = app.screens.get_screen("chat")
    app.api.view = dict(VIEW, phase="describe", messages=[])
    screen.drafts["c1"] = "half typed"
    app.api.replies["chat"] = offline
    app.go("chat", chat_id="c1")
    assert screen.composer.disabled and screen.input.text == "half typed"
    del app.api.replies["chat"]
    press(screen, "Try again")
    assert not screen.composer.disabled and screen.input.text == "half typed"


# --- A4, A6: the sign-in link ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("link", ["banknoteai://signed-in?code=old", "banknoteai://signed-in", "banknoteai://x"])
def test_an_old_sign_in_link_changes_nothing_while_signed_in(app, link):
    app.storage.set("tok")
    app.go("found")
    app.received_link(link)
    ticks()
    assert app.screens.current == "found" and app.storage.get() == "tok" and not app.menu.disabled
    assert not [c for c in app.api.calls if c[0] == "exchange"]


def test_the_app_started_by_an_old_link_opens_the_chats(app, monkeypatch):
    monkeypatch.setattr("banknoteai.android_bridge.start", lambda _on_link: "banknoteai://signed-in?code=old")
    app.storage.set("tok")
    app.on_start()
    ticks()
    assert app.screens.current == "chats"


def test_a_sign_in_that_lost_its_connection_can_be_tried_again(app):
    tries = []

    def exchange(code, verifier):
        tries.append((code, verifier))
        if len(tries) == 1:
            raise ApiError(NO_CONNECTION)
        app.storage.set("new")
        return {}
    app.api.replies["exchange"] = exchange
    app.storage.verifier = "v1"
    app.received_link("banknoteai://signed-in?code=abc")
    ticks()
    screen = app.screens.get_screen("signin")
    assert "No connection" in texts(screen)
    press(screen, "Try again")
    assert tries == [("abc", "v1")] * 2 and app.screens.current == "chats" and app.storage.verifier is None
    assert not buttons(screen, "Try again")


def test_a_refused_or_expired_sign_in_cannot_be_tried_again(app, monkeypatch):
    from banknoteai.ui import app as app_module

    def refused(*_args):
        raise ApiError("The sign-in has expired. Please sign in again.", 400)
    screen = app.screens.get_screen("signin")
    app.api.replies["exchange"] = refused
    app.storage.verifier = "v1"
    app.received_link("banknoteai://signed-in?code=abc")
    ticks()
    assert "has expired" in texts(screen) and not buttons(screen, "Try again") and app.storage.verifier is None

    def offline(*_args):
        raise ApiError(NO_CONNECTION, unsure=True)
    app.api.replies["exchange"] = offline
    app.storage.verifier = "v2"
    app.received_link("banknoteai://signed-in?code=def")
    ticks()
    now = app_module.time.time()
    monkeypatch.setattr(app_module.time, "time", lambda: now + 121)  # the website no longer knows the code
    calls = len(app.api.calls)
    press(screen, "Try again")
    assert "has expired" in texts(screen) and len(app.api.calls) == calls and app.storage.verifier is None


# --- A7, A8, A9 -----------------------------------------------------------------------------------------------------
def test_clearing_the_account_ends_on_settings_wherever_the_customer_went(app, later):
    from kivy.core.window import Window
    from kivy.uix.modalview import ModalView

    app.go("settings")
    later("settings")
    app.screens.get_screen("settings").clear()
    dialog = next(w for w in Window.children if isinstance(w, ModalView))
    press(dialog, "Clear all data")
    app.go("chat", chat_id="c1")
    later("chat")
    later("clear_account")
    chat_screen = app.screens.get_screen("chat")
    assert app.screens.current == "settings" and chat_screen.composer.disabled and not chat_screen.loaded


def test_a_late_new_chat_does_not_open_over_another_page(app, later):
    app.go("chats")
    app.screens.get_screen("chats").new_chat()
    app.go("found")
    later("new_chat")
    assert app.screens.current == "found"
    app.go("chats")
    app.screens.get_screen("chats").new_chat()
    later("new_chat")
    assert app.screens.current == "chat"


def test_the_button_to_skip_a_question_stays_until_it_is_sent_and_after_a_failure(app, later):
    label = "Continue without another photo"
    app.api.view = dict(VIEW, phase="describe", held=True, held_label=label, messages=[GREETING])
    app.go("chat", chat_id="c1")
    later("chat")
    screen = app.screens.get_screen("chat")
    write(screen, "a red note")
    press(screen, label)
    assert buttons(screen, label) and not [c for c in app.api.calls if c[0] == "show_held"]

    def offline(*_args):
        raise ApiError(NO_CONNECTION)
    app.go("chat", chat_id="c1")
    app.api.replies["show_held"] = offline
    app.go("chat", chat_id="c2")
    later("chat", "c2")
    press(screen, label)
    assert not buttons(screen, label)
    later("show_held")
    assert buttons(screen, label)


# --- Larger system fonts --------------------------------------------------------------------------------------------
def test_buttons_and_their_row_grow_with_a_larger_font_and_shrink_again(app):
    from kivy.metrics import dp, sp

    from banknoteai.ui.widgets import AppButton, Row

    row = Row(height=52, width=dp(340))
    modern, unknown = AppButton("Modern (last 25 years)", height=52), AppButton("Unknown", height=52)
    for button in (modern, unknown):
        row.add_widget(button)
    ticks(3)
    assert row.height == modern.height == dp(52)
    modern.font_size = sp(15) * 2
    ticks(3)
    assert modern.texture_size[1] <= modern.height and modern.height == unknown.height == row.height > dp(52)
    modern.font_size = sp(15)
    ticks(3)
    assert row.height == unknown.height == dp(52)
    row.show(False)
    modern.font_size = sp(15) * 2
    ticks(3)
    assert row.height == 0  # hidden, it stays so


def test_a_long_title_takes_two_lines_at_most(app):
    from kivy.metrics import dp, sp

    from banknoteai.ui.widgets import Title

    title = Title(width=dp(210))
    title.font_size = sp(15) * 1.3
    title.full = "Purple note with a bearded man & a library [building] on the back side"
    ticks(2)
    assert title.text.startswith("Purple note with a") and title.text.endswith("…")
    assert title.texture_size[1] <= dp(52)
    title.width = dp(2000)
    ticks(2)
    assert title.text.endswith("man &amp; a library &bl;building&br; on the back side")


def test_no_empty_strip_above_the_text_box(app):
    app.go("chat", chat_id="c1")
    ticks(2)
    assert app.screens.get_screen("chat").buttons.height == 0
