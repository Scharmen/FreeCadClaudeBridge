"""The windows' texts and style sheet (the windows themselves are tested in FreeCAD)."""

import re
import sys
from pathlib import Path

import pytest

ADDON = Path(__file__).resolve().parents[2] / "plugin" / "addon" / "ClaudeBridge"
sys.path.insert(0, str(ADDON))

from claudebridge.bridge import settings  # noqa: E402
from claudebridge.panel import look, pref_pages, skin  # noqa: E402


def test_every_setting_has_its_place_in_the_window():
    assert set(pref_pages.ROWS) == set(settings.SCHEMA)
    pages = {p[0] for p in pref_pages.PAGES}
    assert pages == set(pref_pages.INTRO) and {row[0] for row in pref_pages.ROWS.values()} <= pages


def test_no_setting_is_explained_as_a_number():
    for name, what, zero in (row[1:] for row in pref_pages.ROWS.values()):
        assert name and what and "=" not in name + what + zero


def test_what_zero_means_is_said_where_it_is_special():
    for key, spec in settings.SCHEMA.items():
        if spec[1] == 0 and not pref_pages.is_switch(spec):
            assert pref_pages.ROWS[key][3], key


@pytest.mark.parametrize("dark", [True, False])
def test_the_style_sheet_is_complete(dark):
    sheet = skin.window_sheet(look.theme(dark), "C:\\Program Files\\images")
    assert sheet.count("{") == sheet.count("}") and "\\" not in sheet
    pictures = set(re.findall(r'images/([\w-]+\.png)', sheet))
    assert pictures and all((ADDON / "claudebridge" / "panel" / "images" / p).is_file() for p in pictures)
