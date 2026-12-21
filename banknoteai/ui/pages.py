"""The sign-in screen and the simple pages: the chat list, Found, My photos and the settings."""

from __future__ import annotations

from kivy.app import App
from kivy.clock import mainthread
from kivy.metrics import dp, sp
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.checkbox import CheckBox
from kivy.uix.gridlayout import GridLayout
from kivy.uix.image import Image
from kivy.uix.modalview import ModalView
from kivy.uix.screenmanager import Screen
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput

from banknoteai import __version__, android_bridge, timezones
from banknoteai.chatlogic import delete_choices, found_tag
from banknoteai.config import (AUTHOR, AUTHOR_URL, GOOGLE_WEB_CLIENT_ID, LEGAL_NOTICE_URL, PRIVACY_URL, SITE_URL,
                               TERMS_URL)
from banknoteai.markup import escape, link
from banknoteai.pkce import challenge_of, new_verifier
from banknoteai.ui.widgets import (DANGER, GREEN, MUTED, AppButton, Card, Column, IconButton, Picture, Row, Text,
                                   beside, dialog, icon, message, numista_button, run, while_current)

EDUCATIONAL = ("BanknoteAI is a free, non-commercial, experimental project, developed as part of the AI Engineering "
               "programme at Turing College. You are talking to an artificial intelligence: its answers and "
               "identifications can be wrong, so check them before you rely on them.")


def _app():
    return App.get_running_app()


def byline(size: float = 13) -> Text:
    """"An educational AI project by Kostiantyn Lozhkin", the name linked to the author's site (as on the website)."""
    links: list[str] = []
    return Text(markup_text=f"An educational AI project by {link(AUTHOR, AUTHOR_URL, links)}", links=links,
                size=size, color=MUTED, halign="center")


def legal_links() -> Row:
    """The Privacy Policy, the Terms of Service and the Legal Notice as buttons (big enough to tap), opened in a tab
    inside the app."""
    row = Row(height=44, spacing=6)
    for label, url in (("Privacy Policy", PRIVACY_URL), ("Terms of Service", TERMS_URL),
                       ("Legal Notice", LEGAL_NOTICE_URL)):
        button = AppButton(label, lambda u=url: android_bridge.open_url(u), kind="secondary", height=44)
        button.font_size = sp(13)
        row.add_widget(button)
    return row


def when(value: str | None) -> str:
    """"19 Dec 2026, 22:04 CET", as on the website: in the customer's timezone (Settings)."""
    return timezones.show(value, _app().storage.timezone)


class Page(Screen):
    """A title bar and a scrolling column; open() fills it."""

    title = ""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        layout = BoxLayout(orientation="vertical", padding=(dp(14), dp(10)), spacing=dp(8))
        self.head = Row(height=52)
        self.head_title = Text(self.title, size=22, bold=True, color=GREEN)
        self.head_title.size_hint_y = 1
        self.head_title.valign = "middle"
        self.head.add_widget(self.head_title)
        layout.add_widget(self.head)
        self.scroll = ScrollView(do_scroll_x=False, bar_width=dp(4))
        self.body = Column(spacing=10, padding=(0, 0, 6, 16))  # 6 on the right: clear of the scroll bar
        self.scroll.add_widget(self.body)
        layout.add_widget(self.scroll)
        self.add_widget(layout)
        self.generation = 0  # each opening: an older, slower answer never replaces a newer one

    def open(self, **_kwargs):
        pass

    def load(self, work, show) -> None:
        """"Loading…", then show(work()) or the failure with Try again, for this opening of the page only."""
        self.loading()
        run(work, while_current(self, show), while_current(self, self.failed))

    def reset(self) -> None:
        """Signed out or another account: nothing of the earlier one stays on the page."""
        self.generation += 1
        self.body.clear_widgets()

    def loading(self, text: str = "Loading…") -> None:
        self.generation += 1
        self.body.clear_widgets()
        self.body.add_widget(Text(text, color=MUTED))

    def failed(self, error: Exception) -> None:
        self.body.clear_widgets()
        self.body.add_widget(Text(str(error), color=DANGER))
        self.body.add_widget(AppButton("Try again", lambda: self.open(), kind="secondary"))


