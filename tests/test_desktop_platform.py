import unittest
from unittest.mock import patch

from freeflow.desktop_platform import x11_available
from freeflow.hotkey import normalize_key
from freeflow.inject import TextInjector
from freeflow.models import Context


class PlatformTests(unittest.TestCase):
    def test_x11_and_wayland(self):
        with patch.dict("os.environ", {"DISPLAY": ":0", "XDG_SESSION_TYPE": "x11"}, clear=True):
            self.assertTrue(x11_available())
        with patch.dict("os.environ", {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0"}, clear=True):
            self.assertFalse(x11_available())

    def test_modifier_names(self):
        for key, expected in [("ctrl_l", "ctrl"), ("shift_r", "shift"), ("cmd_l", "win"), ("alt_r", "alt")]:
            self.assertEqual(normalize_key(key), expected)

    @patch("freeflow.inject.IS_WINDOWS", False)
    @patch("freeflow.desktop_platform.type_text")
    @patch("freeflow.desktop_platform.foreground", return_value=("editor", "", 7))
    def test_type_only_for_matching_focus(self, foreground, type_text):
        injector = TextInjector()
        self.assertTrue(injector.insert("hello", Context(window_handle=7)).ok)
        type_text.assert_called_once_with("hello")
        type_text.reset_mock()
        self.assertFalse(injector.insert("hello", Context(window_handle=8)).ok)
        self.assertFalse(injector.insert("hello", Context()).ok)
        self.assertFalse(injector.insert("hello", Context(window_handle=7), method="clipboard").ok)
        foreground.return_value = ("Bitwarden", "", 7)
        self.assertFalse(injector.insert("hello", Context(window_handle=7)).ok)
        type_text.assert_not_called()
