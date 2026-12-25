import unittest

from freeflow.cleanup import (
    TextCleaner,
    apply_dictionary,
    apply_snippets,
    fix_capitalization,
    llm_guard,
    remove_fillers,
    resolve_self_corrections,
    rule_clean,
)
from freeflow.config import Config
from freeflow.models import Context


class CleanupRuleTests(unittest.TestCase):
    def test_remove_fillers(self):
        self.assertEqual(remove_fillers("Um, hello everyone"), "hello everyone")
        self.assertEqual(remove_fillers("This is, uhm, a test"), "This is, a test")
        self.assertEqual(remove_fillers("Well uh let's go"), "Well let's go")
        self.assertEqual(remove_fillers("I hmm think so"), "I think so")

    def test_remove_fillers_keeps_real_words(self):
        self.assertEqual(remove_fillers("I had had enough"), "I had had enough")
        self.assertEqual(remove_fillers("He said that that was fine"), "He said that that was fine")
        self.assertEqual(remove_fillers("the the cat sat"), "the cat sat")
        self.assertEqual(remove_fillers("under the umbrella"), "under the umbrella")
        self.assertEqual(remove_fillers("extra effort"), "extra effort")

    def test_self_correction(self):
        self.assertEqual(
            resolve_self_corrections("Let's meet at 6 pm, actually let's do 7 pm."),
            "Let's do 7 pm.",
        )
        self.assertEqual(
            resolve_self_corrections("Send it Monday, no, I mean Tuesday."),
            "Tuesday.",
        )
        self.assertEqual(
            resolve_self_corrections("First point. Buy milk, sorry, buy oat milk."),
            "First point. Buy oat milk.",
        )

    def test_self_correction_does_not_touch_normal_phrases(self):
        text = "What I mean is this: it works."
        self.assertEqual(resolve_self_corrections(text), text)
        text2 = "He actually finished the work."
        self.assertEqual(resolve_self_corrections(text2), text2)

    def test_dictionary(self):
        d = {"kubenetes": "Kubernetes", "jane doe": "Jane Doe", "postgres": "Postgres"}
        self.assertEqual(apply_dictionary("we use kubenetes and postgres with jane doe", d),
                         "we use Kubernetes and Postgres with Jane Doe")
        # whole word only
        self.assertEqual(apply_dictionary("postgresql is different", d), "postgresql is different")
        # case-insensitive replacement
        self.assertEqual(apply_dictionary("KUBENETES", d), "Kubernetes")

    def test_snippet_standalone(self):
        snippets = {"my email signature": "Best,\nAlex"}
        self.assertEqual(apply_snippets("my email signature", snippets), "Best,\nAlex")

    def test_snippet_in_sentence(self):
        snippets = {"my email signature": "Best regards."}
        self.assertEqual(
            apply_snippets("Please add my email signature to the draft.", snippets),
            "Please add best regards to the draft.",
        )

    def test_snippet_trigger_in_expansion_does_not_loop(self):
        snippets = {"sig": "My sig line."}
        out = apply_snippets("sig", snippets)
        self.assertEqual(out, "My sig line.")

    def test_snippet_all_occurrences_are_replaced(self):
        snippets = {"sig": "My sig line."}
        out = apply_snippets("sig and sig here", snippets)
        self.assertEqual(out, "my sig line and my sig line here")
        self.assertEqual(out.lower().count("sig"), 2)

    def test_capitalization(self):
        self.assertEqual(fix_capitalization("hello world. this is i'm testing. i like it!"),
                         "Hello world. This is I'm testing. I like it!")

    def test_context_spacing(self):
        cfg = Config()
        ctx = Context(before_text="Hello", after_text="world")
        self.assertEqual(rule_clean("there", cfg, ctx), " There ")
        ctx2 = Context(before_text="Hello ")
        self.assertEqual(rule_clean("there", cfg, ctx2), "There")
        ctx3 = Context(before_text="Hello ")
        self.assertEqual(rule_clean("there.", cfg, ctx3), "There.")

    def test_full_rule_clean(self):
        cfg = Config()
        cfg.dictionary = {"kubenetes": "Kubernetes"}
        cfg.snippets = {"my email signature": "Best,\nAlex"}
        raw = "um, so we deployed kubenetes, actually we deployed postgres. uh my email signature"
        out = rule_clean(raw, cfg, Context())
        self.assertEqual(out, "We deployed postgres. Best,\nAlex")

    def test_empty(self):
        cfg = Config()
        self.assertEqual(rule_clean("   ", cfg), "")
        self.assertEqual(rule_clean("um, uh", cfg), "")

    def test_cleanup_disabled_returns_raw(self):
        cfg = Config()
        cfg.cleanup_enabled = False
        cleaner = TextCleaner(transport=lambda p, t: {})
        self.assertEqual(cleaner.clean("um hello", cfg, Context()), "um hello")