# --- Sign-in -------------------------------------------------------------------------------------------------------------
class SignInScreen(Page):
    title = "BanknoteAI"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.status = Text("", color=MUTED)
        self.paste = None

    def open(self, **_kwargs):
        """As the website's home page: who made it and why, that it is AI, then the sign-in with what it accepts."""
        self.body.clear_widgets()
        emblem = Image(source=_app().asset("emblem.png"), size_hint_y=None, height=dp(72))
        self.body.add_widget(emblem)
        self.body.add_widget(Text("What is this banknote?", size=20, bold=True, halign="center"))
        self.body.add_widget(byline())
        self.body.add_widget(Text(EDUCATIONAL, size=13, color=MUTED, halign="center"))
        self.body.add_widget(Text("Take a photo of a banknote or a coin, choose one from your gallery, or describe it "
                                  "in your own words. The assistant finds it in the catalog, with its pictures, "
                                  "details and museum records.", halign="center"))
        self.body.add_widget(AppButton("Sign in with Google", self.sign_in))
        if android_bridge.google_sign_in_available():
            self.body.add_widget(Text("Choose one of the Google accounts on this phone.", size=13, color=MUTED,
                                      halign="center"))
            self.body.add_widget(AppButton("Sign in in a browser tab", self.sign_in_in_browser, kind="secondary"))
            self.body.add_widget(Text("For phones without Google Play services, or another Google account.",
                                      size=13, color=MUTED, halign="center"))
        else:
            self.body.add_widget(Text("Google's sign-in opens in a browser tab and comes back to the app.", size=13,
                                      color=MUTED, halign="center"))
        if not android_bridge.ANDROID:  # on a computer the browser cannot open the app: paste its link
            self.paste = TextInput(hint_text="banknoteai://signed-in?code=…", multiline=False, size_hint_y=None,
                                   height=dp(44))
            self.body.add_widget(self.paste)
            self.body.add_widget(AppButton("Continue", lambda: _app().received_link(self.paste.text),
                                           kind="secondary"))
        links: list[str] = []
        self.body.add_widget(Text(markup_text=f"By signing in, you accept the "
                                              f"{link('Terms of Service', TERMS_URL, links)}. How your data is handled "
                                              f"is explained in the {link('Privacy Policy', PRIVACY_URL, links)}.",
                                  links=links, size=13, halign="center"))
        self.body.add_widget(self.status)
        self.body.add_widget(legal_links())

    def show(self, text: str) -> None:
        self.status.text = escape(text)

    def reset(self) -> None:
        super().reset()
        self.status.text = ""  # no "Signing in…" left from the last sign-in

    def sign_in(self) -> None:
        """The phone's Google account sheet (one tap); the browser tab where the phone has none."""
        if not android_bridge.google_sign_in_available():
            self.sign_in_in_browser()
            return
        self.show("Opening your Google accounts…")
        run(_app().api.google_nonce,
            lambda nonce: android_bridge.google_id_token(GOOGLE_WEB_CLIENT_ID, nonce, self.account_chosen),
            lambda error: self.show(str(error)))

    @mainthread
    def account_chosen(self, id_token: str | None, why: str, detail: str = "") -> None:
        if id_token:
            self.show("Signing in…")
            run(lambda: _app().api.google_sign_in(id_token), lambda _user: _app().signed_in(),
                lambda error: self.show(str(error)))
        elif why == "cancelled":
            self.show("")
        else:  # the reason is shown: it tells what Google refused
            self.show("")
            dialog("Sign in in a browser tab?", "Google's account list did not work on this phone. You can sign in "
                   "in a browser tab instead." + (f"\n\nReason: {detail}" if detail else ""),
                   [("tab", "Sign in in a browser tab"), ("cancel", "Cancel")], lambda _v: self.sign_in_in_browser())

    def sign_in_in_browser(self) -> None:
        verifier = new_verifier()
        _app().storage.verifier = verifier
        android_bridge.open_url(_app().api.login_url(challenge_of(verifier)))
        self.show("Continue in the sign-in tab. You come back here after signing in.")


