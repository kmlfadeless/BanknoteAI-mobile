"""The parts without Kivy: the sign-in link, the message markup, what a phase shows, photos, the token file."""

import io

import pytest
from PIL import Image

from banknoteai import chatlogic, markup, photos, pkce, timezones
from banknoteai.storage import Storage


def test_the_challenge_is_the_s256_of_the_verifier_and_matches_the_servers_rules():
    import re

    verifier = pkce.new_verifier()
    assert re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier)
    challenge = pkce.challenge_of(verifier)
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge) and challenge != pkce.challenge_of(pkce.new_verifier())
    # RFC 7636, appendix B
    assert pkce.challenge_of("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") == \
        "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


@pytest.mark.parametrize("link, code", [
    ("banknoteai://signed-in?code=abc_-1", "abc_-1"),
    ("  banknoteai://signed-in?code=abc  ", "abc"),
    ("banknoteai://signed-in?code=", None),
    ("banknoteai://signed-in?code=a&code=b", None),
    ("banknoteai://other?code=abc", None),
    ("https://banknote.lozhkin.dev/?code=abc", None),
    ("", None),
])
def test_only_the_sign_in_link_gives_a_code(link, code):
    assert pkce.code_from_link(link) == code


def test_markup_shows_bold_and_https_links_and_nothing_else_as_markup():
    text, links = markup.to_markup("**Hi** [b]x[/b] & [Numista](https://en.numista.com/1) [bad](http://x)")
    assert text.startswith("[b]Hi[/b] &bl;b&br;x&bl;/b&br; &amp; [ref=0]")
    assert links == ["https://en.numista.com/1"] and "http://x" not in "".join(links)
    assert "&bl;bad&br;(http://x)" in text
    bold_link, links = markup.to_markup("**[A](https://a.example)**")
    assert bold_link.startswith("[b][ref=0]") and links == ["https://a.example"]


def test_what_each_phase_shows():
    kind = chatlogic.controls("choose_kind", False)
    assert kind.kind and not kind.composer
    method = chatlogic.controls("choose_method", False)
    assert method.method and not method.composer
    assert chatlogic.controls("describe", True).method and not chatlogic.controls("describe", False).method
    period = chatlogic.controls("choose_era", False)
    assert period.period and period.composer and period.composer_enabled
    photo = chatlogic.controls("await_photos", False)
    assert photo.photo_panel and photo.composer and not photo.composer_enabled
    listed = {"picker": {"items": []}}
    assert chatlogic.active_picker(listed, "results") and not chatlogic.active_picker(listed, "describe")
    assert chatlogic.last_list_index([{"picker": 1}, {"text": "x"}, {"card": 1}, {"text": "y"}]) == 2
    assert chatlogic.last_list_index([{"text": "x"}]) == -1


def test_usage_and_labels_as_on_the_website():
    assert chatlogic.usage_line({"model_calls": 2, "tokens_in": 1000, "tokens_out": 234, "cost_usd": 0.0012,
                                 "cost_source": "provider", "cost_complete": True, "catalog_requests": 1}) == \
        "2 AI calls · 1,234 tokens · $0.0012 · 1 catalog request"
    assert chatlogic.usage_line({"model_calls": 1, "cost_usd": 0.5}) == "1 AI call · about $0.5000"
    assert chatlogic.usage_line({"model_calls": 1}) == "1 AI call · price unknown"
    assert chatlogic.usage_line(None) == ""
    assert chatlogic.mine_text({}, 2, "coin") == ("Number 2 is my coin", False)
    assert chatlogic.mine_text({"mine_label": "Save to Found"}, 2, "coin") == ("Save number 2 to Found", True)
    assert chatlogic.found_tag({"kind": "coin", "items": [1, 2]}) == "2 coins"
    assert chatlogic.found_tag({"kind": "coin", "items": [1], "total_items": 3}) == "3 coins"  # on other pages too
    assert chatlogic.found_tag({"kind": "banknote", "items": [1], "total_items": 1}) == "banknote"
    assert [v for v, _ in chatlogic.delete_choices(0)] == ["cancel", "all"]
    assert [v for v, _ in chatlogic.delete_choices(3)] == ["cancel", "all", "keep"]


def test_send_says_how_many_photos_it_sends():
    assert [chatlogic.send_label(n) for n in (0, 1, 2)] == ["Send photo", "Send photo", "Send 2 photos"]


def test_the_next_chats_are_asked_for_near_the_end_of_the_list():
    assert chatlogic.near_end(0, 2000, 800, 240)  # at the end
    assert chatlogic.near_end(.1, 2000, 800, 240)  # 120 pixels before it
    assert not chatlogic.near_end(.5, 2000, 800, 240)
    assert not chatlogic.near_end(0, 600, 800, 240)  # shorter than the window: Load more does it


