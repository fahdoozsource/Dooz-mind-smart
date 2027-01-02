import unittest

from zimil.core.change_policy import (
    memory_admission, owner_approval_gate, validate_change_record,
)


class TestChangePolicy(unittest.TestCase):
    def test_requires_record_across_domains(self):
        self.assertFalse(validate_change_record({"scope": "knowledge"} )["ok"])
        record = {
            "problem": "duplicate lesson", "scope": "lesson",
            "owner": "owner", "interface": "review queue",
            "dependencies": ["memory"], "preserve": ["citations"],
            "tests": ["test_dedup"], "rollback": "restore previous record",
            "duplicate_check": "searched existing lessons",
            "replaced_item": "none",
        }
        self.assertTrue(validate_change_record(record)["ok"])

    def test_unverified_memory_is_not_promoted(self):
        result = memory_admission({
            "source": "https://example.org", "captured_at": "2027-01-01",
            "category": "science", "access": "public",
            "review_status": "candidate",
            "evidence": [{
                "source": "https://example.org/article",
                "accessed_at": "2027-01-01T10:00:00Z",
                "passage": "source passage",
            }],
        })
        self.assertEqual(result["tier"], "candidate_incomplete")
        self.assertFalse(result["reusable_without_fresh_search"])
        self.assertTrue(result["requires_conflict_check"])

    def test_source_label_without_structured_evidence_is_not_verified(self):
        result = memory_admission({
            "source": "https://example.org",
            "captured_at": "2027-01-01",
            "category": "science",
            "access": "public",
            "review_status": "verified",
            "evidence": ["a source name is not a supporting passage"],
        })
        self.assertEqual(result["tier"], "candidate_incomplete")
        self.assertIn("evidence", result["missing_metadata"])
        self.assertEqual(result["evidence_records_count"], 0)

    def test_verified_memory_requires_freshness(self):
        item = {
            "source": "https://example.org", "captured_at": "2027-01-01",
            "category": "science", "access": "public",
            "review_status": "verified",
            "reviewer": "owner",
            "owner_approved": True,
            "evidence": [{
                "source": "https://example.org/article",
                "accessed_at": "2027-01-01T10:00:00Z",
                "passage": "source passage",
            }],
        }
        self.assertTrue(memory_admission(item)["reusable_without_fresh_search"])

    def test_owner_approval_does_not_override_external_boundaries(self):
        result = owner_approval_gate(
            "privileged", owner_approved=True, legally_permitted=False,
            platform_permitted=True, within_configured_scope=True,
        )
        self.assertFalse(result["allowed"])
        self.assertIn("legal_basis_not_established", result["blocked_reasons"])


if __name__ == "__main__":
    unittest.main()
