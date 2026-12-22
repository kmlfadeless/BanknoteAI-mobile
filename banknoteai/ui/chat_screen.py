"""A chat, as on the website's chat page (app/static/chat.js): the messages, the result lists with their buttons,
the buttons of each step (banknote or coin, photo or description, the period), the photo step with the camera and
the gallery, and the text box."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.checkbox import CheckBox
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.gridlayout import GridLayout
from kivy.uix.modalview import ModalView
from kivy.uix.screenmanager import Screen
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput

from banknoteai import android_bridge
from banknoteai.api import REFUSALS
from banknoteai.chatlogic import (KINDS, PERIODS, WANTS, active_picker, controls, customer_messages, delete_choices,
                                  facts, last_list_index, mine_text, plain, send_label, turn_outcome, usage_line)
from banknoteai.config import MAX_PHOTOS
from banknoteai.markup import escape, link, to_markup
from banknoteai.photos import PhotoProblem, prepare
from banknoteai.ui.widgets import (CARD, DANGER, DANGER_SOFT, GOLD_PALE, GREEN, GREEN_SOFT, HISTORY_TINT, INK, MUTED,
                                   AppButton, Card,
                                   Column, IconButton, Picture, Row, Text, Title, dialog, message, numista_button,
                                   open_photo, picture_from_bytes, run, small_copy, while_current)

MAX_MESSAGE = 2000
# After a lost answer (ChatScreen.reconcile): the server is asked every few seconds, for as long as an answer may take,
# then only when the customer asks for it.
LOOK_EVERY = 3  # seconds
LOOK_FOR = 180
LOOK_TRIES = 3  # without a connection
CHECKING = "The connection was interrupted. Checking your chat…"
BACK_LABELS = {"chats": "Chats", "found": "Found", "photos": "Photos"}  # where the chat's Back button returns


def _api():
    return App.get_running_app().api


@dataclass
class Turn:
    """One action sent to the assistant: what is needed to show its answer or, if that is lost, to find out what
    became of it."""

    chat_id: str
    generation: int  # the opening of the chat it was sent from
    phase: str | None  # the step then
    asked: list[str]  # the customer's messages before it, as the server has them
    sent: Card  # the customer's message on the screen
    user_text: str
    done: Callable | None = None
    draft: str = ""
    photos: list[bytes] = field(default_factory=list)
    origin: tuple | None = None  # (button, its message, its place): put back if the action was not carried out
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


# --- Pieces of a message -------------------------------------------------------------------------------------------------
def source_line(item: dict, links: list[str]) -> str:
    """"Source: Numista · N#…" (the record opens with its button, numista_button), or the server's own line (an AI
    suggestion), then the museum records."""
    if item.get("source") and not item.get("url"):
        text, _ = to_markup(item["source"], links)
    else:
        text = f"Source: Numista · {escape(str(item.get('numista_id') or ''))}"
    museum = item.get("museum") or []
    if museum:
        text += f" · Museum record{'s' if len(museum) > 1 else ''}: " + ", ".join(
            link(m.get("source") or "Museum", m.get("url"), links) for m in museum)
    return text


def credits_line(credits: list[dict], links: list[str]) -> str:
    named = []
    for credit in credits:
        who = ", ".join(x for x in (credit.get("author"), credit.get("licence")) if x)
        named.append(link(credit.get("source") or "Wikimedia Commons", credit.get("page"), links)
                     + (f" ({escape(who)})" if who else ""))
    return f"[size=13sp]Picture{'s' if len(credits) > 1 else ''}: {'; '.join(named)}[/size]"


def pictures_row(images: list[str], links: list[str] | None, fallbacks: list[str] | None,
                 height: float = 120, credit_gone=None) -> GridLayout:
    """The item's pictures (front, back). One that does not load goes; when none is left, ONE "No image" (never the
    customer's own photo: next to a result it reads as that result's picture). credit_gone(): the pictures' credit
    no longer fits (as on the website): the catalog's picture replaced the credited one, or none is left."""
    row = GridLayout(cols=2, size_hint_y=None, height=dp(height), spacing=dp(6))
    lost = []  # pictures that did not load (one may fail while it is made, before it is placed)

    def fallback(picture, source):
        picture.page = source  # the catalog's picture: a tap opens it, not the credited page
        if credit_gone is not None:
            credit_gone()

    def gone(picture):
        picture.lost = True  # also when it failed before it was placed
        lost.append(picture)
        if picture.parent is row:
            row.remove_widget(picture)
        if len(lost) == len(images[:2]):
            if credit_gone is not None:
                credit_gone()
            if not row.children:
                row.add_widget(Picture([], height=height))
    for i, src in enumerate(images[:2]):
        sources = [src, (fallbacks or [None, None])[i] if i < len(fallbacks or []) else None]
        page = (links or [None, None])[i] if i < len(links or []) else None
        picture = Picture([s for s in sources if s], page=page or src or "", height=height, on_gone=gone,
                          on_fallback=fallback)
        if not getattr(picture, "lost", False):
            row.add_widget(picture)
    if not row.children:
        row.add_widget(Picture([], height=height))
    return row


def own_photos_row(photos: list[str]) -> GridLayout:
    """The customer's saved photos under their message, as small copies; a tap opens one full size (as the website's
    chat does)."""
    row = GridLayout(cols=2, size_hint_y=None, height=dp(110), spacing=dp(6))
    for photo in photos[:2]:
        row.add_widget(Picture([small_copy(photo), photo], height=110, on_tap=lambda u=photo: open_photo(u)))
    return row


