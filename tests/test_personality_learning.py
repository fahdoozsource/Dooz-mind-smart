import tempfile
import unittest
from pathlib import Path


class TestPersonalityLearningIsolation(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        root = Path(self.td.name)
        from zimil.ops.personality_learning import PersonalityLearningStore

        self.store = PersonalityLearningStore(
            user_path=root / "user_personality_profiles.json",
            owner_path=root / "owner_personality_profile.json",
        )

    def tearDown(self):
        self.td.cleanup()

    def test_user_profiles_are_isolated_and_never_read_owner_file(self):
        self.assertTrue(self.store.observe_message("u1", "عايز الرد بالمصري وباختصار"))
        self.assertTrue(self.store.observe_message("u1", "خلّي الرد بالمصري وباختصار دايمًا"))
        self.assertTrue(self.store.observe_message("u2", "من فضلك اشرحلي بالتفصيل"))
        self.assertTrue(self.store.observe_message("u2", "بحب الشرح بالتفصيل مع أمثلة"))
        self.assertTrue(self.store.observe_message("u2", "اديني مثال عملي وخطوة بخطوة"))
        self.assertTrue(self.store.observe_message("u2", "بحب الأمثلة العملية والشرح بالترتيب"))
        u1 = self.store.user_prompt_context("u1")
        u2 = self.store.user_prompt_context("u2")
        self.assertIn("مصري طبيعي", u1)
        self.assertIn("مختصر", u1)
        self.assertNotIn("تفصيل", u1)
        self.assertIn("تفصيل", u2)
        self.assertIn("أمثلة عملية", u2)
        self.assertIn("خطوة بخطوة", u2)
        self.assertNotIn("مصري طبيعي", u2)

    def test_owner_profile_is_separate_and_owner_only(self):
        self.assertTrue(self.store.observe_message("owner-id", "يا صاحبي عايز الشرح بالمصري", is_owner=True))
        self.assertTrue(self.store.observe_message("owner-id", "يا صاحبي كلمني بالمصري وبنفس الود", is_owner=True))
        owner = self.store.owner_prompt_context(is_owner=True)
        self.assertIn("مصري طبيعي", owner)
        self.assertIn("ودود", owner)
        self.assertEqual(self.store.owner_prompt_context(is_owner=False), "")
        self.assertEqual(self.store.user_prompt_context("owner-id"), "")
        self.assertFalse(self.store.observe_message("owner", "بالمصري", is_owner=False))

    def test_raw_message_and_secret_are_not_saved(self):
        secret = "sk-abcdefghijklmnopqrstuvwxyz012345"
        self.assertFalse(self.store.observe_message("u1", secret))
        self.assertTrue(self.store.observe_message("u1", "بالمصري وباختصار"))
        self.assertEqual(self.store.user_prompt_context("u1"), "")
        raw = (Path(self.td.name) / "user_personality_profiles.json").read_text(encoding="utf-8")
        self.assertNotIn(secret, raw)
        self.assertNotIn("بالمصري وباختصار", raw)
        self.assertIn("dialect", raw)

    def test_router_learning_uses_distinct_owner_and_user_files(self):
        from unittest.mock import patch
        from zimil.memory.router_memory import MemoryStore
        from zimil.ops import personality_learning

        root = Path(self.td.name)
        memory = MemoryStore(db_path=root / "memory.sqlite3", md_log_path=root / "memory.md")
        with patch.object(personality_learning, "_USER_FILE", root / "users.json"), \
                patch.object(personality_learning, "_OWNER_FILE", root / "owner.json"):
            memory.infer_profile_from_message("member-1", "عايز رد بالمصري وباختصار")
            memory.infer_profile_from_message("member-1", "خلّي الرد بالمصري وباختصار دايمًا")
            memory.infer_profile_from_message("owner-id", "يا صاحبي عايز الشرح بالمصري", is_owner=True)
            memory.infer_profile_from_message("owner-id", "يا صاحبي كلمني بالمصري وبنفس الود", is_owner=True)
            store = personality_learning.PersonalityLearningStore()
            self.assertIn("مصري طبيعي", store.user_prompt_context("member-1"))
            self.assertIn("مصري طبيعي", store.owner_prompt_context(is_owner=True))
            self.assertEqual(store.user_prompt_context("owner-id"), "")
            self.assertEqual(store.owner_prompt_context(is_owner=False), "")

    def test_one_observation_is_not_learned_until_repeated(self):
        self.assertTrue(self.store.observe_message("u-single", "بالمصري"))
        self.assertEqual(self.store.user_prompt_context("u-single"), "")
        self.assertTrue(self.store.observe_message("u-single", "كلمني بالمصري دايمًا"))
        self.assertIn("مصري طبيعي", self.store.user_prompt_context("u-single"))

    def test_owner_profile_is_only_applied_when_adaptive_is_selected(self):
        from zimil.ops.reply_styles import ReplyPrefs

        with tempfile.TemporaryDirectory() as td:
            prefs = ReplyPrefs(Path(td) / "prefs.json")
            prefs.set("owner-id", style="default")
            ordinary = prefs.prompt_block("owner-id", owner_profile="OWNER_PRIVATE_MARKER", is_owner=True)
            self.assertNotIn("OWNER_PRIVATE_MARKER", ordinary)
            prefs.set("owner-id", style="adaptive")
            adaptive = prefs.prompt_block("owner-id", owner_profile="OWNER_PRIVATE_MARKER", is_owner=True)
            self.assertIn("OWNER_PRIVATE_MARKER", adaptive)
            self.assertNotIn("USER_PROFILE_MARKER", adaptive)

    def test_clear_user_requires_specific_user_and_owner_clear_requires_owner(self):
        self.store.observe_message("u1", "عايز رد مختصر")
        self.assertTrue(self.store.clear_user("u1"))
        self.assertEqual(self.store.user_prompt_context("u1"), "")
        self.store.observe_message("owner-id", "عايز رد مختصر", is_owner=True)
        self.assertFalse(self.store.clear_owner(is_owner=False))
        self.assertTrue(self.store.clear_owner(is_owner=True))
        self.assertEqual(self.store.owner_prompt_context(is_owner=True), "")


if __name__ == "__main__":
    unittest.main()
