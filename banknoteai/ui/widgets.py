"""Shared widgets in the website's colours: wrapped text with links, buttons, icon buttons, cards, pictures loaded in
the background, dialogs, and running a call off the screen's thread."""

from __future__ import annotations

import io
import os
import threading
from collections import OrderedDict
from collections.abc import Callable

from kivy.app import App
from kivy.clock import Clock
from kivy.core.image import Image as CoreImage
from kivy.core.text import LabelBase
from kivy.core.text.markup import MarkupLabel
from kivy.graphics import Color, Line, Rectangle, RoundedRectangle
from kivy.graphics.transformation import Matrix
from kivy.metrics import dp, sp
from kivy.properties import ListProperty, NumericProperty, StringProperty
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.scatter import Scatter
from kivy.uix.stencilview import StencilView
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


def _session() -> int:
    """Which sign-in the app is in: it changes with every sign-in and sign-out (BanknoteApp.session)."""
    return getattr(App.get_running_app(), "session", 0)


def run(work: Callable, done: Callable | None = None, failed: Callable[[Exception], None] | None = None) -> None:
    """work() on a background thread; done(result) or failed(error) back on the screen's thread. An answer that
    comes after a sign-out or another sign-in is dropped: an old account's reply (or its refused token) never reaches
    the screens of the next one."""
    session = _session()

    def target():
        try:
            result = work()
        except Exception as error:  # shown by the screen; a signed-out token takes the app to the sign-in screen
            Clock.schedule_once(lambda _dt, e=error: _session() == session and _failed(e, failed))
            return
        if done is not None:
            Clock.schedule_once(lambda _dt: _session() == session and done(result))
    threading.Thread(target=target, daemon=True).start()


def while_current(owner, callback: Callable) -> Callable:
    """callback(value), or nothing if owner (a page, the chat screen) was opened again or left since: its generation,
    raised at each opening, has changed. A slower, older answer never replaces a newer one."""
    generation = owner.generation
    return lambda value: callback(value) if owner.generation == generation else None


def _failed(error: Exception, failed: Callable | None) -> None:
    from banknoteai.api import SignedOut

    if isinstance(error, SignedOut):
        App.get_running_app().signed_out(expired=error.by_server)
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
        try:
            android_bridge.open_url(self.links[int(ref)])
        except (ValueError, IndexError):
            pass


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


# --- Pictures ----------------------------------------------------------------------------------------------------------
_cache: OrderedDict[str, bytes] = OrderedDict()  # the last pictures shown (in memory only, never on disk)
_CACHE_SIZE = 60


def forget_pictures() -> None:
    """Empties the picture cache (signing out, clearing the account): it may hold the customer's own photos."""
    _cache.clear()


class Picture(Image):
    """A picture loaded in the background: the first of sources that loads (a public link, or one of our own
    /api/ paths with the token); "No image" if none does, or on_gone(picture) when given (the row decides).
    A tap opens page (a public https page) or calls on_tap (a saved photo opens full size)."""

    page = StringProperty("")

    def __init__(self, sources: list[str], page: str = "", height: float = 120, on_gone=None, on_tap=None,
                 on_fallback=None, **kwargs):
        super().__init__(size_hint_y=None, height=dp(height), fit_mode="contain", **kwargs)
        self.page = page
        self.on_gone = on_gone
        self.on_tap = on_tap
        self.on_fallback = on_fallback  # on_fallback(picture, source): the first source failed, the next is tried
        self.sources = [s for s in sources if s]
        self._gone() if not self.sources else self._load(0)

    def _load(self, index: int) -> None:
        source = self.sources[index]
        if source in _cache:
            self._show(_cache[source], index)
            return
        api = App.get_running_app().api

        def loaded(data: bytes):
            if self._show(data, index):  # only a picture that can be shown is kept
                _cache[source] = data
                while len(_cache) > _CACHE_SIZE:
                    _cache.popitem(last=False)
        run(lambda: api.image(source), loaded, lambda _error: self._next(index))

    def _next(self, index: int) -> None:
        """sources[index] could not be loaded or shown: the next one, else none."""
        if index + 1 < len(self.sources):
            if self.on_fallback is not None:
                self.on_fallback(self, self.sources[index + 1])
            self._load(index + 1)
        else:
            self._gone()

    def _show(self, data: bytes, index: int) -> bool:
        try:
            self.texture = CoreImage(io.BytesIO(data), ext=_ext(data)).texture
            return True
        except Exception:
            self._next(index)
            return False

    def _gone(self) -> None:
        if self.on_gone is not None:
            self.on_gone(self)
        else:
            self._show_placeholder()

    def _show_placeholder(self) -> None:
        self.source = App.get_running_app().asset("no-image.png")
        self.page = ""

    def on_touch_up(self, touch):
        if self.collide_point(*touch.pos) and not touch.is_mouse_scrolling and touch.grab_current is None:
            if self.on_tap is not None:
                self.on_tap()
                return True
            if self.page.startswith("https://"):
                android_bridge.open_url(self.page)
                return True
        return super().on_touch_up(touch)


