# Changelog

What changes for the people who use the app. The version is `__version__` in `banknoteai/__init__.py`.

## 0.4.0

- Photos, a description or both can be sent together in one message, as on the website.
- When the photo and the description contradict each other, two buttons say which is right.
- "Preparing your photo…" while a chosen photo is read or downloaded from the cloud, with Cancel. Nothing is sent
  without it by mistake.
- "Choose photos" opens Android's photo picker again (Android 13 and newer).
- Text and photos that were not sent are still there when the chat is opened again.
- The progress panel shows its check marks, and the seconds no longer flicker.
- Security: Pillow 13.0.0 and libjpeg-turbo 3.2.2 open the photos (CVE-2026-112399, CVE-2026-96643).

Sending photos with a description needs the website version that accepts both in one request.
