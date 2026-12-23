"""The website's /api/ calls (docs/mobile-app.md in the BanknoteAI repository). Synchronous: the screens run them in a
background thread (run() in banknoteai/ui/background.py)."""

from __future__ import annotations

import contextlib
from typing import Protocol

import requests
from urllib3.exceptions import NewConnectionError

from banknoteai.config import SITE_URL, USER_AGENT

# (seconds to connect, seconds to wait for the answer). The app's own limits: the server sets none for a request, and it
# finishes and keeps a chat turn even when the app no longer waits for it (ApiError.unsure).
CONNECT = 10
QUICK = (CONNECT, 20)  # reads and settings
CATALOG = (CONNECT, 60)  # one catalog request: a result's details, its printing figures
PICTURES = (CONNECT, 90)  # the search for a list's pictures
TURN = (CONNECT, 180)  # a chat turn: the assistant's answer
UPLOAD = (30, 180)  # a turn with photos: urllib3 also applies the first value while the request is being sent

# Refusals the server answers in its own words (JSON "error"): 400 a wrong request, 409 a step that no longer fits
# (an older list, other answers still running, today's AI limit). Shown as they are, not as a failure.
REFUSALS = (400, 409, 413, 429)
MESSAGES = {404: "This was not found. It may have been deleted.",
            413: "The photos are too large.",
            429: "Too many requests at once. Please wait a moment and try again.",
            502: "The assistant is not available right now. Please try again in a moment.",
            503: "The assistant is not available right now.",
            504: "The server took too long to answer. Please try again."}
NO_CONNECTION = "No connection to the server. Check the internet connection and try again."
TOO_SLOW = "The server took too long to answer. Please try again."


class ApiError(Exception):
    """A refusal or failure, with the message to show (the server's own words when it gave some). unsure: the request
    may have reached the server and been carried out, only its answer was lost."""

    def __init__(self, message: str, status: int = 0, unsure: bool = False):
        super().__init__(message)
        self.status, self.unsure = status, unsure


class SignedOut(ApiError):
    """The token is missing, expired or revoked: the app shows the sign-in screen. by_server: the server refused it
    (expired or revoked), not just none kept here."""

    def __init__(self, message: str, status: int = 401, by_server: bool = False):
        super().__init__(message, status)
        self.by_server = by_server


class TokenStore(Protocol):
    """Where the token is kept between runs (banknoteai/storage.py on the phone; a dict in the tests)."""

    def get(self) -> str | None: ...

    def set(self, token: str | None) -> None: ...