def open_photo(url: str) -> None:
    """A saved photo full size, in the app (PhotoViewer)."""
    if url:
        PhotoViewer(url).open()


def small_copy(url: str) -> str:
    """A saved photo's small copy (?size=thumb: at most 320 pixels), for a list or a message: the full photo is asked
    for only when it is opened."""
    return url if "?" in url else f"{url}?size=thumb"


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


# --- A saved photo full size -------------------------------------------------------------------------------------------
class ZoomArea(Scatter):
    """The photo in the viewer: two fingers zoom (up to 6 times), one finger moves a zoomed photo, a double tap (or
    zoomed all the way out) shows the whole photo again. The photo always covers its side of the screen when zoomed,
    so it cannot be pushed out of sight. On a computer the mouse wheel zooms."""

    def __init__(self, **kwargs):
        super().__init__(do_rotation=False, scale_min=1, scale_max=6, auto_bring_to_front=False, **kwargs)
        self.image = Image(fit_mode="contain", opacity=0)  # shown once the photo is there (an empty one is white)
        self.add_widget(self.image)
        self.bind(size=lambda *_: setattr(self.image, "size", self.size))

    def whole(self, *_args) -> None:
        """The whole photo, fitted to the area (the parent's size)."""
        if self.parent is not None:
            self.transform = Matrix()
            self.pos, self.size = self.parent.pos, self.parent.size

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos) or self.parent is None or not self.parent.collide_point(*touch.pos):
            return False  # a zoomed photo reaches under the Close button: that touch is the button's
        if touch.is_double_tap:
            self.whole()
            return True
        if touch.is_mouse_scrolling and touch.button in ("scrollup", "scrolldown"):
            factor = 1.2 if touch.button == "scrolldown" else 1 / 1.2
            factor = max(self.scale_min / self.scale, min(self.scale_max / self.scale, factor))
            self.apply_transform(Matrix().scale(factor, factor, factor), anchor=self.to_local(*touch.pos))
            self.keep_in_view()
            return True
        return super().on_touch_down(touch)

    def on_transform_with_touch(self, _touch):
        self.keep_in_view()

    def keep_in_view(self) -> None:
        area = self.parent
        if area is None:
            return
        if self.scale <= 1.001:
            self.whole()
            return
        x, y = self.pos
        width, height = self.bbox[1]
        if width >= area.width:  # zoomed past the side: no gap at either edge
            x = min(area.x, max(area.right - width, x))
        else:
            x = area.center_x - width / 2
        if height >= area.height:
            y = min(area.y, max(area.top - height, y))
        else:
            y = area.center_y - height / 2
        self.pos = (x, y)


class Stage(FloatLayout, StencilView):
    """Where the zoomed photo is shown: nothing of it is drawn outside (over the Close button)."""


