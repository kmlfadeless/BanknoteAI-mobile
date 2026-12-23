"""What only Android does: opening links in a tab inside the app, receiving the sign-in link
(banknoteai://signed-in), taking a photo with the phone's camera app and choosing photos from the gallery. On a
computer (development) links open in the default browser, and photos are chosen from files
(choose_files in banknoteai/ui/photo_step.py).

Photos: the camera app writes into a new MediaStore entry this app creates (no storage permission from Android 10 on,
no camera permission: the camera app takes the picture). The app copies it into its own cache, reads it and deletes
both the copy and the entry, so the photo does not stay in the gallery. Photos chosen from the gallery are read the
same way and left where they are.

If Android closes the app while the camera is open, the photo never comes back to be deleted. So before opening the
camera the app writes the entry's URI and file name into its private storage, and at the next start it deletes
exactly those entries (URI and name must both match) and its own half-read copies: never anything else, never a
photo chosen from the gallery.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import threading
import time
import webbrowser
from collections.abc import Callable

from kivy.utils import platform

from banknoteai.photos import MAX_SOURCE_BYTES, TOO_LARGE, PhotoProblem

log = logging.getLogger(__name__)
ANDROID = platform == "android"
CAMERA_REQUEST, GALLERY_REQUEST = 4711, 4712
RESULT_OK = -1

_pending: dict[int, tuple] = {}

if ANDROID:  # pragma: no cover - runs on the phone only
    from android import activity as android_activity
    from jnius import autoclass, cast

    PythonActivity = autoclass("org.kivy.android.PythonActivity")
    Intent = autoclass("android.content.Intent")
    Bundle = autoclass("android.os.Bundle")
    Uri = autoclass("android.net.Uri")
    Build = autoclass("android.os.Build$VERSION")
    ContentValues = autoclass("android.content.ContentValues")
    MediaStore = autoclass("android.provider.MediaStore")
    MediaColumns = autoclass("android.provider.MediaStore$MediaColumns")
    ImagesMedia = autoclass("android.provider.MediaStore$Images$Media")
    FileUtils = autoclass("android.os.FileUtils")
    FileOutputStream = autoclass("java.io.FileOutputStream")


def camera_available() -> bool:
    return ANDROID


TOOLBAR = 0xFF1D4A37 - (1 << 32)  # the website's green as Android's ARGB int (Java ints are signed)


def open_url(url: str) -> None:
    """A page in a tab inside the app (Custom Tabs: the phone's browser, with its cookies and Google's sign-in, over
    the app); in the browser itself if the phone has no browser that offers such tabs."""
    if not ANDROID:
        webbrowser.open(url)
        return
    activity, uri = PythonActivity.mActivity, Uri.parse(url)  # pragma: no cover - phone only
    try:  # pragma: no cover
        colours = autoclass("androidx.browser.customtabs.CustomTabColorSchemeParams$Builder")() \
            .setToolbarColor(TOOLBAR).build()
        builder = autoclass("androidx.browser.customtabs.CustomTabsIntent$Builder")()
        builder.setDefaultColorSchemeParams(colours)
        builder.setShowTitle(True)
        builder.build().launchUrl(activity, uri)
    except Exception as error:  # pragma: no cover
        log.warning("in-app tab failed: %s", type(error).__name__)
        activity.startActivity(Intent(Intent.ACTION_VIEW, uri))


def system_bar_insets() -> tuple[int, int]:
    """(top, bottom): the pixels the status bar and the navigation bar cover. Android 15 lays out apps that target it
    edge to edge, under both bars; older versions keep the window between them (nothing to leave free)."""
    if not ANDROID or Build.SDK_INT < 35:
        return 0, 0
    try:  # pragma: no cover - phone only
        insets = PythonActivity.mActivity.getWindow().getDecorView().getRootWindowInsets()
        if insets is None:
            return 0, 0
        kinds = autoclass("android.view.WindowInsets$Type")
        bars = insets.getInsets(kinds.systemBars() | kinds.displayCutout())
        return bars.top, bars.bottom
    except Exception as error:  # pragma: no cover
        log.warning("reading the system bars failed: %s", type(error).__name__)
        return 0, 0


# --- Google's account sheet (Credential Manager) ------------------------------------------------------------------
GOOGLE_ID_TOKEN_TYPE = "com.google.android.libraries.identity.googleid.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL"  # noqa: S105
_callbacks: list = []  # pyjnius callbacks must stay referenced until Android calls them


def google_sign_in_available() -> bool:
    return ANDROID


def google_id_token(client_id: str, nonce: str, done: Callable[[str | None, str, str], None]) -> None:
    """Shows the phone's Google account sheet. done(id_token, "", "") on success, or done(None, why, detail) with why
    "cancelled" (the customer closed it) or "unavailable" (no Google Play services, no Google account, an error:
    the browser sign-in is the way then), and detail the error's name and Google's message (never the token).
    done is called on Android's thread."""
    if not ANDROID:
        done(None, "unavailable", "")
        return
    _show_account_sheet(client_id, nonce, done)  # pragma: no cover - phone only