class Api:
    def __init__(self, tokens: TokenStore, site: str = SITE_URL, session: requests.Session | None = None):
        self.site = site.rstrip("/")
        self.tokens = tokens
        self.http = session or requests.Session()
        self.http.headers["User-Agent"] = USER_AGENT

    # --- Sign-in ---------------------------------------------------------------------------------------------------
    def login_url(self, challenge: str) -> str:
        return f"{self.site}/app/login?challenge={challenge}"

    def exchange(self, code: str, verifier: str) -> dict:
        """The one-time code from the browser and this app's verifier → the app token (kept) and the account."""
        data = self._send("POST", "/api/app/token", json={"code": code, "verifier": verifier}, auth=False)
        self.tokens.set(data["token"])
        return data["user"]

    def google_nonce(self) -> str:
        """A single-use nonce for the phone's Google account sheet."""
        return self._send("POST", "/api/app/google/nonce", auth=False)["nonce"]

    def google_sign_in(self, id_token: str) -> dict:
        """Google's ID token from the account sheet → the app token (kept) and the account."""
        data = self._send("POST", "/api/app/google", json={"id_token": id_token}, auth=False)
        self.tokens.set(data["token"])
        return data["user"]

    def me(self) -> dict:
        """The account of the token. No screen needs it; the website's tests expect the call to be there."""
        return self._send("GET", "/api/app/me")["user"]

    def sign_out(self, token: str | None = None) -> None:
        """Forgets the token here and ends it on the server (offline it simply expires there). token: the one to end
        when the app already forgot it (it signs out on the screen at once, then tells the server)."""
        token = token or self.tokens.get()
        self._forget(token)
        if not token:
            return
        with contextlib.suppress(ApiError):  # signed out here anyway
            self._send("POST", "/api/app/logout", token=token)

    # --- Reads -----------------------------------------------------------------------------------------------------
    def chats(self, limit: int | None = None, before: str | None = None) -> dict:
        """{"chats": [...], "next": cursor or None}, the last active first. limit: at most this many (1-50; without
        it, all of them); before: the "next" of the previous page."""
        params = {k: v for k, v in (("limit", limit), ("before", before)) if v is not None}
        data = self._send("GET", "/api/chats", params=params or None)
        return {"chats": data.get("chats") or [], "next": data.get("next") or None}

    def new_chat(self) -> str:
        return self._send("POST", "/api/chats/new")["id"]

    def chat(self, chat_id: str) -> dict:
        return self._send("GET", f"/api/chat/{chat_id}")

    def found(self, page: int | None = None) -> dict:
        """One page of Found (20 items; page 1 first): {"entries", "page", "pages", "per_page", "total"}. A page past
        the end comes back as the last one ("page" says which). Without page: everything as one page."""
        return _paged(self._send("GET", "/api/found", params=None if page is None else {"page": page}), "entries")

    def photos(self, page: int | None = None) -> dict:
        """One page of My photos (20; page 1 first): {"photos", "page", "pages", "per_page", "total"}; each photo has
        "thumb_url" (at most 320 pixels on its longest side) for the list and "url" (the saved photo)."""
        return _paged(self._send("GET", "/api/photos", params=None if page is None else {"page": page}), "photos")

    def settings(self) -> dict:
        return self._send("GET", "/api/settings")

    def progress(self, chat_id: str) -> dict:
        return self._send("GET", f"/api/chat/{chat_id}/progress")

    def image(self, path_or_url: str) -> bytes:
        """A picture: our own (a saved photo, with the token) or a public one (Wikimedia Commons, the catalog). Our own
        is only ever asked for at the site's /api/ path; a refused token signs out as any other call does."""
        own = path_or_url.startswith("/")
        url = self.site + path_or_url if own else path_or_url
        headers = self._auth() if own else {}
        try:
            response = self.http.get(url, headers=headers, timeout=QUICK, allow_redirects=not own)
        except requests.RequestException as error:
            raise ApiError("The picture could not be loaded.") from error
        if own and response.status_code in (301, 302, 303, 401):
            self._forget(headers["Authorization"][len("Bearer "):])
            raise SignedOut("Please sign in again.", 401, by_server=True)
        if response.status_code != 200 or not response.headers.get("Content-Type", "").startswith("image/"):
            raise ApiError("The picture could not be loaded.", response.status_code)
        return response.content

    # --- A chat's buttons and messages (each returns the server's reply: new messages, phase, ...) -------------------
    def send(self, chat_id: str, text: str) -> dict:
        return self._turn(chat_id, "messages", {"text": text})

    def choose_kind(self, chat_id: str, kind: str, wants: dict | None = None) -> dict:
        """Banknote or coin, with the choices ticked above the buttons ({"history": bool, "buy": bool})."""
        return self._turn(chat_id, "kind", {"kind": kind} | ({"wants": wants} if wants is not None else {}))

    def choose_method(self, chat_id: str, method: str) -> dict:
        """The step older versions of the app ask for. No screen needs it any more (submit_photos, send); the website
        keeps it, and its tests expect the call to be there."""
        return self._turn(chat_id, "method", {"method": method})

    def choose_period(self, chat_id: str, period: str) -> dict:
        return self._turn(chat_id, "period", {"period": period})

    def mark_mine(self, chat_id: str, number: int, revision) -> dict:
        return self._turn(chat_id, "mine", {"number": number, "revision": revision})

    def not_mine(self, chat_id: str, number: int, revision) -> dict:
        return self._turn(chat_id, "not-mine", {"number": number, "revision": revision})

    def show_held(self, chat_id: str) -> dict:
        """"Continue without another photo" / "Skip this question and show results": the results kept while the
        assistant's question is open (no new search)."""
        return self._turn(chat_id, "show-held", {})

    def verify(self, chat_id: str, number: int, revision) -> dict:
        return self._turn(chat_id, "verify", {"number": number, "revision": revision})

    def more_search(self, chat_id: str, revision=None) -> dict:
        return self._turn(chat_id, "more", {} if revision is None else {"revision": revision})

    def submit_photos(self, chat_id: str, photos: list[bytes], text: str = "") -> dict:
        """One or two photos, and what the customer wrote with them. The server keeps two messages then: what it read
        from the photos ("user_text"), and the text."""
        files = [("photos", (f"photo{i + 1}.jpg", data, "image/jpeg")) for i, data in enumerate(photos)]
        return self._send("POST", f"/api/chat/{chat_id}/photo", files=files, data={"text": text} if text else None,
                          timeout=UPLOAD)

    def details(self, chat_id: str, number: int, revision) -> dict:
        return self._send("POST", f"/api/chat/{chat_id}/details", json={"number": number, "revision": revision},
                          timeout=CATALOG)

    def item_history(self, chat_id: str, number: int, revision) -> dict:
        """"History" under a result: the assistant decides how to answer (a chat turn)."""
        return self._turn(chat_id, "history", {"number": number, "revision": revision})

    def where_to_buy(self, chat_id: str, number: int, revision) -> dict:
        """"Where to buy" under a result: the assistant searches shops in the profile country (a chat turn)."""
        return self._turn(chat_id, "offers", {"number": number, "revision": revision})

    def figures(self, chat_id: str, number: int, revision) -> dict:
        return self._send("POST", f"/api/chat/{chat_id}/figures", json={"number": number, "revision": revision},
                          timeout=CATALOG)

    def pictures(self, chat_id: str, revision) -> dict:
        return self._send("POST", f"/api/chat/{chat_id}/pictures", json={"revision": revision}, timeout=PICTURES)

    def delete_chat(self, chat_id: str, keep_found: bool) -> None:
        self._send("POST", f"/api/chat/{chat_id}/delete", json={"keep_found": keep_found})

    # --- Found, photos, settings, account -------------------------------------------------------------------------
    def remove_from_found(self, chat_id: str, numista_id: str = "", item_id: str = "") -> None:
        self._send("POST", "/api/found/remove", json={"chat_id": chat_id, "numista_id": numista_id,
                                                      "item_id": item_id})

    def remove_photo(self, photo_id: str) -> int:
        return self._send("POST", f"/api/photos/{photo_id}/remove", json={})["left"]

    def choose_model(self, model_id: str) -> dict:
        return self._send("POST", "/api/settings/model", json={"model": model_id})

    def store_photos(self, on: bool) -> bool:
        return self._send("POST", "/api/settings/photos", json={"store": on})["store_photos"]

    def set_timezone(self, zone: str) -> str:
        return self._send("POST", "/api/settings/timezone", json={"timezone": zone})["timezone"]

    def set_country(self, code: str) -> str:
        """The profile country (shared with the website): where shop offers are searched."""
        return self._send("POST", "/api/settings/country", json={"country": code})["country"]

    def clear_account(self) -> None:
        self._send("POST", "/api/account/clear", json={"confirm": "clear"})

    def remove_account(self) -> None:
        self._send("POST", "/api/account/remove", json={"confirm": "remove"})
        self.tokens.set(None)

    # --- Plumbing --------------------------------------------------------------------------------------------------
    def _turn(self, chat_id: str, action: str, body: dict) -> dict:
        return self._send("POST", f"/api/chat/{chat_id}/{action}", json=body, timeout=TURN)

    def _auth(self, token: str | None = None) -> dict:
        token = token or self.tokens.get()
        if not token:
            raise SignedOut("Please sign in.", 401)
        return {"Authorization": f"Bearer {token}"}

    def _forget(self, token: str | None) -> None:
        """A refused token is forgotten, unless another sign-in has replaced it meanwhile (a late answer to an old
        account's request must not sign out the new one)."""
        if token and self.tokens.get() == token:
            self.tokens.set(None)

    def _send(self, method: str, path: str, *, json=None, files=None, data=None, params=None,
              auth: bool = True, timeout: tuple[int, int] = QUICK, token: str | None = None):
        headers = self._auth(token) if auth else {}
        sent_token = headers.get("Authorization", "")[len("Bearer "):] or None
        try:
            response = self.http.request(method, self.site + path, params=params, json=json, files=files,
                                         data=data, headers=headers, timeout=timeout, allow_redirects=False)
        except requests.RequestException as error:
            if _never_sent(error):
                raise ApiError(NO_CONNECTION) from error
            raise ApiError(TOO_SLOW if isinstance(error, requests.Timeout) else NO_CONNECTION, unsure=True) from error
        if response.status_code == 401 or (auth and response.status_code in (301, 302, 303)):
            self._forget(sent_token)
            raise SignedOut("Please sign in again.", 401, by_server=True)
        return _content(response)


