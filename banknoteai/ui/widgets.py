"""Shared widgets in the website's colours: wrapped text with links, buttons, cards, pictures loaded in the
background, dialogs, and running a call off the screen's thread."""

from __future__ import annotations

import io
import threading
from collections import OrderedDict
from collections.abc import Callable

from kivy.app import App
from kivy.clock import Clock
from kivy.core.image import Image as CoreImage
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.properties import ListProperty, StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.utils import get_color_from_hex as hex_color

from banknoteai import android_bridge
from banknoteai.markup import to_markup

PAPER = hex_color("#f6f1e5")
CARD = hex_color("#fffdf8")
INK = hex_color("#1f2a24")
MUTED = hex_color("#5d6a61")
LINE = hex_color("#dccfb2")
GREEN = hex_color("#1d4a37")
GREEN_MID = hex_color("#2c6650")
GREEN_SOFT = hex_color("#e3eee6")
GOLD_PALE = hex_color("#f6eed6")
DANGER = hex_color("#9f2f27")
DANGER_SOFT = hex_color("#fbe9e6")


def dps(value):
    """dp() of a number or of each number of a padding tuple."""
    return [dp(v) for v in value] if isinstance(value, (tuple, list)) else dp(value)


def run(work: Callable, done: Callable | None = None, failed: Callable[[Exception], None] | None = None) -> None:
    """work() on a background thread; done(result) or failed(error) back on the screen's thread."""
    def target():
        try:
            result = work()
        except Exception as error:  # shown by the screen; a signed-out token takes the app to the sign-in screen
            Clock.schedule_once(lambda _dt, e=error: _failed(e, failed))
            return
        if done is not None:
            Clock.schedule_once(lambda _dt: done(result))
    threading.Thread(target=target, daemon=True).start()


def _failed(error: Exception, failed: Callable | None) -> None:
    from banknoteai.api import SignedOut

    if isinstance(error, SignedOut):
        App.get_running_app().signed_out()
        return
    if failed is not None:
        failed(error)
    else:
        message(str(error) or "Something went wrong.")


class Text(Label):
    """Wrapped text that grows to its height. markup_text takes the website's **bold** and [links](https://...)."""

    links = ListProperty()

    def __init__(self, text: str = "", markup_text: str | None = None, links: list[str] | None = None,
                 size: float = 15, color=INK, bold: bool = False, halign: str = "left", **kwargs):
        super().__init__(markup=True, color=color, font_size=sp(size), bold=bold, halign=halign, valign="top",
                         size_hint_y=None, **kwargs)
        if markup_text is not None:
            self.text, self.links = markup_text, links or []
        else:
            self.text, self.links = to_markup(text)
        self.bind(width=lambda *_: setattr(self, "text_size", (self.width, None)),
                  texture_size=lambda *_: setattr(self, "height", self.texture_size[1]))
        self.bind(on_ref_press=lambda _label, ref: self._open(ref))

    def _open(self, ref: str) -> None:
        try:
            android_bridge.open_url(self.links[int(ref)])
        except (ValueError, IndexError):
            pass


class AppButton(Button):
    """kind: primary (green), confirm (green, bold), secondary (outline), danger (red), choice (pale)."""

    def __init__(self, text: str, on_press: Callable | None = None, kind: str = "primary", height: float = 46,
                 **kwargs):
        colours = {"primary": (GREEN, (1, 1, 1, 1)), "confirm": (GREEN_MID, (1, 1, 1, 1)),
                   "secondary": (GREEN_SOFT, GREEN), "danger": (DANGER, (1, 1, 1, 1)),
                   "choice": (GOLD_PALE, INK)}
        background, colour = colours[kind]
        kwargs.setdefault("size_hint_y", None)
        super().__init__(text=text, background_normal="", background_down="", background_color=background,
                         color=colour, font_size=sp(15), bold=kind in ("primary", "confirm", "danger"),
                         height=dp(height), halign="center", valign="middle", **kwargs)
        self.bind(size=lambda *_: setattr(self, "text_size", (self.width - dp(12), None)))
        if on_press is not None:
            self.bind(on_release=lambda *_: on_press())


