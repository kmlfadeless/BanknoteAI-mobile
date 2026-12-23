"""Shared widgets in the website's colours: wrapped text with links, buttons, icon buttons, cards and dialogs."""

from __future__ import annotations

import contextlib
import os
from collections.abc import Callable

from kivy.core.text import LabelBase
from kivy.core.text.markup import MarkupLabel
from kivy.graphics import Color, Line, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.properties import ListProperty, NumericProperty, StringProperty
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.checkbox import CheckBox
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.utils import get_color_from_hex as hex_color

from banknoteai import android_bridge
from banknoteai.markup import escape, to_markup

PAPER = hex_color("#f6f1e5")
CARD = hex_color("#fffdf8")
INK = hex_color("#1f2a24")
MUTED = hex_color("#5d6a61")
LINE = hex_color("#dccfb2")
GREEN = hex_color("#1d4a37")
GREEN_MID = hex_color("#2c6650")
GREEN_SOFT = hex_color("#e3eee6")
GOLD_PALE = hex_color("#f6eed6")
HISTORY_TINT = hex_color("#f6f1e4")  # the assistant's history texts: apart from the catalog's details
DANGER = hex_color("#9f2f27")
DANGER_SOFT = hex_color("#fbe9e6")

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "assets")
# Google's Material Icons (assets/MaterialIcons-LICENSE.txt), the same icons as the website's menu.
LabelBase.register("Icons", os.path.join(ASSETS, "MaterialIcons-Regular.ttf"))
ICONS = {"chats": "\ue0bf", "found": "\ue866", "photos": "\ue413", "settings": "\ue8b8", "add": "\ue145",
         "back": "\ue5c4", "delete": "\ue92e", "unfound": "\ue59a", "timezone": "\ue8b5", "check": "\ue5ca"}


def icon(name: str, size: float = 24) -> str:
    """The icon as markup, for a Label or Button with markup=True."""
    return f"[font=Icons][size={size}sp]{ICONS[name]}[/size][/font]"


def dps(value):
    """dp() of a number or of each number of a padding tuple."""
    return [dp(v) for v in value] if isinstance(value, (tuple, list)) else dp(value)


class Text(Label):
    """Wrapped text that grows to its height. markup_text takes the website's **bold** and [links](https://...)."""

    links = ListProperty()

    def __init__(self, text: str = "", markup_text: str | None = None, links: list[str] | None = None,
                 size: float = 15, color=INK, bold: bool = False, halign: str = "left", **kwargs):
        # height 0 until the text is laid out: an empty line (a status not shown yet) takes no room
        super().__init__(markup=True, color=color, font_size=sp(size), bold=bold, halign=halign, valign="top",
                         size_hint_y=None, height=0, **kwargs)
        if markup_text is not None:
            self.text, self.links = markup_text, links or []
        else:
            self.text, self.links = to_markup(text)
        self.bind(width=lambda *_: setattr(self, "text_size", (self.width, None)),
                  texture_size=lambda *_: setattr(self, "height", self.texture_size[1]))
        self.bind(on_ref_press=lambda _label, ref: self._open(ref))

    def _open(self, ref: str) -> None:
        with contextlib.suppress(ValueError, IndexError):
            android_bridge.open_url(self.links[int(ref)])


class Title(Text):
    """A heading of at most two lines beside buttons: a longer one ends with "…" (also with a larger system font).
    full is the whole text."""

    full = StringProperty("")
    LINES = 2

    def __init__(self, **kwargs):
        super().__init__("", bold=True, color=GREEN, **kwargs)
        self.size_hint_y, self.valign = 1, "middle"
        self.bind(full=self.shorten_to_fit, width=self.shorten_to_fit, font_size=self.shorten_to_fit)

    def shorten_to_fit(self, *_args) -> None:
        def fits(text: str) -> bool:
            label = MarkupLabel(text=escape(text), font_size=self.font_size, bold=True, text_size=(self.width, None))
            label.refresh()
            return label.texture.height <= line * (self.LINES + .5)
        one = MarkupLabel(text="X", font_size=self.font_size, bold=True)
        one.refresh()
        line = one.texture.height
        shown = self.full
        if shown and not fits(shown):
            low, high = 0, len(shown)  # the longest beginning that fits with "…"
            while low < high:
                middle = (low + high + 1) // 2
                low, high = (middle, high) if fits(shown[:middle].rstrip() + "…") else (low, middle - 1)
            shown = shown[:low].rstrip() + "…"
        self.text = escape(shown)