class Details(Column):
    """"More details": asked from the server the first time it is opened (one catalog request); the printing
    figures only on a further tap."""

    def __init__(self, screen: ChatScreen | None, number: int, revision, known: dict | None = None):
        super().__init__(spacing=4)
        self.screen, self.number, self.revision = screen, number, revision
        self.chat_id = screen.chat_id if screen is not None else ""  # the chat this list belongs to
        self.loaded, self.loading = known is not None, False
        self.figures = self.figures_problem = None
        self.toggle = AppButton("More details", self.flip, kind="secondary", height=36)
        self.content = Column(spacing=4)
        self.add_widget(self.toggle)
        self.known = known
        self.open = False

    def flip(self):
        self.open = not self.open
        self.toggle.text = "Hide details" if self.open else "More details"
        if not self.open:
            self.remove_widget(self.content)
            return
        self.add_widget(self.content)
        if self.loaded and self.known is not None:
            self.fill(self.known)
            self.known = None
        elif not self.loaded and not self.loading:
            self.loading = True
            self.content.clear_widgets()
            self.content.add_widget(Text("Getting the catalog details…", color=MUTED))
            chat_id, number, revision = self.chat_id, self.number, self.revision
            self.screen.call(lambda: _api().details(chat_id, number, revision), self.got, self.failed)

    def got(self, data: dict):
        self.loading, self.loaded = False, True
        self.fill(data)

    def failed(self, error: Exception):
        self.loading = False
        self.content.clear_widgets()
        self.content.add_widget(Text(f"Could not get the details: {error}. Close and open again to retry.",
                                     color=DANGER, size=13))

    def fill(self, data: dict):
        self.content.clear_widgets()
        for label, value in data.get("more") or []:
            self.content.add_widget(Text(markup_text=f"[b]{escape(str(label))}:[/b] {escape(str(value))}"))
        label = data.get("figures_label") or "Printing figures"
        if data.get("figures") == "":
            self.content.add_widget(Text(markup_text=f"[b]{escape(label)}:[/b] not known"))
        elif data.get("figures"):
            self.content.add_widget(Text(markup_text=f"[b]{escape(label)}:[/b] {escape(str(data['figures']))}"))
        elif "figures" in data and data["figures"] is None:
            self.figures = AppButton(f"Show {label.lower()}", lambda: self.ask_figures(label), kind="secondary",
                                     height=36)
            self.content.add_widget(self.figures)
        for key in ("about", "check"):
            if data.get(key):
                self.content.add_widget(Text(data[key], color=MUTED if key == "check" else INK))
        if data.get("expired"):
            self.content.add_widget(Text("The catalog details are only kept for an hour; see the Numista link for "
                                         "them.", color=MUTED, size=13))

    def ask_figures(self, label: str):
        button = self.figures
        button.disabled, button.text = True, "Asking the catalog…"
        self.drop_figures_problem()

        def got(data):
            if button.parent is not self.content:
                return  # a newer list came meanwhile: the number asked about now means another item
            index = self.content.children.index(button)
            self.content.remove_widget(button)
            self.content.add_widget(Text(markup_text=f"[b]{escape(label)}:[/b] {escape(str(data.get('figures')))}"),
                                    index=index)

        def failed(error):
            if button.parent is not self.content:
                return
            button.disabled, button.text = False, f"Show {label.lower()}"
            self.figures_problem = Text(f"Could not get them: {error}", color=DANGER, size=13)
            self.content.add_widget(self.figures_problem, index=self.content.children.index(button))
        chat_id, number, revision = self.chat_id, self.number, self.revision
        self.screen.call(lambda: _api().figures(chat_id, number, revision), got, failed)

    def drop_figures_problem(self):
        if self.figures_problem is not None:
            self.content.remove_widget(self.figures_problem)
            self.figures_problem = None

    def lock(self):
        """A newer list came: this one's numbers now mean its items. What is shown stays readable."""
        if self.figures is not None and self.figures.parent is self.content:
            self.content.remove_widget(self.figures)
        self.drop_figures_problem()


