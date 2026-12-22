# BanknoteAI for Android

The Android app of [BanknoteAI](https://banknote.lozhkin.dev): find a banknote or coin by description or by photo,
with the camera or from the gallery. Written in Python with [Kivy](https://kivy.org); it uses the website's `/api/`
calls, so everything (search, limits, data rules) stays on the website. Android 10 or newer.

## How it works

| Part | Where |
|---|---|
| Sign-in: the phone's Google account sheet (Credential Manager, one tap); or a browser tab inside the app (Custom Tabs), Google, a one-time code with PKCE. Both end with an app token | `banknoteai/pkce.py`, `banknoteai/ui/app.py` |
| The website's calls (the token, error messages, time limits) | `banknoteai/api.py` |
| The token and the timezone, in the app's private storage | `banknoteai/storage.py` |
| Times in the customer's timezone (Settings, as on the website; Europe/Berlin by default) | `banknoteai/timezones.py` |
| Room for Android's status and navigation bars (Android 15 draws apps under them) | `banknoteai/android_bridge.py` |
| Chats (10 at a time, more as the list is scrolled), Found and My photos (20 a page), Settings | `banknoteai/ui/pages.py` |
| A chat: messages, result lists, the buttons of each step, the photo step | `banknoteai/ui/chat_screen.py` |
| What a step shows (as the website's chat page) | `banknoteai/chatlogic.py` |
| Camera, gallery, links in a tab inside the app, the sign-in link back from the tab | `banknoteai/android_bridge.py` |
| Photos: turned upright, at most 2048 pixels, JPEG without EXIF (no location) | `banknoteai/photos.py` |
| Slow answers: each reaches only the chat, the opening of a page and the sign-in it was asked for (`ChatScreen.call`, `Page.load`, the session in `run`); signing out empties the screens and the pictures in memory | `banknoteai/ui/chat_screen.py`, `banknoteai/ui/pages.py`, `banknoteai/ui/widgets.py` |
| Who made it, the AI notice, and the website's Privacy Policy, Terms of Service and Legal Notice (linked, never copied) | `banknoteai/ui/pages.py`, `banknoteai/config.py` |

The sign-in and the calls are described on the website's side in `docs/mobile-app.md` of the BanknoteAI repository.

**Lists in pages.** Only what is on the screen is asked for, with its pictures:

| Page | What the app asks for |
|---|---|
| Your chats | `GET /api/chats?limit=10`, the last active first. When the list is scrolled near its end (or with Load more under it), the next 10: `GET /api/chats?limit=10&before=<next>`, with the `next` of the previous answer, until it is null. "Loading…" shows while a page comes; one request at a time; a chat that is already on the list is not added twice. Deleting a chat loads the list again from its first page |
| Found | `GET /api/found?page=N`: 20 items a page, Previous / Next and "Page X of Y". A chat's card shows its items on this page; its "Remove all" and its count ("3 banknotes") cover all of its items in Found. After a removal the same page is asked for again: when it is now empty, the server answers with the page before it |
| My photos | `GET /api/photos?page=N`: 20 a page, as Found; each photo is shown as its small copy (`thumb_url`, at most 320 pixels). A tap opens the saved photo full size in the app (`url`, asked for only then) |

A chat opened from Found or My photos has a Back button to that page (Android's Back too), which comes back on the same
page at the same place; the menu opens a page from its first page, as the website's menu. Another sign-in starts on the
first pages again.

**Saved photos full size.** A tap on a saved photo (My photos, or under the customer's message in a chat) opens it over
the whole screen: two fingers zoom, one moves a zoomed photo, a double tap shows the whole photo again; Close or
Android's Back closes it. The photo is asked for through the app's own call with the token, never in a browser; it is
kept only as the shown picture while the viewer is open (not in the picture cache, never on the phone's storage), and
signing out closes the viewer. A photo removed meanwhile says so.

**Sending photos.** In the photo step (the chat asks for a photo: after By photo, or later when the assistant asks
for another side) the text box is off and its Send button sends the photos: "Send photo" or "Send 2 photos" in green,
off until a photo is chosen and again when all are removed, "Sending…" until the answer comes (a second tap sends
nothing). "Describe instead" switches to a description. After the photo step Send sends text again.

**Photos.** The camera app takes the picture into a new gallery entry that this app creates; the app reads it and
deletes it at once, so it does not stay in the gallery. If Android closes the app while the camera is open, the app
deletes that entry at its next start: it notes each entry it makes (address and file name) in its private storage
first, and deletes only those, never a photo chosen from the gallery. The app asks for no camera or storage
permission. Photos are sent only to the website, which reads them with AI and keeps them only with "Save my photos"
on (otherwise at most an hour in the server's memory, to compare them with the results' pictures).

**Icons** are Google's [Material Icons](https://github.com/google/material-design-icons) (Apache License 2.0,
`assets/MaterialIcons-LICENSE.txt`), the same as in the website's menu.

**Pictures** of results come from Wikimedia Commons, museum records or the catalog's own links, as on the website.
They are kept in memory while the app runs, never on the phone's storage. When the catalog's picture is shown instead
of a credited Commons picture (or none loads), the credit line goes, as on the website.

## Tests

The tests run the logic, the website's calls against a fake server, and the real screens on a virtual display
(no network), in Docker: `make test`, or `bash scripts/test.sh` (from Git Bash on Windows). The script runs:

```sh
docker build -t banknoteai-mobile-test -f ci/test.Dockerfile .
docker run --rm --network none -v "$PWD:/app:ro" -e HOME=/tmp banknoteai-mobile-test
```

## Running it on a computer

```sh
pip install -r requirements-dev.txt
BANKNOTEAI_URL=https://banknote.lozhkin.dev python main.py
```

On a computer the browser cannot hand the sign-in back to the app: after signing in, copy the "Open the app" link
from the page into the field on the sign-in screen.

## Building the APK

`buildozer.spec` holds the Android settings (Buildozer and python-for-android, pinned). The build runs in Docker
(`ci/build.Dockerfile`), the same locally and in GitHub Actions. Commands (from PowerShell or Git Bash; Git for Windows and Docker needed):

| Command | What it does |
|---|---|
| `make keystore` | Once: makes the upload key `keys/banknoteai.jks` and asks for its passwords |
| `make apk` | Builds the signed APK with the key from `.env`: `dist/banknoteai-<version>.apk` and its `.sha256` |
| `make github-secrets` | Sends the signing values from `.env` to the repository's GitHub secrets (needs `gh`) |
| `make test` | The tests |

`.env` (from `.env.example`), `keys/` and `dist/` stay out of git. Keep a copy of the keystore file and its
passwords somewhere safe: Android installs an update only when it is signed with the same key.

The first build downloads the Android SDK and NDK and compiles Python, Kivy and Pillow (about half an hour); they are
kept in the Docker volume `banknoteai-android-build`, so later builds take a few minutes.

**A release:** raise `__version__` in `banknoteai/__init__.py`, then push the tag `v<version>`. The workflow
`Release APK` checks that the tag is the version, builds and signs the APK, then publishes it at
<https://banknote.lozhkin.dev/download/banknoteai.apk> (with `banknoteai.apk.sha256` and `version.txt`) and checks
that the website serves exactly this file. Run by hand from the Actions tab, it only builds (the APK is the run's
artifact, kept for 7 days). Releases reuse the build cache of `main`, which a change to `buildozer.spec` or
`ci/build.Dockerfile` on `main` refreshes; GitHub drops it after 7 days without a build, and a run by hand on `main`
makes it again.

Publishing uses the GitHub environment `production`: secrets `DEPLOY_SSH_KEY` (the upload key, which can only upload
a release and switch the download to it) and `DEPLOY_KNOWN_HOSTS`, variables `DEPLOY_HOST` and `DEPLOY_PORT`. The
server side is in the infrastructure repository (`docs/banknote-app.md`, "Android app"). The signing values stay
repository secrets (`make github-secrets`).
