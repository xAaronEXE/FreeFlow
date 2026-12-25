import unittest

from freeflow.context import classify_app, is_restricted_app


class RestrictedAppTests(unittest.TestCase):
    def test_exact_password_manager_executables_are_restricted(self):
        for name in ("1Password", "1Password.exe", "Bitwarden", "KeePassXC", "KeePass",
                     "LastPass", "DASHlane", "Enpass", "ProtonPass", "NordPass", "Keeper",
                     "C:\\Program Files\\Keeper\\Keeper.exe"):
            self.assertTrue(is_restricted_app(name), name)

    def test_generic_title_words_do_not_restrict(self):
        cases = [
            ("chrome", "Housekeeper schedule - Google Chrome"),
            ("notepad", "passwords.txt - Notepad"),
            ("slack", "Keeper bot - Slack"),
            ("code", "password_reset.py - Visual Studio Code"),
            ("explorer", "Password Managers - File Explorer"),
            ("chrome", "KeePassXC download page - Chrome"),
        ]
        for app, title in cases:
            self.assertFalse(is_restricted_app(app, title), f"{app} / {title}")

    def test_restriction_does_not_depend_on_title(self):
        self.assertTrue(is_restricted_app("Bitwarden", "anything"))
        self.assertFalse(is_restricted_app("chrome", "1Password vault"))


class AppClassificationTests(unittest.TestCase):
    def test_email(self):
        self.assertEqual(classify_app("OUTLOOK.EXE", "Inbox"), "email")
        self.assertEqual(classify_app("chrome", "Inbox - user@gmail.com - Gmail"), "email")
        self.assertEqual(classify_app("thunderbird", "Write: Re: plan"), "email")

    def test_ai(self):
        self.assertEqual(classify_app("ChatGPT", "New chat"), "ai")
        self.assertEqual(classify_app("chrome", "Claude"), "ai")
        self.assertEqual(classify_app("msedge", "Perplexity"), "ai")

    def test_other(self):
        self.assertEqual(classify_app("notepad", "notes.txt"), "other")
        self.assertEqual(classify_app("slack", "Spark something"), "other")
        self.assertEqual(classify_app("code", "cursor.py - Visual Studio Code"), "other")
        self.assertEqual(classify_app("", ""), "other")


if __name__ == "__main__":
    unittest.main()