# --- Chats ---------------------------------------------------------------------------------------------------------------
class Tappable(ButtonBehavior, Card):
    pass


class ChatsScreen(Page):
    title = "Your chats"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.head.add_widget(IconButton("add", "New chat", self.new_chat, kind="primary", width=76, height=52))

    def open(self, **_kwargs):
        self.load(_app().api.chats, self.show)

    def show(self, chats: list[dict]) -> None:
        self.body.clear_widgets()
        if not chats:
            self.body.add_widget(Text("No chats yet. Start one with New chat.", color=MUTED))
        for chat in chats:  # one card per chat: a tap opens it, its own Delete is inside it on the right
            row = Tappable(padding=(12, 8, 8, 8))
            row.bind(on_release=lambda _w, c=chat: _app().go("chat", chat_id=c["id"]))
            texts = Column(spacing=2)
            texts.add_widget(Text(chat.get("title") or "New chat", bold=True))
            found = chat.get("found_count") or 0
            texts.add_widget(Text(when(chat.get("updated_at")) + (f"  ·  {found} in Found" if found else ""),
                                  size=13, color=MUTED))
            row.add_widget(beside(texts, IconButton("delete", "Delete", lambda c=chat: self.delete(c),
                                                    kind="danger_soft", width=60, height=50)))
            self.body.add_widget(row)

    creating = False  # a second tap while the first new chat is being made makes no second chat

    def new_chat(self) -> None:
        if self.creating:
            return
        self.creating = True

        def made(chat_id):
            self.creating = False
            _app().go("chat", chat_id=chat_id)

        def failed(error):
            self.creating = False
            message(str(error))
        run(_app().api.new_chat, made, failed)

    def reset(self) -> None:
        super().reset()
        self.creating = False

    def delete(self, chat: dict) -> None:
        def chosen(value):
            run(lambda: _app().api.delete_chat(chat["id"], keep_found=value == "keep"), lambda _r: self.open())
        count = chat.get("found_count") or 0
        found = f" It has {count} item{'s' if count != 1 else ''} in your Found list." if count else ""
        dialog("Delete this chat?", f"{chat.get('title') or 'New chat'}\n\nIts messages are deleted for good.{found}",
               delete_choices(count), chosen, danger=("all", "keep"))