class ItemCard(Card):
    """One item of a result list: its pictures, short facts and source; buttons while the list is active."""

    def __init__(self, screen: ChatScreen, picker: dict, item: dict, active: bool):
        super().__init__(background=CARD, padding=10)
        self.screen, self.picker, self.item = screen, picker, item
        self.number = item.get("number")
        self.mine = False
        self.not_mine = False  # "Not this one" was pressed
        self.about = None
        self.pictures = pictures_row(item.get("images") or [], item.get("links"), item.get("fallbacks"),
                                     credit_gone=self.drop_credits)
        self.add_widget(self.pictures)
        self.about = Text("")
        self.add_widget(self.about)
        numista = numista_button(item.get("url"))  # stays when the list is locked: it is the attribution
        if numista is not None:
            self.add_widget(numista)
        self.actions = []
        self.history_box = None  # the short history the assistant wrote for this result
        self.offers = None  # the shop offers the assistant found for this result
        self.history_button = self.buy_button = None
        self.render()
        if active:
            details = Details(screen, self.number, picker.get("revision"))
            self.add_widget(details)
            self.actions.append(details)
            # One set of actions: the answer first (green Confirm match; Not this one for the only result, which is
            # saved as the answer without a confirmation), then the requests to the assistant (History, Where to
            # buy: quieter), at most three side by side (a phone is narrow), more on the next row.
            saving = mine_text(picker, self.number, None)[1]
            buttons = []
            if picker.get("mine_buttons"):
                buttons.append(AppButton(picker.get("mine_label") or "Confirm match", self.choose, kind="confirm",
                                         height=44))
            if picker.get("not_mine_button"):
                buttons.append(AppButton(picker.get("not_mine_label") or "Not this one", self.reject,
                                         kind="secondary", height=44))
            if item.get("history_available") and not saving:
                self.history_button = AppButton("History", lambda: self.ask("history"), kind="choice", height=44)
                buttons.append(self.history_button)
            if item.get("buyable") and not saving:
                self.buy_button = AppButton("Where to buy", lambda: self.ask("buy"), kind="choice", height=44)
                buttons.append(self.buy_button)
            for start in range(0, len(buttons), 3):
                row = Row(height=44)
                for button in buttons[start:start + 3]:
                    row.add_widget(button)
                self.add_widget(row)
                self.actions.append(row)
            if item.get("checkable"):
                button = AppButton("Check in catalog", lambda: screen.post(
                    lambda chat_id: _api().verify(chat_id, self.number, picker.get("revision")),
                    f"Check number {self.number} in the catalog"), height=40)
                self.add_widget(button)
                self.actions.append(button)

    def render(self):
        item, links = self.item, []
        saving = mine_text(self.picker, self.number, None)[1]
        lines = []
        if self.not_mine:
            lines.append("[color=5d6a61][b]Not yours[/b][/color]")
        elif self.mine:
            lines.append(f"[color=1d4a37][b]{'Saved' if saving else 'Yours'}[/b][/color]")
        title, _ = to_markup(f"{self.number}. **{item.get('title') or ''}**", links)
        lines.append(title)
        if facts(item):
            lines.append(escape(facts(item)))
        if item.get("note"):
            lines.append(f"[size=13sp]{escape(item['note'])}[/size]")
        if item.get("status"):
            lines.append(f"[size=13sp][i]{escape(item['status'])}[/i][/size]")
        if item.get("credits"):
            lines.append(credits_line(item["credits"], links))
        lines.append(f"[size=13sp]{source_line(item, links)}[/size]")
        self.about.text, self.about.links = "\n".join(lines), links
        self.background = GREEN_SOFT if self.mine and not self.not_mine else CARD

    def drop_credits(self):
        """The credited pictures are not the ones shown (the catalog's came instead, or none): no credit line."""
        if self.item.pop("credits", None) and self.about is not None:
            self.render()

    def choose(self):
        text, saving = mine_text(self.picker, self.number, self.screen.kind)
        self.screen.post(lambda chat_id: _api().mark_mine(chat_id, self.number, self.picker.get("revision")),
                         text, done=lambda: self.screen.mark_mine([self.number], keep=saving))

    def reject(self):
        self.screen.post(lambda chat_id: _api().not_mine(chat_id, self.number, self.picker.get("revision")),
                         f"This is not my {self.screen.kind or 'item'}",
                         done=lambda: self.screen.mark_not_mine([self.number]))

    def ask(self, goal: str):
        """History or Where to buy: the request goes to the assistant (a chat turn); it decides how to answer."""
        revision = self.picker.get("revision")
        if goal == "history":
            full = self.history_button is not None and self.history_button.text == "Full history"
            self.screen.post(lambda chat_id: _api().item_history(chat_id, self.number, revision),
                             f"Tell me the {'full ' if full else ''}history of number {self.number}")
        else:
            self.screen.post(lambda chat_id: _api().where_to_buy(chat_id, self.number, revision),
                             f"Where can I buy number {self.number}?")

    def apply_goals(self, history: dict, shop: dict | None):
        """What the assistant already wrote or found (kept with the chat: nothing is asked again on a reload), and
        the buttons that follow from it: "Full history" after an introduction, none once the full story is in the
        chat; no Where to buy while offers are shown (it stays after a failed search or none found: try again)."""
        # What the customer asked for is its own chat message: the card shows only the start-of-chat goals.
        if history.get("intro") and not history.get("intro_in_chat"):
            self.show_history(history["intro"])
        if shop and not shop.get("in_chat"):
            self.show_offers(shop)
        if self.history_button is not None:
            self.history_button.text = "Full history" if history.get("intro") else "History"
            if history.get("detail"):
                self._drop(self.history_button)
        if self.buy_button is not None and shop and shop.get("offers"):
            self._drop(self.buy_button)

    def _drop(self, button):
        if button.parent is not None:
            row = button.parent
            row.remove_widget(button)
            if not row.children and row in self.actions:
                self.remove_widget(row)
                self.actions.remove(row)
        if button is self.history_button:
            self.history_button = None
        if button is self.buy_button:
            self.buy_button = None

    def show_history(self, intro: str):
        """The short history the assistant wrote: apart from the catalog's details (its own tinted box)."""
        if self.history_box is not None:
            return
        self.history_box = Card(background=HISTORY_TINT, padding=8, spacing=2)
        self.history_box.add_widget(Text("History", bold=True, size=14))
        self.history_box.add_widget(Text(intro))
        self.add_widget(self.history_box)

    def show_offers(self, shop: dict):
        """The start-of-chat goal's shop offers, on the card (see offers_column)."""
        if self.offers is not None:
            self.remove_widget(self.offers)
        self.offers = offers_column(shop)
        self.add_widget(self.offers)

    def lock(self):
        for widget in self.actions:
            if isinstance(widget, Details) and widget.loaded:
                widget.lock()
                continue  # opened details stay readable
            self.remove_widget(widget)
        self.actions = []

    def enrich(self, found: dict):
        """Commons pictures and museum records, after the list is shown; the catalog's pictures become fallbacks."""
        if found.get("museum"):
            self.item["museum"] = found["museum"]
        if found.get("images"):
            self.item["fallbacks"] = self.item.get("images") or []
            self.item["images"], self.item["links"] = found["images"], found.get("links") or []
            if found.get("credits"):
                self.item["credits"] = found["credits"]
            index = self.children.index(self.pictures)
            self.remove_widget(self.pictures)
            self.pictures = pictures_row(self.item["images"], self.item["links"], self.item["fallbacks"],
                                         credit_gone=self.drop_credits)
            self.add_widget(self.pictures, index=index)
        self.render()