class LlmCleanupTests(unittest.TestCase):
    def cfg(self):
        cfg = Config()
        cfg.llm_enabled = True
        cfg.llm_model = "test-model"
        return cfg

    def test_guard_accepts_dropped_words_and_punctuation(self):
        raw = "um so let's meet at 6 pm, actually let's do 7 pm"
        cleaned = "Let's meet at 7 pm."
        self.assertEqual(llm_guard(raw, cleaned), cleaned)

    def test_guard_rejects_added_words(self):
        self.assertIsNone(llm_guard("buy milk", "Buy milk and eggs."))
        self.assertIsNone(llm_guard("hello", "Hello, how are you today?"))

    def test_guard_allows_dictionary_terms(self):
        cleaned = llm_guard("we deployed kubenetes", "We deployed Kubernetes.", ["Kubernetes"])
        self.assertEqual(cleaned, "We deployed Kubernetes.")

    def test_guard_rejects_unspoken_dictionary_terms(self):
        self.assertIsNone(llm_guard("deploy today", "Kubernetes deploy Kubernetes today", ["Kubernetes"]))
        self.assertIsNone(llm_guard("deploy today", "Kubernetes deploy today", ["Kubernetes"]))

    def test_guard_rejects_extra_repeated_words(self):
        self.assertIsNone(llm_guard("no no", "no no no no"))
        self.assertIsNone(llm_guard("buy milk", "buy milk milk"))
        self.assertEqual(llm_guard("no no", "No."), "No.")

    def test_llm_success_is_used(self):
        captured = {}

        def transport(payload, timeout_s):
            captured["payload"] = payload
            captured["timeout"] = timeout_s
            return {"choices": [{"message": {"content": "Let's do 7 pm."}}]}

        cleaner = TextCleaner(transport=transport)
        out = cleaner.clean("um, let's meet at 6 pm, actually let's do 7 pm.", self.cfg(), Context(dictionary_context=["Kubernetes"]))
        self.assertEqual(out, "Let's do 7 pm.")
        self.assertEqual(captured["payload"]["model"], "test-model")
        self.assertEqual(captured["payload"]["temperature"], 0)
        self.assertEqual(captured["timeout"], 1.5)

    def test_llm_added_words_fall_back_to_rules(self):
        def transport(payload, timeout_s):
            return {"choices": [{"message": {"content": "Hello world, this is extra content."}}]}

        cleaner = TextCleaner(transport=transport)
        out = cleaner.clean("um, hello, actually hello world.", self.cfg(), Context())
        self.assertEqual(out, "Hello world.")

    def test_llm_error_falls_back_to_rules(self):
        def transport(payload, timeout_s):
            raise TimeoutError("timed out")

        cleaner = TextCleaner(transport=transport)
        out = cleaner.clean("um, hello there", self.cfg(), Context())
        self.assertEqual(out, "Hello there")

    def test_llm_malformed_response_falls_back(self):
        cleaner = TextCleaner(transport=lambda p, t: {"nope": True})
        self.assertEqual(cleaner.clean("uh, hello", self.cfg(), Context()), "Hello")

    def test_llm_not_called_when_disabled(self):
        called = []
        cleaner = TextCleaner(transport=lambda p, t: called.append(1) or {})
        cleaner.clean("um hello", Config(), Context())
        self.assertEqual(called, [])


if __name__ == "__main__":
    unittest.main()