class PhotoViewer(ModalView):
    """One of the customer's saved photos, full size, over the whole screen, as the website opens the original when
    its small copy is clicked. Asked for (with the token, through the app's own /api/ path, never a browser) only
    when opened, and kept only as the shown picture while the viewer is open: never on the phone's storage, never in
    the picture cache. Close or Android's Back closes it; signing out closes it too."""

    current: PhotoViewer | None = None  # the viewer open now

    def __init__(self, url: str, **kwargs):
        super().__init__(size_hint=(1, 1), auto_dismiss=True, background="", background_color=(0, 0, 0, 0),
                         overlay_color=(.06, .07, .06, .96), **kwargs)
        self.url = url
        self.generation = 0  # each download; closing the viewer drops a late answer (while_current)
        root = App.get_running_app().root
        box = BoxLayout(orientation="vertical", padding=(dp(8), dp(8)), spacing=dp(6))
        with box.canvas.before:  # dark and opaque at once (the overlay only fades in)
            Color(.06, .07, .06, 1)
            backdrop = Rectangle()
        box.bind(pos=lambda *_: setattr(backdrop, "pos", box.pos), size=lambda *_: setattr(backdrop, "size", box.size))
        if root is not None:  # Android 15 draws under the status and navigation bars: the app's room for them
            box.padding = (dp(8), root.padding[1] + dp(8), dp(8), root.padding[3] + dp(8))
        head = Row(height=48)
        title = Text("Your photo", size=17, bold=True, color=(1, 1, 1, 1))
        title.size_hint_y, title.valign = 1, "middle"
        head.add_widget(title)
        head.add_widget(AppButton("Close", self.dismiss, kind="secondary", height=48, size_hint_x=None,
                                  width=dp(96)))
        box.add_widget(head)
        self.area = Stage()
        self.zoom = ZoomArea(size_hint=(None, None))
        self.area.add_widget(self.zoom)
        self.area.bind(pos=self.zoom.whole, size=self.zoom.whole)
        box.add_widget(self.area)
        self.status = Column(spacing=8, padding=(16, 0))
        box.add_widget(self.status)
        self.hint = Text("Pinch to zoom, drag to move, double tap for the whole photo.", size=13,
                         color=(1, 1, 1, .7), halign="center")
        box.add_widget(self.hint)
        self.add_widget(box)
        self.bind(on_dismiss=self._closed)

    def open(self, *args, **kwargs):
        if PhotoViewer.current is not None:
            PhotoViewer.current.dismiss()
        PhotoViewer.current = self
        super().open(*args, **kwargs)
        self.load()
        return self

    def load(self) -> None:
        self.generation += 1
        self.zoom.image.opacity = 0
        self.status.clear_widgets()
        self.status.add_widget(Text("Loading the photo…", color=(1, 1, 1, .8), halign="center"))
        api, url = App.get_running_app().api, self.url
        run(lambda: api.image(url), while_current(self, self.show), while_current(self, self.failed))

    def show(self, data: bytes) -> None:
        try:
            self.zoom.image.texture = CoreImage(io.BytesIO(data), ext=_ext(data)).texture
        except Exception:
            self.failed(None)
            return
        self.zoom.image.opacity = 1
        self.status.clear_widgets()
        self.zoom.whole()

    def failed(self, error: Exception | None) -> None:
        self.status.clear_widgets()
        gone = getattr(error, "status", 0) in (403, 404)
        self.status.add_widget(Text("This photo is no longer available. It may have been removed." if gone
                                    else "The photo could not be loaded.", color=(1, .8, .78, 1), halign="center"))
        if not gone:
            self.status.add_widget(AppButton("Try again", self.load, kind="secondary", height=44))

    def _closed(self, *_args) -> None:
        self.generation += 1  # a download still on its way is dropped
        self.zoom.image.texture, self.zoom.image.opacity = None, 0  # the photo leaves memory with the viewer
        if PhotoViewer.current is self:
            PhotoViewer.current = None


def close_photo_viewer() -> None:
    """Signing out or another account: the open viewer (an account's photo) closes."""
    if PhotoViewer.current is not None:
        PhotoViewer.current.dismiss(animation=False)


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