class PickerView(Column):
    """A result list: the intro, every item, the closing text, and "One more search" while it is active."""

    def __init__(self, screen: ChatScreen, picker: dict, active: bool):
        super().__init__(spacing=8)
        self.screen, self.picker = screen, picker
        self.add_widget(Text(picker.get("intro") or ""))
        self.cards = [ItemCard(screen, picker, item, active) for item in picker.get("items") or []]
        for card in self.cards:
            self.add_widget(card)
        self.add_widget(Text(picker.get("footer") or ""))
        self.more = None
        if active and picker.get("more_search"):
            self.more = AppButton("One more search", lambda: screen.post(
                lambda chat_id: _api().more_search(chat_id, picker.get("revision")), "One more search, please"),
                kind="secondary", height=40)
            self.add_widget(self.more)

    def lock(self):
        for card in self.cards:
            card.lock()
        if self.more is not None:
            self.remove_widget(self.more)
            self.more = None

    def mark_mine(self, numbers: list, keep: bool = False):
        mine = {str(n) for n in numbers}
        for card in self.cards:
            card.mine = str(card.number) in mine or (keep and card.mine)
            card.render()

    def mark_not_mine(self, numbers: list):
        rejected = {str(n) for n in numbers}
        for card in self.cards:
            if str(card.number) in rejected:
                card.not_mine = True
                for button in [w for w in card.actions if not isinstance(w, Details)]:  # More details stays
                    card.remove_widget(button)
                    card.actions.remove(button)
                card.render()


# Where a seller is, as the server assessed it: local sellers need no tag; those not serving the country are never shown.
MARKET_TAGS = {"ships_here": "ships to your country", "unknown": "location not confirmed"}


def offers_column(shop: dict, in_message: bool = False) -> Column:
    """Shop offers from a web search (untrusted pages, opened in the browser), one compact card each: seller,
    listing, the seller's market when not local, the price as the page wrote it (or "see listing"), and the link.
    On a card with a heading; in the message that answers Where to buy, the message's own text says it."""
    column = Column(spacing=6)
    if shop.get("replaced"):
        column.add_widget(Text("A newer shop search for this item replaced these offers: see further down.",
                               size=12, color=MUTED))
        return column
    country = shop.get("country") or ""
    found = shop.get("offers") or []
    if not in_message:
        column.add_widget(Text(f"Where to buy, in {country}", bold=True))
        if not found:
            column.add_widget(Text(f"I found no suitable offer for it in {country}. You can try again with "
                                   f"Where to buy." if shop.get("outcome") == "no_relevant_results"
                                   else "The shop search did not work this time. You can try again later.",
                                   color=MUTED))
    for offer in found:
        links: list[str] = []
        price = (f"[b]{escape(offer['price'])}[/b]" if offer.get("price") else "[i]see listing[/i]")
        tag = "  ·  ".join(t for t in (MARKET_TAGS.get(offer.get("market") or ""),
                                         "variant not confirmed" if offer.get("fit") == "same_type" else "") if t)
        lines = [f"[size=13sp][color=5d6a61]{escape(offer.get('site') or '')}"
                 + (f"  ·  {tag}" if tag else "") + "[/color][/size]",
                 f"[b]{escape(offer.get('title') or offer.get('site') or '')}[/b]"
                 + ("  [i]completed auction[/i]" if offer.get("completed") else ""),
                 f"Price: {price}", link("Open listing", offer.get("url"), links)]
        box = Card(background=GOLD_PALE, padding=8, spacing=2)
        box.add_widget(Text(markup_text="\n".join(lines), links=links))
        column.add_widget(box)
    if found:
        column.add_widget(Text("Found by a web search. Prices and availability may change: check the exact issue, "
                               "its condition and the shipping costs on the shop's site. These shops are not "
                               "checked by us.", size=12, color=MUTED))
    return column


def cards_view(view: dict) -> Column:
    """Cards of chats from before the list showed every item's details: shown as they were, without buttons."""
    box = Column(spacing=8)
    several = len(view.get("cards") or []) > 1
    for card in view.get("cards") or []:
        panel = Card()
        panel.add_widget(Text((f"{card.get('number')}. " if several else "") + (card.get("title") or ""), bold=True,
                              size=17))
        links: list[str] = []
        if card.get("images"):
            credit = Text(markup_text=credits_line(card["credits"], links), links=links) if card.get("credits") \
                else None
            links = []
            dropped = []

            def credit_gone(credit=credit, panel=panel, dropped=dropped):
                dropped.append(True)
                if credit is not None and credit.parent is panel:
                    panel.remove_widget(credit)
            panel.add_widget(pictures_row(card["images"], card.get("links"), card.get("fallbacks"),
                                          credit_gone=credit_gone))
            if credit is not None and not dropped:
                panel.add_widget(credit)
        for label, value in card.get("rows") or []:
            panel.add_widget(Text(markup_text=f"[b]{escape(str(label))}:[/b] {escape(str(value))}"))
        if card.get("about"):
            panel.add_widget(Text(card["about"]))
        if card.get("more"):
            details = Details(None, card.get("number"), None, known={"more": card["more"]})
            panel.add_widget(details)
        panel.add_widget(Text(markup_text=f"[size=13sp]{source_line(card, links)}[/size]", links=links))
        if (numista := numista_button(card.get("url"))) is not None:
            panel.add_widget(numista)
        box.add_widget(panel)
    box.add_widget(Text(view.get("footer") or ""))
    return box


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
            return False
        seconds = int(time.monotonic() - self.started)
        if self.ask and not self.asking:
            self.asking = True
            run(lambda: _api().progress(self.chat_id), self.show, lambda _e: setattr(self, "asking", False))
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


