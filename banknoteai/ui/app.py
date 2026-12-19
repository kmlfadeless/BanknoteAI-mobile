"""The app: the screens, the menu at the bottom, the sign-in link and the Back key."""

from __future__ import annotations

import os

from kivy.app import App
from kivy.clock import Clock, mainthread
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.screenmanager import NoTransition, ScreenManager

from banknoteai import android_bridge
from banknoteai.api import Api
from banknoteai.pkce import code_from_link
from banknoteai.storage import Storage
from banknoteai.ui import widgets
from banknoteai.ui.widgets import AppButton, Row

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "assets")
MENU = (("chats", "Chats"), ("found", "Found"), ("photos", "My photos"), ("settings", "Settings"))


class BanknoteApp(App):
    title = "BanknoteAI"
    icon = os.path.join(ASSETS, "icon.png")

    def build(self):
        from banknoteai.ui.chat_screen import ChatScreen
        from banknoteai.ui.pages import ChatsScreen, FoundScreen, PhotosScreen, SettingsScreen, SignInScreen

        Window.clearcolor = widgets.PAPER
        Window.softinput_mode = "below_target"  # the text box stays above the keyboard
        Window.bind(on_keyboard=self._key)
        self.storage = Storage(self.user_data_dir)
        self.api = Api(self.storage)
        self.screens = ScreenManager(transition=NoTransition())
        for screen in (SignInScreen(name="signin"), ChatsScreen(name="chats"), ChatScreen(name="chat"),
                       FoundScreen(name="found"), PhotosScreen(name="photos"), SettingsScreen(name="settings")):
            self.screens.add_widget(screen)
        self.menu = Row(height=56, spacing=0)
        self.menu_buttons = {}
        for name, label in MENU:
            button = AppButton(label, lambda n=name: self.go(n), kind="secondary", height=56)
            self.menu_buttons[name] = button
            self.menu.add_widget(button)
        root = BoxLayout(orientation="vertical")
        root.add_widget(self.screens)
        root.add_widget(self.menu)
        return root

    def on_start(self):
        link = android_bridge.start(self.received_link)
        if link:
            self.received_link(link)
        elif self.storage.get():
            self.go("chats")
        else:
            self.go("signin")

    def asset(self, name: str) -> str:
        return os.path.join(ASSETS, name)

    # --- Navigation ------------------------------------------------------------------------------------------------
    def go(self, name: str, **kwargs) -> None:
        screen = self.screens.get_screen(name)
        self.screens.current = name
        signed_in = name != "signin"
        self.menu.opacity, self.menu.disabled = (1, False) if signed_in else (0, True)
        self.menu.height = dp(56) if signed_in else 0
        current = "chats" if name == "chat" else name
        for menu_name, button in self.menu_buttons.items():
            button.background_color = widgets.GREEN if menu_name == current else widgets.GREEN_SOFT
            button.color = (1, 1, 1, 1) if menu_name == current else widgets.GREEN
        screen.open(**kwargs)

    def _key(self, _window, key, *_args):
        """Android's Back: from a chat or a page to the chat list; from the chat list the app closes."""
        if key != 27:
            return False
        if self.screens.current in ("chats", "signin"):
            return False
        self.go("chats")
        return True

    # --- Sign-in ---------------------------------------------------------------------------------------------------
    @mainthread
    def received_link(self, link: str) -> None:
        """banknoteai://signed-in?code=...: the code and this app's verifier become the app's token."""
        code, verifier = code_from_link(link), self.storage.verifier
        if not code or not verifier:
            self.go("signin")
            self.screens.get_screen("signin").show("This sign-in link is not valid. Please sign in again.")
            return
        self.go("signin")
        self.screens.get_screen("signin").show("Signing in…")

        def signed_in(_user):
            self.storage.verifier = None
            self.go("chats")

        def failed(error):
            self.storage.verifier = None
            self.screens.get_screen("signin").show(str(error))
        widgets.run(lambda: self.api.exchange(code, verifier), signed_in, failed)

    def signed_out(self) -> None:
        self.storage.set(None)
        Clock.schedule_once(lambda _dt: self.go("signin"))
