"""The panel shown while a request runs: the step, the steps done and the seconds."""

import ast
from pathlib import Path

import pytest
from PIL import ImageFont

pytest.importorskip("kivy")

from banknoteai.ui import working
from banknoteai.ui.widgets import ASSETS, ICONS

ROOT = Path(__file__).resolve().parent.parent
MISSING = "\U000f0000"  # in no font


@pytest.fixture
def panel(app, monkeypatch):
    """The panel, with the time and the answers in the test's hands: panel.at(seconds), panel.answer(*steps)."""
    now, asked = [100.0], []
    monkeypatch.setattr(working.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(working, "run", lambda _work, done, failed: asked.append((done, failed)))
    shown = working.Working("c1")

    def at(seconds):
        now[0] = 100.0 + seconds
        shown.update(1)

    def answer(*steps):
        asked.pop(0)[0]({"running": True, "steps": list(steps)})
    shown.at, shown.answer, shown.asked = at, answer, asked
    yield shown
    shown.stop()


def test_the_seconds_stay_when_the_step_is_answered(panel):
    """Regression: every answer about the progress wiped the seconds, and the next second brought them back."""
    written = []
    panel.at(5)
    panel.now.bind(text=lambda _label, text: written.append(text))
    for second in (6, 7, 8):
        panel.answer("Reading", "Searching")
        panel.at(second)
    assert written == ["Searching  ·  5 s", "Searching  ·  6 s", "Searching  ·  7 s", "Searching  ·  8 s"]


def test_a_new_step_comes_with_the_seconds_and_a_quick_answer_shows_none(panel):
    panel.at(1)
    assert panel.now.text == "Working on it…"
    panel.answer("Reading")
    assert panel.now.text == "Reading"
    panel.at(3)
    panel.answer("Reading", "A  ·  B [x]")  # the dot of the text is not taken for the one before the seconds
    assert panel.now.text == "A  ·  B &bl;x&br;  ·  3 s"
    panel.at(4)
    assert panel.now.text == "A  ·  B &bl;x&br;  ·  4 s"


def test_steps_done_have_a_check_mark_that_the_font_can_draw(panel):
    """Regression: Roboto, the app's text font, has no ✓; it was drawn as an empty box."""
    panel.at(1)
    panel.answer("Reading", "Asking [the] catalog", "Searching")
    first, second = panel.done.text.split("\n")
    assert first == f"[font=Icons][size=14sp]{ICONS['check']}[/size][/font] Reading"
    assert "✓" not in panel.done.text and second.endswith("Asking &bl;the&br; catalog")


def drawn(font, character: str) -> bytes:
    return bytes(font.getmask(character))


def test_the_fonts_can_draw_every_icon_and_every_character_of_the_apps_texts():
    """A character that a font does not have is drawn as its box for a missing one."""
    from kivy import kivy_data_dir

    icons = ImageFont.truetype(f"{ASSETS}/MaterialIcons-Regular.ttf", 24)
    assert all(drawn(icons, symbol) != drawn(icons, MISSING) for symbol in ICONS.values())
    roboto = ImageFont.truetype(f"{kivy_data_dir}/fonts/Roboto-Regular.ttf", 24)
    texts = {node.value for path in (ROOT / "banknoteai").rglob("*.py")
             for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
             if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    used = {c for text in texts for c in text if ord(c) > 126} - set(ICONS.values()) - {"→"}  # →: in docstrings
    assert {"…", "·"} <= used and drawn(roboto, "✓") == drawn(roboto, MISSING)
    assert not [c for c in used if drawn(roboto, c) == drawn(roboto, MISSING)]