# --- The screen --------------------------------------------------------------------------------------------------------
class ChatScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.chat_id = ""
        self.phase = None
        self.kind = None
        self.photo_offered = self.photos_available = self.store_photos = False
        self.found_count = 0
        self.waiting = False
        self.loaded = False  # the chat's messages and step are known: only then can anything be sent
        self.asked: list[str] = []  # the customer's messages in this chat, as the server has them
        self.want_boxes: dict = {}  # the tickboxes above Banknote / Coin, while they are shown
        self.pickers: list[PickerView] = []
        self.photos: list[bytes] = []
        self.photo_problem = ""
        # Each opening of a chat is a new generation: an answer to a call made for an earlier one is dropped, so a
        # slow reply for chat A never lands in chat B (or in A opened again, which loads afresh).
        self.generation = 0
        self.working: Working | None = None
        self.pending: set[str] = set()  # chats with an answer still on its way (asked before they were left)
        self.drafts: dict[str, str] = {}  # text typed but not sent, per chat
        self.unresolved: dict[str, Turn] = {}  # per chat, an action whose outcome is not known yet (reconcile)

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
        self.input = TextInput(hint_text="Describe the banknote or coin…", multiline=True, font_size=dp(15))
        self.send_button = AppButton("Send", self.submit, size_hint_x=None, width=dp(80), height=64)
        self.composer.add_widget(self.input)
        self.composer.add_widget(self.send_button)
        layout.add_widget(self.composer)
        self.add_widget(layout)

    # --- Background calls for what is on the screen --------------------------------------------------------------------
    def call(self, work, done=None, failed=None):
        """work() in the background; done or failed only if the screen still shows the same opening of the same chat.
        work must not read the screen: the caller gives it the chat's id."""
        failed = failed or (lambda error: message(str(error) or "Something went wrong."))
        run(work, done and while_current(self, done), while_current(self, failed))

    def leave(self):
        """The chat is left (another chat, another page): its answers still on their way are dropped, its progress is
        no longer asked about, and the text typed in it is kept for when it is opened again."""
        self.generation += 1
        self.stop_working()
        self.waiting = False
        if self.chat_id:
            self.drafts[self.chat_id] = self.input.text

    def reset(self):
        """Signed out or another account: nothing of the chat stays (messages, chosen photos, typed text)."""
        self.leave()
        self.chat_id, self.input.text = "", ""
        self.empty()
        self.pending.clear()
        self.unresolved.clear()
        self.drafts.clear()

    def empty(self):
        """No chat is shown: nothing of the last one stays, and nothing can be sent until one is loaded."""
        self.loaded, self.phase, self.title.full = False, None, ""
        self.messages.clear_widgets()
        self.buttons.clear_widgets()
        self.pickers, self.photos, self.photo_problem = [], [], ""
        self.composer.disabled = True
        self.update_send()

    # --- Opening a chat ---------------------------------------------------------------------------------------------
    def open(self, chat_id: str = "", notice: str = "", draft: str = "", **_kwargs):
        """notice: a line shown under the messages once loaded (why the chat was loaded again). draft: text to put
        back in the text box if it is empty (a message that could not be sent)."""
        self.leave()
        self.back_button.rename(BACK_LABELS.get(App.get_running_app().back_to, "Chats"))
        if chat_id:
            self.chat_id = chat_id
        chat_id = self.chat_id
        self.input.text = self.drafts.pop(chat_id, "") or draft
        self.empty()
        self.messages.add_widget(Text("Loading…", color=MUTED))
        self.call(lambda: _api().chat(chat_id), lambda view: self.opened(view, notice), self.failed_to_open)

    def opened(self, view: dict, notice: str = ""):
        turn = self.unresolved.get(self.chat_id)
        if turn is not None and (not turn.unsure or self.outcome(turn, view) == "answered"):
            self.settle(turn, view)
            return
        self.show_view(view, notice)
        if turn is not None:
            self.reconcile(turn)
        elif self.chat_id in self.pending:  # asked before the chat was left: wait for it, then load the chat again
            self.hold()
            self.show_working(Working(self.chat_id))

    def refresh(self, chat_id: str, notice: str = "", draft: str = ""):
        """An answer for a chat that was left came: the chat is loaded again if it is on the screen (it then shows
        that answer); otherwise an unsent text waits for it."""
        if self.chat_id == chat_id and self.manager is not None and self.manager.current == self.name:
            self.open(notice=notice, draft=draft)
        elif draft and not self.drafts.get(chat_id, "").strip():
            self.drafts[chat_id] = draft

    def failed_to_open(self, error: Exception):
        self.empty()
        self.messages.add_widget(Text(str(error), color=DANGER))
        self.messages.add_widget(AppButton("Try again", lambda: self.open(), kind="secondary"))

    def show_view(self, view: dict, notice: str = ""):
        self.messages.clear_widgets()
        self.pickers, self.loaded = [], True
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
        if view.get("held") and self.messages.children:
            self.show_held_button(self.messages.children[0], view.get("held_label"))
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
        shown = controls(phase, self.photo_offered)
        if phase not in ("results", "selected"):
            self.lock_pickers()
        self.buttons.clear_widgets()
        if shown.kind:
            self.buttons.add_widget(Text("Also, if you like (optional):", size=13, color=MUTED))
            for want, label in WANTS:
                row = Row(height=40)
                box = CheckBox(active=bool(self.want_boxes.get(want) and self.want_boxes[want].active),
                               size_hint_x=None, width=dp(40), color=GREEN)
                row.add_widget(box)
                text = Text(label)
                text.size_hint_y, text.valign = 1, "middle"
                row.add_widget(text)
                self.want_boxes[want] = box
                self.buttons.add_widget(row)
            row = Row(height=64)
            for kind, label in KINDS:
                row.add_widget(AppButton(label, lambda k=kind, t=label: self.choose_kind(k, t), kind="choice",
                                         height=64))
            self.buttons.add_widget(row)
        else:
            self.want_boxes = {}
        if shown.method:
            row = Row(height=64)
            if self.photos_available:
                row.add_widget(AppButton("By photo\n[size=12sp]One or two photos[/size]", lambda: self.post(
                    lambda chat_id: _api().choose_method(chat_id, "photo"), "By photo"), kind="choice", height=64,
                    markup=True))
            row.add_widget(AppButton("By description\n[size=12sp]Type it below[/size]", self.by_description,
                                     kind="choice", height=64, markup=True))
            self.buttons.add_widget(row)
        if shown.period:
            row = Row(height=52)
            for period, label in PERIODS:
                row.add_widget(AppButton(label, lambda p=period, t=label: self.post(
                    lambda chat_id: _api().choose_period(chat_id, p), t), kind="choice", height=52))
            self.buttons.add_widget(row)
        if shown.photo_panel:
            self.buttons.add_widget(self.photo_panel())
        self.composer.show(shown.composer)
        self.input.disabled = not shown.composer_enabled
        self.input.hint_text = ("Take or choose a photo above, then send it" if shown.photo_panel
                                else "Describe the banknote or coin…")
        self.update_send()

    def update_send(self) -> None:
        """Send sends the text; in the upload step it is the one button that sends the photos: "Send photo" or
        "Send 2 photos" in green, off until a photo is chosen, "Sending…" (off) until the answer comes."""
        if self.phase == "await_photos":
            self.send_button.text = "Sending…" if self.waiting else send_label(len(self.photos))
            self.send_button.paint("confirm")
            self.send_button.width = dp(132)
            self.send_button.disabled = self.waiting or not self.photos
        else:
            self.send_button.text = "Send"
            self.send_button.paint("primary")
            self.send_button.width = dp(80)
            self.send_button.disabled = self.waiting or not self.loaded

    def submit(self) -> None:
        """The Send button: the chosen photos in the upload step, otherwise the typed text."""
        if self.phase == "await_photos":
            self.send_photos()
        else:
            self.send()

    def chosen_wants(self) -> dict:
        return {want: bool(box.active) for want, box in self.want_boxes.items()}

    def choose_kind(self, kind: str, label: str) -> None:
        wants = self.chosen_wants()  # as ticked now (the boxes go when the step's buttons are cleared)
        self.post(lambda chat_id: _api().choose_kind(chat_id, kind, wants), label)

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

    def by_description(self):
        if self.phase == "describe":  # before the first description: just the text box
            self.photo_offered = False
            self.show_phase(self.phase)
            self.input.focus = True
            return
        self.post(lambda chat_id: _api().choose_method(chat_id, "description"), "By description")

    # --- The photo step ---------------------------------------------------------------------------------------------
    def photos_for_now(self):
        """Where the camera or the gallery hands its photos: to this opening of this chat only (a photo taken for
        chat A is never offered in chat B)."""
        generation = self.generation
        return lambda raw, problem: self.received_photos(raw, problem, generation)

    def photo_panel(self) -> Card:
        panel = Card(background=GOLD_PALE)
        row = Row(height=48)
        if android_bridge.camera_available():
            row.add_widget(AppButton("Take a photo", lambda: android_bridge.take_photo(self.photos_for_now())))
        row.add_widget(AppButton("Choose photos", self.choose_photos, kind="secondary"))
        panel.add_widget(row)
        panel.add_widget(Text("The front and the back of one item work best. One or two photos.", size=13,
                              color=MUTED))
        if self.photos:
            previews = Row(height=110)
            for index, data in enumerate(self.photos):
                box = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(110))
                box.add_widget(picture_from_bytes(data, 80))
                box.add_widget(AppButton("Remove", lambda i=index: self.remove_photo(i), kind="secondary",
                                         height=30))
                previews.add_widget(box)
            panel.add_widget(previews)
        if self.photo_problem:
            panel.add_widget(Text(self.photo_problem, color=DANGER, size=13))
        notice = ("Your photos are analyzed by our AI provider and saved with this chat (only you see them; "
                  "Settings)." if self.store_photos else
                  "Your photos are analyzed by our AI provider and are not stored.")
        panel.add_widget(Text(notice, size=13, color=MUTED))
        # The photos go with Send below (update_send); describing it in words is the other way on.
        panel.add_widget(AppButton("Describe instead", lambda: self.post(
            lambda chat_id: _api().choose_method(chat_id, "description"), "By description"), kind="secondary",
            height=40))
        return panel

    def choose_photos(self):
        if android_bridge.ANDROID:
            android_bridge.choose_photos(self.photos_for_now(), limit=MAX_PHOTOS - len(self.photos) or 1)
            return
        received = self.photos_for_now()
        view = ModalView(size_hint=(.95, .9))  # on a computer: choose files
        box = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(8))
        chooser = FileChooserListView(filters=["*.jpg", "*.jpeg", "*.png", "*.webp"], multiselect=True)
        box.add_widget(chooser)

        def use():
            view.dismiss()
            data = []
            for path in chooser.selection[:MAX_PHOTOS]:
                with open(path, "rb") as file:
                    data.append(file.read())
            received(data, None)
        box.add_widget(AppButton("Use these photos", use))
        view.add_widget(box)
        view.open()

    def received_photos(self, raw: list[bytes], problem: str | None, generation: int | None = None):
        """From the camera, the gallery or the files (any thread): made ready in the background, then shown.
        generation: the opening of the chat they were taken for (photos_for_now); after it they are dropped."""
        def ready():
            prepared, issue = [], problem
            for data in raw:
                try:
                    prepared.append(prepare(data))
                except PhotoProblem as error:
                    issue = str(error)
            return prepared, issue

        def stale() -> bool:  # the chat was left meanwhile: not offered in another one
            return generation is not None and generation != self.generation

        def show(result):
            if stale():
                return
            prepared, issue = result
            for data in prepared:
                if len(self.photos) >= MAX_PHOTOS:
                    issue = "At most two photos: remove one first."
                    break
                self.photos.append(data)
            self.photo_problem = issue or ""
            if self.phase == "await_photos":
                self.show_phase(self.phase)
        Clock.schedule_once(lambda _dt: stale() or run(ready, show), 0)

    def remove_photo(self, index: int):
        del self.photos[index]
        self.photo_problem = ""
        self.show_phase(self.phase)

    def send_photos(self):
        if not self.photos or self.waiting:
            return
        photos = list(self.photos)
        thumbs = Row(height=90)
        for data in photos:
            thumbs.add_widget(picture_from_bytes(data, 84))

        def sent():
            self.photos = []
            self.photo_problem = ""
        self.post(lambda chat_id: _api().submit_photos(chat_id, photos),
                  "1 photo" if len(photos) == 1 else f"{len(photos)} photos", done=sent, extra=thumbs,
                  photos=photos)

    # --- Sending ----------------------------------------------------------------------------------------------------
    def send(self):
        text = self.input.text.strip()[:MAX_MESSAGE]
        if not text or self.waiting or not self.loaded:
            return
        self.input.text = ""
        self.post(lambda chat_id: _api().send(chat_id, text), text, draft=text)

    def post(self, action, user_text: str, done=None, extra=None, draft: str = "", photos=(), origin=None) -> bool:
        """action(chat_id): the call, for the chat on the screen now (its id is taken here, not when the call runs).
        The question's buttons go away at once; the reply decides what comes next. One request at a time: False if
        one is still running (or the chat is not loaded), and then nothing changes. draft, photos: what was typed or
        chosen, given back if the server did not take it. origin: a button in a message that goes with the action."""
        if self.waiting or not self.loaded:
            return False
        sent = self.bubble("user", user_text)
        if extra is not None:
            sent.add_widget(extra)
        turn = Turn(self.chat_id, self.generation, self.phase, list(self.asked), sent, user_text, done, draft,
                    list(photos))
        if origin is not None and origin.parent is not None:
            turn.origin = (origin, origin.parent, origin.parent.children.index(origin))
            origin.parent.remove_widget(origin)
        self.hold()
        self.messages.add_widget(sent)
        self.show_working(Working(turn.chat_id))
        self.pending.add(turn.chat_id)
        self.to_bottom()
        run(lambda: action(turn.chat_id), lambda data: self.answered(turn, data),
            lambda error: self.not_answered(turn, error))
        return True

    def hold(self) -> None:
        """One request at a time: no buttons and no text box until its outcome is known."""
        self.waiting = True
        self.buttons.clear_widgets()
        self.composer.disabled = True
        self.update_send()  # "Sending…" in the upload step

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
            turn.sent.text.text, turn.sent.text.links = to_markup(data["user_text"])
        self.asked.append(plain(data.get("user_text") or turn.user_text))
        self.photo_offered = bool(data.get("photo_offered"))
        messages = data.get("messages") or []
        if any(m.get("picker") for m in messages):
            self.lock_pickers()
        self.kind = data.get("kind") or self.kind
        added = [self.add_message(m, active_picker(m, data.get("phase"))) for m in messages]
        last = added[-1] if added else None
        if data.get("held") and last is not None:
            self.show_held_button(last, data.get("held_label"))
        if data.get("more_search") and not any(m.get("picker") for m in messages) and last is not None:
            more = AppButton("One more search", lambda: self.post(
                lambda chat_id: _api().more_search(chat_id), "One more search, please", origin=more),
                kind="secondary", height=40)
            last.add_widget(more)
        line = usage_line((data.get("usage") or {}).get("message"))
        if line and last is not None:
            last.add_widget(Text(line, size=12, color=MUTED))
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
            asked = next((w for w, m in zip(added, messages) if m.get("offers") or m.get("history")), added[0])
            Clock.schedule_once(lambda _dt: self.scroll.scroll_to(asked, padding=dp(8), animate=False), 0.15)

    def not_answered(self, turn: Turn, error: Exception) -> None:
        """Refused before anything happened, or never sent: the question is still open, its buttons come back.
        Otherwise the chat here may be behind the server's: its answer was lost (the server finishes a turn whether
        or not the app still waits), the step no longer fits (409: a newer list, a step already done) or the turn
        broke off (5xx). Then the chat is brought up to date before anything can be sent again."""
        shown, turn.error = self.is_shown(turn), error
        status, turn.unsure = getattr(error, "status", 0), getattr(error, "unsure", False)
        if turn.unsure or status == 409 or status >= 500:
            self.unresolved[turn.chat_id] = turn
            if shown:
                self.reconcile(turn)
            else:
                self.refresh(turn.chat_id)  # now if it is on the screen, otherwise when it is opened again
            return
        if not shown:
            self.refresh(turn.chat_id, notice=problem_text(error), draft=turn.draft)
            return
        self.waiting = False
        self.give_back(turn.draft)
        if turn.origin is not None:
            button, message_, index = turn.origin
            message_.add_widget(button, index=index)
        if turn.photos:
            self.messages.remove_widget(turn.sent)  # the photos stay chosen for another try
        self.show_phase(self.phase)
        self.messages.add_widget(self.bubble("assistant", problem_text(error), error=True))
        self.to_bottom()

    def give_back(self, draft: str) -> None:
        if draft and not self.input.text.strip():
            self.input.text = draft  # sent again in a moment, not lost

    # --- After a lost answer: what the server did -------------------------------------------------------------------
    # Nothing is ever sent again by itself. While this runs nothing else can be sent in the chat, and the typed text
    # and the chosen photos are kept in the turn (self.unresolved), also when the chat is left and opened again.
    def reconcile(self, turn: Turn) -> None:
        turn.generation, turn.looked_since = self.generation, time.monotonic()
        turn.failures, turn.quiet = 0, False
        self.hold()
        self.show_working(Working(turn.chat_id, CHECKING if turn.unsure else "Updating the chat…", ask=False))
        self.to_bottom()
        if turn.unsure:
            self.look_later(turn)
        else:
            self.look(turn)

    def look_later(self, turn: Turn) -> None:
        Clock.schedule_once(lambda _dt: self.look(turn), LOOK_EVERY)

    def look(self, turn: Turn) -> None:
        """Asks whether the server is still at it, and if not, for the chat as it is now."""
        if turn.generation != self.generation:
            return  # the chat was left: it goes on when the chat is opened again
        chat_id, unsure = turn.chat_id, turn.unsure

        def ask():
            progress = _api().progress(chat_id) if unsure else {}
            return progress, None if progress.get("running") else _api().chat(chat_id)
        self.call(ask, lambda found: self.looked(turn, *found), lambda error: self.look_failed(turn, error))

    def looked(self, turn: Turn, progress: dict, view: dict | None) -> None:
        turn.failures = 0
        if view is None:
            turn.quiet = False
            self.working.show(progress)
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
            self.waiting = False
            self.stop_working()
            self.failed_to_open(error)
            return
        turn.failures += 1
        if turn.failures < LOOK_TRIES:
            self.look_later(turn)
        else:
            self.offer_to_look(turn, str(error))

    def offer_to_look(self, turn: Turn, why: str) -> None:
        """Not for ever by itself: from here on when the customer asks for it."""
        self.stop_working()
        card = self.bubble("assistant", f"{why} It is not known yet whether your last request was carried out. "
                                        f"What you wrote or chose is kept.", error=True)

        def again():
            self.messages.remove_widget(card)
            self.reconcile(turn)
        card.add_widget(AppButton("Check again", again, kind="secondary"))
        self.messages.add_widget(card)
        self.to_bottom()

    @staticmethod
    def outcome(turn: Turn, view: dict) -> str:
        """"answered", "taken" or "missing" (turn_outcome); an action the server refused or broke off counts as
        missing: what was typed or chosen for it is given back."""
        return turn_outcome(view, turn.asked, turn.phase, turn.draft) if turn.unsure else "missing"

    def settle(self, turn: Turn, view: dict) -> None:
        """The chat as the server has it. What it did not take comes back: the text if it never arrived, the photos
        while the server still waits for them."""
        outcome = self.outcome(turn, view)
        self.unresolved.pop(turn.chat_id, None)
        self.generation += 1  # as when it is opened: answers for the old messages on the screen are dropped
        self.waiting = False
        self.stop_working()
        self.photo_problem = ""
        self.photos = list(turn.photos) if outcome != "answered" and view.get("phase") == "await_photos" else []
        notice = {"answered": "", "missing": problem_text(turn.error),
                  "taken": "The assistant did not answer your last message. Please try again."}[outcome]
        self.show_view(view, notice)
        if outcome == "missing":
            self.give_back(turn.draft)

    # --- Deleting ---------------------------------------------------------------------------------------------------
    def delete(self):
        count, chat_id = self.found_count, self.chat_id
        found = f" It has {count} item{'s' if count != 1 else ''} in your Found list." if count else ""

        def deleted(_result):
            App.get_running_app().go("chats")
            self.drafts.pop(chat_id, None)
            self.unresolved.pop(chat_id, None)

        def chosen(value):
            self.call(lambda: _api().delete_chat(chat_id, keep_found=value == "keep"), deleted)
        dialog("Delete this chat?", f"Its messages are deleted for good.{found}", delete_choices(count), chosen,
               danger=("all", "keep"))
