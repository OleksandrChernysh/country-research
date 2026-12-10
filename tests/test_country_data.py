import json
import tempfile
import unittest
from pathlib import Path

from scripts.fetch_religion import parse_count
from scripts.fetch_visa_limits import classify_requirement
from scripts.generate_ranked_table import row_str
from scripts.score_countries import score_country
from scripts.tax_residency_calc import calculate_country
from scripts.validate_countries import validate_file


def sample_country():
    return {
        "code": "XX",
        "name": "Example",
        "low_budget_country": True,
        "weather": {"heating_months_below_15c": 0},
        "requires_military_deregistration": False,
        "visa_ua": {"requirement": "365", "requirement_type": "visa_free", "visa_free_days": 365},
        "is_eu": False,
        "has_temporary_protection": False,
        "has_low_threshold_nomad_visa": False,
        "medicine_delivery_tier": "fast",
        "main_religion": "christianity",
        "tax_calc_model": {
            "label": "Example tax model",
            "rent_eur": 300,
            "living_other_eur": 300,
            "pit_rate": 0.15,
            "pit_threshold": 0,
            "pit_mult": 1,
            "soc_rate": 0,
            "soc_fixed": 0,
            "tax_free_months": 0,
        },
    }


BASE_ENV = {
    "LOW_BUDGET_ONLY": "false",
    "MEDICINE_DELIVERY_REQUIRED": "false",
    "PRIORITY_CLIMATE": "any",
    "TAX_BASE_EUR": "1500",
    "NET_AFTER_UA_EUR": "3000",
    "TAX_HORIZON_MONTHS": "36",
}


