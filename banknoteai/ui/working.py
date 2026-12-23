"""The panel shown while a request runs."""

from __future__ import annotations

import time

from kivy.app import App
from kivy.clock import Clock

from banknoteai.markup import escape
from banknoteai.ui.background import run
from banknoteai.ui.widgets import GOLD_PALE, MUTED, Card, Text, icon


class Working(Card):
    """While a request runs: the step the assistant is on (asked about once a second; ask=False: only what show()
    is given), the steps done, the seconds so far."""

    def __init__(self, chat_id: str, text: str = "Working on it…", ask: bool = True):
        super().__init__(background=GOLD_PALE)
        self.chat_id, self.started, self.ask = chat_id, time.monotonic(), ask
        self.asking = self.stopped = False
        self.step = text
        self.now = Text(text, bold=True)
        self.done = Text("", color=MUTED, size=13)
        self.add_widget(self.now)
        self.add_widget(self.done)
        self.tick = Clock.schedule_interval(self.update, 1)

    def update(self, _dt) -> None:
        if self.stopped:
            return
        self.write()
        if self.ask and not self.asking:
            self.asking = True
            api = App.get_running_app().api
            run(lambda: api.progress(self.chat_id), self.show, lambda _e: setattr(self, "asking", False))

    def show(self, progress: dict) -> None:
        self.asking = False
        steps = progress.get("steps") or []
        if self.stopped or not progress.get("running") or not steps:
            return
        self.step = steps[-1]
        self.done.text = "\n".join(f"{icon('check', 14)} {escape(step)}" for step in steps[:-1])
        self.write()

    def write(self) -> None:
        """The only place that writes the line with the step and the seconds: a new step never takes the seconds away
        until the next second."""
        seconds = int(time.monotonic() - self.started)
        self.now.text = escape(self.step) + (f"  ·  {seconds} s" if seconds >= 2 else "")

    def stop(self) -> None:
        self.stopped = True
        self.tick.cancel()
        if self.parent is not None:
            self.parent.remove_widget(self)
