"""Where the app connects to. BANKNOTEAI_URL overrides the site (a local server while developing on a computer)."""

import os

from banknoteai import __version__

SITE_URL = os.environ.get("BANKNOTEAI_URL", "https://banknote.lozhkin.dev").rstrip("/")
# The website's Google client (not a secret): the account sheet issues its ID tokens for it (docs/mobile-app.md).
GOOGLE_WEB_CLIENT_ID = "510730146288-5gditra982nu4hao0km0fuoh1lkd4rls.apps.googleusercontent.com"
APP_LINK = "banknoteai://signed-in"  # the website hands the sign-in code to the app here (docs/mobile-app.md)
USER_AGENT = f"BanknoteAI-Android/{__version__} (+https://banknote.lozhkin.dev)"

# The website's legal pages and the author, as in its footer. The legal notice (Impressum) lives on the author's site
# and is linked, never copied: no postal address in this repository.
AUTHOR = "Kostiantyn Lozhkin"
AUTHOR_URL = "https://lozhkin.dev"
PRIVACY_URL = "https://banknote.lozhkin.dev/privacy"
TERMS_URL = "https://banknote.lozhkin.dev/terms"
LEGAL_NOTICE_URL = "https://lozhkin.dev/legal-notice/"

# The server's own limits (app/domain/images.py): one or two photos of at most 8 MB each.
MAX_PHOTOS = 2
MAX_PHOTO_BYTES = 8 * 1024 * 1024
