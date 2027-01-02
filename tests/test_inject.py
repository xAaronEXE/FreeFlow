import unittest

from freeflow.inject import TextInjector
from freeflow.models import Context


class FakeInjector(TextInjector):
    def __init__(self, paste_ok=True, type_ok=True, clipboard_ok=True, foreground=0, non_text=False):
        self.clipboard = "original"
        self.paste_ok = paste_ok
        self.type_ok = type_ok
        self.clipboard_ok = clipboard_ok
        self.foreground = foreground
        self.non_text = non_text
        self.paste_calls = 0
        self.typed = []
        self.set_calls = []

    def current_foreground_handle(self):
        return self.foreground

    def clipboard_has_non_text(self):
        return self.non_text

    def get_clipboard_text(self):
        return self.clipboard

    def set_clipboard_text(self, text):
        self.set_calls.append(text)
        if not self.clipboard_ok:
            return False
        self.clipboard = text
        return True

    def send_paste(self):
        self.paste_calls += 1
        return self.paste_ok

    def send_unicode(self, text):
        self.typed.append(text)
        return self.type_ok


from unittest.mock import patch


@patch("freeflow.inject.IS_WINDOWS", True)
class InjectorDecisionTests(unittest.TestCase):
    def test_clipboard_insert_and_restore(self):
        inj = FakeInjector()
        res = inj.insert("hello world", Context(), method="auto", restore=True,
                         paste_delay_ms=0, restore_delay_ms=0)
        self.assertTrue(res.ok)
        self.assertEqual(res.method, "clipboard")
        self.assertEqual(inj.paste_calls, 1)
        self.assertEqual(inj.clipboard, "original")  # restored
        self.assertEqual(inj.set_calls[0], "hello world")

    def test_no_restore_keeps_text(self):
        inj = FakeInjector()
        res = inj.insert("hello", Context(), method="clipboard", restore=False,
                         paste_delay_ms=0, restore_delay_ms=0)
        self.assertTrue(res.ok)
        self.assertEqual(inj.clipboard, "hello")

    def test_paste_failure_falls_back_to_typing_in_auto(self):
        inj = FakeInjector(paste_ok=False)
        res = inj.insert("hello", Context(), method="auto", restore=True,
                         paste_delay_ms=0, restore_delay_ms=0)
        self.assertTrue(res.ok)
        self.assertEqual(res.method, "type")
        self.assertEqual(inj.typed, ["hello"])
        self.assertEqual(inj.clipboard, "original")

    def test_paste_failure_in_clipboard_mode_does_not_type(self):
        inj = FakeInjector(paste_ok=False)
        res = inj.insert("hello", Context(), method="clipboard", restore=True,
                         paste_delay_ms=0, restore_delay_ms=0)
        self.assertFalse(res.ok)
        self.assertEqual(res.method, "clipboard")
        self.assertEqual(inj.typed, [])
        self.assertIn("Ctrl+V", res.message)

    def test_type_mode_does_not_touch_clipboard(self):
        inj = FakeInjector()
        res = inj.insert("hello", Context(), method="type",
                         paste_delay_ms=0, restore_delay_ms=0)
        self.assertTrue(res.ok)
        self.assertEqual(res.method, "type")
        self.assertEqual(inj.set_calls, [])
        self.assertEqual(inj.paste_calls, 0)

    def test_type_failure_reports(self):
        inj = FakeInjector(paste_ok=False, type_ok=False)
        res = inj.insert("hello", Context(), method="type",
                         paste_delay_ms=0, restore_delay_ms=0)
        self.assertFalse(res.ok)
        self.assertEqual(res.method, "type")

    def test_clipboard_write_failure(self):
        inj = FakeInjector(clipboard_ok=False)
        res = inj.insert("hello", Context(), method="auto", restore=True,
                         paste_delay_ms=0, restore_delay_ms=0)
        # Writing the clipboard fails, then typing is tried.
        self.assertTrue(res.ok)
        self.assertEqual(res.method, "type")

    def test_restricted_app_blocks_insert(self):
        inj = FakeInjector()
        ctx = Context(app_name="1Password", restricted=True)
        res = inj.insert("secret", ctx, method="auto", restore=True,
                         paste_delay_ms=0, restore_delay_ms=0)
        self.assertFalse(res.ok)
        self.assertEqual(res.method, "blocked")
        self.assertEqual(inj.clipboard, "secret")  # left for manual paste
        self.assertEqual(inj.paste_calls, 0)
        self.assertEqual(inj.typed, [])

    def test_non_text_clipboard_skips_paste_and_types_in_auto(self):
        inj = FakeInjector(non_text=True)
        res = inj.insert("hello", Context(), method="auto", restore=True,
                         paste_delay_ms=0, restore_delay_ms=0)
        self.assertTrue(res.ok)
        self.assertEqual(res.method, "type")
        self.assertEqual(inj.typed, ["hello"])
        self.assertEqual(inj.paste_calls, 0)
        self.assertEqual(inj.set_calls, [])  # image/files clipboard untouched

    def test_non_text_clipboard_in_clipboard_mode_is_refused(self):
        inj = FakeInjector(non_text=True)
        res = inj.insert("hello", Context(), method="clipboard", restore=True,
                         paste_delay_ms=0, restore_delay_ms=0)
        self.assertFalse(res.ok)
        self.assertEqual(res.method, "clipboard")
        self.assertIn("non-text", res.message)
        self.assertEqual(inj.paste_calls, 0)
        self.assertEqual(inj.set_calls, [])
        self.assertEqual(inj.typed, [])

    def test_empty_text_is_noop(self):
        inj = FakeInjector()
        res = inj.insert("", Context(), method="auto")
        self.assertTrue(res.ok)
        self.assertEqual(res.method, "noop")
        self.assertEqual(inj.paste_calls, 0)
        self.assertEqual(inj.set_calls, [])

    def test_focus_change_blocks_insert_and_copies_text(self):
        inj = FakeInjector(foreground=999)
        ctx = Context(app_name="Notepad", window_handle=123)
        res = inj.insert("hello", ctx, method="auto", restore=True,
                         paste_delay_ms=0, restore_delay_ms=0)
        self.assertFalse(res.ok)
        self.assertEqual(res.method, "blocked")
        self.assertIn("Focus moved", res.message)
        self.assertEqual(inj.clipboard, "hello")
        self.assertEqual(inj.paste_calls, 0)
        self.assertEqual(inj.typed, [])

    def test_focus_change_does_not_overwrite_non_text_clipboard(self):
        inj = FakeInjector(foreground=999, non_text=True)
        ctx = Context(app_name="Notepad", window_handle=123)
        res = inj.insert("hello", ctx, method="auto")
        self.assertFalse(res.ok)
        self.assertIn("History", res.message)
        self.assertEqual(inj.set_calls, [])
        self.assertEqual(inj.paste_calls, 0)

    def test_same_focus_inserts(self):
        inj = FakeInjector(foreground=123)
        ctx = Context(app_name="Notepad", window_handle=123)
        res = inj.insert("hello", ctx, method="auto", restore=True,
                         paste_delay_ms=0, restore_delay_ms=0)
        self.assertTrue(res.ok)
        self.assertEqual(res.method, "clipboard")
        self.assertEqual(inj.paste_calls, 1)

    def test_unknown_window_handle_skips_focus_check(self):
        inj = FakeInjector(foreground=999)
        res = inj.insert("hello", Context(window_handle=0), method="clipboard", restore=True,
                         paste_delay_ms=0, restore_delay_ms=0)
        self.assertTrue(res.ok)

    def test_same_clipboard_not_rewritten_on_restore(self):
        inj = FakeInjector()
        inj.clipboard = "hello"
        res = inj.insert("hello", Context(), method="clipboard", restore=True,
                         paste_delay_ms=0, restore_delay_ms=0)
        self.assertTrue(res.ok)
        self.assertEqual(inj.set_calls, ["hello"])  # no pointless restore write


if __name__ == "__main__":
    unittest.main()
