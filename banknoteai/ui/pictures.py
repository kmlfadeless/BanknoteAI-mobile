"""Pictures loaded in the background, and a saved photo full size over the whole screen."""

from __future__ import annotations

import io
from collections import OrderedDict

from kivy.app import App
from kivy.core.image import Image as CoreImage
from kivy.graphics import Color, Rectangle
from kivy.graphics.transformation import Matrix
from kivy.metrics import dp
from kivy.properties import StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.image import Image
from kivy.uix.modalview import ModalView
from kivy.uix.scatter import Scatter
from kivy.uix.stencilview import StencilView

from banknoteai import android_bridge
from banknoteai.ui.background import run, while_current
from banknoteai.ui.widgets import AppButton, Column, Row, Text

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


def covering(start: float, end: float, at: float, length: float) -> float:
    """Where a side of the photo begins so that it leaves no gap between start and end; a shorter one is centred."""
    if length < end - start:
        return (start + end - length) / 2
    return min(start, max(end - length, at))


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
        self.pos = (covering(area.x, area.right, x, width), covering(area.y, area.top, y, height))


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


def open_photo(url: str) -> None:
    """A saved photo full size, in the app (PhotoViewer)."""
    if url:
        PhotoViewer(url).open()


def close_photo_viewer() -> None:
    """Signing out or another account: the open viewer (an account's photo) closes."""
    if PhotoViewer.current is not None:
        PhotoViewer.current.dismiss(animation=False)