def _content(response: requests.Response) -> dict:
    """The answer's JSON object, or the refusal or failure it stands for."""
    try:
        data = response.json()
    except ValueError:
        data = None
    if response.ok and isinstance(data, dict):
        return data
    message = data.get("error") if isinstance(data, dict) else None
    if not message:  # the web server's own pages (nginx: 413, 429, 502, 504) have no JSON
        message = MESSAGES.get(response.status_code, "The server ran into a problem. Please try again in a moment.")
    # A gateway's error or an answer cut short says nothing about what the server did.
    raise ApiError(message, response.status_code, unsure=response.ok or response.status_code in (502, 503, 504))


def _never_sent(error: requests.RequestException) -> bool:
    """Whether the connection was never made (offline, no address, no answer to the connection attempt): the server
    then cannot have the request."""
    reason = getattr(error.args[0], "reason", None) if error.args else None
    return isinstance(error, requests.ConnectTimeout) or isinstance(reason, NewConnectionError)


def _paged(data: dict, key: str) -> dict:
    """A page as the screens use it: the list under key, and page/pages (1 of 1 from a server without pages)."""
    rows = data.get(key) or []
    page = max(int(data.get("page") or 1), 1)
    return {key: rows, "page": page, "pages": max(int(data.get("pages") or 1), page),
            "per_page": data.get("per_page") or len(rows), "total": data.get("total", len(rows))}