if ANDROID:  # pragma: no cover - phone only
    from android.runnable import run_on_ui_thread
    from jnius import PythonJavaClass, java_method

    class _CredentialCallback(PythonJavaClass):
        __javainterfaces__ = ["androidx/credentials/CredentialManagerCallback"]
        __javacontext__ = "app"

        def __init__(self, done):
            super().__init__()
            self.done = done

        def _finish(self, token, why, detail=""):
            if self in _callbacks:
                _callbacks.remove(self)
            self.done(token, why, detail)

        @java_method("(Ljava/lang/Object;)V")
        def onResult(self, response):
            try:
                credential = cast("androidx.credentials.GetCredentialResponse", response).getCredential()
                if credential.getType() != GOOGLE_ID_TOKEN_TYPE:
                    self._finish(None, "unavailable", f"credential type {credential.getType()}")
                    return
                token = _kotlin_static("com.google.android.libraries.identity.googleid.GoogleIdTokenCredential",
                                       "createFrom", credential.getData())
                self._finish(token.getIdToken(), "")
            except Exception as error:
                log.warning("reading the Google sign-in failed: %s", type(error).__name__)
                self._finish(None, "unavailable", f"reading the answer: {type(error).__name__}: {error}"[:300])

        @java_method("(Ljava/lang/Object;)V")
        def onError(self, error):
            name = error.getClass().getName() if error is not None else ""
            try:
                message = error.getMessage() or ""
            except Exception:
                message = ""
            detail = f"{name.rsplit('.', 1)[-1]}: {message}"[:300]
            log.info("Google account sheet: %s", detail)
            self._finish(None, "cancelled" if name.endswith("GetCredentialCancellationException") else "unavailable",
                         detail)

    def _kotlin_static(class_name: str, method: str, *args):
        """A Kotlin companion's function: as a static method (@JvmStatic), else through the Companion field."""
        java_class = autoclass(class_name)
        try:
            return getattr(java_class, method)(*args)
        except Exception:
            return getattr(java_class.Companion, method)(*args)

    @run_on_ui_thread
    def _show_account_sheet(client_id: str, nonce: str, done) -> None:
        try:
            activity = PythonActivity.mActivity
            option = autoclass("com.google.android.libraries.identity.googleid.GetGoogleIdOption$Builder")() \
                .setFilterByAuthorizedAccounts(False).setServerClientId(client_id).setNonce(nonce) \
                .setAutoSelectEnabled(False).build()
            request = autoclass("androidx.credentials.GetCredentialRequest$Builder")() \
                .addCredentialOption(option).build()
            manager = _kotlin_static("androidx.credentials.CredentialManager", "create", activity)
            callback = _CredentialCallback(done)
            _callbacks.append(callback)
            manager.getCredentialAsync(activity, request, None, activity.getMainExecutor(), callback)
        except Exception as error:
            log.warning("Google account sheet failed: %s", type(error).__name__)
            done(None, "unavailable", f"opening: {type(error).__name__}: {error}"[:300])


# --- The sign-in link -----------------------------------------------------------------------------------------------
def start(on_link: Callable[[str], None]) -> str | None:
    """Listens for the sign-in link (on_link gets every banknoteai:// link received later) and for the camera and
    gallery results; returns the link the app was started with."""
    if not ANDROID:
        return None
    activity = PythonActivity.mActivity  # pragma: no cover - phone only
    clean_leftovers(_private_dir(), _cache_dir(), _delete_camera_entry)

    def received(intent):
        data = intent.getData() if intent is not None else None
        if data is not None:
            on_link(data.toString())

    android_activity.bind(on_new_intent=received)
    android_activity.bind(on_activity_result=_activity_result)
    intent = activity.getIntent()
    data = intent.getData() if intent is not None else None
    if data is None:
        return None
    activity.setIntent(Intent())  # handled once: not again when Android recreates the activity
    return data.toString()