class AppButton(Button):
    """kind: primary (green), confirm (green, bold), secondary (pale green), danger (red), danger_soft (pale red),
    choice (pale gold). Rounded; a little darker while pressed, faded while off. fill and color can be changed later
    (the menu), or both with paint(). height is the least: with a larger system font, or a longer label, the button
    grows to its text (needed), and its Row with it (shared: the height of the tallest one beside it)."""

    fill = ListProperty(GREEN)
    needed = NumericProperty(0)
    shared = NumericProperty(0)
    COLOURS = {"primary": (GREEN, (1, 1, 1, 1)), "confirm": (GREEN_MID, (1, 1, 1, 1)),
               "secondary": (GREEN_SOFT, GREEN), "danger": (DANGER, (1, 1, 1, 1)), "danger_soft": (DANGER_SOFT, DANGER),
               "choice": (GOLD_PALE, INK)}

    def __init__(self, text: str, on_press: Callable | None = None, kind: str = "primary", height: float = 46,
                 radius: float = 8, **kwargs):
        background, colour = self.COLOURS[kind]
        kwargs.setdefault("size_hint_y", None)
        super().__init__(text=text, background_normal="", background_down="", background_color=(0, 0, 0, 0),
                         color=colour, font_size=sp(15), bold=kind in ("primary", "confirm", "danger"),
                         height=dp(height), halign="center", valign="middle", **kwargs)
        self.fill = background
        self.disabled_color = (*colour[:3], .6)
        with self.canvas.before:
            self._colour = Color(*background)
            self._shape = RoundedRectangle(radius=[dp(radius)])
        self.bind(pos=self._draw, size=self._draw, fill=self._draw, state=self._draw, disabled=self._draw)
        self.least = dp(height)
        self.bind(width=lambda *_: setattr(self, "text_size", (self.width - dp(12), None)),
                  texture_size=lambda *_: setattr(self, "needed", self.texture_size[1] + dp(4)),
                  needed=self._grow, shared=self._grow)
        if on_press is not None:
            self.bind(on_release=lambda *_: on_press())

    def paint(self, kind: str) -> None:
        """The colours of another kind (Send turns into the green "Send photo" in the upload step)."""
        self.fill, self.color = self.COLOURS[kind]
        self.disabled_color = (*self.color[:3], .6)
        self.bold = kind in ("primary", "confirm", "danger")

    def _grow(self, *_):
        if self.size_hint_y is None:
            self.height = max(self.least, self.needed, self.shared)

    def _draw(self, *_):
        shade = .85 if self.state == "down" else 1
        alpha = .45 if self.disabled else 1
        self._colour.rgba = (self.fill[0] * shade, self.fill[1] * shade, self.fill[2] * shade, self.fill[3] * alpha)
        self._shape.pos, self._shape.size = self.pos, self.size


def numista_button(url: str | None) -> AppButton | None:
    """The catalog record on Numista as a button (a small link in the source line was hard to see and to tap).
    None without an https link."""
    if not url or not url.startswith("https://"):
        return None
    return AppButton("Open on Numista", lambda: android_bridge.open_url(url), kind="choice", height=44)


