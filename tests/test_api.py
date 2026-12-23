"""The website's calls, against a fake session: what is sent, and how answers and failures come back."""

import pytest
import requests

from banknoteai.api import Api, ApiError, SignedOut


class Response:
    def __init__(self, status=200, data=None, content=b"", content_type="application/json"):
        self.status_code, self._data, self.content = status, data, content
        self.headers = {"Content-Type": content_type}
        self.ok = status < 400

    def json(self):
        if self._data is None:
            raise ValueError("no json")
        return self._data


class Session:
    def __init__(self, *answers):
        self.answers, self.sent, self.headers = list(answers), [], {}

    def request(self, method, url, **kwargs):
        self.sent.append((method, url, kwargs))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)


class Tokens:
    def __init__(self, token="tok"):
        self.token = token

    def get(self):
        return self.token

    def set(self, token):
        self.token = token


def api(*answers, token="tok"):
    tokens = Tokens(token)
    return Api(tokens, site="https://example.test/", session=Session(*answers)), tokens


def test_sign_in_exchanges_the_code_without_a_token_and_keeps_the_new_one():
    client, tokens = api(Response(data={"token": "new", "user": {"name": "Ann", "email": "a@x"}}), token=None)
    assert client.login_url("ch") == "https://example.test/app/login?challenge=ch"
    assert client.exchange("code", "verifier") == {"name": "Ann", "email": "a@x"}
    method, url, kwargs = client.http.sent[0]
    assert (method, url) == ("POST", "https://example.test/api/app/token")
    assert kwargs["json"] == {"code": "code", "verifier": "verifier"} and "Authorization" not in kwargs["headers"]
    assert tokens.token == "new"


def test_one_tap_sign_in_asks_a_nonce_then_sends_googles_id_token_and_keeps_the_new_token():
    client, tokens = api(Response(data={"nonce": "n1"}),
                         Response(data={"token": "new", "user": {"name": "Ann", "email": "a@x"}}), token=None)
    assert client.google_nonce() == "n1"
    assert client.google_sign_in("id-token") == {"name": "Ann", "email": "a@x"}
    (m1, u1, k1), (m2, u2, k2) = client.http.sent
    assert (m1, u1, m2, u2) == ("POST", "https://example.test/api/app/google/nonce",
                                "POST", "https://example.test/api/app/google")
    assert k2["json"] == {"id_token": "id-token"} and "Authorization" not in k1["headers"] | k2["headers"]
    assert tokens.token == "new"


def test_a_refused_id_token_keeps_no_token():
    client, tokens = api(Response(400, {"error": "The Google sign-in has expired. Please try again."}), token=None)
    with pytest.raises(ApiError, match="expired"):
        client.google_sign_in("old")
    assert tokens.token is None


def test_calls_carry_the_token_and_never_follow_a_redirect():
    client, _ = api(Response(data={"chats": [{"id": "c1"}], "next": None}))
    assert client.chats() == {"chats": [{"id": "c1"}], "next": None}
    _, url, kwargs = client.http.sent[0]
    assert url == "https://example.test/api/chats" and kwargs["params"] is None
    assert kwargs["headers"] == {"Authorization": "Bearer tok"} and kwargs["allow_redirects"] is False


@pytest.mark.parametrize("answer", [Response(401, {"error": "Please sign in again."}), Response(302)])
def test_a_refused_token_is_forgotten(answer):
    client, tokens = api(answer)
    with pytest.raises(SignedOut) as refused:
        client.found()
    assert tokens.token is None and refused.value.by_server


def test_a_late_refusal_of_an_old_token_keeps_the_new_sign_in():
    """A request of the old account is refused after another sign-in replaced its token: the new one stays."""
    client, tokens = api(Response(401, {"error": "Please sign in again."}), token="old")
    send = client.http.request

    def answered_after_a_new_sign_in(*args, **kwargs):
        tokens.set("new")
        return send(*args, **kwargs)
    client.http.request = answered_after_a_new_sign_in
    with pytest.raises(SignedOut):
        client.found()
    assert client.http.sent[0][2]["headers"] == {"Authorization": "Bearer old"} and tokens.token == "new"


