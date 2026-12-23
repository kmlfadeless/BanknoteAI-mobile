"""Settings: the AI model, saving photos, the timezone, the country, the account."""

from __future__ import annotations

from collections.abc import Callable

from kivy.metrics import dp
from kivy.uix.modalview import ModalView
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput

from banknoteai import __version__, timezones
from banknoteai.config import AUTHOR, AUTHOR_URL
from banknoteai.markup import link
from banknoteai.ui.background import run
from banknoteai.ui.page import Page, app, legal_links
from banknoteai.ui.widgets import MUTED, AppButton, Card, Column, Text, dialog, icon, message, tick_row


def titled(title: str, about: str = "") -> Card:
    card = Card()
    card.add_widget(Text(title, size=18, bold=True))
    if about:
        card.add_widget(Text(about, size=13, color=MUTED))
    return card


def choice_window(title: str, *above) -> tuple[ModalView, Column]:
    """A window to choose one of many, and the scrolling column for the choices; above: widgets under the title."""
    view = ModalView(size_hint=(.92, .8), auto_dismiss=True, background_color=(0, 0, 0, .45))
    card = Card(padding=14, spacing=8)
    card.size_hint_y = 1
    card.unbind(minimum_height=card.setter("height"))
    card.add_widget(Text(title, size=18, bold=True))
    for widget in above:
        card.add_widget(widget)
    scroll = ScrollView(do_scroll_x=False, bar_width=dp(4))
    choices = Column(spacing=4)
    scroll.add_widget(choices)
    card.add_widget(scroll)
    view.add_widget(card)
    return view, choices


