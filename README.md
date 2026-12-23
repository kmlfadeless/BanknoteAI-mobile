# BanknoteAI for Android

The Android app of [BanknoteAI](https://banknote.lozhkin.dev): find a banknote or coin by description, by photo (with
the camera or from the gallery), or both. Written in Python with [Kivy](https://kivy.org); it uses the website's `/api/`
calls, so everything (search, limits, data rules) stays on the website. Android 10 or newer. What is new:
[CHANGELOG.md](CHANGELOG.md).

## How it works

| Part | Where |
|---|---|
| Sign-in: the phone's Google account sheet (Credential Manager, one tap); or a browser tab inside the app (Custom Tabs), Google, a one-time code with PKCE. Both end with an app token | `banknoteai/pkce.py`, `banknoteai/ui/app.py` |
| The website's calls (the token, error messages, time limits) | `banknoteai/api.py` |
| The token and the timezone, in the app's private storage | `banknoteai/storage.py` |
| Times in the customer's timezone (Settings, as on the website; Europe/Berlin by default) | `banknoteai/timezones.py` |
| Room for Android's status and navigation bars (Android 15 draws apps under them) | `banknoteai/android_bridge.py` |
| The chat list (10 at a time, more as it is scrolled); Found and My photos (20 a page); Settings | `banknoteai/ui/chats.py`, `saved.py`, `settings.py` (what they share: `page.py`) |
| A chat: messages, the buttons of each step, sending | `banknoteai/ui/chat_screen.py` |
| Its result lists; its photos; the progress of a request; what follows a lost answer | `banknoteai/ui/results.py`, `photo_step.py`, `working.py`, `recovery.py` |
| What a step shows (as the website's chat page) | `banknoteai/chatlogic.py` |
| Camera, gallery, links in a tab inside the app, the sign-in link back from the tab | `banknoteai/android_bridge.py` |
| Photos: shrunk to at most 2048 pixels, turned upright, a new JPEG with nothing else of the original (no location, camera data or comment) | `banknoteai/photos.py` |
| Slow answers: each reaches only the chat, the opening of a page and the sign-in it was asked for (`ChatScreen.call`, `Page.load`, the session in `run`); signing out empties the screens and the pictures in memory | `banknoteai/ui/background.py` |
| Buttons, cards, texts and dialogs in the website's colours; pictures and the photo viewer | `banknoteai/ui/widgets.py`, `banknoteai/ui/pictures.py` |
| Who made it, the AI notice, and the website's Privacy Policy, Terms of Service and Legal Notice (linked, never copied) | `banknoteai/ui/sign_in.py`, `banknoteai/ui/settings.py`, `banknoteai/config.py` |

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

**Lost answers.** The server finishes an answer and keeps it with the chat even when the phone has lost its connection
meanwhile. So when an answer does not arrive, the app does not offer the old step again: it asks the server whether it
is still at work (every 3 seconds, for up to 3 minutes; three times without a connection), then shows the chat as the
server has it. Nothing is ever sent again by itself. A text that never arrived comes back into the text box, and photos
that never arrived stay chosen, both together if they were sent together; what the server has is not given back. If the
check itself fails, Check again does it once more, also after the chat was left and opened again. A step the server
refuses because the chat has moved on (409) loads the chat again too. A request that was never sent (offline) needs no
check: the buttons come back at once. Nothing can be sent while a chat is loading.

**Time limits** (`banknoteai/api.py`): 10 seconds to connect (30 for photos, as the limit also covers sending them),
then 20 for a page, 60 to 90 for the catalog and pictures, 180 for the assistant.

**The sign-in link** (`banknoteai://signed-in`) is ignored while signed in. If the connection fails while its code is
exchanged for the token, Try again uses the same code for as long as the website accepts it (2 minutes); a refused
code ends that sign-in. An unfinished sign-in is forgotten after 15 minutes.

**Photos, words or both.** While the chat asks for the item, one or two photos and a description can be sent together
with the one Send button, or either alone, as on the website. The photo panel is large for the first message and when
the assistant asks for a photo, and in brief beside its other questions. Send turns green once a photo is chosen and
says "Send photo" or "Send 2 photos" when there are no words; it is off, as "Sending…", until the answer comes. Photos
and words are one request (`POST /api/chat/<id>/photo` with `photos` and `text`); the server keeps them as two messages,
what it read from the photos and the customer's words, and the chat shows them so.

While a chosen photo is still being read, downloaded from the cloud or made ready, the panel says "Preparing your
photo…" and nothing can be sent: the photo would be left out. "Cancel" goes on without it.

Text and photos that were not sent stay with their chat when it is left and opened again, also when they were on their
way and the connection failed for certain. They are never sent by themselves, are kept in memory only and go with a
sign-out. A photo still being prepared when its chat is left is dropped.

When the two contradict each other, the server asks which is right (`photo_question`, also after the chat is opened
again). "The photo is right" and "My description is right" send exactly these words as a message; the correct details
can be typed instead.

**Photos.** The camera app takes the picture into a new gallery entry that this app creates; the app reads it and
deletes it at once, so it does not stay in the gallery. If Android closes the app while the camera is open, the app
deletes that entry at its next start: it notes each entry it makes (address and file name) in its private storage
first, and deletes only those, never a photo chosen from the gallery. The app asks for no camera or storage
permission. Photos are read on a thread of their own, as one that is only in the cloud is downloaded first. A JPEG of up
to 210 megapixels is decoded at a fraction of its size, so it needs little memory; PNG and
progressive JPEG are decoded whole, up to 52 megapixels. WebP opens only on a computer (up to 25 megapixels): Pillow in
the APK is built without it, and the message names the formats that work. Photos are sent only to the website, which reads them with AI and keeps them only with "Save my photos"
on (otherwise at most an hour in the server's memory, to compare them with the results' pictures).

**Icons** are Google's [Material Icons](https://github.com/google/material-design-icons) (Apache License 2.0,
`assets/MaterialIcons-LICENSE.txt`), the same as in the website's menu.

**Pictures** of results come from Wikimedia Commons, museum records or the catalog's own links, as on the website.
They are kept in memory while the app runs, never on the phone's storage. When the catalog's picture is shown instead
of a credited Commons picture (or none loads), the credit line goes, as on the website.

## Commands

From PowerShell, Git Bash or a Linux shell; they need Docker, make and, on Windows, Git for Windows. `make` lists them.

| Command | What it does |
|---|---|
| `make test` | The tests, offline |
| `make review` | Every code quality and security check, without the tests; changes no file |
| `make hooks` | Once per clone: the pre-commit hooks (needs uv); `make hooks-run` runs them on all files |
| `make lock` | Updates `uv.lock` after a change in `pyproject.toml` |
| `make renovate-check` | Validates the configuration of the dependency updates |
| `make apk` | Builds the signed APK with the key from `.env`: `dist/banknoteai-<version>.apk` and its `.sha256` |
| `make keystore` | Once: makes the upload key `keys/banknoteai.jks` and asks for its passwords |
| `make github-secrets` | Sends the signing values from `.env` to the repository's GitHub secrets (needs `gh`) |

What the checks are, which of them block, the workflows and the dependency updates:
[docs/development.md](docs/development.md).

## Tests

The tests run the logic, the website's calls against a fake server, and the real screens on a virtual display
(no network), in Docker: `make test`. The image (`ci/test.Dockerfile`) has the packages of `uv.lock`, installed with
`uv sync --locked`, so the tests run with the same versions here and in GitHub Actions. One file or test only:
`bash scripts/test.sh tests/test_logic.py -k markup` (from Git Bash on Windows).

## Running it on a computer

With [uv](https://docs.astral.sh/uv/), which also gets the right Python:

```sh
uv sync --locked
BANKNOTEAI_URL=https://banknote.lozhkin.dev uv run python main.py
```

PowerShell sets the address first: `$env:BANKNOTEAI_URL = "https://banknote.lozhkin.dev"`.

On a computer the browser cannot hand the sign-in back to the app: after signing in, copy the "Open the app" link
from the page into the field on the sign-in screen.

## Building the APK

`buildozer.spec` holds the Android settings (Buildozer and python-for-android, pinned). The build runs in Docker
(`ci/build.Dockerfile`), the same locally and in GitHub Actions: `make apk` (see the commands above).

`.env` (from `.env.example`), `keys/` and `dist/` stay out of git. Keep a copy of the keystore file and its
passwords somewhere safe: Android installs an update only when it is signed with the same key.

The first build downloads the Android SDK and NDK and compiles Python, Kivy and Pillow (about half an hour); they are
kept in the Docker volume `banknoteai-android-build`, so later builds take a few minutes.

**Package versions.** `buildozer.spec` names the version of every Python package in the APK; Python itself has that of
the python-for-android release (`p4a.branch`). Pillow and the libjpeg-turbo inside it come from the recipes in
`recipes/`, as python-for-android's own are old versions with known security holes. `recipes/kivy` only leaves out a
patch that Kivy 2.3.2 no longer needs. pyjnius comes ready-made for Android from PyPI. `pyproject.toml` has the same
versions for the tests, and a test compares them. python-for-android keeps what it finds installed or compiled
whatever its version, so `ci/build-apk.sh` installs the packages anew when the list has changed since the last build in
that cache, and compiles everything anew when a recipe or the version of Kivy or pyjnius has. It then looks into the APK
and stops if a package there does not have the version of `buildozer.spec` or `recipes/`, or if the
permissions are not exactly the allowed ones.

The build log has a red `ERROR: No matching distribution found` for Pillow, Kivy and `android`: python-for-android asks
PyPI for a ready-made Android package first and compiles the source when there is none. It is not a failure.

**A release:** raise `__version__` in `banknoteai/__init__.py` and describe the version in `CHANGELOG.md`, then push the tag `v<version>`. The workflow
`Release APK` checks that the tag is the version, builds and signs the APK, runs the tests, the code checks and the secret
scan beside it, and only if all succeeded publishes it at
<https://banknote.lozhkin.dev/download/banknoteai.apk> (with `banknoteai.apk.sha256` and `version.txt`) and checks
that the website serves exactly this file. Run by hand from the Actions tab, it only builds (the APK is the run's
artifact, kept for 7 days). A release takes about 20 minutes, less with a build cache. Only a run by hand on `main`
saves that cache, and GitHub removes it after 7 days without use: worth it only before several releases within a week.

Publishing uses the GitHub environment `production`: secrets `DEPLOY_SSH_KEY` (the upload key, which can only upload
a release and switch the download to it) and `DEPLOY_KNOWN_HOSTS`, variables `DEPLOY_HOST` and `DEPLOY_PORT`. The
server side is in the infrastructure repository (`docs/banknote-app.md`, "Android app"). The signing values stay
repository secrets (`make github-secrets`).

## License

Copyright (c) 2026 Kostiantyn Lozhkin. All rights reserved. The repository is public, but this is proprietary,
source-available code, **not open source**: see [`LICENSE`](LICENSE). The source code is available for portfolio review
and professional evaluation only; any reuse, modification, redistribution, deployment, or commercial or non-commercial
use requires prior written permission (contact: kostiantyn@lozhkin.dev). You may install and use the app as published on
the [website](https://banknote.lozhkin.dev/mobile-app). Statutory exceptions and the rights the GitHub Terms of Service
give GitHub users are not affected.

Third-party material keeps its own terms: the Material Icons font is under the
[Apache License 2.0](assets/MaterialIcons-LICENSE.txt), and the packages in `uv.lock` and in the APK under their own
licenses.
