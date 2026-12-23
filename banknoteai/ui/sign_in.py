"""The sign-in screen: the phone's Google account sheet, or a browser tab."""

from __future__ import annotations

from kivy.clock import mainthread
from kivy.metrics import dp
from kivy.uix.image import Image
from kivy.uix.textinput import TextInput

from banknoteai import android_bridge
from banknoteai.config import AUTHOR, AUTHOR_URL, GOOGLE_WEB_CLIENT_ID, PRIVACY_URL, TERMS_URL
from banknoteai.markup import escape, link
from banknoteai.pkce import challenge_of, new_verifier
from banknoteai.ui.background import run
from banknoteai.ui.page import Page, app, legal_links
from banknoteai.ui.widgets import MUTED, AppButton, Column, Text, dialog


EDUCATIONAL = ("BanknoteAI is a free, non-commercial, experimental project, developed as part of the AI Engineering "
               "programme at Turing College. You are talking to an artificial intelligence: its answers and "
               "identifications can be wrong, so check them before you rely on them.")


def byline(size: float = 13) -> Text:
    """"An educational AI project by Kostiantyn Lozhkin", the name linked to the author's site (as on the website)."""
    links: list[str] = []
    return Text(markup_text=f"An educational AI project by {link(AUTHOR, AUTHOR_URL, links)}", links=links,
                size=size, color=MUTED, halign="center")


class SignInScreen(Page):
    title = "BanknoteAI"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.status = Text("", color=MUTED)
        self.retry = Column()  # Try again, when the sign-in only lost its connection

    def open(self, **_kwargs):
        """As the website's home page: who made it and why, that it is AI, then the sign-in with what it accepts."""
        self.body.clear_widgets()
        emblem = Image(source=app().asset("emblem.png"), size_hint_y=None, height=dp(72))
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
            paste = TextInput(hint_text="banknoteai://signed-in?code=…", multiline=False, size_hint_y=None,
                              height=dp(44))
            self.body.add_widget(paste)
            self.body.add_widget(AppButton("Continue", lambda: app().received_link(paste.text),
                                           kind="secondary"))
        links: list[str] = []
        self.body.add_widget(Text(markup_text=f"By signing in, you accept the "
                                              f"{link('Terms of Service', TERMS_URL, links)}. How your data is handled "
                                              f"is explained in the {link('Privacy Policy', PRIVACY_URL, links)}.",
                                  links=links, size=13, halign="center"))
        self.body.add_widget(self.status)
        self.body.add_widget(self.retry)
        self.body.add_widget(legal_links())

    def show(self, text: str, again=None) -> None:
        """again: what Try again under the text does (without it: no such button)."""
        self.status.text = escape(text)
        self.retry.clear_widgets()
        if again is not None:
            self.retry.add_widget(AppButton("Try again", again, kind="secondary"))

    def reset(self) -> None:
        super().reset()
        self.show("")  # no "Signing in…" left from the last sign-in

    def sign_in(self) -> None:
        """The phone's Google account sheet (one tap); the browser tab where the phone has none."""
        if not android_bridge.google_sign_in_available():
            self.sign_in_in_browser()
            return
        self.show("Opening your Google accounts…")
        run(app().api.google_nonce,
            lambda nonce: android_bridge.google_id_token(GOOGLE_WEB_CLIENT_ID, nonce, self.account_chosen),
            lambda error: self.show(str(error)))

    @mainthread
    def account_chosen(self, id_token: str | None, why: str, detail: str = "") -> None:
        if id_token:
            self.show("Signing in…")
            run(lambda: app().api.google_sign_in(id_token), lambda _user: app().signed_in(),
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
        app().storage.verifier = verifier
        android_bridge.open_url(app().api.login_url(challenge_of(verifier)))
        self.show("Continue in the sign-in tab. You come back here after signing in.")
