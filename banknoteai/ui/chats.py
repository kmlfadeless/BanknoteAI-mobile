"""Your chats: the list, a new chat, deleting one."""

from __future__ import annotations

from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.behaviors import ButtonBehavior

from banknoteai.chatlogic import delete_choices, near_end
from banknoteai.ui.background import run, while_current
from banknoteai.ui.page import Page, app, when
from banknoteai.ui.widgets import DANGER, MUTED, AppButton, Card, Column, IconButton, Text, beside, dialog, message


class Tappable(ButtonBehavior, Card):
    pass


class ChatsScreen(Page):
    """The chats, the last active first: 10 at a time; the next 10 come when the list is scrolled near its end (or
    with Load more), until the server has no more ("next" is null)."""

    title = "Your chats"
    PAGE = 10
    MARGIN = 240  # dp from the end of the list: the next page is asked for from here

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.head.add_widget(IconButton("add", "New chat", self.new_chat, kind="primary", width=76, height=52))
        self.list = Column(spacing=10)
        self.footer = Column(spacing=6)
        self.shown: set[str] = set()  # the ids on the list: a chat that moved between pages is not shown twice
        self.next: str | None = None  # the server's cursor for the next page; None: the list is complete
        self.fetching = False  # one request for the next page at a time
        self.keep_top: float | None = None  # while a page is added: the distance scrolled from the top, kept
        self.scroll.bind(scroll_y=self.scrolled, on_scroll_start=lambda *_: setattr(self, "keep_top", None))
        self.body.bind(height=self.hold_position)

    def open(self, **_kwargs):
        self.shown, self.next, self.fetching, self.keep_top = set(), None, False, None
        self.load(lambda: app().api.chats(limit=self.PAGE), self.show)

    def reset(self) -> None:
        super().reset()
        self.shown, self.next, self.fetching, self.keep_top = set(), None, False, None
        self.creating = False

    def show(self, page: dict) -> None:
        self.body.clear_widgets()
        self.list.clear_widgets()
        self.shown = set()
        self.scroll.scroll_y = 1
        if not page.get("chats"):
            self.body.add_widget(Text("No chats yet. Start one with New chat.", color=MUTED))
        self.body.add_widget(self.list)
        self.body.add_widget(self.footer)
        self.append(page)

    def append(self, page: dict) -> None:
        for chat in page.get("chats") or []:
            if chat.get("id") in self.shown:
                continue
            self.shown.add(chat.get("id"))
            self.list.add_widget(self.card(chat))
        self.next = page.get("next")
        self.show_footer()

    def card(self, chat: dict) -> Tappable:
        """One card per chat: a tap opens it, its own Delete is inside it on the right."""
        row = Tappable(padding=(12, 8, 8, 8))
        row.bind(on_release=lambda _w, c=chat: app().go("chat", chat_id=c["id"]))
        texts = Column(spacing=2)
        texts.add_widget(Text(chat.get("title") or "New chat", bold=True))
        found = chat.get("found_count") or 0
        texts.add_widget(Text(when(chat.get("updated_at")) + (f"  ·  {found} in Found" if found else ""),
                              size=13, color=MUTED))
        row.add_widget(beside(texts, IconButton("delete", "Delete", lambda c=chat: self.delete(c),
                                                kind="danger_soft", width=60, height=50)))
        return row

    def show_footer(self, problem: str = "") -> None:
        """Under the list: "Loading…" while the next page is asked for, else Load more while there is one."""
        self.footer.clear_widgets()
        if problem:
            self.footer.add_widget(Text(problem, size=13, color=DANGER))
        if self.fetching:
            self.footer.add_widget(Text("Loading…", size=13, color=MUTED, halign="center"))
        elif self.next:
            self.footer.add_widget(AppButton("Load more", self.load_more, kind="secondary", height=40))

    def load_more(self) -> None:
        if self.fetching or not self.next:
            return
        self.fetching, cursor = True, self.next
        self.keep_top = (1 - self.scroll.scroll_y) * max(self.body.height - self.scroll.height, 0)
        self.show_footer()

        def got(page: dict) -> None:
            self.fetching = False
            self.append(page)
            Clock.schedule_once(lambda _dt: setattr(self, "keep_top", None), .5)

        def failed(error: Exception) -> None:
            self.fetching, self.keep_top = False, None
            self.show_footer(str(error))
        run(lambda: app().api.chats(limit=self.PAGE, before=cursor), while_current(self, got),
            while_current(self, failed))

    def scrolled(self, *_args) -> None:
        """Near the end of the list: the next page, once (also while Kivy's scrolling slows down after the touch)."""
        if self.next and not self.fetching and self.keep_top is None and near_end(
                self.scroll.scroll_y, self.body.height, self.scroll.height, dp(self.MARGIN)):
            self.load_more()

    def hold_position(self, *_args) -> None:
        """A page added below keeps what is on the screen where it is (Kivy keeps the relative position instead,
        which would jump to the new end and ask for yet another page)."""
        if self.keep_top is not None and self.body.height > self.scroll.height:
            self.scroll.scroll_y = max(0., min(1., 1 - self.keep_top / (self.body.height - self.scroll.height)))

    creating = False  # a second tap while the first new chat is being made makes no second chat

    def new_chat(self) -> None:
        if self.creating:
            return
        self.creating = True

        def made(chat_id):
            self.creating = False
            if self.manager.current == self.name:  # not out of another page opened meanwhile: the list has the chat
                app().go("chat", chat_id=chat_id)

        def failed(error):
            self.creating = False
            message(str(error))
        run(app().api.new_chat, made, failed)

    def delete(self, chat: dict) -> None:
        """After the delete the list is loaded again from its first page (the server's order and cursors stay right)."""
        def chosen(value):
            run(lambda: app().api.delete_chat(chat["id"], keep_found=value == "keep"), lambda _r: self.open())
        count = chat.get("found_count") or 0
        found = f" It has {count} item{'s' if count != 1 else ''} in your Found list." if count else ""
        dialog("Delete this chat?", f"{chat.get('title') or 'New chat'}\n\nIts messages are deleted for good.{found}",
               delete_choices(count), chosen, danger=("all", "keep"))
