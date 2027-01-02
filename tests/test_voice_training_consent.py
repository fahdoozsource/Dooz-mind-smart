from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from zimil.ops.auth import AuthStore, VOICE_TRAINING_CONSENT_VERSION


class VoiceTrainingConsentLedgerTests(unittest.TestCase):
    def test_registration_records_optional_grant_and_policy_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = AuthStore(Path(tmp) / "auth.sqlite3")
            store.setup_owner("owner", "owner-pass-123")
            user = store.create_self_user(
                "voice@example.com", "user-pass-123",
                voice_training_consent=True,
            )

            status = store.voice_training_consent_status(user["id"])
            self.assertTrue(status["recorded"])
            self.assertTrue(status["granted"])
            self.assertEqual(status["policy_version"], VOICE_TRAINING_CONSENT_VERSION)
            self.assertEqual(status["source"], "registration")

    def test_missing_registration_choice_is_not_consent(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = AuthStore(Path(tmp) / "auth.sqlite3")
            store.setup_owner("owner", "owner-pass-123")
            user = store.create_self_user("no-consent@example.com", "user-pass-123")

            status = store.voice_training_consent_status(user["id"])
            self.assertFalse(status["recorded"])
            self.assertFalse(status["granted"])

    def test_user_can_grant_and_later_withdraw_with_audit_history(self):
        import sqlite3

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "auth.sqlite3"
            store = AuthStore(db)
            store.setup_owner("owner", "owner-pass-123")
            user = store.create_self_user("change@example.com", "user-pass-123")

            granted = store.set_voice_training_consent(user["id"], True)
            self.assertTrue(granted["granted"])
            revoked = store.set_voice_training_consent(user["id"], False)
            self.assertFalse(revoked["granted"])

            with sqlite3.connect(str(db)) as conn:
                rows = conn.execute(
                    "SELECT granted FROM auth_voice_training_consents "
                    "WHERE user_id = ? ORDER BY created_at, id",
                    (user["id"],),
                ).fetchall()
            self.assertEqual([bool(row[0]) for row in rows], [True, False])

    def test_non_boolean_consent_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = AuthStore(Path(tmp) / "auth.sqlite3")
            store.setup_owner("owner", "owner-pass-123")
            user = store.create_self_user("invalid@example.com", "user-pass-123")
            with self.assertRaises(ValueError):
                store.set_voice_training_consent(user["id"], "yes")  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
