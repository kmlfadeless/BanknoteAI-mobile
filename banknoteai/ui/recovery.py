"""After a lost answer: finding out what the server did. The server finishes an answer and keeps it with the chat even
when the phone has lost its connection. Nothing is ever sent again by itself: the app asks whether the server is still
at it, then shows the chat as the server has it. While this runs nothing else can be sent in the chat, and the typed
text and the chosen photos are kept in the turn, also when the chat is left and opened again."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, NamedTuple

from kivy.app import App
from kivy.clock import Clock

from banknoteai.api import REFUSALS
from banknoteai.chatlogic import turn_outcome
from banknoteai.ui.widgets import AppButton, Card
from banknoteai.ui.working import Working

if TYPE_CHECKING:
    from banknoteai.ui.chat_screen import ChatScreen

# The server is asked every few seconds, for as long as an answer may take, then only when the customer asks for it.
LOOK_EVERY = 3  # seconds
LOOK_FOR = 180
LOOK_TRIES = 3  # without a connection
CHECKING = "The connection was interrupted. Checking your chat…"


class Draft(NamedTuple):
    """What is in the text box and chosen in the photo panel, but not sent: kept per chat, in memory only."""

    text: str = ""
    photos: tuple[bytes, ...] = ()


NOTHING = Draft()


@dataclass
class Turn:
    """One action sent to the assistant: what is needed to show its answer or, if that is lost, to find out what
    became of it."""

    chat_id: str
    generation: int  # the opening of the chat it was sent from
    phase: str | None  # the step then
    asked: list[str]  # the customer's messages before it, as the server has them
    sent: list[Card]  # the customer's message on the screen; photos and the words with them are two
    user_text: str
    done: Callable | None = None
    unsent: Draft = NOTHING  # what was typed and chosen for it: given back if the server did not take it
    # (button, its message, its place): put back if the action was not carried out
    origin: tuple[AppButton, Any, int] | None = None
    error: Exception | None = None
    unsure: bool = False  # the server may have carried it out (else it refused it or broke it off)
    looked_since: float = 0
    failures: int = 0  # looks without a connection, in a row
    quiet: bool = False  # one look has already found no answer and nothing running


def problem_text(error: Exception) -> str:
    """A refusal in the server's own words (an older list, other answers still running, today's limit, too many
    requests) as it is; anything else as a failure."""
    if getattr(error, "status", 0) in REFUSALS:
        return str(error)
    return f"Something went wrong: {error}"


class Recovery:
    def __init__(self, screen: ChatScreen):
        self.screen = screen
        self.unresolved: dict[str, Turn] = {}  # per chat, an action whose outcome is not known yet

    def settled_by(self, view: dict) -> bool:
        """The chat was opened: whether it already shows what became of its unresolved action (and is shown so)."""
        turn = self.unresolved.get(self.screen.chat_id)
        if turn is None or (turn.unsure and self.outcome(turn, view) != "answered"):
            return False
        self.settle(turn, view)
        return True

    def start(self, turn: Turn) -> None:
        turn.generation, turn.looked_since = self.screen.generation, time.monotonic()
        turn.failures, turn.quiet = 0, False
        self.screen.hold(sending_photos=bool(turn.unsent.photos))
        self.screen.show_working(Working(turn.chat_id, CHECKING if turn.unsure else "Updating the chat…", ask=False))
        self.screen.to_bottom()
        if turn.unsure:
            self.look_later(turn)
        else:
            self.look(turn)

    def look_later(self, turn: Turn) -> None:
        Clock.schedule_once(lambda _dt: self.look(turn), LOOK_EVERY)

    def look(self, turn: Turn) -> None:
        """Asks whether the server is still at it, and if not, for the chat as it is now."""
        if turn.generation != self.screen.generation:
            return  # the chat was left: it goes on when the chat is opened again
        api, chat_id, unsure = App.get_running_app().api, turn.chat_id, turn.unsure

        def ask():
            progress = api.progress(chat_id) if unsure else {}
            return progress, None if progress.get("running") else api.chat(chat_id)
        self.screen.call(ask, lambda found: self.looked(turn, *found), lambda error: self.look_failed(turn, error))

    def looked(self, turn: Turn, progress: dict, view: dict | None) -> None:
        turn.failures = 0
        if view is None:
            turn.quiet = False
            if self.screen.working is not None:
                self.screen.working.show(progress)
            if time.monotonic() - turn.looked_since < LOOK_FOR:
                self.look_later(turn)
            else:
                self.offer_to_look(turn, "The assistant is still working on its answer.")
            return
        # Without an answer in the chat, once more: a request that has just arrived shows no progress yet.
        if turn.unsure and not turn.quiet and self.outcome(turn, view) != "answered":
            turn.quiet = True
            self.look_later(turn)
            return
        self.settle(turn, view)

    def look_failed(self, turn: Turn, error: Exception) -> None:
        if getattr(error, "status", 0) == 404:  # deleted meanwhile (on the website)
            self.unresolved.pop(turn.chat_id, None)
            self.screen.waiting = False
            self.screen.stop_working()
            self.screen.failed_to_open(error)
            return
        turn.failures += 1
        if turn.failures < LOOK_TRIES:
            self.look_later(turn)
        else:
            self.offer_to_look(turn, str(error))

    def offer_to_look(self, turn: Turn, why: str) -> None:
        """Not for ever by itself: from here on when the customer asks for it."""
        self.screen.stop_working()
        card = self.screen.bubble("assistant", f"{why} It is not known yet whether your last request was carried out. "
                                               f"What you wrote or chose is kept.", error=True)

        def again():
            self.screen.messages.remove_widget(card)
            self.start(turn)
        card.add_widget(AppButton("Check again", again, kind="secondary"))
        self.screen.messages.add_widget(card)
        self.screen.to_bottom()

    @staticmethod
    def outcome(turn: Turn, view: dict) -> str:
        """"answered", "taken" or "missing" (turn_outcome); an action the server refused or broke off counts as
        missing: what was typed or chosen for it is given back."""
        return turn_outcome(view, turn.asked, turn.phase, turn.unsent.text) if turn.unsure else "missing"

    def settle(self, turn: Turn, view: dict) -> None:
        """The chat as the server has it. What it did not take comes back: the text and the photos if they never
        arrived; the photos also while the server still waits for them. (A step that takes no photos drops them.)"""
        outcome = self.outcome(turn, view)
        self.unresolved.pop(turn.chat_id, None)
        screen = self.screen
        screen.generation += 1  # as when it is opened: answers for the old messages on the screen are dropped
        screen.waiting = False
        screen.stop_working()
        screen.photo_step.clear()
        if outcome == "missing":
            screen.give_back(turn.unsent)
        elif outcome == "taken" and view.get("phase") == "await_photos":
            screen.give_back(Draft(photos=turn.unsent.photos))
        notice = {"missing": problem_text(turn.error) if turn.error is not None else "",
                  "taken": "The assistant did not answer your last message. Please try again."}.get(outcome, "")
        screen.show_view(view, notice)
