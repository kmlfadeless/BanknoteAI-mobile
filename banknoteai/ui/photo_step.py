"""The photos for a chat's next message: the panel with the camera and the gallery, and the photos chosen so far. They
are sent with the text box's Send (ChatScreen.send), alone or with words."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.modalview import ModalView

from banknoteai import android_bridge
from banknoteai.config import MAX_PHOTOS
from banknoteai.photos import PhotoProblem, prepare
from banknoteai.ui.background import run
from banknoteai.ui.pictures import picture_from_bytes
from banknoteai.ui.widgets import DANGER, GOLD_PALE, MUTED, AppButton, Card, Row, Text

if TYPE_CHECKING:
    from banknoteai.ui.chat_screen import ChatScreen


class Incoming:
    """What one use of the camera or the gallery brings, for this opening of this chat only (a photo taken for chat A
    is never offered in chat B). While it is read, downloaded from the cloud and made ready, nothing can be sent."""

    def __init__(self, step: PhotoStep):
        self.step, self.generation, self.dropped = step, step.screen.generation, False

    @property
    def stale(self) -> bool:
        return self.dropped or self.generation != self.step.screen.generation

    def reading(self) -> None:
        """Photos were chosen and are being read (any thread). It counts at once: not a frame later, when Send could
        already have been tapped."""
        if self not in self.step.incoming:
            self.step.incoming.append(self)
            Clock.schedule_once(lambda _dt: self.step.refresh(), 0)

    def __call__(self, raw: list[bytes], problem: str | None) -> None:
        """They are read, or there are none (any thread): made ready in the background, then shown."""
        def ready() -> tuple[list[bytes], str | None]:
            prepared, issue = [], problem
            for data in raw:
                try:
                    prepared.append(prepare(data))
                except PhotoProblem as error:
                    issue = str(error)
            return prepared, issue

        def begin(_dt) -> None:
            if not self.stale:
                run(ready, lambda result: self.finished(*result),
                    lambda _error: self.finished([], "The photo could not be read."))
        if raw:
            self.reading()
        Clock.schedule_once(begin, 0)

    def finished(self, prepared: list[bytes], problem: str | None) -> None:
        if not self.stale:
            if self in self.step.incoming:
                self.step.incoming.remove(self)
            self.step.add(prepared, problem)


class PhotoStep:
    def __init__(self, screen: ChatScreen):
        self.screen = screen
        self.photos: list[bytes] = []
        self.incoming: list[Incoming] = []  # chosen, but not ready yet
        self.problem = ""

    @property
    def preparing(self) -> bool:
        return self.screen.shown.photos and any(not incoming.stale for incoming in tuple(self.incoming))

    def clear(self) -> None:
        self.photos, self.problem = [], ""
        self.drop_incoming()

    def drop_incoming(self) -> None:
        for incoming in self.incoming:
            incoming.dropped = True
        self.incoming = []

    # --- The panel -------------------------------------------------------------------------------------------------
    def panel(self, compact: bool) -> Card:
        """compact: beside a question that needs no photo, without the invitation."""
        panel = Card(background=GOLD_PALE, padding=8 if compact else 12)
        if not compact:
            panel.add_widget(Text("Add one or two photos, describe it below, or both", bold=True))
            panel.add_widget(Text("The front and the back of one item work best.", size=13, color=MUTED))
        if self.preparing:
            panel.add_widget(Text("Preparing your photo…", bold=True))
            panel.add_widget(Text("You can send it in a moment. A photo from the cloud is downloaded first.", size=13,
                                  color=MUTED))
            panel.add_widget(AppButton("Cancel", self.cancel, kind="secondary", height=40))
        else:
            panel.add_widget(self.sources(40 if compact else 48, "secondary" if compact else "primary"))
        if self.photos:
            panel.add_widget(self.previews())
        if self.problem:
            panel.add_widget(Text(self.problem, color=DANGER, size=13))
        notice = ("Your photos are analyzed by our AI provider and saved with this chat (only you see them; "
                  "Settings)." if self.screen.store_photos else
                  "Your photos are analyzed by our AI provider and are not stored.")
        panel.add_widget(Text(notice, size=13, color=MUTED))
        return panel

    def sources(self, height: int, camera_kind: str) -> Row:
        row = Row(height=height)
        if android_bridge.camera_available():
            row.add_widget(AppButton("Take a photo", self.take, kind=camera_kind, height=height))
        row.add_widget(AppButton("Choose photos", self.choose, kind="secondary", height=height))
        return row

    def previews(self) -> Row:
        row = Row(height=110)
        for index, data in enumerate(self.photos):
            box = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(110))
            box.add_widget(picture_from_bytes(data, 80))
            box.add_widget(AppButton("Remove", lambda i=index: self.remove(i), kind="secondary", height=30))
            row.add_widget(box)
        return row

    # --- Choosing --------------------------------------------------------------------------------------------------
    def take(self) -> None:
        incoming = Incoming(self)
        android_bridge.take_photo(incoming, incoming.reading)

    def choose(self) -> None:
        incoming = Incoming(self)
        if android_bridge.ANDROID:
            android_bridge.choose_photos(incoming, incoming.reading, limit=MAX_PHOTOS - len(self.photos) or 1)
        else:
            choose_files(incoming)

    def cancel(self) -> None:
        """A download that takes too long: whatever still comes of it is dropped, and the chat goes on without it."""
        self.drop_incoming()
        self.refresh()

    def refresh(self) -> None:
        if self.screen.shown.photos and not self.screen.waiting:  # else shown with the answer
            self.screen.show_phase(self.screen.phase)

    def add(self, prepared: list[bytes], problem: str | None) -> None:
        if not self.screen.shown.photos:
            return  # the chat has moved on to a step that takes no photos
        room = MAX_PHOTOS - len(self.photos)
        self.photos += prepared[:room]
        self.problem = "At most two photos: remove one first." if len(prepared) > room else problem or ""
        self.refresh()

    def remove(self, index: int) -> None:
        del self.photos[index]
        self.problem = ""
        self.screen.show_phase(self.screen.phase)


def thumbnails(photos: Sequence[bytes]) -> Row:
    """In the customer's message."""
    row = Row(height=90)
    for data in photos:
        row.add_widget(picture_from_bytes(data, 84))
    return row


def choose_files(incoming: Incoming) -> None:
    """On a computer: photos from files."""
    view = ModalView(size_hint=(.95, .9))
    box = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(8))
    chooser = FileChooserListView(filters=["*.jpg", "*.jpeg", "*.png", "*.webp"], multiselect=True)
    box.add_widget(chooser)

    def use() -> None:
        view.dismiss()
        if paths := chooser.selection[:MAX_PHOTOS]:
            android_bridge.read_in_background(lambda: [Path(path).read_bytes() for path in paths], incoming,
                                              incoming.reading)
    box.add_widget(AppButton("Use these photos", use))
    view.add_widget(box)
    view.open()
