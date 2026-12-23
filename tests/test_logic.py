"""The parts without Kivy: the sign-in link, the message markup, what a phase shows, photos, the token file."""

import contextlib
import io
import resource
import struct
import time
import zlib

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
    kind = chatlogic.controls("choose_kind", False, True)
    assert kind.kind and not kind.composer and not kind.photos
    period = chatlogic.controls("choose_era", False, True)
    assert period.period and period.composer and not period.photos
    for phase, offered, compact in (("describe", True, False), ("describe", False, True),
                                    ("await_photos", False, False), ("choose_method", False, False)):
        item = chatlogic.controls(phase, offered, True)
        assert item.photos and item.composer and item.compact is compact and not item.kind
        assert not chatlogic.controls(phase, offered, False).photos  # no photos on this server: words only
    assert not chatlogic.controls("results", False, True).photos and chatlogic.controls("results", False, True).composer
    hints = [chatlogic.text_hint(chatlogic.controls("describe", *switches))
             for switches in ((True, True), (False, True), (True, False))]
    assert hints == ["Add photos above, describe it here, or both…", "Answer here, or add photos above…",
                     "Describe the banknote or coin…"]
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
    assert [chatlogic.send_label(n, "") for n in (0, 1, 2)] == ["Send", "Send photo", "Send 2 photos"]
    assert [chatlogic.send_label(n, "a red note") for n in (0, 1, 2)] == ["Send"] * 3
    assert chatlogic.send_label(1, "  \n") == "Send photo"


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


def _corners(data):
    """The colour of each corner: top left, top right, bottom left, bottom right."""
    image = Image.open(io.BytesIO(data)).convert("RGB")
    w, h = image.size
    names = {(255, 0, 0): "red", (0, 255, 0): "green", (0, 0, 255): "blue", (255, 255, 255): "white"}

    def name(x, y):
        pixel = image.getpixel((x, y))
        return min(names.items(), key=lambda n: sum(abs(a - b) for a, b in zip(n[0], pixel)))[1]
    return [name(w // 8, h // 8), name(w * 7 // 8, h // 8), name(w // 8, h * 7 // 8), name(w * 7 // 8, h * 7 // 8)]


def _four_colours(size, fmt="JPEG", **save):
    image = Image.new("RGB", size, "white")
    half = (size[0] // 2, size[1] // 2)
    for colour, at in (("red", (0, 0)), ("lime", (half[0], 0)), ("blue", (0, half[1]))):
        image.paste(colour, (*at, at[0] + half[0], at[1] + half[1]))
    out = io.BytesIO()
    image.save(out, fmt, **save)
    return out.getvalue()


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
@pytest.mark.parametrize("orientation, corners", [
    (1, "red green blue white"), (2, "green red white blue"), (3, "white blue green red"),
    (4, "blue white red green"), (5, "red blue green white"), (6, "blue red white green"),
    (7, "white green blue red"), (8, "green white red blue")])
def test_every_orientation_is_turned_upright_after_the_photo_was_shrunk(fmt, orientation, corners):
    exif = Image.Exif()
    exif[0x0112] = orientation
    ready = photos.prepare(_four_colours((4400, 2200), fmt, exif=exif))
    assert _corners(ready) == corners.split()
    assert Image.open(io.BytesIO(ready)).size == ((2048, 1024) if orientation < 5 else (1024, 2048))


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_nothing_of_the_original_but_the_picture_is_sent(fmt):
    from PIL import PngImagePlugin

    exif = Image.Exif()
    exif[0x010F], exif[0x0112], exif[0x8825] = "SECRETCAMERA", 6, {2: (48.0, 8.0, 0.0)}  # maker, orientation, GPS
    extra = {"JPEG": {"comment": b"SECRETCOMMENT", "xmp": b"<x>SECRETXMP</x>", "icc_profile": b"SECRETICC" * 20},
             "WEBP": {"xmp": b"<x>SECRETXMP</x>", "icc_profile": b"SECRETICC" * 20}, "PNG": {}}[fmt]
    if fmt == "PNG":
        extra["pnginfo"] = PngImagePlugin.PngInfo()
        extra["pnginfo"].add_text("Comment", "SECRETCOMMENT")
        extra["pnginfo"].add_itxt("XML:com.adobe.xmp", "<x>SECRETXMP</x>")
    original = _four_colours((600, 400), fmt, exif=exif, **extra)
    assert b"SECRET" in original
    ready = photos.prepare(original)
    assert b"SECRET" not in ready and b"Exif" not in ready and b"adobe" not in ready
    kinds = set()
    at = 2
    while ready[at + 1] != 0xDA:  # every segment before the picture itself
        kinds.add(ready[at + 1])
        at += 2 + int.from_bytes(ready[at + 2:at + 4], "big")
    assert 0xFE not in kinds and not kinds & set(range(0xE1, 0xF0))  # no comment, no APP1-APP15
    assert _corners(ready) == ["blue", "red", "white", "green"]


def test_a_200_megapixel_jpeg_is_decoded_small(monkeypatch):
    from PIL import ImageFile

    out = io.BytesIO()
    Image.new("L", (16320, 12240), 90).save(out, "JPEG", quality=30)
    decoded = []
    load = ImageFile.ImageFile.load

    def noted(self):
        if self.tile:
            decoded.append(self.size)
        return load(self)
    monkeypatch.setattr(ImageFile.ImageFile, "load", noted)
    limit = Image.MAX_IMAGE_PIXELS
    ready = Image.open(io.BytesIO(photos.prepare(out.getvalue())))
    assert ready.size == (2048, 1536) and decoded[0] == (4080, 3060)
    assert limit == Image.MAX_IMAGE_PIXELS  # Pillow's own protection stays as it was


@pytest.mark.parametrize("fmt, save", [("JPEG", {}), ("JPEG", {"progressive": True}), ("PNG", {}), ("WEBP", {})])
def test_a_photo_over_the_limit_is_refused_in_plain_words_before_it_is_decoded(monkeypatch, fmt, save):
    monkeypatch.setattr(photos, "MAX_WHOLE_PIXELS", 999 if fmt != "WEBP" else 10 ** 6)
    monkeypatch.setattr(photos, "MAX_WEBP_PIXELS", 999)
    monkeypatch.setattr(photos, "MAX_JPEG_PIXELS", 999 if not save else 10 ** 6)
    monkeypatch.setattr(photos, "_shrunk_upright", lambda _image: pytest.fail("decoded"))
    with pytest.raises(photos.PhotoProblem, match=r"^This photo is too large to open"):
        photos.prepare(_four_colours((100, 100), fmt, **save))


def png_chunk(kind, content):
    return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))


def test_an_animated_png_with_a_huge_canvas_takes_no_memory():
    """CVE-2026-112399 (Pillow before 13.0.0): the whole canvas was allocated before its size was checked."""
    side = 13_000  # 169 megapixels: 676 MB
    header = png_chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 6, 0, 0, 0))
    first = struct.pack(">IIIIIHHBB", 0, 1, 1, 0, 0, 1, 1, 2, 0)  # a frame of one pixel; then back to what was before
    data = (b"\x89PNG\r\n\x1a\n" + header + png_chunk(b"acTL", struct.pack(">II", 2, 0)) + png_chunk(b"fcTL", first)
            + png_chunk(b"IDAT", zlib.compress(bytes(5))) + png_chunk(b"IEND", b""))
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    with pytest.raises(photos.PhotoProblem, match="too large"):
        photos.prepare(data)
    assert resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before < 100_000  # KB