class IconButton(AppButton):
    """An icon with its name in small print below it (the bottom menu, a card's actions). label is the name."""

    def __init__(self, name: str, label: str, on_press: Callable | None = None, kind: str = "secondary",
                 width: float | None = 64, height: float = 54, icon_size: float = 24, **kwargs):
        if width is not None:
            kwargs.setdefault("size_hint_x", None)
            kwargs["width"] = dp(width)
        super().__init__(f"{icon(name, icon_size)}\n[size=11sp]{escape(label)}[/size]", on_press, kind=kind,
                         height=height, markup=True, **kwargs)
        self.icon_name, self.icon_size = name, icon_size
        self.label = label
        self.bold = False
        self.line_height = 1.05

    def rename(self, label: str) -> None:
        self.text, self.label = f"{icon(self.icon_name, self.icon_size)}\n[size=11sp]{escape(label)}[/size]", label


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
            Color(*LINE)  # a thin border, as on the website: each card's edge is clear on the paper
            self._border = Line(width=dp(.7))
        self.bind(pos=self._draw, size=self._draw, background=self._draw)

    def _draw(self, *_):
        self._colour.rgba = self.background
        self._shape.pos, self._shape.size = self.pos, self.size
        self._border.rounded_rectangle = (self.x, self.y, self.width, self.height, dp(10))


class Column(BoxLayout):
    """A vertical stack that grows with its content (inside a ScrollView); empty, it takes no room."""

    def __init__(self, spacing=8, padding=0, **kwargs):
        kwargs.setdefault("height", 0)  # not Kivy's 100 pixels until the first child comes
        super().__init__(orientation="vertical", size_hint_y=None, spacing=dp(spacing), padding=dps(padding),
                         **kwargs)
        self.bind(minimum_height=self.setter("height"))


class Row(BoxLayout):
    """Side by side, at least this high; its buttons grow together when the text of one needs more room."""

    def __init__(self, height=46, spacing=8, **kwargs):
        super().__init__(orientation="horizontal", size_hint_y=None, height=dp(height), spacing=dp(spacing),
                         **kwargs)
        self.least, self.hidden = dp(height), False

    def add_widget(self, widget, *args, **kwargs):
        super().add_widget(widget, *args, **kwargs)
        if isinstance(widget, AppButton):
            widget.bind(needed=self.fit)
            self.fit()

    def show(self, shown: bool) -> None:
        """Hidden, it takes no room and no taps (the menu on the sign-in screen, the text box beside a choice)."""
        self.hidden, self.opacity, self.disabled = not shown, 1 if shown else 0, not shown
        self.fit()

    def fit(self, *_args) -> None:
        grown = [b for b in self.children if isinstance(b, AppButton)]
        tallest = max((b.needed for b in grown), default=0)
        for button in grown:
            button.shared = tallest if tallest > button.least else 0
        self.height = 0 if self.hidden else max([self.least, tallest, *(b.least for b in grown)])


def tick_row(label: str, active: bool, group: str | None = None, height: float = 44) -> tuple[Row, CheckBox]:
    """A tickbox (in a group: one of several) with its text."""
    row = Row(height=height)
    box = CheckBox(active=active, group=group, size_hint_x=None, width=dp(40), color=GREEN)
    row.add_widget(box)
    row.add_widget(middle(Text(label)))
    return row, box


def middle(text: Text) -> Text:
    """The text in the middle of its row's height."""
    text.size_hint_y, text.valign = 1, "middle"
    return text


def beside(left, *buttons, gap: float = 8) -> BoxLayout:
    """left (text that grows downwards) with buttons on its right, centred beside it: a card's actions."""
    line = BoxLayout(size_hint_y=None, spacing=dp(gap))
    left.pos_hint = {"center_y": .5}
    line.add_widget(left)
    for button in buttons:
        holder = AnchorLayout(size_hint_x=None, width=button.width)
        holder.add_widget(button)
        line.add_widget(holder)

    def fit(*_):
        line.height = max(left.height, *(b.height for b in buttons))
    for widget in (left, *buttons):
        widget.bind(height=fit)
    fit()
    return line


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
