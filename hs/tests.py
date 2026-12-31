from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from api.services.llm_service import LLMUnavailable
from api.tests import signed_in_client
from hs.models import ItcHsMaster
from hs.services.ask_service import HSAskService
from hs.services.codes import extract_hs_codes
from hs.services.rag_service import select_conditions
from hs.services.compliance_service import assess, find_requirements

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


class ComplianceTests(SimpleTestCase):

    def test_status_comes_from_the_official_policy(self):
        for policy, conditions, expected in (
            ("Free", "", "free"),
            ("Free", "Subject to BIS", "conditions"),
            ("Restricted", "", "restricted"),
            ("STE (State Trading Enterprise)", "", "restricted"),
            ("Prohibited", "However, allowed for EOUs", "prohibited"),
            ("", "", "unknown"),
            (None, "", "unknown"),
            ("Something new", "", "unknown"),
        ):
            self.assertEqual(assess(policy, conditions)[0], expected, policy)

    def test_requirements_are_read_from_the_conditions(self):
        self.assertEqual(
            find_requirements("Free if CIF value is above Rs 100, subject to BIS standards"),
            ["BIS certification", "Minimum price"],
        )


class ChapterConditionTests(SimpleTestCase):
    CHAPTER = "1. Needs BIS\n2. Needs a permit\nfrom the port\n3. Needs a licence"

    def test_only_the_named_conditions_are_used(self):
        for reference, expected in (
            ("Subject to Policy Condition 2 of the Chapter", "2. Needs a permit\nfrom the port"),
            ("Subject to Policy Condition No.3 of Chapter-1", "3. Needs a licence"),
            ("Policy Condition (1) and Policy Condition (3) of the Chapter", "1. Needs BIS\n3. Needs a licence"),
            ("Subject to Policy Condition 1 &3of the Chapter", "1. Needs BIS\n3. Needs a licence"),
        ):
            self.assertEqual(select_conditions(reference, self.CHAPTER), expected, reference)

    def test_unclear_references_are_not_guessed(self):
        self.assertIsNone(select_conditions("See the chapter", self.CHAPTER))
        self.assertIsNone(select_conditions("Policy Condition 9 of the Chapter", self.CHAPTER))
        self.assertIsNone(select_conditions("Policy Condition 1 to 3 of the Chapter", self.CHAPTER))
        self.assertIsNone(select_conditions("Policy Condition 2 of the Chapter", "1. a\n1. b\n2. c"))


class AskContextTests(SimpleTestCase):

    @patch("hs.services.ask_service.ItcHsMaster.objects")
    def test_short_code_includes_its_eight_digit_codes(self, objects):
        objects.filter.return_value.order_by.return_value = []
        HSAskService().get_structured_context(["1101"], "export")
        self.assertIn(("hs_code__startswith", "1101"), str_leaves(objects.filter.call_args.args[0]))


@patch("hs.services.ask_service.VectorService.find_context", return_value=[])
@patch("hs.services.ask_service.LLMService.get_reasoning", return_value="No authorisation is needed.")
@patch("hs.services.ask_service.HSAskService.get_structured_context", return_value="HS DATA")
class AskPolicyTests(TestCase):

    def ask(self, question):
        return signed_in_client().post(
            "/api/v1/hs/ask/", {"question": question, "schedule_type": "import"}, format="json"
        ).json()

    @patch("hs.services.ask_service.ItcHsMaster.objects")
    def test_official_policy_does_not_depend_on_the_ai(self, objects, *mocks):
        objects.filter.return_value = [
            ItcHsMaster(hs_code="71069221", schedule_type="import", policy="Restricted", metadata={"path": "Silver"})
        ]
        policy = self.ask("Is 7106.92.21 allowed?")["policies"][0]
        self.assertEqual((policy["hs_code"], policy["status"]), ("71069221", "restricted"))
        self.assertIn("DGFT authorisation", policy["message"])

    def test_a_question_without_a_full_code_has_no_policy(self, *mocks):
        self.assertEqual(self.ask("What is the policy for 7106 since 2024?")["policies"], [])


class SearchTests(TestCase):

    @patch("hs.views.search.HSSearchService.search")
    def test_results_include_the_conditions(self, search):
        # Without them, the page would show a code with conditions as plain "Free".
        search.return_value = [ItcHsMaster(hs_code="85076000", policy="Free", policy_conditions="BIS")], None
        body = signed_in_client().post("/api/v1/hs/search/", {"query": "battery", "schedule_type": "import"}, format="json").json()
        self.assertEqual(body["results"][0]["policy_conditions"], "BIS")


def str_leaves(q):
    return [leaf for child in q.children
            for leaf in (str_leaves(child) if hasattr(child, "children") else [child])]


@patch("hs.services.predict_service.VectorService.embed", return_value=[0.0])
@patch("hs.services.predict_service.HSPredictRepository.hybrid_search")
@patch("hs.services.predict_service.LLMService.get_reasoning")
class PredictTests(TestCase):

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

    def test_codes_are_shown_when_the_ai_is_down(self, llm, search, embed):
        search.return_value = [dict(c) for c in CANDIDATES]
        llm.side_effect = LLMUnavailable()
        body = self.predict()
        self.assertEqual([p["hs_code"] for p in body["predictions"]], ["85044030", "85044090"])
        self.assertIsNone(body["explanation"])

    @patch("hs.services.compliance_service.HSRAGService")
    @patch("hs.services.compliance_service.HSService.get_by_code")
    def test_report_without_a_code_works_when_the_ai_is_down(self, get_by_code, rag, llm, search, embed):
        search.return_value = [dict(c) for c in CANDIDATES]
        llm.side_effect = LLMUnavailable()
        get_by_code.return_value = ItcHsMaster(hs_code="85044030", schedule_type="import", policy="Free", hs_level=8)
        rag.return_value.chapter_conditions.return_value = None
        rag.return_value.build_context_for_hs.return_value = ("", [])
        response = signed_in_client().post(
            "/api/v1/hs/compliance/", {"description": "phone charger", "schedule_type": "import"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual((response.json()["hs_code"], response.json()["summary"]), ("85044030", None))
        llm.assert_called_once()  # the user must not wait for a second timeout

    def test_unrelated_input_returns_nothing(self, llm, search, embed):
        search.return_value = [{**CANDIDATES[0], "vector_score": 0.1}]
        self.assertEqual(self.predict()["predictions"], [])
        llm.assert_not_called()
