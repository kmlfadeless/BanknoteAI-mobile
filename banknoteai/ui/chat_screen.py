"""A chat, as on the website's chat page (app/static/chat.js): the messages, the result lists with their buttons,
the buttons of each step (banknote or coin, photo or description, the period), the photo step with the camera and
the gallery, and the text box."""

from __future__ import annotations

import time

from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.gridlayout import GridLayout
from kivy.uix.modalview import ModalView
from kivy.uix.screenmanager import Screen
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput

from banknoteai import android_bridge
from banknoteai.chatlogic import (KINDS, PERIODS, active_picker, controls, delete_choices, facts, last_list_index,
                                  mine_text, usage_line)
from banknoteai.config import MAX_PHOTOS
from banknoteai.markup import escape, link, to_markup
from banknoteai.photos import PhotoProblem, prepare
from banknoteai.ui.widgets import (CARD, DANGER, DANGER_SOFT, GOLD_PALE, GREEN, GREEN_SOFT, INK, MUTED, AppButton, Card,
                                   Column, IconButton, Picture, Row, Text, dialog, picture_from_bytes, run)

MAX_MESSAGE = 2000


def _api():
    return App.get_running_app().api


# --- Pieces of a message -------------------------------------------------------------------------------------------------
def source_line(item: dict, links: list[str]) -> str:
    """"Source: Numista · N#…" (linked), or the server's own line (an AI suggestion), then the museum records."""
    if item.get("source"):
        text, _ = to_markup(item["source"], links)
    elif item.get("url"):
        text = "Source: " + link(f"Numista · {item.get('numista_id')}", item["url"], links)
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
                 height: float = 120, own: str = "") -> GridLayout:
    """The item's pictures (front, back). One that does not load goes; when none is left, ONE stand-in: the
    customer's own photo from earlier in the chat (own), marked "Your photo", else "No image"."""
    row = GridLayout(cols=2, size_hint_y=None, height=dp(height), spacing=dp(6))

    def gone(picture):
        picture.lost = True  # also when it failed before it was placed
        if picture.parent is row:
            row.remove_widget(picture)
            if not row.children:
                row.add_widget(stand_in(own, height))
    for i, src in enumerate(images[:2]):
        sources = [src, (fallbacks or [None, None])[i] if i < len(fallbacks or []) else None]
        page = (links or [None, None])[i] if i < len(links or []) else None
        picture = Picture([s for s in sources if s], page=page or src or "", height=height, on_gone=gone)
        if not getattr(picture, "lost", False):
            row.add_widget(picture)
    if not row.children:
        row.add_widget(stand_in(own, height))
    return row


def stand_in(own: str, height: float):
    """For an item without a picture: the customer's own photo with "Your photo" under it, else "No image"."""
    if not own:
        return Picture([], height=height)
    box = Column(spacing=2)
    box.add_widget(Picture([own], height=height - 22))
    box.add_widget(Text("Your photo", color=MUTED, size=12))
    return box


def own_photos_row(photos: list[str]) -> GridLayout:
    """The customer's saved photos under their message."""
    row = GridLayout(cols=2, size_hint_y=None, height=dp(110), spacing=dp(6))
    for photo in photos[:2]:
        row.add_widget(Picture([photo], height=110))
    return row


class Details(Column):
    """"More details": asked from the server the first time it is opened (one catalog request); the printing
    figures only on a further tap."""

    def __init__(self, screen: ChatScreen, number: int, revision, known: dict | None = None):
        super().__init__(spacing=4)
        self.screen, self.number, self.revision = screen, number, revision
        self.loaded, self.loading = known is not None, False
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
            run(lambda: _api().details(self.screen.chat_id, self.number, self.revision), self.got, self.failed)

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

        def got(data):
            index = self.content.children.index(button)
            self.content.remove_widget(button)
            self.content.add_widget(Text(markup_text=f"[b]{escape(label)}:[/b] {escape(str(data.get('figures')))}"),
                                    index=index)

        def failed(error):
            button.disabled, button.text = False, f"Show {label.lower()} ({error})"
        run(lambda: _api().figures(self.screen.chat_id, self.number, self.revision), got, failed)