# --- Photos ---------------------------------------------------------------------------------------------------------
def take_photo(done: Callable[[list[bytes], str | None], None], reading: Callable[[], None]) -> None:
    """Opens the camera app; done(photos, problem) is called on a background thread, reading() before that, as soon as
    there is a photo to read."""
    if not ANDROID:
        done([], "There is no camera here.")
        return
    entry = None
    try:  # pragma: no cover - phone only
        activity = PythonActivity.mActivity
        name = f"banknoteai-{time.time_ns()}.jpg"
        values = ContentValues()
        values.put(MediaColumns.DISPLAY_NAME, name)
        values.put(MediaColumns.MIME_TYPE, "image/jpeg")
        values.put(MediaColumns.RELATIVE_PATH, "Pictures/BanknoteAI")
        uri = activity.getContentResolver().insert(ImagesMedia.EXTERNAL_CONTENT_URI, values)
        entry = (uri.toString(), name)
        remember_camera_entry(_private_dir(), *entry)
        intent = Intent(MediaStore.ACTION_IMAGE_CAPTURE)
        intent.putExtra(MediaStore.EXTRA_OUTPUT, cast("android.os.Parcelable", uri))
        intent.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION)
        _pending[CAMERA_REQUEST] = (done, reading, (uri, name))
        activity.startActivityForResult(intent, CAMERA_REQUEST)
    except Exception as error:  # pragma: no cover - no camera app, ...
        log.warning("camera failed: %s", type(error).__name__)
        _pending.pop(CAMERA_REQUEST, None)
        if entry is not None:  # only the empty entry just made: an earlier photo may still be being read
            _discard_camera_entry(*entry)
        done([], "The camera could not be opened.")


def choose_photos(done: Callable[[list[bytes], str | None], None], reading: Callable[[], None],
                  limit: int = 2) -> None:
    """Opens the photo picker (Android 13+) or the file chooser; done and reading as for take_photo."""
    if not ANDROID:
        done([], "Choosing photos is done in the app on a computer.")
        return
    try:
        if Build.SDK_INT >= 33:
            intent = Intent(MediaStore.ACTION_PICK_IMAGES)
            if limit > 1:
                # Not putExtra(name, limit): of its versions for numbers pyjnius takes the one for a short, and the
                # picker, which reads an int, then closes at once.
                extras = Bundle()
                extras.putInt(MediaStore.EXTRA_PICK_IMAGES_MAX, limit)
                intent.putExtras(extras)
        else:
            intent = Intent(Intent.ACTION_GET_CONTENT)
            intent.setType("image/*")
            intent.addCategory(Intent.CATEGORY_OPENABLE)
            intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, limit > 1)
        _pending[GALLERY_REQUEST] = (done, reading, None)
        PythonActivity.mActivity.startActivityForResult(intent, GALLERY_REQUEST)
    except Exception as error:
        log.warning("photo picker failed: %s", type(error).__name__)
        done([], "The photos could not be opened.")


def read_in_background(read: Callable[[], list[bytes]], done: Callable[[list[bytes], str | None], None],
                       reading: Callable[[], None], problem: str | None = None) -> None:
    """reading() at once, then done(read(), problem) on a thread of its own: a photo that is only in the cloud is
    downloaded while it is read, which would freeze Android's main thread. (pyjnius detaches the thread from Java when
    it ends.)"""
    reading()

    def work():
        try:
            photos, said = read(), problem
        except PhotoProblem as error:
            photos, said = [], str(error)
        except Exception as error:
            log.warning("reading a photo failed: %s", type(error).__name__)
            photos, said = [], "The photo could not be read."
        done(photos, said)
    threading.Thread(target=work, daemon=True).start()


def _activity_result(request: int, result: int, intent) -> None:  # pragma: no cover - phone only
    """Android calls this on its main thread: only the photos' addresses are taken here (the permission to read them
    lasts as long as the activity), the files are read in the background."""
    if request not in _pending:
        return
    done, reading, camera = _pending.pop(request)
    try:
        if request == CAMERA_REQUEST:
            uri, name = camera

            def camera_photo():
                try:
                    return [_read(uri)] if result == RESULT_OK else []
                finally:
                    _discard_camera_entry(uri.toString(), name)  # not kept in the gallery
            read_in_background(camera_photo, done, reading if result == RESULT_OK else lambda: None)
            return
        if result != RESULT_OK or intent is None:
            done([], None)
            return
        uris = []
        clip = intent.getClipData()
        if clip is not None:
            uris = [clip.getItemAt(i).getUri() for i in range(clip.getItemCount())]
        elif intent.getData() is not None:
            uris = [intent.getData()]
        read_in_background(lambda: [_read(uri) for uri in uris[:2]], done, reading,
                           "At most two photos: the first two are used." if len(uris) > 2 else None)
    except Exception as error:
        log.warning("reading a photo failed: %s", type(error).__name__)
        done([], "The photo could not be read.")


