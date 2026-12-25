import unittest

from freeflow.hotkey import Action, HotkeyStateMachine, parse_combo


class FakeClock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t

    def advance(self, ms):
        self.t += ms / 1000.0


def make(clock, short=500, window=1000):
    return HotkeyStateMachine(
        "ctrl+alt", "ctrl+alt+space", "esc", short_tap_ms=short, cancel_window_ms=window, clock=clock
    )


class HotkeyStateMachineTests(unittest.TestCase):
    def test_parse_combo(self):
        self.assertEqual(parse_combo("Ctrl + Alt"), frozenset({"ctrl", "alt"}))
        self.assertEqual(parse_combo("left ctrl + Win"), frozenset({"ctrl", "win"}))

    def test_hold_and_release_commits(self):
        clock = FakeClock()
        m = make(clock)
        self.assertIsNone(m.on_key_down("ctrl"))
        a = m.on_key_down("alt")
        self.assertEqual((a.kind, a.hands_free), (Action.START, False))
        self.assertTrue(m.recording)
        clock.advance(800)
        # Releasing either key of the combo ends the push-to-talk hold.
        a = m.on_key_up("ctrl")
        self.assertEqual(a.kind, Action.COMMIT)
        self.assertIsNone(m.on_key_up("alt"))
        self.assertFalse(m.recording)

    def test_short_tap_cancels(self):
        clock = FakeClock()
        m = make(clock)
        m.on_key_down("ctrl")
        m.on_key_down("alt")
        clock.advance(200)
        a = m.on_key_up("alt")
        self.assertEqual(a.kind, Action.CANCEL)
        m.on_key_up("ctrl")
        self.assertFalse(m.recording)

    def test_double_tap_locks_hands_free(self):
        clock = FakeClock()
        m = make(clock)
        # First quick tap.
        m.on_key_down("ctrl")
        m.on_key_down("alt")
        clock.advance(100)
        self.assertEqual(m.on_key_up("alt").kind, Action.CANCEL)
        m.on_key_up("ctrl")
        clock.advance(150)
        # Second press within short_tap_ms: hands-free start.
        m.on_key_down("ctrl")
        a = m.on_key_down("alt")
        self.assertEqual((a.kind, a.hands_free), (Action.START, True))
        clock.advance(1000)
        self.assertIsNone(m.on_key_up("alt"))
        m.on_key_up("ctrl")
        self.assertTrue(m.recording)
        # Tap hands-free hotkey: commit.
        clock.advance(200)
        m.on_key_down("ctrl")
        m.on_key_down("alt")
        a = m.on_key_down("space")
        self.assertEqual(a.kind, Action.COMMIT)
        self.assertFalse(m.recording)
        m.on_key_up("space"); m.on_key_up("alt"); m.on_key_up("ctrl")

    def test_hands_free_toggle(self):
        clock = FakeClock()
        m = make(clock)
        # The hands-free combo shares the push-to-talk prefix. Alt starts PTT,
        # then Space completes the hands-free combo and locks the session.
        self.assertIsNone(m.on_key_down("ctrl"))
        a = m.on_key_down("alt")
        self.assertEqual((a.kind, a.hands_free), (Action.START, False))
        a = m.on_key_down("space")
        self.assertEqual(a.kind, Action.LOCK)
        m.on_key_up("space"); m.on_key_up("alt"); m.on_key_up("ctrl")
        self.assertTrue(m.recording)
        clock.advance(2000)
        # Holding push-to-talk keys alone must not toggle off.
        self.assertIsNone(m.on_key_down("ctrl"))
        self.assertIsNone(m.on_key_down("alt"))
        self.assertIsNone(m.on_key_down("ctrl"))
        m.on_key_up("alt"); m.on_key_up("ctrl")
        self.assertTrue(m.recording)
        # Full hands-free combo toggles off.
        m.on_key_down("ctrl"); m.on_key_down("alt")
        a = m.on_key_down("space")
        self.assertEqual(a.kind, Action.COMMIT)
        self.assertFalse(m.recording)

    def test_escape_cancels_in_both_modes(self):
        clock = FakeClock()
        m = make(clock)
        m.on_key_down("ctrl"); m.on_key_down("alt")
        clock.advance(700)
        a = m.on_key_down("esc")
        self.assertEqual(a.kind, Action.CANCEL)
        self.assertFalse(m.recording)
        m.on_key_up("esc"); m.on_key_up("alt"); m.on_key_up("ctrl")
        clock.advance(100)
        m.on_key_down("ctrl")
        self.assertEqual(m.on_key_down("alt").kind, Action.START)
        self.assertEqual(m.on_key_down("space").kind, Action.LOCK)
        m.on_key_up("space"); m.on_key_up("alt"); m.on_key_up("ctrl")
        self.assertTrue(m.recording)
        clock.advance(500)
        self.assertEqual(m.on_key_down("esc").kind, Action.CANCEL)
        m.on_key_up("esc")

    def test_other_key_early_cancels_as_app_shortcut(self):
        clock = FakeClock()
        m = make(clock)
        m.on_key_down("ctrl"); m.on_key_down("alt")
        clock.advance(300)
        self.assertEqual(m.on_key_down("c").kind, Action.CANCEL)
        self.assertFalse(m.recording)

    def test_other_key_late_is_ignored(self):
        clock = FakeClock()
        m = make(clock)
        m.on_key_down("ctrl"); m.on_key_down("alt")
        clock.advance(1200)
        self.assertIsNone(m.on_key_down("c"))
        self.assertTrue(m.recording)
        clock.advance(200)
        self.assertEqual(m.on_key_up("alt").kind, Action.COMMIT)

    def test_alt_alone_does_not_start(self):
        clock = FakeClock()
        m = make(clock)
        self.assertIsNone(m.on_key_down("alt"))
        self.assertIsNone(m.on_key_up("alt"))
        self.assertFalse(m.recording)
        self.assertIsNone(m.on_key_down("ctrl"))
        a = m.on_key_down("alt")
        self.assertEqual((a.kind, a.hands_free), (Action.START, False))
        clock.advance(600)
        self.assertEqual(m.on_key_up("ctrl").kind, Action.COMMIT)
        m.on_key_up("alt")

    def test_custom_hands_free_combo_without_space(self):
        clock = FakeClock()
        m = HotkeyStateMachine("ctrl+alt", "ctrl+alt+f9", "esc", clock=clock)
        m.on_key_down("ctrl")
        self.assertEqual(m.on_key_down("alt").kind, Action.START)
        self.assertEqual(m.on_key_down("f9").kind, Action.LOCK)
        m.on_key_up("f9"); m.on_key_up("alt"); m.on_key_up("ctrl")
        self.assertTrue(m.recording)
        clock.advance(600)
        m.on_key_down("ctrl"); m.on_key_down("alt")
        self.assertEqual(m.on_key_down("f9").kind, Action.COMMIT)

    def test_escape_while_idle_emits_cancel_for_processing(self):
        clock = FakeClock()
        m = make(clock)
        a = m.on_key_down("esc")
        self.assertEqual(a.kind, Action.CANCEL)
        self.assertIsNone(m.on_key_down("esc"))  # key repeat does not spam cancel
        m.on_key_up("esc")
        self.assertFalse(m.recording)

    def test_reset_after_session(self):
        clock = FakeClock()
        m = make(clock)
        m.on_key_down("ctrl"); m.on_key_down("alt")
        clock.advance(700)
        self.assertEqual(m.on_key_up("alt").kind, Action.COMMIT)
        m.on_key_up("ctrl")
        m.reset()
        self.assertFalse(m.recording)
        # A new press starts normally.
        m.on_key_down("ctrl"); a = m.on_key_down("alt")
        self.assertEqual((a.kind, a.hands_free), (Action.START, False))


if __name__ == "__main__":
    unittest.main()