class ItemCard(Card):
    """One item of a result list: its pictures, short facts and source; buttons while the list is active."""

    def __init__(self, screen: ChatScreen, picker: dict, item: dict, active: bool):
        super().__init__(background=CARD, padding=10)
        self.screen, self.picker, self.item = screen, picker, item
        self.number = item.get("number")
        self.mine = False
        self.own = screen.own_photo  # the customer's photo from before this list: the stand-in for no picture
        self.pictures = pictures_row(item.get("images") or [], item.get("links"), item.get("fallbacks"), own=self.own)
        self.add_widget(self.pictures)
        self.about = Text("")
        self.add_widget(self.about)
        self.actions = []
        self.render()
        if active:
            details = Details(screen, self.number, picker.get("revision"))
            self.add_widget(details)
            self.actions.append(details)
            if picker.get("mine_buttons"):
                label = picker.get("mine_label") or "This is mine"
                button = AppButton(label, self.choose, kind="confirm", height=40)
                self.add_widget(button)
                self.actions.append(button)
            if item.get("checkable"):
                button = AppButton("Check in catalog", lambda: screen.post(
                    lambda: _api().verify(screen.chat_id, self.number, picker.get("revision")),
                    f"Check number {self.number} in the catalog"), height=40)
                self.add_widget(button)
                self.actions.append(button)

    def render(self):
        item, links = self.item, []
        saving = mine_text(self.picker, self.number, None)[1]
        lines = []
        if self.mine:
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
        self.background = GREEN_SOFT if self.mine else CARD

    def choose(self):
        text, saving = mine_text(self.picker, self.number, self.screen.kind)
        self.screen.post(lambda: _api().mark_mine(self.screen.chat_id, self.number, self.picker.get("revision")),
                         text, done=lambda: self.screen.mark_mine([self.number], keep=saving))

    def lock(self):
        for widget in self.actions:
            if isinstance(widget, Details) and widget.loaded:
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
                                         own=self.own)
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
                lambda: _api().more_search(screen.chat_id, picker.get("revision")), "One more search, please"),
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
            panel.add_widget(pictures_row(card["images"], card.get("links"), card.get("fallbacks")))
            if card.get("credits"):
                panel.add_widget(Text(markup_text=credits_line(card["credits"], links), links=links))
                links = []
        for label, value in card.get("rows") or []:
            panel.add_widget(Text(markup_text=f"[b]{escape(str(label))}:[/b] {escape(str(value))}"))
        if card.get("about"):
            panel.add_widget(Text(card["about"]))
        if card.get("more"):
            details = Details(None, card.get("number"), None, known={"more": card["more"]})
            panel.add_widget(details)
        panel.add_widget(Text(markup_text=f"[size=13sp]{source_line(card, links)}[/size]", links=links))
        box.add_widget(panel)
    box.add_widget(Text(view.get("footer") or ""))
    return box


