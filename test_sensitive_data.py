"""Tests for Presidio checks on database-creation input."""

import unittest

from sensitive_data import SensitiveFinding, detect_sensitive_inputs


class SensitiveDataTests(unittest.TestCase):
    def test_detects_person_names_and_email_addresses(self) -> None:
        findings = detect_sensitive_inputs([
            ("Thema", "John Smith can be reached at john.smith@example.com."),
        ])

        self.assertIn(SensitiveFinding("Thema", "PERSON", "John Smith"), findings)
        self.assertIn(SensitiveFinding("Thema", "EMAIL_ADDRESS", "john.smith@example.com"), findings)

    def test_detects_public_and_fictional_names_in_user_input(self) -> None:
        findings = detect_sensitive_inputs([
            ("Thema", "Die Datenbank handelt von Albert Einstein."),
            ("Beschreibung", "Die Datenbank handelt von Max Mustermann."),
        ])

        detected_values = [finding.value for finding in findings if finding.entity_type == "PERSON"]
        self.assertTrue(any("Albert Einstein" in value for value in detected_values))
        self.assertTrue(any("Max Mustermann" in value for value in detected_values))

    def test_ignores_empty_user_input(self) -> None:
        self.assertEqual(detect_sensitive_inputs([("Beschreibung", "  ")]), [])


if __name__ == "__main__":
    unittest.main()
