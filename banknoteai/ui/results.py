"""The result lists of a chat: an item with its pictures, details and buttons, shop offers, and the cards of old
chats."""

from __future__ import annotations

from collections.abc import Callable
from itertools import zip_longest
from typing import TYPE_CHECKING, Any

from kivy.app import App
from kivy.metrics import dp
from kivy.uix.gridlayout import GridLayout

from banknoteai.chatlogic import facts, mine_text
from banknoteai.markup import escape, link, to_markup
from banknoteai.ui.pictures import Picture, open_photo, small_copy
from banknoteai.ui.widgets import (CARD, DANGER, GOLD_PALE, GREEN_SOFT, HISTORY_TINT, INK, MUTED, AppButton, Card,
                                   Column, Row, Text, numista_button)

if TYPE_CHECKING:
    from banknoteai.ui.chat_screen import ChatScreen


def _api() -> Any:
    return App.get_running_app().api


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
                 height: float = 120, credit_gone: Callable[[], None] | None = None) -> GridLayout:
    """The item's pictures (front, back). One that does not load goes; when none is left, ONE "No image" (never the
    customer's own photo: next to a result it reads as that result's picture). credit_gone(): the pictures' credit
    no longer fits (as on the website): the catalog's picture replaced the credited one, or none is left."""
    row = GridLayout(cols=2, size_hint_y=None, height=dp(height), spacing=dp(6))
    images = images[:2]
    lost: list[Picture] = []  # pictures that did not load (one may fail while it is made, before it is placed)
    drop_credit = credit_gone or (lambda: None)

    def fallback(picture: Picture, source: str) -> None:
        picture.page = source  # the catalog's picture: a tap opens it, not the credited page
        drop_credit()

    def gone(picture: Picture) -> None:
        lost.append(picture)
        if picture.parent is row:
            row.remove_widget(picture)
        if len(lost) == len(images):
            drop_credit()
            if not row.children:
                row.add_widget(Picture([], height=height))

    for image, page, catalog in zip_longest(images, (links or [])[:len(images)], (fallbacks or [])[:len(images)]):
        picture = Picture([s for s in (image, catalog) if s], page=page or image or "", height=height, on_gone=gone,
                          on_fallback=fallback)
        if picture not in lost:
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


def fact(label: str, value) -> Text:
    return Text(markup_text=f"[b]{escape(str(label))}:[/b] {escape(str(value))}")


class Details(Column):
    """"More details": asked from the server the first time it is opened (one catalog request); the printing
    figures only on a further tap."""

    def __init__(self, screen: ChatScreen | None, number: int | None, revision, known: dict | None = None):
        super().__init__(spacing=4)
        self.screen, self.number, self.revision = screen, number, revision
        self.chat_id = screen.chat_id if screen is not None else ""  # the chat this list belongs to
        self.loaded, self.loading = known is not None, False
        self.figures: AppButton | None = None
        self.figures_problem: Text | None = None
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
        elif self.screen is not None and not self.loaded and not self.loading:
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
            self.content.add_widget(fact(label, value))
        label = data.get("figures_label") or "Printing figures"
        if data.get("figures") is not None:
            self.content.add_widget(fact(label, data["figures"] or "not known"))
        elif "figures" in data:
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
        button, screen = self.figures, self.screen
        if button is None or screen is None:
            return
        button.disabled, button.text = True, "Asking the catalog…"
        self.drop_figures_problem()

        def got(data):
            if button.parent is not self.content:
                return  # a newer list came meanwhile: the number asked about now means another item
            index = self.content.children.index(button)
            self.content.remove_widget(button)
            self.content.add_widget(fact(label, data.get("figures")), index=index)

        def failed(error):
            if button.parent is not self.content:
                return
            button.disabled, button.text = False, f"Show {label.lower()}"
            self.figures_problem = Text(f"Could not get them: {error}", color=DANGER, size=13)
            self.content.add_widget(self.figures_problem, index=self.content.children.index(button))
        chat_id, number, revision = self.chat_id, self.number, self.revision
        screen.call(lambda: _api().figures(chat_id, number, revision), got, failed)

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
        self.number: int = item.get("number") or 0
        self.mine = False
        self.not_mine = False  # "Not this one" was pressed
        self.about: Text | None = None  # after the pictures: one may fail while the row is made
        self.pictures = pictures_row(item.get("images") or [], item.get("links"), item.get("fallbacks"),
                                     credit_gone=self.drop_credits)
        self.add_widget(self.pictures)
        self.about = Text("")
        self.add_widget(self.about)
        numista = numista_button(item.get("url"))  # stays when the list is locked: it is the attribution
        if numista is not None:
            self.add_widget(numista)
        self.actions: list[Any] = []
        self.history_box: Card | None = None  # the short history the assistant wrote for this result
        self.offers: Column | None = None  # the shop offers the assistant found for this result
        self.history_button: AppButton | None = None
        self.buy_button: AppButton | None = None
        self.render()
        if active:
            self.add_actions()

    def add_actions(self) -> None:
        """More details, then one set of buttons, at most three side by side (a phone is narrow)."""
        details = Details(self.screen, self.number, self.picker.get("revision"))
        self.add_widget(details)
        self.actions.append(details)
        buttons = self.answer_buttons() + self.request_buttons()
        for start in range(0, len(buttons), 3):
            row = Row(height=44)
            for button in buttons[start:start + 3]:
                row.add_widget(button)
            self.add_widget(row)
            self.actions.append(row)
        if self.item.get("checkable"):
            check = AppButton("Check in catalog", self.check, height=40)
            self.add_widget(check)
            self.actions.append(check)

    def answer_buttons(self) -> list[AppButton]:
        """The green Confirm match; Not this one for the only result, which is saved as the answer without a
        confirmation."""
        buttons, picker = [], self.picker
        if picker.get("mine_buttons"):
            buttons.append(AppButton(picker.get("mine_label") or "Confirm match", self.choose, kind="confirm",
                                     height=44))
        if picker.get("not_mine_button"):
            buttons.append(AppButton(picker.get("not_mine_label") or "Not this one", self.reject, kind="secondary",
                                     height=44))
        return buttons

    def request_buttons(self) -> list[AppButton]:
        """The requests to the assistant, quieter: History, Where to buy. None in a list for saving."""
        if mine_text(self.picker, self.number, None)[1]:
            return []
        if self.item.get("history_available"):
            self.history_button = AppButton("History", lambda: self.ask("history"), kind="choice", height=44)
        if self.item.get("buyable"):
            self.buy_button = AppButton("Where to buy", lambda: self.ask("buy"), kind="choice", height=44)
        return [button for button in (self.history_button, self.buy_button) if button is not None]

    def check(self) -> None:
        self.screen.post(lambda chat_id: _api().verify(chat_id, self.number, self.picker.get("revision")),
                         f"Check number {self.number} in the catalog")

    def render(self):
        if self.about is None:
            return
        item, links = self.item, list[str]()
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
        if self.item.pop("credits", None):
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


