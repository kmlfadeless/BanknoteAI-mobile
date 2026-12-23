"""The photos for a chat: the panel with the camera and the gallery, the photos chosen so far, and sending them."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from kivy.app import App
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


class PhotoStep:
    def __init__(self, screen: ChatScreen):
        self.screen = screen
        self.photos: list[bytes] = []
        self.problem = ""

    def clear(self) -> None:
        self.photos, self.problem = [], ""

    # --- The panel -------------------------------------------------------------------------------------------------
    def panel(self) -> Card:
        panel = Card(background=GOLD_PALE)
        row = Row(height=48)
        if android_bridge.camera_available():
            row.add_widget(AppButton("Take a photo", lambda: android_bridge.take_photo(self.receiver())))
        row.add_widget(AppButton("Choose photos", self.choose, kind="secondary"))
        panel.add_widget(row)
        panel.add_widget(Text("The front and the back of one item work best. One or two photos.", size=13,
                              color=MUTED))
        if self.photos:
            panel.add_widget(self.previews())
        if self.problem:
            panel.add_widget(Text(self.problem, color=DANGER, size=13))
        notice = ("Your photos are analyzed by our AI provider and saved with this chat (only you see them; "
                  "Settings)." if self.screen.store_photos else
                  "Your photos are analyzed by our AI provider and are not stored.")
        panel.add_widget(Text(notice, size=13, color=MUTED))
        # The photos go with Send below (ChatScreen.update_send); describing it in words is the other way on.
        panel.add_widget(AppButton("Describe instead", lambda: self.screen.post(
            lambda chat_id: App.get_running_app().api.choose_method(chat_id, "description"), "By description"),
            kind="secondary", height=40))
        return panel

    def previews(self) -> Row:
        row = Row(height=110)
        for index, data in enumerate(self.photos):
            box = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(110))
            box.add_widget(picture_from_bytes(data, 80))
            box.add_widget(AppButton("Remove", lambda i=index: self.remove(i), kind="secondary", height=30))
            row.add_widget(box)
        return row

    # --- Choosing --------------------------------------------------------------------------------------------------
    def receiver(self) -> Callable[[list[bytes], str | None], None]:
        """Where the camera or the gallery hands its photos: to this opening of this chat only (a photo taken for
        chat A is never offered in chat B)."""
        generation = self.screen.generation
        return lambda raw, problem: self.received(raw, problem, generation)

    def choose(self) -> None:
        if android_bridge.ANDROID:
            android_bridge.choose_photos(self.receiver(), limit=MAX_PHOTOS - len(self.photos) or 1)
        else:
            choose_files(self.receiver())

    def received(self, raw: list[bytes], problem: str | None, generation: int | None = None) -> None:
        """From the camera, the gallery or the files (any thread): made ready in the background, then shown.
        generation: the opening of the chat they were taken for (receiver); after it they are dropped."""
        def ready():
            prepared, issue = [], problem
            for data in raw:
                try:
                    prepared.append(prepare(data))
                except PhotoProblem as error:
                    issue = str(error)
            return prepared, issue

        def stale() -> bool:  # the chat was left meanwhile: not offered in another one
            return generation is not None and generation != self.screen.generation

        def show(result) -> None:
            if not stale():
                self.add(*result)

        def begin(_dt) -> None:
            if not stale():
                run(ready, show)
        Clock.schedule_once(begin, 0)

    def add(self, prepared: list[bytes], problem: str | None) -> None:
        room = MAX_PHOTOS - len(self.photos)
        self.photos += prepared[:room]
        self.problem = "At most two photos: remove one first." if len(prepared) > room else problem or ""
        if self.screen.phase == "await_photos":
            self.screen.show_phase(self.screen.phase)

    def remove(self, index: int) -> None:
        del self.photos[index]
        self.problem = ""
        self.screen.show_phase(self.screen.phase)

    # --- Sending ---------------------------------------------------------------------------------------------------
    def send(self) -> None:
        if not self.photos or self.screen.waiting:
            return
        photos = list(self.photos)
        thumbs = Row(height=90)
        for data in photos:
            thumbs.add_widget(picture_from_bytes(data, 84))
        self.screen.post(lambda chat_id: App.get_running_app().api.submit_photos(chat_id, photos),
                         "1 photo" if len(photos) == 1 else f"{len(photos)} photos", done=self.clear, extra=thumbs,
                         photos=photos)


def choose_files(received: Callable[[list[bytes], str | None], None]) -> None:
    """On a computer: photos from files."""
    view = ModalView(size_hint=(.95, .9))
    box = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(8))
    chooser = FileChooserListView(filters=["*.jpg", "*.jpeg", "*.png", "*.webp"], multiselect=True)
    box.add_widget(chooser)

    def use() -> None:
        view.dismiss()
        photos = []
        for path in chooser.selection[:MAX_PHOTOS]:
            with open(path, "rb") as file:
                photos.append(file.read())
        received(photos, None)
    box.add_widget(AppButton("Use these photos", use))
    view.add_widget(box)
    view.open()