class Card(BoxLayout):
    """A rounded panel that grows with its content."""

    background = ListProperty(CARD)

    def __init__(self, background=CARD, padding=12, spacing=6, **kwargs):
        super().__init__(orientation="vertical", size_hint_y=None, padding=dps(padding), spacing=dp(spacing),
                         **kwargs)
        self.background = background
        self.bind(minimum_height=self.setter("height"))
        with self.canvas.before:
            self._colour = Color(*self.background)
            self._shape = RoundedRectangle(radius=[dp(10)])
        self.bind(pos=self._draw, size=self._draw, background=self._draw)

    def _draw(self, *_):
        self._colour.rgba = self.background
        self._shape.pos, self._shape.size = self.pos, self.size


class Column(BoxLayout):
    """A vertical stack that grows with its content (inside a ScrollView)."""

    def __init__(self, spacing=8, padding=0, **kwargs):
        super().__init__(orientation="vertical", size_hint_y=None, spacing=dp(spacing), padding=dps(padding),
                         **kwargs)
        self.bind(minimum_height=self.setter("height"))


class Row(BoxLayout):
    def __init__(self, height=46, spacing=8, **kwargs):
        super().__init__(orientation="horizontal", size_hint_y=None, height=dp(height), spacing=dp(spacing),
                         **kwargs)


# --- Pictures ----------------------------------------------------------------------------------------------------------
_cache: OrderedDict[str, bytes] = OrderedDict()  # the last pictures shown (in memory only, never on disk)
_CACHE_SIZE = 60


class Picture(Image):
    """A picture loaded in the background: the first of sources that loads (a public link, or one of our own
    /api/ paths with the token); "No image" if none does. on_tap: what a tap does (open its page)."""

    page = StringProperty("")

    def __init__(self, sources: list[str], page: str = "", height: float = 120, **kwargs):
        super().__init__(size_hint_y=None, height=dp(height), fit_mode="contain", **kwargs)
        self.page = page
        self.sources = [s for s in sources if s]
        self._show_placeholder() if not self.sources else self._load(0)

    def _load(self, index: int) -> None:
        source = self.sources[index]
        if source in _cache:
            self._show(_cache[source])
            return
        api = App.get_running_app().api

        def failed(_error):
            if index + 1 < len(self.sources):
                self._load(index + 1)
            else:
                self._show_placeholder()

        def loaded(data: bytes):
            _cache[source] = data
            while len(_cache) > _CACHE_SIZE:
                _cache.popitem(last=False)
            self._show(data)
        run(lambda: api.image(source), loaded, failed)

    def _show(self, data: bytes) -> None:
        try:
            self.texture = CoreImage(io.BytesIO(data), ext=_ext(data)).texture
        except Exception:
            self._show_placeholder()

    def _show_placeholder(self) -> None:
        self.source = App.get_running_app().asset("no-image.png")
        self.page = ""

    def on_touch_up(self, touch):
        if self.collide_point(*touch.pos) and self.page.startswith("https://") and not touch.is_mouse_scrolling \
                and touch.grab_current is None:
            android_bridge.open_url(self.page)
            return True
        return super().on_touch_up(touch)


def _ext(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:3] == b"GIF":
        return "gif"
    return "jpg"


def picture_from_bytes(data: bytes, height: float = 110) -> Image:
    image = Image(size_hint=(None, None), size=(dp(height), dp(height)), fit_mode="contain")
    image.texture = CoreImage(io.BytesIO(data), ext=_ext(data)).texture
    return image


# --- Dialogs -----------------------------------------------------------------------------------------------------------
def dialog(title: str, text: str, choices: list[tuple[str, str]], chosen: Callable[[str], None] | None = None,
           danger: tuple[str, ...] = ()) -> ModalView:
    """A question with buttons (value, label), one per row; chosen(value) after a tap. "cancel" only closes."""
    view = ModalView(size_hint=(.9, None), auto_dismiss=True, background_color=(0, 0, 0, .45))
    card = Card(padding=18, spacing=10)
    card.add_widget(Text(title, size=18, bold=True))
    if text:
        card.add_widget(Text(text, color=MUTED))

    def pick(value):
        view.dismiss()
        if chosen is not None and value != "cancel":
            chosen(value)
    for value, label in choices:
        kind = "danger" if value in danger else "secondary" if value == "cancel" else "primary"
        card.add_widget(AppButton(label, lambda v=value: pick(v), kind=kind))
    card.bind(height=lambda *_: setattr(view, "height", card.height))
    view.add_widget(card)
    view.open()
    return view


def message(text: str, title: str = "Something went wrong") -> None:
    dialog(title, text, [("cancel", "OK")])