def test_without_a_token_nothing_is_sent():
    client, _ = api(token=None)
    with pytest.raises(SignedOut) as missing:
        client.settings()
    assert not missing.value.by_server
    assert client.http.sent == []


@pytest.mark.parametrize("answer, text", [
    (Response(409, {"error": "Please choose with the buttons first."}), "Please choose with the buttons first."),
    (Response(500, None), "The server ran into a problem. Please try again in a moment."),
    (Response(404, None), "This was not found. It may have been deleted."),
    (Response(429, None, content_type="text/html"), "Too many requests at once. Please wait a moment and try again."),
    (requests.Timeout(), "The server took too long to answer. Please try again."),
    (requests.ConnectionError(), "No connection to the server. Check the internet connection and try again."),
])
def test_failures_come_back_as_messages_to_show(answer, text):
    client, tokens = api(answer)
    with pytest.raises(ApiError, match=text.replace(".", r"\.")) as error:
        client.send("c1", "hello")
    assert not isinstance(error.value, SignedOut) and tokens.token == "tok"


def test_photos_go_as_multipart_jpegs_and_buttons_as_json():
    client, _ = api(Response(data={"messages": []}), Response(data={"messages": []}))
    client.submit_photos("c1", [b"one", b"two"])
    assert client.http.sent[0][2]["data"] is None  # no words: no field for them
    _, url, kwargs = client.http.sent[0]
    assert url.endswith("/api/chat/c1/photo")
    assert kwargs["files"] == [("photos", ("photo1.jpg", b"one", "image/jpeg")),
                               ("photos", ("photo2.jpg", b"two", "image/jpeg"))]
    client.mark_mine("c1", 2, 5)
    assert client.http.sent[1][2]["json"] == {"number": 2, "revision": 5}


def test_words_written_with_photos_go_in_the_same_request():
    client, _ = api(Response(data={"messages": []}))
    client.submit_photos("c1", [b"one"], "a red note")
    [(method, url, kwargs)] = client.http.sent
    assert (method, url) == ("POST", "https://example.test/api/chat/c1/photo")
    assert kwargs["data"] == {"text": "a red note"} and len(kwargs["files"]) == 1 and kwargs["json"] is None


def test_own_pictures_need_the_token_public_ones_do_not():
    client, _ = api(Response(content=b"jpeg", content_type="image/jpeg"),
                    Response(content=b"png", content_type="image/png"), Response(content=b"<html>",
                                                                               content_type="text/html"))
    assert client.image("/api/chat/c1/photos/p1") == b"jpeg"
    assert client.http.sent[0][1] == "https://example.test/api/chat/c1/photos/p1"
    assert client.http.sent[0][2]["headers"] == {"Authorization": "Bearer tok"}
    assert client.image("https://upload.wikimedia.org/x.png") == b"png"
    assert client.http.sent[1][2]["headers"] == {}
    with pytest.raises(ApiError):
        client.image("https://example.org/page")


def test_a_saved_photo_is_asked_for_with_the_token_and_a_refusal_is_told_apart():
    client, tokens = api(Response(status=404, content=b"<html>", content_type="text/html"),
                         Response(status=401, content=b"<html>", content_type="text/html"),
                         Response(status=401, data={"error": "Please sign in."}))
    with pytest.raises(ApiError) as gone:  # removed meanwhile (or another account's): not found, still signed in
        client.image("/api/chat/c1/photos/p9")
    assert gone.value.status == 404 and not isinstance(gone.value, SignedOut) and tokens.token == "tok"
    assert client.http.sent[0][2]["allow_redirects"] is False  # our own photo: never followed elsewhere
    with pytest.raises(ApiError) as public:  # a public picture's own refusal says nothing about our sign-in
        client.image("https://upload.wikimedia.org/x.jpg")
    assert not isinstance(public.value, SignedOut) and tokens.token == "tok"
    with pytest.raises(SignedOut) as refused:
        client.image("/api/chat/c1/photos/p1")
    assert refused.value.by_server and tokens.token is None


