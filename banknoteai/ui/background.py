"""Calls off the screen's thread, and their answers back on it: only for the sign-in and the page that asked."""

from __future__ import annotations

import threading
from collections.abc import Callable

from kivy.app import App
from kivy.clock import Clock

from banknoteai.api import SignedOut
from banknoteai.ui.widgets import message


def _session() -> int:
    """Which sign-in the app is in: it changes with every sign-in and sign-out (BanknoteApp.session)."""
    return getattr(App.get_running_app(), "session", 0)


def run(work: Callable, done: Callable | None = None, failed: Callable[[Exception], None] | None = None) -> None:
    """work() on a background thread; done(result) or failed(error) back on the screen's thread. An answer that
    comes after a sign-out or another sign-in is dropped: an old account's reply (or its refused token) never reaches
    the screens of the next one."""
    session = _session()

    def deliver(callback: Callable, value) -> None:
        Clock.schedule_once(lambda _dt: callback(value) if _session() == session else None)

    def target() -> None:
        try:
            result = work()
        except Exception as error:  # shown by the screen; a signed-out token takes the app to the sign-in screen
            deliver(lambda problem: report(problem, failed), error)
            return
        if done is not None:
            deliver(done, result)
    threading.Thread(target=target, daemon=True).start()


def report(error: Exception, failed: Callable[[Exception], None] | None) -> None:
    """A failed call: a refused token signs out, anything else goes to failed or, without it, into a message."""
    if isinstance(error, SignedOut):
        App.get_running_app().signed_out(expired=error.by_server)
    elif failed is not None:
        failed(error)
    else:
        message(str(error) or "Something went wrong.")


def while_current(owner, callback: Callable) -> Callable:
    """callback(value), or nothing if owner (a page, the chat screen) was opened again or left since: its generation,
    raised at each opening, has changed. A slower, older answer never replaces a newer one."""
    generation = owner.generation
    return lambda value: callback(value) if owner.generation == generation else None
