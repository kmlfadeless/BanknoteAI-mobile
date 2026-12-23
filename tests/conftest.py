"""The app on a computer with a fake server: calls are made at once (app), or answered when the test says so (later).
Needs a display (xvfb in Docker) and Kivy; the tests without them do not use these fixtures."""

import os

import pytest

from tests.screens import FakeApi, use_run

os.environ.setdefault("KIVY_NO_ARGS", "1")
os.environ.setdefault("KIVY_NO_CONSOLELOG", "1")


@pytest.fixture
def app(monkeypatch, tmp_path):
    from kivy.app import App
    from kivy.base import EventLoop

    from banknoteai.ui import app as app_module
    from banknoteai.ui import background

    def run_now(work, done=None, failed=None):
        try:
            result = work()
        except Exception as error:
            background.report(error, failed)
            return
        if done is not None:
            done(result)
    use_run(monkeypatch, run_now)
    monkeypatch.setattr(app_module.BanknoteApp, "user_data_dir", str(tmp_path))
    opened = []
    monkeypatch.setattr("banknoteai.android_bridge.open_url", opened.append)
    EventLoop.ensure_window()
    application = app_module.BanknoteApp()
    App._running_app = application
    application.root = application.build()
    application.api = FakeApi()
    application.opened = opened
    yield application
    App._running_app = None


@pytest.fixture
def later(app, monkeypatch):
    """The calls are made at once, but their answers come only when the test delivers them, in any order (a slow
    network). deliver(name, *args) hands over the first held answer of that call."""
    from banknoteai.ui import background

    held = []

    def run_later(work, done=None, failed=None):
        before = len(app.api.calls)
        try:
            result, error = work(), None
        except Exception as problem:
            result, error = None, problem
        call = app.api.calls[before][:2] if len(app.api.calls) > before else (None, ())
        held.append((call, result, error, done, failed))

    def deliver(name, *args):
        entry = next(e for e in held if e[0][0] == name and e[0][1][:len(args)] == args)
        held.remove(entry)
        _call, result, error, done, failed = entry
        if error is not None:
            background.report(error, failed)
        elif done is not None:
            done(result)
    use_run(monkeypatch, run_later)
    return deliver