class VisaRequirementTests(unittest.TestCase):
    def test_classifies_supported_requirements_without_conflating_unknown(self):
        cases = {
            "90": (90, "visa_free"),
            "e-visa": (None, "e_visa"),
            "visa on arrival": (None, "visa_on_arrival"),
            "visa required": (0, "visa_required"),
            "not in dataset": (None, "unknown"),
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(classify_requirement(value), expected)


class ReligionParsingTests(unittest.TestCase):
    def test_parse_count_handles_grouping_and_small_or_missing_values(self):
        self.assertEqual(parse_count("1,234,567"), 1234567)
        self.assertEqual(parse_count("<10K"), 0)
        self.assertEqual(parse_count("—"), 0)


class CountryScoringTests(unittest.TestCase):
    def test_tax_score_uses_configured_horizon(self):
        country = sample_country()
        country["tax_calc_model"]["tax_free_months"] = 12

        one_year = score_country(country, {**BASE_ENV, "TAX_HORIZON_MONTHS": "12"})
        three_years = score_country(country, BASE_ENV)

        self.assertEqual(one_year["breakdown"]["tax"], 15)
        self.assertEqual(three_years["breakdown"]["tax"], 10)

    def test_visa_requirement_types_have_distinct_legal_scores(self):
        expected = {"unknown": 0, "e_visa": -5, "visa_on_arrival": -5, "visa_required": -15}
        for requirement_type, expected_score in expected.items():
            with self.subTest(requirement_type=requirement_type):
                country = sample_country()
                country["visa_ua"] = {"visa_free_days": None, "requirement_type": requirement_type}
                result = score_country(country, BASE_ENV)
                self.assertEqual(result["breakdown"]["legal"], expected_score)

    def test_non_eu_preference_does_not_exceed_legal_score_cap(self):
        result = score_country(sample_country(), {**BASE_ENV, "PREFER_NON_EU": "true"})
        self.assertEqual(result["breakdown"]["legal"], 20)

    def test_military_ineligibility_is_not_overridden_by_non_eu_preference(self):
        country = sample_country()
        country["requires_military_deregistration"] = True
        result = score_country(country, {**BASE_ENV, "PREFER_NON_EU": "true"})
        self.assertFalse(result["eligible"])
        self.assertEqual(result["breakdown"]["legal"], -50)
        self.assertIn("requires_military_deregistration", result["ineligible_reasons"])

    def test_budget_and_religion_gates_are_reported(self):
        country = sample_country()
        country["low_budget_country"] = False
        result = score_country(country, {**BASE_ENV, "LOW_BUDGET_ONLY": "true", "MAIN_RELIGION": "exclude:christianity"})
        self.assertFalse(result["eligible"])
        self.assertIn("not_low_budget", result["ineligible_reasons"])
        self.assertIn("religion_excluded", result["ineligible_reasons"])

    def test_negative_post_residency_balance_marks_country_ineligible(self):
        country = sample_country()
        result = score_country(country, {**BASE_ENV, "NET_AFTER_UA_EUR": "500"})
        self.assertFalse(result["eligible"])
        self.assertIn("negative_net_after_residency", result["ineligible_reasons"])

    def test_ranked_table_displays_ineligibility_reason(self):
        row = row_str({
            "code": "XX",
            "name": "Example",
            "eligible": False,
            "ineligible_reasons": ["negative_net_after_residency"],
        }, 1)
        self.assertIn("❌ (negative_net_after_residency)", row)


class TaxCalculationTests(unittest.TestCase):
    def test_social_contribution_threshold_is_inclusive(self):
        model = {
            "label": "Threshold model",
            "rent_eur": 0,
            "living_other_eur": 0,
            "pit_rate": 0,
            "pit_threshold": 0,
            "pit_mult": 1,
            "pit_deduct_soc": False,
            "soc_rate": 0.1,
            "soc_fixed": 0,
            "soc_threshold_eur": 750,
            "soc_fixed_above_threshold": 194.71,
            "tax_free_months": 0,
        }
        at_threshold = calculate_country(model, {"NET_AFTER_UA_EUR": "2000"}, 750)
        below_threshold = calculate_country(model, {"NET_AFTER_UA_EUR": "2000"}, 749)

        self.assertAlmostEqual(at_threshold["local_tax_total"], 269.71)
        self.assertAlmostEqual(below_threshold["local_tax_total"], 74.9)


class CountryValidatorTests(unittest.TestCase):
    def validate_json(self, value):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "XX.json"
            path.write_text(json.dumps(value), encoding="utf-8")
            return validate_file(str(path))

    def test_accepts_minimal_country_record(self):
        errors, warnings = self.validate_json({
            "code": "XX",
            "name": "Example",
            "low_budget_country": True,
            "main_religion": "christianity",
            "weather": {},
            "visa_ua": {},
        })
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_rejects_non_object_json_without_crashing(self):
        errors, warnings = self.validate_json(["not", "a", "country"])
        self.assertEqual(errors, ["XX.json: top-level JSON value must be an object"])
        self.assertEqual(warnings, [])

    def test_reports_phone_match_count_without_exposing_number(self):
        record = {
            "code": "XX",
            "name": "Example",
            "low_budget_country": True,
            "main_religion": "christianity",
            "weather": {},
            "visa_ua": {},
            "contact": "+15551234567",
        }
        errors, _ = self.validate_json(record)
        self.assertEqual(errors, ["XX.json: contains 1 phone-like string(s)"])
        self.assertNotIn("+15551234567", " ".join(errors))

    def test_rejects_invalid_tax_model_values(self):
        record = {
            "code": "XX",
            "name": "Example",
            "low_budget_country": True,
            "main_religion": "christianity",
            "weather": {},
            "visa_ua": {},
            "tax_calc_model": {
                "label": "Bad model",
                "rent_eur": -1,
                "living_other_eur": 1,
                "pit_rate": 1.2,
                "tax_free_months": 0,
            },
        }
        errors, _ = self.validate_json(record)
        self.assertIn("XX.json: tax_calc_model.rent_eur must be a non-negative number", errors)
        self.assertIn("XX.json: tax_calc_model.pit_rate must be between 0 and 1", errors)


if __name__ == "__main__":
    unittest.main()