# --- Found -----------------------------------------------------------------------------------------------------------
class FoundScreen(Page):
    title = "Found"

    def open(self, **_kwargs):
        self.load(_app().api.found, self.show)

    def show(self, entries: list[dict]) -> None:
        self.body.clear_widgets()
        self.body.add_widget(Text("The banknotes and coins you identified, with their catalog links.", color=MUTED))
        if not entries:
            self.body.add_widget(Text("Nothing yet. Start a chat to find a banknote or coin."))
        for entry in entries:  # as on My photos: the pictures, what it is, then the chat and Remove buttons
            card = Card(spacing=8)
            items = entry.get("items") or []
            for item in items:
                card.add_widget(self.item(entry, item, several=len(items) > 1))
            about = f"{found_tag(entry).capitalize()}  ·  {entry.get('title') or 'Chat'}"
            about += " (chat deleted)" if entry.get("chat_deleted") else ""
            actions = []
            if not entry.get("chat_deleted"):
                actions.append(IconButton("chats", "Chat", lambda e=entry: _app().go("chat", chat_id=e["chat_id"])))
            actions.append(IconButton("unfound", "Remove all" if len(items) > 1 else "Remove",
                                      lambda e=entry: self.remove(e, None), kind="danger_soft", width=72))
            card.add_widget(beside(Text(about, size=13, color=MUTED), *actions))
            self.body.add_widget(card)
        self.body.add_widget(Text("Names and descriptions here are written by our AI assistant; the catalog entries "
                                  "are on Numista. Removing an item here does not change its chat.", size=13,
                                  color=MUTED))

    def item(self, entry: dict, item: dict, several: bool = False) -> BoxLayout:
        box = Column(spacing=6)
        pictures = item.get("pictures") or []
        row = GridLayout(cols=min(len(pictures), 2) or 1, size_hint_y=None, height=dp(150), spacing=dp(6))
        for picture in pictures[:2] or [None]:
            row.add_widget(Picture([picture["image"]] if picture else [], page=(picture or {}).get("page", ""),
                                   height=150))
        box.add_widget(row)
        links: list[str] = []
        parts = []
        if item.get("title"):
            parts.append(f"[b]{escape(item['title'])}[/b]" + (f", {escape(item['years'])}" if item.get("years")
                                                               else ""))
            if item.get("description"):
                parts.append(escape(item["description"]))
        else:
            parts.append("[b]Catalog item[/b]")
        if item.get("status"):
            parts.append(f"[i]{escape(item['status'])}[/i]")
        if item.get("numista_id"):  # the record opens with its button below the text
            parts.append(f"Source: Numista · {escape(item['numista_id'])}")
        else:
            parts.append("Source: our AI's suggestion, not verified in the catalog")
        if pictures:
            named = []
            for p in pictures:
                who = ", ".join(x for x in (p.get("author"), p.get("licence")) if x)
                named.append(link(p.get("source_name") or "Wikimedia Commons", p.get("page"), links)
                             + (f" ({escape(who)})" if who else ""))
            parts.append(f"Picture{'s' if len(pictures) > 1 else ''}: " + "; ".join(named))
        records = item.get("open_sources") or []
        if records:
            parts.append(f"Museum record{'s' if len(records) > 1 else ''}: "
                         + ", ".join(link(r.get("source") or "Museum", r.get("url"), links) for r in records))
        text = Text(markup_text="\n".join(parts), links=links)
        if several:  # each item has its own Remove; the one at the bottom removes them all
            box.add_widget(beside(text, IconButton("unfound", "Remove", lambda: self.remove(entry, item),
                                                   kind="danger_soft")))
        else:
            box.add_widget(text)
        if (numista := numista_button(item.get("url"))) is not None:
            box.add_widget(numista)
        return box

    def remove(self, entry: dict, item: dict | None) -> None:
        several = len(entry.get("items") or []) > 1
        if item is not None and not several:
            item = None  # the last item of an entry is the whole entry

        def chosen(_value):
            run(lambda: _app().api.remove_from_found(entry["chat_id"], (item or {}).get("numista_id") or "",
                                                     (item or {}).get("item_id") or ""), lambda _r: self.open())
        question = "Remove this item from Found?" if item is not None or not several \
            else "Remove all of these from Found?"
        dialog(question, "", [("cancel", "Cancel"), ("remove", "Remove")], chosen, danger=("remove",))


# --- My photos ---------------------------------------------------------------------------------------------------------
class PhotosScreen(Page):
    title = "My photos"

    def open(self, **_kwargs):
        self.load(_app().api.photos, self.show)

    def show(self, photos: list[dict]) -> None:
        self.body.clear_widgets()
        self.body.add_widget(Text("The photos you uploaded for a search while Save my photos was on (Settings). Only "
                                  "you see them. Removing a photo keeps what was read from it in its chat.",
                                  color=MUTED))
        if not photos:
            self.body.add_widget(Text("No saved photos."))
        for photo in photos:
            card = Card(spacing=8)
            card.add_widget(Picture([photo["url"]], height=200))
            texts = Column(spacing=2)
            texts.add_widget(Text(photo.get("chat_title") or "Chat", bold=True))
            texts.add_widget(Text(when(photo.get("created_at")), size=13, color=MUTED))
            card.add_widget(beside(texts,
                                   IconButton("chats", "Chat", lambda p=photo: _app().go("chat", chat_id=p["chat_id"])),
                                   IconButton("delete", "Remove", lambda p=photo: self.remove(p), kind="danger_soft",
                                              width=72)))
            self.body.add_widget(card)

    def remove(self, photo: dict) -> None:
        dialog("Remove this photo?", "It is deleted for good. Its chat keeps what was read from it.",
               [("cancel", "Cancel"), ("remove", "Remove photo")],
               lambda _v: run(lambda: _app().api.remove_photo(photo["id"]), lambda _r: self.open()),
               danger=("remove",))