def test_repeated_exif_headers_in_a_png_take_no_time():
    """CVE-2026-96643 (Pillow before 13.0.0): each header copied all the rest again."""
    plain = io.BytesIO()
    Image.new("RGB", (4, 4)).save(plain, "PNG")
    data = plain.getvalue()
    end = data.index(b"IDAT") - 4
    started = time.process_time()
    with contextlib.suppress(photos.PhotoProblem):  # refused or not, but at once
        photos.prepare(data[:end] + png_chunk(b"eXIf", b"Exif\x00\x00" * 200_000) + data[end:])
    assert time.process_time() - started < 2


def test_where_pillow_has_no_webp_as_in_the_apk_the_message_does_not_offer_it(monkeypatch):
    from PIL import WebPImagePlugin, features

    webp = _four_colours((80, 60), "WEBP")
    assert photos.prepare(webp) and "WebP" in photos.wrong_format()
    monkeypatch.setattr(WebPImagePlugin, "SUPPORTED", False)
    monkeypatch.setattr(features, "check", lambda name: name != "webp")
    with pytest.raises(photos.PhotoProblem, match=r"^Please choose JPEG or PNG photos.$"):
        photos.prepare(webp)


def test_what_goes_wrong_inside_pillow_is_never_shown(monkeypatch):
    def png_of(width, height):  # only a header: enough for Pillow's own limit
        import struct
        import zlib

        head = b"IHDR" + struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
        return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + head + struct.pack(">I", zlib.crc32(head))
    whole = _four_colours((800, 600))
    for data in (png_of(30000, 30000), whole[:len(whole) // 2], whole[:30], _four_colours((800, 600), "PNG")[:200]):
        with pytest.raises(photos.PhotoProblem) as problem:
            photos.prepare(data)
        assert str(problem.value) in (photos.TOO_LARGE, photos.wrong_format(),
                                      "This photo could not be read. Please choose another one.")
    monkeypatch.setattr(photos, "_shrunk_upright", lambda _image: 1 / 0)
    with pytest.raises(photos.PhotoProblem, match="could not be read"):
        photos.prepare(whole)


def test_photos_are_read_on_a_thread_of_their_own():
    """Android hands a chosen photo over on its main thread: reading it there (from the cloud) would freeze it."""
    pytest.importorskip("kivy")
    import queue
    import threading

    from banknoteai import android_bridge as bridge

    results, started = queue.Queue(), threading.Event()

    def done(photos_, problem):
        results.put((photos_, problem, threading.current_thread()))

    def too_large():
        raise photos.PhotoProblem(photos.TOO_LARGE)

    def broken():
        raise RuntimeError("java.io.FileNotFoundException: content://secret")
    bridge.read_in_background(lambda: [b"1"], done, started.set, "At most two photos: the first two are used.")
    assert started.is_set()  # said at once: nothing is sent without the photo meanwhile
    read, problem, thread = results.get(timeout=5)
    assert read == [b"1"] and problem.startswith("At most two") and thread is not threading.current_thread()
    bridge.read_in_background(too_large, done, started.set)
    assert results.get(timeout=5)[:2] == ([], photos.TOO_LARGE)
    bridge.read_in_background(broken, done, started.set)
    assert results.get(timeout=5)[:2] == ([], "The photo could not be read.")


@pytest.mark.parametrize("limit", [1, 2])
def test_the_photo_picker_gets_its_limit_as_an_int(monkeypatch, limit):
    """putExtra(name, 2) passed a Java short: Android's picker found no valid limit and closed at once."""
    from unittest.mock import MagicMock

    from banknoteai import android_bridge as bridge

    android = {name: MagicMock() for name in ("Intent", "Bundle", "MediaStore", "PythonActivity", "Build")}
    android["Build"].SDK_INT = 35
    for name, java_class in android.items():
        monkeypatch.setattr(bridge, name, java_class, raising=False)
    monkeypatch.setattr(bridge, "ANDROID", True)
    monkeypatch.setattr(bridge, "_pending", {})
    failed = []
    bridge.choose_photos(lambda *result: failed.append(result), lambda: None, limit=limit)
    intent, extras = android["Intent"].return_value, android["Bundle"].return_value
    android["PythonActivity"].mActivity.startActivityForResult.assert_called_once_with(intent, bridge.GALLERY_REQUEST)
    assert not failed and not intent.putExtra.called
    if limit > 1:
        extras.putInt.assert_called_once_with(android["MediaStore"].EXTRA_PICK_IMAGES_MAX, limit)
        intent.putExtras.assert_called_once_with(extras)
    else:
        assert not intent.putExtras.called  # the picker's own default is one photo; it refuses a limit of 1


def test_the_verifier_of_an_unfinished_sign_in_runs_out(tmp_path, monkeypatch):
    from banknoteai import storage as module

    storage = Storage(str(tmp_path))
    storage.verifier = "v1"
    now = module.time.time()
    monkeypatch.setattr(module.time, "time", lambda: now + module.VERIFIER_LIFETIME - 5)
    assert storage.verifier == "v1"
    monkeypatch.setattr(module.time, "time", lambda: now + module.VERIFIER_LIFETIME + 5)
    assert storage.verifier is None


def test_what_became_of_an_action_whose_answer_was_lost():
    def view(*messages, phase="describe"):
        return {"phase": phase, "messages": [{"role": r, "text": t} for r, t in messages]}
    hello, note = ("assistant", "Hello"), ("user", "a  red note ")
    outcome = chatlogic.turn_outcome
    assert outcome(view(hello), [], "describe", "a red note") == "missing"
    assert outcome(view(hello, note), [], "describe", "a red note") == "taken"
    assert outcome(view(hello, note, hello), [], "describe", "a red note") == "answered"
    assert outcome(view(hello, note, hello), ["a red note"], "describe", "a red note") == "missing"
    assert outcome(view(hello, ("user", "Coin"), hello, phase="choose_era"), [], "choose_kind") == "answered"
    assert outcome(view(hello, phase="choose_kind"), [], "choose_kind") == "missing"
    photo = ("user", "Photo: a red note")  # photos with words: two messages; photos alone: one, in the same step
    assert outcome(view(hello, photo, note, hello), [], "describe", "a red note") == "answered"
    assert outcome(view(hello, photo, note), [], "describe", "a red note") == "taken"
    assert outcome(view(hello, photo, hello), [], "describe") == "answered"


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
