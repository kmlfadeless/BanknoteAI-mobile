"""The panel shown while a request runs."""

from __future__ import annotations

import time

from kivy.app import App
from kivy.clock import Clock

from banknoteai.markup import escape
from banknoteai.ui.background import run
from banknoteai.ui.widgets import GOLD_PALE, MUTED, Card, Text


class Working(Card):
    """While a request runs: the step the assistant is on (asked about once a second; ask=False: only what show()
    is given), the steps done, the seconds so far."""

    def __init__(self, chat_id: str, text: str = "Working on it…", ask: bool = True):
        super().__init__(background=GOLD_PALE)
        self.chat_id, self.started, self.ask = chat_id, time.monotonic(), ask
        self.asking = self.stopped = False
        self.now = Text(text, bold=True)
        self.done = Text("", color=MUTED, size=13)
        self.add_widget(self.now)
        self.add_widget(self.done)
        self.tick = Clock.schedule_interval(self.update, 1)

    def update(self, _dt):
        if self.stopped:
            return
        seconds = int(time.monotonic() - self.started)
        if self.ask and not self.asking:
            self.asking = True
            api = App.get_running_app().api
            run(lambda: api.progress(self.chat_id), self.show, lambda _e: setattr(self, "asking", False))
        self.now.text = self.now.text.split("  ·  ")[0] + (f"  ·  {seconds} s" if seconds >= 2 else "")

    def show(self, progress: dict):
        self.asking = False
        steps = progress.get("steps") or []
        if self.stopped or not progress.get("running") or not steps:
            return
        self.now.text = escape(steps[-1])
        self.done.text = "\n".join(f"✓ {escape(step)}" for step in steps[:-1])

    def stop(self):
        self.stopped = True
        self.tick.cancel()
        if self.parent is not None:
            self.parent.remove_widget(self)