class Working(Card):
    """While a request runs: the step the assistant is on (asked about once a second), the steps done, the
    seconds so far."""

    def __init__(self, chat_id: str):
        super().__init__(background=GOLD_PALE)
        self.chat_id, self.started, self.asking, self.stopped = chat_id, time.monotonic(), False, False
        self.now = Text("Working on it…", bold=True)
        self.done = Text("", color=MUTED, size=13)
        self.add_widget(self.now)
        self.add_widget(self.done)
        self.tick = Clock.schedule_interval(self.update, 1)

    def update(self, _dt):
        seconds = int(time.monotonic() - self.started)
        if not self.asking:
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
        self.pickers: list[PickerView] = []
        self.photos: list[bytes] = []
        self.own_photo = ""  # the customer's latest saved photo in this chat (a stand-in for a result's picture)

        layout = BoxLayout(orientation="vertical", padding=(dp(10), dp(8)), spacing=dp(6))
        head = Row(height=52)
        head.add_widget(IconButton("back", "Chats", lambda: App.get_running_app().go("chats"), width=60, height=52))
        self.title = Text("", bold=True, color=GREEN)
        self.title.size_hint_y, self.title.valign = 1, "middle"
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
        self.send_button = AppButton("Send", self.send, size_hint_x=None, width=dp(80), height=64)
        self.composer.add_widget(self.input)
        self.composer.add_widget(self.send_button)
        layout.add_widget(self.composer)
        self.add_widget(layout)

    # --- Opening a chat ---------------------------------------------------------------------------------------------
    def open(self, chat_id: str = "", **_kwargs):
        if chat_id:
            self.chat_id = chat_id
        self.messages.clear_widgets()
        self.buttons.clear_widgets()
        self.pickers, self.photos, self.waiting = [], [], False
        self.own_photo = ""
        self.title.text = ""
        self.messages.add_widget(Text("Loading…", color=MUTED))
        run(lambda: _api().chat(self.chat_id), self.show_view, self.failed_to_open)

    def failed_to_open(self, error: Exception):
        self.messages.clear_widgets()
        self.messages.add_widget(Text(str(error), color=DANGER))
        self.messages.add_widget(AppButton("Try again", lambda: self.open(), kind="secondary"))

    def show_view(self, view: dict):
        self.messages.clear_widgets()
        self.own_photo = ""
        self.title.text = escape(view.get("title") or "New chat")
        self.kind, self.found_count = view.get("kind"), view.get("found_count") or 0
        self.photos_available, self.store_photos = bool(view.get("photos")), bool(view.get("store_photos"))
        self.photo_offered = bool(view.get("photo_offered"))
        messages = view.get("messages") or []
        last = last_list_index(messages)
        for i, message in enumerate(messages):
            self.add_message(message, i == last and active_picker(message, view.get("phase")))
        if self.pickers:
            self.pickers[-1].mark_mine(view.get("mine") or [])
        self.show_phase(view.get("phase"))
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
            if message.get("photos"):
                widget.add_widget(own_photos_row(message["photos"]))
                self.own_photo = message["photos"][0]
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

    def enrich(self, picker: PickerView):
        """Commons pictures arrive after the list is on screen; a newer list makes the answer stale."""
        revision = picker.picker.get("revision")

        def got(data: dict):
            if not self.pickers or self.pickers[-1] is not picker or data.get("revision") != revision:
                return
            for card in picker.cards:
                found = (data.get("items") or {}).get(str(card.number))
                if found:
                    card.enrich(found)
        run(lambda: _api().pictures(self.chat_id, revision), got, lambda _e: None)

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
            row = Row(height=64)
            for kind, label in KINDS:
                row.add_widget(AppButton(label, lambda k=kind, t=label: self.post(
                    lambda: _api().choose_kind(self.chat_id, k), t), kind="choice", height=64))
            self.buttons.add_widget(row)
        if shown.method:
            row = Row(height=64)
            if self.photos_available:
                row.add_widget(AppButton("By photo\n[size=12sp]One or two photos[/size]", lambda: self.post(
                    lambda: _api().choose_method(self.chat_id, "photo"), "By photo"), kind="choice", height=64,
                    markup=True))
            row.add_widget(AppButton("By description\n[size=12sp]Type it below[/size]", self.by_description,
                                     kind="choice", height=64, markup=True))
            self.buttons.add_widget(row)
        if shown.period:
            row = Row(height=52)
            for period, label in PERIODS:
                row.add_widget(AppButton(label, lambda p=period, t=label: self.post(
                    lambda: _api().choose_period(self.chat_id, p), t), kind="choice", height=52))
            self.buttons.add_widget(row)
        if shown.photo_panel:
            self.buttons.add_widget(self.photo_panel())
        self.composer.opacity = 1 if shown.composer else 0
        self.composer.disabled = not (shown.composer and shown.composer_enabled)
        self.composer.height = dp(64) if shown.composer else 0
        self.input.hint_text = "Waiting for your photos" if shown.photo_panel else "Describe the banknote or coin…"

    def by_description(self):
        if self.phase == "describe":  # before the first description: just the text box
            self.photo_offered = False
            self.show_phase(self.phase)
            self.input.focus = True
            return
        self.post(lambda: _api().choose_method(self.chat_id, "description"), "By description")

    # --- The photo step ---------------------------------------------------------------------------------------------
    def photo_panel(self) -> Card:
        panel = Card(background=GOLD_PALE)
        row = Row(height=48)
        if android_bridge.camera_available():
            row.add_widget(AppButton("Take a photo", lambda: android_bridge.take_photo(self.received_photos)))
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
        if getattr(self, "photo_problem", ""):
            panel.add_widget(Text(self.photo_problem, color=DANGER, size=13))
        notice = ("Your photos are analyzed by our AI provider and saved with this chat (only you see them; "
                  "Settings)." if self.store_photos else
                  "Your photos are analyzed by our AI provider and are not stored.")
        panel.add_widget(Text(notice, size=13, color=MUTED))
        actions = Row(height=46)
        search = AppButton("Search", self.send_photos, kind="confirm")
        search.disabled = not self.photos
        actions.add_widget(search)
        actions.add_widget(AppButton("Describe instead", lambda: self.post(
            lambda: _api().choose_method(self.chat_id, "description"), "By description"), kind="secondary"))
        panel.add_widget(actions)
        return panel

    def choose_photos(self):
        if android_bridge.ANDROID:
            android_bridge.choose_photos(self.received_photos, limit=MAX_PHOTOS - len(self.photos) or 1)
            return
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
            self.received_photos(data, None)
        box.add_widget(AppButton("Use these photos", use))
        view.add_widget(box)
        view.open()

    def received_photos(self, raw: list[bytes], problem: str | None):
        """From the camera, the gallery or the files (any thread): made ready in the background, then shown."""
        def ready():
            prepared, issue = [], problem
            for data in raw:
                try:
                    prepared.append(prepare(data))
                except PhotoProblem as error:
                    issue = str(error)
            return prepared, issue

        def show(result):
            prepared, issue = result
            for data in prepared:
                if len(self.photos) >= MAX_PHOTOS:
                    issue = "At most two photos: remove one first."
                    break
                self.photos.append(data)
            self.photo_problem = issue or ""
            if self.phase == "await_photos":
                self.show_phase(self.phase)
        Clock.schedule_once(lambda _dt: run(ready, show), 0)

    def remove_photo(self, index: int):
        del self.photos[index]
        self.photo_problem = ""
        self.show_phase(self.phase)

    def send_photos(self):
        if not self.photos:
            return
        photos = list(self.photos)
        thumbs = Row(height=90)
        for data in photos:
            thumbs.add_widget(picture_from_bytes(data, 84))

        def sent():
            self.photos = []
            self.photo_problem = ""
        self.post(lambda: _api().submit_photos(self.chat_id, photos),
                  "1 photo" if len(photos) == 1 else f"{len(photos)} photos", done=sent, extra=thumbs)

    # --- Sending ----------------------------------------------------------------------------------------------------
    def send(self):
        text = self.input.text.strip()[:MAX_MESSAGE]
        if not text or self.waiting:
            return
        self.input.text = ""
        self.post(lambda: _api().send(self.chat_id, text), text)

    def post(self, action, user_text: str, done=None, extra=None):
        """The question's buttons go away at once; the reply decides what comes next. One request at a time."""
        if self.waiting:
            return
        self.waiting = True
        self.buttons.clear_widgets()
        self.composer.disabled = True
        sent = self.bubble("user", user_text)
        if extra is not None:
            sent.add_widget(extra)
        self.messages.add_widget(sent)
        working = Working(self.chat_id)
        self.messages.add_widget(working)
        self.to_bottom()

        def answered(data: dict):
            self.waiting = False
            working.stop()
            if data.get("user_text"):  # what the photos were read as, above their thumbnails
                sent.text.text, sent.text.links = to_markup(data["user_text"])
            self.photo_offered = bool(data.get("photo_offered"))
            messages = data.get("messages") or []
            if any(m.get("picker") for m in messages):
                self.lock_pickers()
            self.kind = data.get("kind") or self.kind
            added = [self.add_message(m, active_picker(m, data.get("phase"))) for m in messages]
            last = added[-1] if added else None
            if data.get("more_search") and not any(m.get("picker") for m in messages) and last is not None:
                more = AppButton("One more search", lambda: (last.remove_widget(more), self.post(
                    lambda: _api().more_search(self.chat_id), "One more search, please")), kind="secondary",
                    height=40)
                last.add_widget(more)
            line = usage_line((data.get("usage") or {}).get("message"))
            if line and last is not None:
                last.add_widget(Text(line, size=12, color=MUTED))
            if done is not None:
                done()
            self.mark_mine(data.get("mine") or [])
            self.found_count = data.get("found_count", self.found_count)
            if data.get("chat_title"):
                self.title.text = escape(data["chat_title"])
            self.show_phase(data.get("phase"))
            if added:
                Clock.schedule_once(lambda _dt: self.scroll.scroll_to(added[0], padding=dp(8), animate=False), 0.15)

        def failed(error: Exception):
            self.waiting = False
            working.stop()
            if extra is not None:
                self.messages.remove_widget(sent)  # the photos stay chosen for another try
            self.show_phase(self.phase)  # the buttons come back: the question is still open
            self.messages.add_widget(self.bubble("assistant", f"Something went wrong: {error}", error=True))
            self.to_bottom()
        run(action, answered, failed)

    # --- Deleting ---------------------------------------------------------------------------------------------------
    def delete(self):
        count = self.found_count
        found = f" It has {count} item{'s' if count != 1 else ''} in your Found list." if count else ""

        def chosen(value):
            run(lambda: _api().delete_chat(self.chat_id, keep_found=value == "keep"),
                lambda _r: App.get_running_app().go("chats"))
        dialog("Delete this chat?", f"Its messages are deleted for good.{found}", delete_choices(count), chosen,
               danger=("all", "keep"))
