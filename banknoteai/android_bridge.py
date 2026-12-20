"""What only Android does: opening links in a tab inside the app, receiving the sign-in link
(banknoteai://signed-in), taking a photo with the phone's camera app and choosing photos from the gallery. On a
computer (development) links open in the default browser, and photos are chosen from files
(banknoteai/ui/photo_panel.py).

Photos: the camera app writes into a new MediaStore entry this app creates (no storage permission from Android 10 on,
no camera permission: the camera app takes the picture). The app copies it into its own cache, reads it and deletes
both the copy and the entry, so the photo does not stay in the gallery. Photos chosen from the gallery are read the
same way and left where they are.
"""

from __future__ import annotations

import logging
import os
import time
import webbrowser
from collections.abc import Callable

from kivy.utils import platform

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


# --- The sign-in link ------------------------------------------------------------------------------------------------
def start(on_link: Callable[[str], None]) -> str | None:
    """Listens for the sign-in link (on_link gets every banknoteai:// link received later) and for the camera and
    gallery results; returns the link the app was started with."""
    if not ANDROID:
        return None
    activity = PythonActivity.mActivity  # pragma: no cover - phone only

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


# --- Photos ----------------------------------------------------------------------------------------------------------
def take_photo(done: Callable[[list[bytes], str | None], None]) -> None:
    """Opens the camera app; done(photos, problem) is called on a background thread."""
    if not ANDROID:
        done([], "There is no camera here.")
        return
    try:  # pragma: no cover - phone only
        activity = PythonActivity.mActivity
        values = ContentValues()
        values.put(MediaColumns.DISPLAY_NAME, f"banknoteai-{int(time.time())}.jpg")
        values.put(MediaColumns.MIME_TYPE, "image/jpeg")
        values.put(MediaColumns.RELATIVE_PATH, "Pictures/BanknoteAI")
        uri = activity.getContentResolver().insert(ImagesMedia.EXTERNAL_CONTENT_URI, values)
        intent = Intent(MediaStore.ACTION_IMAGE_CAPTURE)
        intent.putExtra(MediaStore.EXTRA_OUTPUT, cast("android.os.Parcelable", uri))
        intent.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION)
        _pending[CAMERA_REQUEST] = (done, uri)
        activity.startActivityForResult(intent, CAMERA_REQUEST)
    except Exception as error:  # pragma: no cover - no camera app, ...
        log.warning("camera failed: %s", type(error).__name__)
        done([], "The camera could not be opened.")


def choose_photos(done: Callable[[list[bytes], str | None], None], limit: int = 2) -> None:
    """Opens the photo picker (Android 13+) or the file chooser; done(photos, problem) on a background thread."""
    if not ANDROID:
        done([], "Choosing photos is done in the app on a computer.")
        return
    try:  # pragma: no cover - phone only
        if Build.SDK_INT >= 33:
            intent = Intent(MediaStore.ACTION_PICK_IMAGES)
            if limit > 1:
                intent.putExtra(MediaStore.EXTRA_PICK_IMAGES_MAX, limit)
        else:
            intent = Intent(Intent.ACTION_GET_CONTENT)
            intent.setType("image/*")
            intent.addCategory(Intent.CATEGORY_OPENABLE)
            intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, limit > 1)
        _pending[GALLERY_REQUEST] = (done, None)
        PythonActivity.mActivity.startActivityForResult(intent, GALLERY_REQUEST)
    except Exception as error:  # pragma: no cover
        log.warning("photo picker failed: %s", type(error).__name__)
        done([], "The photos could not be opened.")


def _activity_result(request: int, result: int, intent) -> None:  # pragma: no cover - phone only
    if request not in _pending:
        return
    done, camera_uri = _pending.pop(request)
    resolver = PythonActivity.mActivity.getContentResolver()
    try:
        if request == CAMERA_REQUEST:
            try:
                photos = [_read(camera_uri)] if result == RESULT_OK else []
            finally:
                resolver.delete(camera_uri, None, None)  # not kept in the gallery
            done(photos, None)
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
        done([_read(uri) for uri in uris[:2]], "At most two photos: the first two are used." if len(uris) > 2
             else None)
    except Exception as error:
        log.warning("reading a photo failed: %s", type(error).__name__)
        done([], "The photo could not be read.")


def _read(uri) -> bytes:  # pragma: no cover - phone only
    """A content:// photo copied into the app's private cache, read and deleted."""
    activity = PythonActivity.mActivity
    path = os.path.join(activity.getCacheDir().getAbsolutePath(), f"photo-{time.time_ns()}.tmp")
    stream = activity.getContentResolver().openInputStream(uri)
    out = FileOutputStream(path)
    try:
        FileUtils.copy(stream, out)
    finally:
        stream.close()
        out.close()
    try:
        with open(path, "rb") as file:
            return file.read()
    finally:
        os.remove(path)
