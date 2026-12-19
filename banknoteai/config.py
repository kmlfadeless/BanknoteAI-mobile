"""Where the app connects to. BANKNOTEAI_URL overrides the site (a local server while developing on a computer)."""

import os

SITE_URL = os.environ.get("BANKNOTEAI_URL", "https://banknote.lozhkin.dev").rstrip("/")
APP_LINK = "banknoteai://signed-in"  # the website hands the sign-in code to the app here (docs/mobile-app.md)
USER_AGENT = "BanknoteAI-Android/0.1 (+https://banknote.lozhkin.dev)"

# The server's own limits (app/domain/images.py): one or two photos of at most 8 MB each.
MAX_PHOTOS = 2
MAX_PHOTO_BYTES = 8 * 1024 * 1024