# --- Settings ------------------------------------------------------------------------------------------------------------
class SettingsScreen(Page):
    title = "Settings"

    def open(self, **_kwargs):
        self.load(_app().api.settings, self.show)

    def show(self, settings: dict) -> None:
        self.body.clear_widgets()
        links: list[str] = []
        made = f"BanknoteAI {__version__}  ·  An educational AI project by {link(AUTHOR, AUTHOR_URL, links)}"
        self.body.add_widget(Text(markup_text=made, links=links, size=13, color=MUTED))
        self.body.add_widget(Text("The answers are written by AI and can be wrong: check them before you rely on "
                                  "them.", size=13, color=MUTED))
        self.body.add_widget(Text("A change of AI model applies from your next message.", color=MUTED))
        models = settings.get("models") or {}
        card = Card()
        card.add_widget(Text("AI model", size=18, bold=True))
        card.add_widget(Text("The model that reads your messages and writes the answers. Limits and data rules are "
                             "the same for all.", size=13, color=MUTED))
        for choice in models.get("choices") or []:
            label = choice["label"] + ("  (default)" if choice["id"] == models.get("default") else "")
            card.add_widget(self.option(label, choice["id"] == models.get("chosen"), group="model",
                                        changed=lambda on, c=choice: on and self.choose_model(c["id"])))
        self.body.add_widget(card)
        if settings.get("photos"):
            card = Card()
            card.add_widget(Text("Photos", size=18, bold=True))
            card.add_widget(self.option("Save my photos", bool(settings.get("store_photos")),
                                        changed=self.store_photos))
            card.add_widget(Text("Off: the photos you send are used for the search only and then forgotten. On: they "
                                 "are also saved with the chat (reduced to at most 1280 pixels, without location or "
                                 "camera data), shown only to you, and deleted when you delete the chat. Applies to "
                                 "photos you send from now on.", size=13, color=MUTED))
            self.body.add_widget(card)
        zone = settings.get("timezone") or timezones.DEFAULT
        if zone != _app().storage.timezone:
            _app().storage.timezone = zone
        card = Card()
        card.add_widget(Text("Timezone", size=18, bold=True))
        card.add_widget(Text("The times in the app and on the website are shown in this timezone.", size=13,
                             color=MUTED))
        card.add_widget(AppButton(f"{icon('timezone', 20)}  {zone.replace('_', ' ')}", self.choose_timezone,
                                  kind="secondary", markup=True))
        self.body.add_widget(card)
        countries = settings.get("countries") or []
        if countries:
            code = settings.get("country") or "DE"
            name = next((c["name"] for c in countries if c["code"] == code), code)
            card = Card()
            card.add_widget(Text("Your country", size=18, bold=True))
            card.add_widget(Text("Shop offers (\"Where to buy\") are searched in this country, in the app and on the "
                                 "website. Only the item's value, currency, issuer, years and this country are "
                                 "searched; nothing about you. Your device's location is never used.", size=13,
                                 color=MUTED))
            card.add_widget(AppButton(name, lambda: self.choose_country(countries, code), kind="secondary"))
            self.body.add_widget(card)
        card = Card()
        card.add_widget(Text("Your account", size=18, bold=True))
        card.add_widget(Text("Clear all data in the account deletes all your chats, your Found list, your saved "
                             "photos, your usage records and your settings. You stay signed in.\nRemove my account "
                             "deletes all of that and your account (name and email), and signs you out.", size=13,
                             color=MUTED))
        card.add_widget(AppButton("Clear all data in the account", self.clear, kind="danger"))
        card.add_widget(AppButton("Remove my account", self.remove, kind="danger"))
        card.add_widget(AppButton("Sign out", self.sign_out, kind="secondary"))
        self.body.add_widget(card)
        links: list[str] = []
        self.body.add_widget(Text(markup_text=link("How the search works", SITE_URL + "/help", links), links=links,
                                  halign="center"))
        self.body.add_widget(legal_links())

    @staticmethod
    def option(label: str, active: bool, changed, group: str | None = None) -> BoxLayout:
        row = Row(height=44)
        box = CheckBox(active=active, group=group, size_hint_x=None, width=dp(40), color=GREEN)
        if group:
            box.allow_no_selection = False
        box.bind(active=lambda _w, on: changed(on))
        row.add_widget(box)
        text = Text(label)
        text.size_hint_y, text.valign = 1, "middle"
        row.add_widget(text)
        return row

    def choose_model(self, model_id: str) -> None:
        run(lambda: _app().api.choose_model(model_id), None, lambda e: (message(str(e)), self.open()))

    def store_photos(self, on: bool) -> None:
        run(lambda: _app().api.store_photos(on), None, lambda e: (message(str(e)), self.open()))

    def choose_country(self, countries: list[dict], current: str) -> None:
        """The country whose shops "Where to buy" searches: a tap saves one (on the server, for the website too)."""
        view = ModalView(size_hint=(.92, .8), auto_dismiss=True, background_color=(0, 0, 0, .45))
        card = Card(padding=14, spacing=8)
        card.size_hint_y = 1
        card.unbind(minimum_height=card.setter("height"))
        card.add_widget(Text("Your country", size=18, bold=True))
        scroll = ScrollView(do_scroll_x=False, bar_width=dp(4))
        results = Column(spacing=4)
        scroll.add_widget(results)
        card.add_widget(scroll)
        view.add_widget(card)

        def chosen(code: str) -> None:
            view.dismiss()
            run(lambda: _app().api.set_country(code), lambda _v: self.open(), lambda e: message(str(e)))

        for country in countries:
            results.add_widget(AppButton(country["name"], lambda c=country["code"]: chosen(c),
                                         kind="confirm" if country["code"] == current else "secondary", height=44))
        view.open()

    def choose_timezone(self) -> None:
        """A search box and the matching zones: a tap saves one (on the server, for the website too)."""
        view = ModalView(size_hint=(.92, .8), auto_dismiss=True, background_color=(0, 0, 0, .45))
        card = Card(padding=14, spacing=8)
        card.size_hint_y = 1
        card.unbind(minimum_height=card.setter("height"))
        card.add_widget(Text("Timezone", size=18, bold=True))
        search = TextInput(hint_text="Search, e.g. Berlin or New York", multiline=False, size_hint_y=None,
                           height=dp(44))
        card.add_widget(search)
        scroll = ScrollView(do_scroll_x=False, bar_width=dp(4))
        results = Column(spacing=4)
        scroll.add_widget(results)
        card.add_widget(scroll)
        view.add_widget(card)

        def chosen(zone: str) -> None:
            view.dismiss()

            def saved(value):
                _app().storage.timezone = value
                self.open()
            run(lambda: _app().api.set_timezone(zone), saved, lambda e: message(str(e)))

        current = _app().storage.timezone or timezones.DEFAULT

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
               lambda _v: run(_app().api.clear_account, self.cleared), danger=("clear",))

    def cleared(self, _result) -> None:
        """The account's data is gone: nothing of it stays on the screens or in memory (the sign-in stays)."""
        _app().new_session()
        message("All data in your account was cleared.", title="Done")
        self.open()

    def remove(self) -> None:
        def chosen(_value):
            _app().removing_account = True  # the server ends this sign-in: no "Please sign in again" for that

            def failed(error):
                _app().removing_account = False
                message(str(error))
            run(_app().api.remove_account, lambda _r: _app().signed_out(), failed)
        dialog("Remove your account?", "Your account and all its data are deleted for good, and you are signed out.",
               [("cancel", "Cancel"), ("remove", "Remove my account")], chosen, danger=("remove",))

    def sign_out(self) -> None:
        """Signed out on the phone at once (nothing of the account stays on the screen while the server is asked),
        then the token is ended on the server too."""
        token = _app().storage.get()
        _app().signed_out()
        run(lambda: _app().api.sign_out(token))

