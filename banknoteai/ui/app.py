"""The app: the screens, the menu at the bottom, the room for Android's bars, the sign-in, the Back key and the
customer's timezone."""

from __future__ import annotations

import os
import time

from kivy.app import App
from kivy.clock import Clock, mainthread
from kivy.core.window import Window
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.screenmanager import NoTransition, ScreenManager

from banknoteai import android_bridge
from banknoteai.api import Api
from banknoteai.pkce import code_from_link
from banknoteai.storage import Storage
from banknoteai.ui.background import run
from banknoteai.ui.chat_screen import ChatScreen
from banknoteai.ui.chats import ChatsScreen
from banknoteai.ui.pictures import close_photo_viewer, forget_pictures
from banknoteai.ui.saved import FoundScreen, PhotosScreen
from banknoteai.ui.settings import SettingsScreen
from banknoteai.ui.sign_in import SignInScreen
from banknoteai.ui.widgets import ASSETS, GREEN, GREEN_SOFT, PAPER, IconButton, Row

MENU = (("chats", "Chats"), ("found", "Found"), ("photos", "My photos"), ("settings", "Settings"))
MENU_HEIGHT = 58
CODE_LIFETIME = 120  # seconds: how long the website accepts the code of a sign-in link
EXPIRED = "Please sign in again: your sign-in has expired or is no longer valid."