class SettingsScreen(Page):
    title = "Settings"

    def open(self, **_kwargs):
        self.load(app().api.settings, self.show)

    def show(self, settings: dict) -> None:
        self.body.clear_widgets()
        links: list[str] = []
        made = f"BanknoteAI {__version__}  ·  An educational AI project by {link(AUTHOR, AUTHOR_URL, links)}"
        self.body.add_widget(Text(markup_text=made, links=links, size=13, color=MUTED))
        self.body.add_widget(Text("The answers are written by AI and can be wrong: check them before you rely on "
                                  "them.", size=13, color=MUTED))
        self.body.add_widget(Text("A change of AI model applies from your next message.", color=MUTED))
        self.body.add_widget(self.model_card(settings.get("models") or {}))
        if settings.get("photos"):
            self.body.add_widget(self.photos_card(bool(settings.get("store_photos"))))
        self.body.add_widget(self.timezone_card(settings.get("timezone") or timezones.DEFAULT))
        if settings.get("countries"):
            self.body.add_widget(self.country_card(settings["countries"], settings.get("country") or "DE"))
        self.body.add_widget(self.account_card())
        # No "How the search works": the website's help page is for signed-in website visitors only, and the app's
        # sign-in is not one: the link led to Google's sign-in instead of the help.
        self.body.add_widget(legal_links())

    def model_card(self, models: dict) -> Card:
        card = titled("AI model", "The model that reads your messages and writes the answers. Limits and data rules "
                                  "are the same for all.")
        for choice in models.get("choices") or []:
            label = choice["label"] + ("  (default)" if choice["id"] == models.get("default") else "")
            row, box = tick_row(label, choice["id"] == models.get("chosen"), group="model")
            box.allow_no_selection = False
            box.bind(active=lambda _box, on, model=choice["id"]: self.save(
                lambda: app().api.choose_model(model)) if on else None)
            card.add_widget(row)
        return card

    def photos_card(self, stored: bool) -> Card:
        card = titled("Photos")
        row, box = tick_row("Save my photos", stored)
        box.bind(active=lambda _box, on: self.save(lambda: app().api.store_photos(on)))
        card.add_widget(row)
        card.add_widget(Text("Off: the photos you send are used for the search only and then forgotten. On: they "
                             "are also saved with the chat (reduced to at most 1280 pixels, without location or "
                             "camera data), shown only to you, and deleted when you delete the chat. Applies to "
                             "photos you send from now on.", size=13, color=MUTED))
        return card

    def timezone_card(self, zone: str) -> Card:
        if zone != app().storage.timezone:
            app().storage.timezone = zone
        card = titled("Timezone", "The times in the app and on the website are shown in this timezone.")
        card.add_widget(AppButton(f"{icon('timezone', 20)}  {zone.replace('_', ' ')}", self.choose_timezone,
                                  kind="secondary", markup=True))
        return card

    def country_card(self, countries: list[dict], code: str) -> Card:
        card = titled("Your country", "Shop offers (\"Where to buy\") are searched in this country, in the app and on "
                                      "the website. Only the item's value, currency, issuer, years and this country "
                                      "are searched; nothing about you. Your device's location is never used.")
        name = next((c["name"] for c in countries if c["code"] == code), code)
        card.add_widget(AppButton(name, lambda: self.choose_country(countries, code), kind="secondary"))
        return card

    def account_card(self) -> Card:
        card = titled("Your account", "Clear all data in the account deletes all your chats, your Found list, your "
                                      "saved photos, your usage records and your settings. You stay signed in.\n"
                                      "Remove my account deletes all of that and your account (name and email), and "
                                      "signs you out.")
        card.add_widget(AppButton("Clear all data in the account", self.clear, kind="danger"))
        card.add_widget(AppButton("Remove my account", self.remove, kind="danger"))
        card.add_widget(AppButton("Sign out", self.sign_out, kind="secondary"))
        return card

    def save(self, setting: Callable[[], object]) -> None:
        """A tickbox: if the server refuses, the page is loaded again and shows what applies."""
        def refused(error: Exception) -> None:
            message(str(error))
            self.open()
        run(setting, None, refused)

    def choose_country(self, countries: list[dict], current: str) -> None:
        """The country whose shops "Where to buy" searches: a tap saves one (on the server, for the website too)."""
        view, results = choice_window("Your country")

        def chosen(code: str) -> None:
            view.dismiss()
            run(lambda: app().api.set_country(code), lambda _v: self.open(), lambda e: message(str(e)))
        for country in countries:
            results.add_widget(AppButton(country["name"], lambda c=country["code"]: chosen(c),
                                         kind="confirm" if country["code"] == current else "secondary", height=44))
        view.open()

    def choose_timezone(self) -> None:
        """A search box and the matching zones: a tap saves one (on the server, for the website too)."""
        search = TextInput(hint_text="Search, e.g. Berlin or New York", multiline=False, size_hint_y=None,
                           height=dp(44))
        view, results = choice_window("Timezone", search)

        def chosen(zone: str) -> None:
            view.dismiss()

            def saved(value):
                app().storage.timezone = value
                self.open()
            run(lambda: app().api.set_timezone(zone), saved, lambda e: message(str(e)))

        current = app().storage.timezone or timezones.DEFAULT

        def fill(*_):
            results.clear_widgets()
            zones = timezones.matching(search.text)
            if not search.text.strip():  # the current one first, then Berlin and UTC, then all from A
                zones = list(dict.fromkeys([current, timezones.DEFAULT, "UTC", *zones]))
            if not zones:
                results.add_widget(Text("No timezone matches.", color=MUTED))
            for zone in zones:
                results.add_widget(AppButton(zone.replace("_", " "), lambda z=zone: chosen(z),
                                             kind="secondary" if zone == current else "choice", height=40))
        search.bind(text=fill)
        fill()
        view.open()

    def clear(self) -> None:
        dialog("Clear all data in the account?", "All your chats, your Found list, your saved photos, your usage "
               "records and your settings are deleted for good. Your account stays.",
               [("cancel", "Cancel"), ("clear", "Clear all data")],
               lambda _v: run(app().api.clear_account, self.cleared), danger=("clear",))

    def cleared(self, _result) -> None:
        """The account's data is gone: nothing of it stays on the screens or in memory (the sign-in stays). Settings
        is shown, also when another page was opened meanwhile: that page is empty now."""
        app().new_session()
        app().go(self.name)
        message("All data in your account was cleared.", title="Done")

    def remove(self) -> None:
        def chosen(_value):
            app().removing_account = True  # the server ends this sign-in: no "Please sign in again" for that

            def failed(error):
                app().removing_account = False
                message(str(error))
            run(app().api.remove_account, lambda _r: app().signed_out(), failed)
        dialog("Remove your account?", "Your account and all its data are deleted for good, and you are signed out.",
               [("cancel", "Cancel"), ("remove", "Remove my account")], chosen, danger=("remove",))

    def sign_out(self) -> None:
        """Signed out on the phone at once (nothing of the account stays on the screen while the server is asked),
        then the token is ended on the server too."""
        token = app().storage.get()
        app().signed_out()
        run(lambda: app().api.sign_out(token))
