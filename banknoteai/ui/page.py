"""What the pages share: the title bar with a scrolling column, lists in pages, times and the legal links."""

from __future__ import annotations

from typing import Any

from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.screenmanager import Screen
from kivy.uix.scrollview import ScrollView

from banknoteai import android_bridge, timezones
from banknoteai.config import LEGAL_NOTICE_URL, PRIVACY_URL, TERMS_URL
from banknoteai.ui.background import run, while_current
from banknoteai.ui.widgets import DANGER, GREEN, MUTED, AppButton, Column, Row, Text, middle


def app() -> Any:
    """The running app: its api, its storage and its navigation."""
    return App.get_running_app()


def legal_links() -> Row:
    """The Privacy Policy, the Terms of Service and the Legal Notice as buttons (big enough to tap), opened in a tab
    inside the app."""
    row = Row(height=44, spacing=6)
    for label, url in (("Privacy Policy", PRIVACY_URL), ("Terms of Service", TERMS_URL),
                       ("Legal Notice", LEGAL_NOTICE_URL)):
        button = AppButton(label, lambda u=url: android_bridge.open_url(u), kind="secondary", height=44)
        button.font_size = sp(13)
        row.add_widget(button)
    return row


def when(value: str | None) -> str:
    """"19 Dec 2026, 22:04 CET", as on the website: in the customer's timezone (Settings)."""
    return timezones.show(value, app().storage.timezone)


class Page(Screen):
    """A title bar and a scrolling column; open() fills it."""

    title = ""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        layout = BoxLayout(orientation="vertical", padding=(dp(14), dp(10)), spacing=dp(8))
        self.head = Row(height=52)
        self.head.add_widget(middle(Text(self.title, size=22, bold=True, color=GREEN)))
        layout.add_widget(self.head)
        self.scroll = ScrollView(do_scroll_x=False, bar_width=dp(4))
        self.body = Column(spacing=10, padding=(0, 0, 6, 16))  # 6 on the right: clear of the scroll bar
        self.scroll.add_widget(self.body)
        layout.add_widget(self.scroll)
        self.add_widget(layout)
        self.generation = 0  # each opening: an older, slower answer never replaces a newer one

    def open(self, **_kwargs):
        pass

    def load(self, work, show) -> None:
        """"Loading…", then show(work()) or the failure with Try again, for this opening of the page only."""
        self.loading()
        run(work, while_current(self, show), while_current(self, self.failed))

    def reset(self) -> None:
        """Signed out or another account: nothing of the earlier one stays on the page."""
        self.generation += 1
        self.body.clear_widgets()

    def loading(self, text: str = "Loading…") -> None:
        self.generation += 1
        self.body.clear_widgets()
        self.body.add_widget(Text(text, color=MUTED))

    def failed(self, error: Exception) -> None:
        self.body.clear_widgets()
        self.body.add_widget(Text(str(error), color=DANGER))
        self.body.add_widget(AppButton("Try again", self.again, kind="secondary"))

    def again(self) -> None:
        """Try again, Remove: the page as it is shown now asked for once more."""
        self.open()


class PagedPage(Page):
    """A page of a list the server splits into pages (Found, My photos: 20 items each), with Previous / Next.
    Only the page shown is asked for, with its pictures. Back from a chat opened here returns to the same page, at
    the same place on it; the menu opens page 1 (as the website's menu)."""

    key = ""  # the list in the server's answer

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.page = 1
        self.left_at: float | None = None  # where the list was scrolled to when it was left

    def fetch(self, page: int) -> dict:
        raise NotImplementedError

    def open(self, page: int = 1, back: bool = False, **_kwargs):
        """back: returning from a chat opened from this page: the page and the place on it as they were left."""
        place = self.left_at if back else None
        self.page = self.page if back else max(int(page), 1)
        self.left_at = None
        self.scroll.scroll_y = 1
        asked = self.page
        self.load(lambda: self.fetch(asked), lambda data: self.shown(data, place))

    def leave(self) -> None:
        self.left_at = self.scroll.scroll_y

    def reset(self) -> None:
        super().reset()
        self.page, self.left_at = 1, None  # another account starts on page 1

    def again(self) -> None:
        """The same page again: after a removal the server answers with the last page if this one is now empty."""
        self.open(page=self.page)

    def shown(self, data: dict, place: float | None = None) -> None:
        self.page = data.get("page") or 1
        self.show(data.get(self.key) or [])
        if (data.get("pages") or 1) > 1:
            self.body.add_widget(pager(self.page, data["pages"], lambda p: self.open(page=p)))
        if place is not None:  # once the page is laid out (its pictures have fixed heights)
            Clock.schedule_once(while_current(self, lambda _dt: setattr(self.scroll, "scroll_y", place)), .1)

    def show(self, rows: list[dict]) -> None:
        raise NotImplementedError


def pager(page: int, pages: int, go) -> Row:
    """Previous · "Page X of Y" · Next, compact for a phone; a button that leads nowhere is off."""
    row = Row(height=40, spacing=6)
    back = AppButton("Previous", lambda: go(page - 1), kind="secondary", height=40, size_hint_x=None, width=dp(96))
    back.disabled = page <= 1
    ahead = AppButton("Next", lambda: go(page + 1), kind="secondary", height=40, size_hint_x=None, width=dp(96))
    ahead.disabled = page >= pages
    where = middle(Text(f"Page {page} of {pages}", size=13, color=MUTED, halign="center"))
    for widget in (back, where, ahead):
        row.add_widget(widget)
    return row
