from unittest.mock import patch

from django.test import SimpleTestCase

from api.tests import signed_in_client
from hs.services.ask_service import HSAskService
from hs.services.codes import extract_hs_codes

CANDIDATES = [
    {"id": i, "hs_code": code, "description": "Item", "chapter": 85, "policy": "Free",
     "policy_conditions": None, "vector_score": score, "path": "Chargers > Item"}
    for i, (code, score) in enumerate([("85044030", 0.8), ("85044090", 0.7)])
]


class CodeExtractionTests(SimpleTestCase):

    def test_common_formats(self):
        for text in ("85044030", "8504.40.30", "8504 40 30", "code 8504.40.30."):
            self.assertEqual(extract_hs_codes(text), ["85044030"], text)
        self.assertEqual(extract_hs_codes("8504 and 8504.40"), ["8504", "850440"])
        self.assertEqual(extract_hs_codes("call 9876543210 or 123"), [])


class AskGuardTests(SimpleTestCase):

    @patch("hs.services.ask_service.ItcHsMaster.objects")
    def test_only_unknown_eight_digit_codes_are_flagged(self, objects):
        objects.filter.return_value.values_list.return_value = ["85044030"]
        check = HSAskService().find_unknown_codes
        self.assertEqual(check("Restricted since 2024, see 8504.40.30"), [])
        self.assertEqual(check("Use 99999999"), ["99999999"])


@patch("hs.services.predict_service.VectorService.embed", return_value=[0.0])
@patch("hs.services.predict_service.HSPredictRepository.hybrid_search")
@patch("hs.services.predict_service.LLMService.get_reasoning")
class PredictTests(SimpleTestCase):

    def predict(self):
        return signed_in_client().post(
            "/api/v1/hs/predict/",
            {"description": "phone charger", "schedule_type": "import"},
            format="json",
        ).json()

    def test_llm_choice_comes_first(self, llm, search, embed):
        search.return_value = [dict(c) for c in CANDIDATES]
        llm.return_value = "HS Code: 8504.40.90\nReasoning: charger"
        body = self.predict()
        self.assertEqual([p["hs_code"] for p in body["predictions"]], ["85044090", "85044030"])
        self.assertIn("charger", body["explanation"])

    def test_invented_code_is_ignored(self, llm, search, embed):
        search.return_value = [dict(c) for c in CANDIDATES]
        llm.return_value = "HS Code: 99999999"
        body = self.predict()
        self.assertEqual(body["predictions"][0]["hs_code"], "85044030")
        self.assertIsNone(body["explanation"])

    def test_unrelated_input_returns_nothing(self, llm, search, embed):
        search.return_value = [{**CANDIDATES[0], "vector_score": 0.1}]
        self.assertEqual(self.predict()["predictions"], [])
        llm.assert_not_called()