def test_signing_out_and_removing_the_account_forget_the_token():
    client, tokens = api(Response(data={"ok": True}))
    client.sign_out()
    assert tokens.token is None and client.http.sent[0][2]["headers"] == {"Authorization": "Bearer tok"}
    client, tokens = api(Response(data={"ok": True}), token=None)
    client.sign_out("tok")  # forgotten on the phone first: the server still ends the token it is given
    assert client.http.sent[0][1].endswith("/api/app/logout")
    assert client.http.sent[0][2]["headers"] == {"Authorization": "Bearer tok"}
    client, tokens = api(requests.ConnectionError())
    client.sign_out()  # offline: signed out here anyway
    assert tokens.token is None
    client, tokens = api(Response(data={"redirect": "/"}))
    client.remove_account()
    assert client.http.sent[0][2]["json"] == {"confirm": "remove"} and tokens.token is None


def test_lists_ask_for_one_page_with_their_query_parameters():
    client, _ = api(Response(data={"chats": [{"id": "c1"}], "next": "cursor-1"}),
                    Response(data={"chats": [{"id": "c2"}], "next": None}),
                    Response(data={"entries": [{"chat_id": "c1", "items": [], "total_items": 3}], "page": 2,
                                   "pages": 3, "per_page": 20, "total": 45}),
                    Response(data={"photos": [], "page": 1, "pages": 1, "per_page": 20, "total": 0}),
                    Response(data={"entries": [{"chat_id": "c1", "items": []}]}))
    assert client.chats(limit=10) == {"chats": [{"id": "c1"}], "next": "cursor-1"}
    assert client.chats(limit=10, before="cursor-1") == {"chats": [{"id": "c2"}], "next": None}
    found = client.found(2)
    assert (found["page"], found["pages"], found["total"]) == (2, 3, 45) and found["entries"][0]["total_items"] == 3
    assert client.photos(1)["photos"] == []
    everything = client.found()  # without a page: everything, as from a server without pages
    assert (everything["page"], everything["pages"], len(everything["entries"])) == (1, 1, 1)
    sent = [(url.removeprefix("https://example.test"), kwargs["params"]) for _m, url, kwargs in client.http.sent]
    assert sent == [("/api/chats", {"limit": 10}), ("/api/chats", {"limit": 10, "before": "cursor-1"}),
                    ("/api/found", {"page": 2}), ("/api/photos", {"page": 1}), ("/api/found", None)]


# --- Time limits, and what a failure says about the request ---------------------------------------------------------
def test_connecting_has_its_own_short_limit():
    from banknoteai import api as module

    client, _ = api(*[Response(data={"chats": []})] * 5)
    client.chats()
    client.send("c1", "a note")
    client.details("c1", 1, 1)
    client.pictures("c1", 1)
    client.submit_photos("c1", [b"x"])
    assert [k["timeout"] for _m, _u, k in client.http.sent] == [(10, 20), (10, 180), (10, 60), (10, 90), (30, 180)]
    assert module.QUICK[0] == module.TURN[0] == module.CONNECT


@pytest.mark.parametrize("answer, unsure", [
    (requests.ConnectTimeout(), False), (requests.ReadTimeout(), True), (requests.ConnectionError("reset"), True),
    (Response(502), True), (Response(504), True), (Response(200), True),  # an answer cut short
    (Response(500, {"error": "x"}), False), (Response(409, {"error": "x"}), False), (Response(429), False)])
def test_a_failure_says_whether_the_server_may_have_carried_the_request_out(answer, unsure):
    client, _ = api(answer)
    with pytest.raises(ApiError) as error:
        client.send("c1", "a note")
    assert error.value.unsure is unsure


def test_a_refused_connection_and_a_lost_answer_are_told_apart_on_a_real_socket():
    import socket
    import threading

    listening = socket.create_server(("127.0.0.1", 0))
    port = listening.getsockname()[1]

    def take_the_request_and_hang_up():
        connection, _ = listening.accept()
        connection.recv(65536)
        connection.close()
        listening.close()
    thread = threading.Thread(target=take_the_request_and_hang_up)
    thread.start()
    client = Api(Tokens(), site=f"http://127.0.0.1:{port}")
    with pytest.raises(ApiError) as lost:
        client.send("c1", "a note")
    thread.join()
    with pytest.raises(ApiError) as refused:
        client.send("c1", "a note")
    assert lost.value.unsure and not refused.value.unsure and "No connection" in str(refused.value)