def _photo(fmt="JPEG", size=(3000, 1000), exif_rotation=None):
    image = Image.new("RGB", size, (200, 30, 30))
    out = io.BytesIO()
    if exif_rotation:
        exif = Image.Exif()
        exif[0x0112] = exif_rotation  # orientation
        exif[0x8825] = {2: (48, 8, 0)}  # GPS
        image.save(out, fmt, exif=exif)
    else:
        image.save(out, fmt)
    return out.getvalue()


def test_photos_are_shrunk_turned_upright_and_sent_without_exif():
    ready = Image.open(io.BytesIO(photos.prepare(_photo(exif_rotation=6))))
    assert ready.format == "JPEG" and ready.size == (683, 2048)  # turned by 90 degrees, at most 2048 pixels
    assert not ready.getexif()
    assert Image.open(io.BytesIO(photos.prepare(_photo("PNG", (800, 600))))).size == (800, 600)


@pytest.mark.parametrize("data", [b"", b"not a picture", _photo("GIF", (10, 10))])
def test_other_files_are_refused(data):
    with pytest.raises(photos.PhotoProblem):
        photos.prepare(data)


def test_the_token_and_verifier_are_kept_in_one_private_file(tmp_path):
    storage = Storage(str(tmp_path))
    assert storage.get() is None and storage.verifier is None
    storage.set("t1")
    storage.verifier = "v1"
    again = Storage(str(tmp_path))
    assert again.get() == "t1" and again.verifier == "v1"
    again.set(None)
    assert Storage(str(tmp_path)).get() is None and Storage(str(tmp_path)).verifier == "v1"


def test_times_in_the_customers_timezone_berlin_by_default():
    assert timezones.show("2026-12-19T18:05:00+00:00", None) == "19 Dec 2026, 19:05 CET"
    assert timezones.show("2026-07-01T08:50:00+00:00", "Europe/Berlin") == "01 Jul 2026, 10:50 CEST"
    assert timezones.show("2026-12-19T18:05:00+00:00", "Asia/Tokyo") == "20 Dec 2026, 03:05 JST"
    assert timezones.show("2026-12-19T18:05:00+00:00", "Not/AZone") == "19 Dec 2026, 18:05 UTC"
    assert timezones.show(None, "UTC") == "" and timezones.show("yesterday", "UTC") == ""
    assert timezones.matching("new york") == ["America/New_York"] and timezones.matching("berlin") == ["Europe/Berlin"]
    assert timezones.names()[0] == "UTC" and "US/Eastern" not in timezones.names()


def test_the_timezone_is_kept_with_the_account(tmp_path):
    storage = Storage(str(tmp_path))
    storage.set("token")
    storage.timezone = "Asia/Tokyo"
    assert Storage(str(tmp_path)).timezone == "Asia/Tokyo"
    storage.timezone = None
    assert storage.timezone is None and storage.get() == "token"


def test_after_android_closed_the_app_only_its_own_camera_entries_and_copies_are_deleted(tmp_path):
    """The camera's gallery entry is noted before the camera opens; at the next start exactly the noted entries
    (address and name) and the app's own half-read copies go. Nothing else: no gallery photo, no other file."""
    pytest.importorskip("kivy")
    import os

    from banknoteai import android_bridge as bridge

    files, cache = tmp_path / "files", tmp_path / "cache"
    files.mkdir()
    cache.mkdir()
    bridge.remember_camera_entry(str(files), "content://media/external/images/media/41", "banknoteai-1.jpg")
    bridge.remember_camera_entry(str(files), "content://media/external/images/media/42", "banknoteai-2.jpg")
    bridge.forget_camera_entry(str(files), "content://media/external/images/media/42")  # read and deleted as usual
    for name in ("photo-123.tmp", "photo-x.tmp", "IMG_0001.jpg", "account.json"):
        (cache / name).write_bytes(b"x")
    deleted = []
    bridge.clean_leftovers(str(files), str(cache), lambda uri, name: deleted.append((uri, name)))
    assert deleted == [("content://media/external/images/media/41", "banknoteai-1.jpg")]
    assert sorted(os.listdir(cache)) == ["IMG_0001.jpg", "account.json", "photo-x.tmp"]
    assert bridge.camera_entries(str(files)) == []

    def refused(_uri, _name):
        raise RuntimeError("not now")
    bridge.remember_camera_entry(str(files), "content://media/external/images/media/43", "banknoteai-3.jpg")
    bridge.clean_leftovers(str(files), str(cache), refused)  # kept, to be tried again at the next start
    assert [e["name"] for e in bridge.camera_entries(str(files))] == ["banknoteai-3.jpg"]
