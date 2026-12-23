"""A chat, as on the website's chat page (app/static/chat.js): the messages, the buttons of each step (banknote or coin,
the period), the text box for words, photos or both, and sending. Its parts: the result lists (results.py), the photos
(photo_step.py), the panel shown while a request runs (working.py) and what follows a lost answer (recovery.py)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.checkbox import CheckBox
from kivy.uix.screenmanager import Screen
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput

from banknoteai.chatlogic import (KINDS, PERIODS, PHOTO_ANSWERS, WANTS, active_picker, controls, customer_messages,
                                  delete_choices, last_list_index, plain, send_label, text_hint, usage_line)
from banknoteai.config import MAX_PHOTOS
from banknoteai.markup import to_markup
from banknoteai.ui.background import run, while_current
from banknoteai.ui.photo_step import PhotoStep, thumbnails
from banknoteai.ui.recovery import NOTHING, Draft, Recovery, Turn, problem_text
from banknoteai.ui.results import PickerView, cards_view, offers_column, own_photos_row
from banknoteai.ui.widgets import (CARD, DANGER, DANGER_SOFT, GREEN_SOFT, HISTORY_TINT, INK, MUTED, AppButton, Card,
                                   Column, IconButton, Row, Text, Title, dialog, message, tick_row)
from banknoteai.ui.working import Working

MAX_MESSAGE = 2000
BACK_LABELS = {"chats": "Chats", "found": "Found", "photos": "Photos"}  # where the chat's Back button returns


def _api() -> Any:
    return App.get_running_app().api


class ChatScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.chat_id = ""
        self.phase: str | None = None
        self.kind: str | None = None
        self.photo_offered = self.photos_available = self.store_photos = False
        self.shown = controls(None, False, False)  # what the step shows
        self.found_count = 0
        self.waiting = self.sending_photos = False
        self.loaded = False  # the chat's messages and step are known: only then can anything be sent
        self.asked: list[str] = []  # the customer's messages in this chat, as the server has them
        self.want_boxes: dict[str, CheckBox] = {}  # the tickboxes above Banknote / Coin, while they are shown
        self.pickers: list[PickerView] = []
        self.photo_question: Row | None = None  # the buttons for "which is right?", while it is open
        # Each opening of a chat is a new generation: an answer to a call made for an earlier one is dropped, so a
        # slow reply for chat A never lands in chat B (or in A opened again, which loads afresh).
        self.generation = 0
        self.working: Working | None = None
        self.pending: set[str] = set()  # chats with an answer still on its way (asked before they were left)
        self.drafts: dict[str, Draft] = {}  # typed and chosen but not sent, per chat that was left
        self.photo_step = PhotoStep(self)
        self.recovery = Recovery(self)

        layout = BoxLayout(orientation="vertical", padding=(dp(10), dp(8)), spacing=dp(6))
        head = Row(height=52)
        self.back_button = IconButton("back", "Chats", lambda: App.get_running_app().back(), width=60, height=52)
        head.add_widget(self.back_button)
        self.title = Title()
        head.add_widget(self.title)
        head.add_widget(IconButton("delete", "Delete", self.delete, kind="danger_soft", width=60, height=52))
        layout.add_widget(head)

        self.scroll = ScrollView(do_scroll_x=False, bar_width=dp(4))
        self.messages = Column(spacing=10, padding=(0, 4, 0, 8))
        self.scroll.add_widget(self.messages)
        layout.add_widget(self.scroll)

        self.buttons = Column(spacing=6)
        layout.add_widget(self.buttons)
        self.composer = Row(height=64)
        self.input = TextInput(hint_text=text_hint(self.shown), multiline=True, font_size=dp(15))
        self.input.bind(text=lambda *_: self.update_send())
        self.send_button = AppButton("Send", self.send, size_hint_x=None, width=dp(80), height=64)
        self.composer.add_widget(self.input)
        self.composer.add_widget(self.send_button)
        layout.add_widget(self.composer)
        self.add_widget(layout)

    # --- Background calls for what is on the screen ------------------------------------------------------------------
    def call(self, work, done=None, failed=None):
        """work() in the background; done or failed only if the screen still shows the same opening of the same chat.
        work must not read the screen: the caller gives it the chat's id."""
        failed = failed or (lambda error: message(str(error) or "Something went wrong."))
        run(work, done and while_current(self, done), while_current(self, failed))

    def leave(self):
        """The chat is left (another chat, another page): its answers still on their way are dropped, its progress is
        no longer asked about, and the text and the photos not sent yet are kept for when it is opened again. (Opening a
        chat leaves the last one a second time: an empty text box then says nothing about what is kept already.)"""
        self.generation += 1
        self.stop_working()
        self.waiting = False
        unsent = Draft(self.input.text, tuple(self.photo_step.photos))
        if self.chat_id and (unsent.text.strip() or unsent.photos):
            self.drafts[self.chat_id] = unsent

    def reset(self):
        """Signed out or another account: nothing of the chat stays (messages, chosen photos, typed text)."""
        self.leave()
        self.chat_id, self.input.text = "", ""
        self.empty()
        self.pending.clear()
        self.recovery.unresolved.clear()
        self.drafts.clear()

    def empty(self):
        """No chat is shown: nothing of the last one stays, and nothing can be sent until one is loaded."""
        self.loaded, self.phase, self.title.full = False, None, ""
        self.messages.clear_widgets()
        self.buttons.clear_widgets()
        self.pickers, self.photo_question = [], None
        self.shown = controls(None, False, False)
        self.photo_step.clear()
        self.composer.disabled = True
        self.update_send()

    # --- Opening a chat ---------------------------------------------------------------------------------------------
    def open(self, chat_id: str = "", notice: str = "", **_kwargs):
        """notice: a line shown under the messages once loaded (why the chat was loaded again)."""
        self.leave()
        self.back_button.rename(BACK_LABELS.get(App.get_running_app().back_to, "Chats"))
        if chat_id:
            self.chat_id = chat_id
        chat_id = self.chat_id
        self.empty()
        unsent = self.drafts.pop(chat_id, NOTHING)
        self.input.text, self.photo_step.photos = unsent.text, list(unsent.photos)
        self.messages.add_widget(Text("Loading…", color=MUTED))
        self.call(lambda: _api().chat(chat_id), lambda view: self.opened(view, notice), self.failed_to_open)

    def opened(self, view: dict, notice: str = ""):
        if self.recovery.settled_by(view):
            return
        self.show_view(view, notice)
        turn = self.recovery.unresolved.get(self.chat_id)
        if turn is not None:
            self.recovery.start(turn)
        elif self.chat_id in self.pending:  # asked before the chat was left: wait for it, then load the chat again
            self.hold()
            self.show_working(Working(self.chat_id))

    def refresh(self, chat_id: str, notice: str = "", unsent: Draft = NOTHING):
        """An answer for a chat that was left came: the chat is loaded again if it is on the screen (it then shows
        that answer). What could not be sent waits for it, and is never sent by itself."""
        if unsent != NOTHING:
            self.drafts.setdefault(chat_id, unsent)
        if self.chat_id == chat_id and self.manager is not None and self.manager.current == self.name:
            self.open(notice=notice)

    def failed_to_open(self, error: Exception):
        photos = self.photo_step.photos
        self.empty()
        self.photo_step.photos = photos  # kept, as the text is, for another try
        self.messages.add_widget(Text(str(error), color=DANGER))
        self.messages.add_widget(AppButton("Try again", self.open, kind="secondary"))

    def show_view(self, view: dict, notice: str = ""):
        self.messages.clear_widgets()
        self.pickers, self.photo_question, self.loaded = [], None, True
        self.title.full = view.get("title") or "New chat"
        self.kind, self.found_count = view.get("kind"), view.get("found_count") or 0
        self.photos_available, self.store_photos = bool(view.get("photos")), bool(view.get("store_photos"))
        self.photo_offered = bool(view.get("photo_offered"))
        messages = view.get("messages") or []
        self.asked = customer_messages(messages)
        last = last_list_index(messages)
        for i, shown in enumerate(messages):
            self.add_message(shown, i == last and active_picker(shown, view.get("phase")))
        if self.pickers:
            self.pickers[-1].mark_mine(view.get("mine") or [])
            self.pickers[-1].mark_not_mine(view.get("not_mine") or [])
        if self.messages.children:
            self.show_question_buttons(self.messages.children[0], view)
        self.apply_goals(view.get("goals"))
        self.show_phase(view.get("phase"))
        if notice:
            self.messages.add_widget(self.bubble("assistant", notice, error=True))
        self.to_bottom()

    # --- Messages ---------------------------------------------------------------------------------------------------
    def add_message(self, message: dict, active: bool = False):
        if message.get("picker"):
            widget = PickerView(self, message["picker"], active)
            self.pickers.append(widget)
        elif message.get("card"):
            widget = cards_view(message["card"])
        else:
            widget = self.bubble(message.get("role", "assistant"), message.get("text") or "")
            if message.get("history"):  # the assistant's history text: apart from the catalog details
                widget.background = HISTORY_TINT
            if message.get("offers"):  # the answer to Where to buy: its own message (the offers kept with the chat)
                widget.add_widget(offers_column(message["offers"], in_message=True))
            if message.get("photos"):
                widget.add_widget(own_photos_row(message["photos"]))
        self.messages.add_widget(widget)
        if active:
            self.enrich(widget)
        return widget

    def bubble(self, role: str, text: str, error: bool = False) -> Card:
        background = DANGER_SOFT if error else GREEN_SOFT if role == "user" else CARD
        card = Card(background=background, padding=10)
        card.text = Text(text, color=DANGER if error else INK)
        card.add_widget(card.text)
        return card

    def lock_pickers(self):
        for picker in self.pickers:
            picker.lock()

    def mark_mine(self, numbers, keep=False):
        if self.pickers:
            self.pickers[-1].mark_mine(numbers, keep)

    def mark_not_mine(self, numbers):
        if self.pickers and numbers:
            self.pickers[-1].mark_not_mine(numbers)

    def enrich(self, picker: PickerView):
        """Commons pictures arrive after the list is on screen; a newer list makes the answer stale."""
        chat_id, revision = self.chat_id, picker.picker.get("revision")

        def got(data: dict):
            if not self.pickers or self.pickers[-1] is not picker or data.get("revision") != revision:
                return
            for card in picker.cards:
                found = (data.get("items") or {}).get(str(card.number))
                if found:
                    card.enrich(found)
        self.call(lambda: _api().pictures(chat_id, revision), got, lambda _e: None)

    def to_bottom(self):
        Clock.schedule_once(lambda _dt: setattr(self.scroll, "scroll_y", 0), 0.1)

    # --- The step's buttons -----------------------------------------------------------------------------------------
    def show_phase(self, phase):
        self.phase = phase
        self.shown = shown = controls(phase, self.photo_offered, self.photos_available)
        if phase not in ("results", "selected"):
            self.lock_pickers()
        if not shown.photos:
            self.photo_step.clear()
        self.buttons.clear_widgets()
        if shown.kind:
            self.show_kinds()
        else:
            self.want_boxes = {}
        if shown.period:
            row = Row(height=52)
            for period, label in PERIODS:
                row.add_widget(AppButton(label, lambda p=period, t=label: self.post(
                    lambda chat_id: _api().choose_period(chat_id, p), t), kind="choice", height=52))
            self.buttons.add_widget(row)
        if shown.photos:
            self.buttons.add_widget(self.photo_step.panel(shown.compact))
        self.composer.show(shown.composer)
        self.input.hint_text = text_hint(shown)
        self.update_send()

    def show_kinds(self) -> None:
        self.buttons.add_widget(Text("Also, if you like (optional):", size=13, color=MUTED))
        for want, label in WANTS:
            before = self.want_boxes.get(want)
            row, self.want_boxes[want] = tick_row(label, bool(before and before.active), height=40)
            self.buttons.add_widget(row)
        row = Row(height=64)
        for kind, label in KINDS:
            row.add_widget(AppButton(label, lambda k=kind, t=label: self.choose_kind(k, t), kind="choice", height=64))
        self.buttons.add_widget(row)

    def update_send(self) -> None:
        """Send sends the text, the chosen photos or both: green once a photo is chosen, "Send photo" or "Send 2
        photos" without words, "Sending…" (off) while photos are on their way. Off too while a chosen photo is still
        being prepared: it would be left out."""
        photos = len(self.photo_step.photos)
        sending = self.waiting and self.sending_photos
        label = "Sending…" if sending else send_label(photos, self.input.text)
        self.send_button.text = label
        self.send_button.paint("confirm" if photos or sending else "primary")
        self.send_button.width = dp(80 if label == "Send" else 132)
        self.send_button.disabled = self.waiting or not self.loaded or self.photo_step.preparing
        if self.photo_question is not None:
            self.photo_question.disabled = self.waiting or self.photo_step.preparing

    def chosen_wants(self) -> dict:
        return {want: bool(box.active) for want, box in self.want_boxes.items()}

    def choose_kind(self, kind: str, label: str) -> None:
        wants = self.chosen_wants()  # as ticked now (the boxes go when the step's buttons are cleared)
        self.post(lambda chat_id: _api().choose_kind(chat_id, kind, wants), label)

    def show_question_buttons(self, after, data: dict) -> None:
        """The buttons of the assistant's open question, in its message."""
        if data.get("held"):
            self.show_held_button(after, data.get("held_label"))
        if data.get("photo_question"):
            self.show_photo_question(after)

    def show_held_button(self, after, label: str | None = None) -> None:
        """The assistant asked before showing unclear results: they can be shown at once (no new catalog request).
        The label says what is skipped: "Continue without another photo" or "Skip this question and show results"."""
        label = label or "Skip this question and show results"
        button = AppButton(label, lambda: self.post(lambda chat_id: _api().show_held(chat_id), label, origin=button),
                           kind="secondary", height=40)
        after.add_widget(button)

    def apply_goals(self, goals: dict | None) -> None:
        """What the assistant wrote or found for the latest list (kept with the chat on the server: a reload shows
        it without asking again): a short history and shop offers on the cards."""
        if not goals or not self.pickers:
            return
        for card in self.pickers[-1].cards:
            card.apply_goals((goals.get("history") or {}).get(str(card.number)) or {},
                             (goals.get("offers") or {}).get(str(card.number)))

    def show_photo_question(self, after) -> None:
        """The photo and the customer's description contradict each other: which is right? A button sends its own words
        as a message; the correct details can be typed instead. The buttons go with the answer."""
        self.drop_photo_question()
        self.photo_question = Row(height=44)
        for answer in PHOTO_ANSWERS:
            self.photo_question.add_widget(AppButton(answer, lambda a=answer: self.post(
                lambda chat_id: _api().send(chat_id, a), a), kind="secondary", height=44))
        after.add_widget(self.photo_question)

    def drop_photo_question(self) -> None:
        if self.photo_question is not None and self.photo_question.parent is not None:
            self.photo_question.parent.remove_widget(self.photo_question)
        self.photo_question = None

    # --- Sending ----------------------------------------------------------------------------------------------------
    def send(self) -> None:
        """The Send button: the typed text, the chosen photos, or both in one request."""
        text, photos = self.input.text.strip()[:MAX_MESSAGE], list(self.photo_step.photos)
        if not (text or photos) or self.waiting or not self.loaded or self.photo_step.preparing:
            return
        self.input.text = ""
        self.photo_step.clear()
        if photos:
            self.post(lambda chat_id: _api().submit_photos(chat_id, photos, text),
                      "1 photo" if len(photos) == 1 else f"{len(photos)} photos",
                      unsent=Draft(text, tuple(photos)))
        else:
            self.post(lambda chat_id: _api().send(chat_id, text), text, unsent=Draft(text))

    def post(self, action: Callable[[str], dict], user_text: str, done: Callable[[], None] | None = None,
             unsent: Draft = NOTHING, origin: AppButton | None = None) -> bool:
        """action(chat_id): the call, for the chat on the screen now (its id is taken here, not when the call runs).
        The question's buttons go away at once; the reply decides what comes next. One request at a time: False if
        one is still running, the chat is not loaded or a photo is being prepared, and then nothing changes. unsent:
        what was typed or chosen, given back if the server did not take it (words sent with photos are a message of
        their own, as the server keeps them). origin: a button in a message that goes with the action."""
        if self.waiting or not self.loaded:
            return False
        if self.photo_step.preparing:
            message("Your photo is still being prepared. Please wait a moment, or cancel it.", "One moment")
            return False
        sent = [self.bubble("user", user_text)]
        if unsent.photos:
            sent[0].add_widget(thumbnails(unsent.photos))
            if unsent.text:
                sent.append(self.bubble("user", unsent.text))
        turn = Turn(self.chat_id, self.generation, self.phase, list(self.asked), sent, user_text, done, unsent)
        if origin is not None and origin.parent is not None:
            turn.origin = (origin, origin.parent, origin.parent.children.index(origin))
            origin.parent.remove_widget(origin)
        self.hold(sending_photos=bool(unsent.photos))
        for bubble in sent:
            self.messages.add_widget(bubble)
        self.show_working(Working(turn.chat_id))
        self.pending.add(turn.chat_id)
        self.to_bottom()
        run(lambda: action(turn.chat_id), lambda data: self.answered(turn, data),
            lambda error: self.not_answered(turn, error))
        return True

    def hold(self, sending_photos: bool = False) -> None:
        """One request at a time: no buttons and no text box until its outcome is known."""
        self.waiting, self.sending_photos = True, sending_photos
        self.buttons.clear_widgets()
        self.composer.disabled = True
        self.update_send()

    def show_working(self, working: Working) -> None:
        self.stop_working()
        self.working = working
        self.messages.add_widget(working)

    def stop_working(self) -> None:
        if self.working is not None:
            self.working.stop()
            self.working = None

    def is_shown(self, turn: Turn) -> bool:
        """Its request has ended: whether the chat is still on the screen as it was when the request was sent."""
        self.pending.discard(turn.chat_id)
        if turn.generation != self.generation:
            return False
        self.stop_working()
        return True

    def answered(self, turn: Turn, data: dict) -> None:
        if not self.is_shown(turn):
            self.refresh(turn.chat_id)  # the chat was left meanwhile: loaded again if it is on the screen
            return
        self.waiting = False
        if data.get("user_text"):  # what the photos were read as, above their thumbnails
            turn.sent[0].text.text, turn.sent[0].text.links = to_markup(data["user_text"])
        self.asked.append(plain(data.get("user_text") or turn.user_text))
        if turn.unsent.photos and turn.unsent.text:
            self.asked.append(plain(turn.unsent.text))
        self.drop_photo_question()  # answered, or asked again below
        self.photo_offered = bool(data.get("photo_offered"))
        added = self.show_reply(data)
        if turn.done is not None:
            turn.done()
        self.mark_mine(data.get("mine") or [])
        self.mark_not_mine(data.get("not_mine") or [])
        self.found_count = data.get("found_count", self.found_count)
        if data.get("chat_title"):
            self.title.full = data["chat_title"]
        self.apply_goals(data.get("goals"))
        self.show_phase(data.get("phase"))
        if added:  # what the customer asked for with a button (offers, history) comes into view
            asked = next((w for w, m in added if m.get("offers") or m.get("history")), added[0][0])
            Clock.schedule_once(lambda _dt: self.scroll.scroll_to(asked, padding=dp(8), animate=False), 0.15)

    def show_reply(self, data: dict) -> list[tuple[Any, dict]]:
        """The reply's messages on the screen, each with its data; the buttons and what it cost go with the last."""
        messages = data.get("messages") or []
        if any(m.get("picker") for m in messages):
            self.lock_pickers()
        self.kind = data.get("kind") or self.kind
        added = [(self.add_message(m, active_picker(m, data.get("phase"))), m) for m in messages]
        if not added:
            return added
        last = added[-1][0]
        self.show_question_buttons(last, data)
        if data.get("more_search") and not any(m.get("picker") for m in messages):
            self.show_more_search(last)
        if line := usage_line((data.get("usage") or {}).get("message")):
            last.add_widget(Text(line, size=12, color=MUTED))
        return added

    def show_more_search(self, after) -> None:
        button = AppButton("One more search", lambda: self.post(
            lambda chat_id: _api().more_search(chat_id), "One more search, please", origin=button),
            kind="secondary", height=40)
        after.add_widget(button)

    def not_answered(self, turn: Turn, error: Exception) -> None:
        """Refused before anything happened, or never sent: the question is still open, its buttons come back.
        Otherwise the chat here may be behind the server's: its answer was lost (the server finishes a turn whether
        or not the app still waits), the step no longer fits (409: a newer list, a step already done) or the turn
        broke off (5xx). Then the chat is brought up to date before anything can be sent again."""
        shown, turn.error = self.is_shown(turn), error
        status, turn.unsure = getattr(error, "status", 0), getattr(error, "unsure", False)
        if turn.unsure or status == 409 or status >= 500:
            self.recovery.unresolved[turn.chat_id] = turn
            if shown:
                self.recovery.start(turn)
            else:
                self.refresh(turn.chat_id)  # now if it is on the screen, otherwise when it is opened again
            return
        if not shown:
            self.refresh(turn.chat_id, notice=problem_text(error), unsent=turn.unsent)
            return
        self.waiting = False
        self.give_back(turn.unsent)
        if turn.origin is not None:
            button, message_, index = turn.origin
            message_.add_widget(button, index=index)
        if turn.unsent.photos:  # they stay chosen for another try
            for bubble in turn.sent:
                self.messages.remove_widget(bubble)
        self.show_phase(self.phase)
        self.messages.add_widget(self.bubble("assistant", problem_text(error), error=True))
        self.to_bottom()

    def give_back(self, unsent: Draft) -> None:
        """Not sent, not lost: in the text box and the photo panel again (shown with the step), to be sent by hand."""
        if unsent.text and not self.input.text.strip():
            self.input.text = unsent.text
        self.photo_step.photos = [*unsent.photos, *self.photo_step.photos][:MAX_PHOTOS]

    # --- Deleting ---------------------------------------------------------------------------------------------------
    def delete(self):
        count, chat_id = self.found_count, self.chat_id
        found = f" It has {count} item{'s' if count != 1 else ''} in your Found list." if count else ""

        def deleted(_result):
            App.get_running_app().go("chats")
            self.drafts.pop(chat_id, None)
            self.recovery.unresolved.pop(chat_id, None)

        def chosen(value):
            self.call(lambda: _api().delete_chat(chat_id, keep_found=value == "keep"), deleted)
        dialog("Delete this chat?", f"Its messages are deleted for good.{found}", delete_choices(count), chosen,
               danger=("all", "keep"))