class BanknoteApp(App):
    title = "BanknoteAI"
    icon = os.path.join(ASSETS, "icon.png")
    session = 0  # +1 at every sign-in and sign-out: answers to an earlier session's calls are dropped (background.run)
    removing_account = False  # while "Remove my account" runs: the server ends the sign-in on purpose
    exchanging: str | None = None  # the code of the sign-in link being exchanged for a token
    back_to = "chats"  # where a chat's Back returns: the chat list, or the Found or My photos page it was opened from

    def build(self):
        Window.clearcolor = PAPER
        Window.softinput_mode = "below_target"  # the text box stays above the keyboard
        Window.bind(on_keyboard=self._key)
        self.storage = Storage(self.user_data_dir)
        self.api = Api(self.storage)
        self.screens = ScreenManager(transition=NoTransition())
        for screen in (SignInScreen(name="signin"), ChatsScreen(name="chats"), ChatScreen(name="chat"),
                       FoundScreen(name="found"), PhotosScreen(name="photos"), SettingsScreen(name="settings")):
            self.screens.add_widget(screen)
        self.menu = Row(height=MENU_HEIGHT, spacing=0)
        self.menu_buttons = {}
        for name, label in MENU:
            button = IconButton(name, label, lambda n=name: self.go(n), width=None, height=MENU_HEIGHT, radius=0)
            self.menu_buttons[name] = button
            self.menu.add_widget(button)
        self.root_box = BoxLayout(orientation="vertical")
        self.root_box.add_widget(self.screens)
        self.root_box.add_widget(self.menu)
        Window.bind(on_resize=lambda *_: Clock.schedule_once(self.fit_bars, .2))
        return self.root_box

    def fit_bars(self, *_args) -> None:
        """Android 15 draws the app under the status bar and the navigation bar: keep the screens between them."""
        top, bottom = android_bridge.system_bar_insets()
        self.root_box.padding = (0, top, 0, bottom)

    def on_start(self):
        self.fit_bars()
        Clock.schedule_once(self.fit_bars, .5)  # the bars' sizes are known once the window is shown
        link = android_bridge.start(self.received_link)
        if link and not self.is_stale(link):
            self.received_link(link)
        elif self.storage.get():
            self.load_timezone()
            self.go("chats")
        else:
            self.go("signin")

    def load_timezone(self) -> None:
        """The times are shown in the customer's timezone (Settings, the same as on the website): the last one known
        at once, then the current one from the server."""
        def loaded(settings):
            zone = settings.get("timezone")
            if zone and zone != self.storage.timezone:
                self.storage.timezone = zone
                if self.screens.current in ("chats", "photos"):  # the pages that show times
                    self.screens.current_screen.again()  # My photos stays on its page
        run(self.api.settings, loaded, lambda _error: None)

    def asset(self, name: str) -> str:
        return os.path.join(ASSETS, name)

    # --- Navigation ------------------------------------------------------------------------------------------------
    def go(self, name: str, **kwargs) -> None:
        screen = self.screens.get_screen(name)
        leaving = self.screens.current_screen
        if leaving is not None and leaving is not screen and hasattr(leaving, "leave"):
            leaving.leave()  # the chat stops asking about its progress; a paged list keeps its place
        if name == "chat" and leaving is not screen:
            self.back_to = leaving.name if leaving is not None and leaving.name in ("found", "photos") else "chats"
        self.screens.current = name
        signed_in = name != "signin"
        self.menu.show(signed_in)
        current = self.back_to if name == "chat" else name
        for menu_name, button in self.menu_buttons.items():
            button.fill = GREEN if menu_name == current else GREEN_SOFT
            button.color = (1, 1, 1, 1) if menu_name == current else GREEN
        screen.open(**kwargs)

    def back(self) -> None:
        """From a chat: to where it was opened from (Found and My photos on the same page as left)."""
        self.go(self.back_to, back=True)

    def _key(self, _window, key, *_args):
        """Android's Back: from a chat to where it was opened from, from a page to the chat list; from the chat list
        the app closes. An open dialog or photo closes first (they take Back before this)."""
        if key != 27:
            return False
        if self.screens.current in ("chats", "signin"):
            return False
        if self.screens.current == "chat":
            self.back()
        else:
            self.go("chats")
        return True

    # --- Sign-in ---------------------------------------------------------------------------------------------------
    @mainthread
    def received_link(self, link: str) -> None:
        """banknoteai://signed-in?code=...: the code and this app's verifier become the app's token."""
        if self.is_stale(link):
            return  # the app stays as it is
        code, verifier = code_from_link(link), self.storage.verifier
        if code and code == self.exchanging:
            return  # the same link once more, while its code is being exchanged
        if not code or not verifier:
            self.go("signin")
            self.screens.get_screen("signin").show("This sign-in link is not valid. Please sign in again.")
            return
        self.go("signin")
        self.exchange(code, verifier, time.time() + CODE_LIFETIME)

    def is_stale(self, link: str) -> bool:
        """An old or made-up sign-in link while signed in, with no sign-in under way (any web page can open one):
        nothing to do."""
        return bool(self.storage.get()) and not (code_from_link(link) and self.storage.verifier)

    def exchange(self, code: str, verifier: str, until: float) -> None:
        """The code for a token. Without an answer from the server the code may still be unused, so it can be tried
        again while the website accepts it (until); any refusal ends this sign-in, as a code works only once."""
        screen, self.exchanging = self.screens.get_screen("signin"), code
        screen.show("Signing in…")

        def failed(error):
            if self.exchanging != code:
                return  # another sign-in link came meanwhile
            self.exchanging = None
            status = getattr(error, "status", 0)
            if (status == 0 or status >= 500) and time.time() < until:
                screen.show(str(error), again=lambda: self.exchange_again(code, verifier, until))
                return
            self.end_browser_sign_in(verifier)
            screen.show(str(error))
        run(lambda: self.api.exchange(code, verifier), lambda _user: self.signed_in(), failed)

    def exchange_again(self, code: str, verifier: str, until: float) -> None:
        if time.time() < until and self.storage.verifier == verifier:
            self.exchange(code, verifier, until)
            return
        self.end_browser_sign_in(verifier)
        self.screens.get_screen("signin").show("The sign-in has expired. Please sign in again.")

    def end_browser_sign_in(self, verifier: str) -> None:
        if self.storage.verifier == verifier:  # not that of a newer sign-in
            self.storage.verifier = None

    def signed_in(self) -> None:
        """After either sign-in (the account sheet or the browser tab): the chat list."""
        self.new_session()
        self.storage.verifier = None
        self.load_timezone()
        self.go("chats")

    def signed_out(self, expired: bool = False) -> None:
        """The token is forgotten (signing out, a removed account, a token the server refused) and nothing of the
        account stays on the screens or in memory. expired: the server refused the sign-in, which the sign-in screen
        then says (never after signing out or removing the account on purpose)."""
        expired = expired and not self.removing_account
        self.removing_account = False
        self.new_session()
        self.storage.set(None)
        self.storage.timezone = None

        def show(_dt):
            self.go("signin")
            if expired:
                self.screens.get_screen("signin").show(EXPIRED)
        Clock.schedule_once(show)

    def new_session(self) -> None:
        """Another account (or none) from now on: calls still running for the earlier one are ignored when they
        answer, and the screens and the pictures in memory are emptied."""
        self.session += 1
        self.exchanging = None
        forget_pictures()
        close_photo_viewer()
        self.back_to = "chats"
        for screen in self.screens.screens:
            if hasattr(screen, "reset"):
                screen.reset()