def _read(uri) -> bytes:  # pragma: no cover - phone only
    """A content:// photo copied into the app's private cache, read and deleted (also when the copy fails)."""
    activity = PythonActivity.mActivity
    path = os.path.join(_cache_dir(), f"photo-{time.time_ns()}.tmp")
    try:
        stream = activity.getContentResolver().openInputStream(uri)
        try:
            out = FileOutputStream(path)
            try:
                FileUtils.copy(stream, out)
            finally:
                out.close()
        finally:
            stream.close()
        if os.path.getsize(path) > MAX_SOURCE_BYTES:
            raise PhotoProblem(TOO_LARGE)
        with open(path, "rb") as file:
            return file.read()
    finally:
        if os.path.exists(path):
            os.remove(path)


# --- Leftovers of a camera photo after Android closed the app -------------------------------------------------------
# Plain Python (the tests check it on a computer); the phone gives the private folders and the MediaStore deletion.
CAMERA_RECORD = "camera-entries.json"  # in the app's private files: the entries made for the camera, not yet deleted
_record = threading.Lock()  # the record is changed by the screen's thread and by the one that reads a photo
TEMPORARY = re.compile(r"photo-\d+\.tmp")  # _read's copies in the app's private cache


def camera_entries(directory: str) -> list[dict]:
    try:
        with open(os.path.join(directory, CAMERA_RECORD), encoding="utf-8") as file:
            entries = json.load(file)
    except (OSError, ValueError):
        return []
    return [e for e in entries if isinstance(e, dict) and e.get("uri") and e.get("name")] \
        if isinstance(entries, list) else []


def _write_camera_entries(directory: str, entries: list[dict]) -> None:
    path = os.path.join(directory, CAMERA_RECORD)
    if not entries:
        if os.path.exists(path):
            os.remove(path)
        return
    with open(path + ".tmp", "w", encoding="utf-8") as file:
        json.dump(entries, file)
    os.replace(path + ".tmp", path)


def remember_camera_entry(directory: str, uri: str, name: str) -> None:
    """Before the camera opens: the entry made for it, so it can still be deleted if the app is closed meanwhile."""
    with _record:
        _write_camera_entries(directory, [*camera_entries(directory), {"uri": uri, "name": name}])


def forget_camera_entry(directory: str, uri: str) -> None:
    with _record:
        _write_camera_entries(directory, [e for e in camera_entries(directory) if e["uri"] != uri])


def clean_leftovers(directory: str, cache: str, delete_entry: Callable[[str, str], None]) -> None:
    """delete_entry(uri, name) for each recorded camera entry (kept in the record if that fails, to try again next
    time), and the app's own half-read copies in its cache. Nothing that was not recorded or made here."""
    left = []
    for entry in camera_entries(directory):
        try:
            delete_entry(entry["uri"], entry["name"])
        except Exception as error:
            log.warning("removing a leftover camera photo failed: %s", type(error).__name__)
            left.append(entry)
    _write_camera_entries(directory, left)
    try:
        names = os.listdir(cache)
    except OSError:
        names = []
    for name in names:
        if TEMPORARY.fullmatch(name):
            with contextlib.suppress(OSError):
                os.remove(os.path.join(cache, name))


def _private_dir() -> str:  # pragma: no cover - phone only
    return PythonActivity.mActivity.getFilesDir().getAbsolutePath()


def _cache_dir() -> str:  # pragma: no cover - phone only
    return PythonActivity.mActivity.getCacheDir().getAbsolutePath()


def _discard_camera_entry(uri: str, name: str) -> None:  # pragma: no cover - phone only
    """Deletes the entry and its note; if Android refuses now, the note stays and the next start tries again."""
    try:
        _delete_camera_entry(uri, name)
    except Exception as error:
        log.warning("removing the camera photo failed: %s", type(error).__name__)
        return
    forget_camera_entry(_private_dir(), uri)


def _delete_camera_entry(uri: str, name: str) -> None:  # pragma: no cover - phone only
    """Exactly that entry, and only while it still has the name this app gave it."""
    PythonActivity.mActivity.getContentResolver().delete(Uri.parse(uri), f"{MediaColumns.DISPLAY_NAME} = ?", [name])