# Where a seller is, as the server assessed it: local sellers need no tag; those not serving the
# country are never shown.
MARKET_TAGS = {"ships_here": "ships to your country", "unknown": "location not confirmed"}


def offers_column(shop: dict, in_message: bool = False) -> Column:
    """Shop offers from a web search (untrusted pages, opened in the browser), one compact card each (offer_card).
    On a card with a heading; in the message that answers Where to buy, the message's own text says it."""
    column = Column(spacing=6)
    if shop.get("replaced"):
        column.add_widget(Text("A newer shop search for this item replaced these offers: see further down.",
                               size=12, color=MUTED))
        return column
    offers = shop.get("offers") or []
    if not in_message:
        country = shop.get("country") or ""
        column.add_widget(Text(f"Where to buy, in {country}", bold=True))
        if not offers:
            column.add_widget(Text(f"I found no suitable offer for it in {country}. You can try again with "
                                   f"Where to buy." if shop.get("outcome") == "no_relevant_results"
                                   else "The shop search did not work this time. You can try again later.",
                                   color=MUTED))
    for offer in offers:
        column.add_widget(offer_card(offer))
    if offers:
        column.add_widget(Text("Found by a web search. Prices and availability may change: check the exact issue, "
                               "its condition and the shipping costs on the shop's site. These shops are not "
                               "checked by us.", size=12, color=MUTED))
    return column


def offer_card(offer: dict) -> Card:
    """Seller, listing, the seller's market when not local, the price as the page wrote it (or "see listing"), and
    the link."""
    links: list[str] = []
    site = offer.get("site") or ""
    seller = [site, MARKET_TAGS.get(offer.get("market") or ""),
              "variant not confirmed" if offer.get("fit") == "same_type" else ""]
    price = f"[b]{escape(offer['price'])}[/b]" if offer.get("price") else "[i]see listing[/i]"
    lines = [f"[size=13sp][color=5d6a61]{'  ·  '.join(escape(part) for part in seller if part)}[/color][/size]",
             f"[b]{escape(offer.get('title') or site)}[/b]"
             + ("  [i]completed auction[/i]" if offer.get("completed") else ""),
             f"Price: {price}", link("Open listing", offer.get("url"), links)]
    card = Card(background=GOLD_PALE, padding=8, spacing=2)
    card.add_widget(Text(markup_text="\n".join(lines), links=links))
    return card


def cards_view(view: dict) -> Column:
    """Cards of chats from before the list showed every item's details: shown as they were, without buttons."""
    box = Column(spacing=8)
    cards = view.get("cards") or []
    for card in cards:
        box.add_widget(old_card(card, f"{card.get('number')}. " if len(cards) > 1 else ""))
    box.add_widget(Text(view.get("footer") or ""))
    return box


def old_card(card: dict, number: str) -> Card:
    panel = Card()
    panel.add_widget(Text(number + (card.get("title") or ""), bold=True, size=17))
    if card.get("images"):
        credited: list[str] = []
        credit = Text(markup_text=credits_line(card.get("credits") or [], credited), links=credited)
        shown = [credit] if card.get("credits") else []

        def credit_gone() -> None:
            shown.clear()
            if credit.parent is panel:
                panel.remove_widget(credit)
        panel.add_widget(pictures_row(card["images"], card.get("links"), card.get("fallbacks"),
                                      credit_gone=credit_gone))
        for line in shown:
            panel.add_widget(line)
    for label, value in card.get("rows") or []:
        panel.add_widget(fact(label, value))
    if card.get("about"):
        panel.add_widget(Text(card["about"]))
    if card.get("more"):
        panel.add_widget(Details(None, card.get("number"), None, known={"more": card["more"]}))
    links: list[str] = []
    panel.add_widget(Text(markup_text=f"[size=13sp]{source_line(card, links)}[/size]", links=links))
    if (numista := numista_button(card.get("url"))) is not None:
        panel.add_widget(numista)
    return panel
