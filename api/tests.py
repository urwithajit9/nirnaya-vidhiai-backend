from unittest.mock import Mock, patch

import requests
from django.apps import apps
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from api.authentication import ClerkUser
from api.services.prompt_service import NEXT_QUESTIONS_RULES, system_prompt
from api.services.vector_service import VectorService
from api.services.llm_service import (
    MAX_CONTEXT_CHARS,
    MAX_PROMPT_CHARS,
    LLMService,
    LLMUnavailable,
    format_sources,
    name_hs_code,
    split_next_questions,
)
from hs.services.prompt_service import ANALYSIS_SYSTEM, QA_SYSTEM

SOURCE = {
    "id": "1",
    "content": "Imports need a licence.",
    "doc_level": "p1",
    "metadata": {"title": "Notification 49/2025-26"},
    "distance": 0.3,
}


def signed_in_client():
    client = APIClient()
    client.force_authenticate(user=ClerkUser({"sub": "user_1"}))
    return client


class LLMServiceTests(SimpleTestCase):

    @patch("api.services.llm_service.requests.post")
    def test_request_stays_within_service_limits(self, post):
        post.return_value = Mock(json=lambda: {"answer": "ok"})
        LLMService().get_reasoning("q" * 5000, "c" * 50000)
        payload = post.call_args.kwargs["json"]
        self.assertLessEqual(len(payload["prompt"]), MAX_PROMPT_CHARS)
        self.assertLessEqual(len(payload["context"]), MAX_CONTEXT_CHARS)

    @patch("api.services.llm_service.requests.post")
    def test_longest_question_is_not_cut(self, post):
        post.return_value = Mock(json=lambda: {"answer": "ok"})
        for system in (system_prompt, QA_SYSTEM, ANALYSIS_SYSTEM):
            LLMService().get_reasoning("q" * 999 + "?", "c", system + NEXT_QUESTIONS_RULES)
            prompt = post.call_args.kwargs["json"]["prompt"]
            self.assertTrue(prompt.endswith("q?"))

    @patch("api.services.llm_service.requests.post", side_effect=requests.Timeout)
    def test_timeout_is_reported_as_unavailable(self, post):
        with self.assertRaises(LLMUnavailable):
            LLMService().get_reasoning("q", "c")

    def test_every_source_is_represented(self):
        text = format_sources([{**SOURCE, "content": "x" * 9000}] * 5, 4000)
        self.assertLessEqual(len(text), 4000)
        for number in range(1, 6):
            self.assertIn(f"[{number}] Notification 49/2025-26", text)


class NextQuestionsTests(SimpleTestCase):

    def test_common_formats(self):
        questions = ["Who needs an IEC?", "Is 8504.40.30 free to import?"]
        for text in (
            "Yes [1].\n\nNEXT QUESTIONS:\n- Who needs an IEC?\n- Is 8504.40.30 free to import?",
            "Yes [1].\n**Next questions:**\n1. Who needs an IEC? [2]\n2. **Is 8504.40.30 free to import?**\n3. Which docu",
            "Yes [1].\n### Next Questions\n\n* Who needs an IEC?\n* Who needs an IEC?\n* Is 8504.40.30 free to import?",
        ):
            self.assertEqual(split_next_questions(text), ("Yes [1].", questions), text)

    def test_an_answer_without_questions_is_unchanged(self):
        self.assertEqual(split_next_questions("Ask DGFT the next questions?"), ("Ask DGFT the next questions?", []))

    @patch("api.services.llm_service.LLMService.get_reasoning")
    def test_invented_codes_and_the_same_question_are_dropped(self, llm):
        llm.return_value = "Yes.\nNEXT QUESTIONS:\n- Is 99999999 free?\n- Is 85044030 free?\n- What is IEC?"
        self.assertEqual(
            LLMService().answer_with_next_questions("What is IEC?", "HS Code: 85044030"),
            ("Yes.", ["Is 85044030 free?"]),
        )

    def test_each_question_names_the_code(self):
        for question, expected in (
            ("Is 7106.92.21 free?", "Is 7106.92.21 free?"),
            ("Is HS Code 71069229 restricted?", "Is HS Code 71069229 restricted?"),
            ("What is the policy under HS Code 710692?", "What is the policy under HS Code 710692?"),
            ("Who may import this HS code?", "Who may import HS code 71069221?"),
            ("What does FTP 2023 allow?", "What does FTP 2023 allow for HS code 71069221?"),
            ("What does Policy Condition 7 allow?", "What does Policy Condition 7 allow for HS code 71069221?"),
        ):
            self.assertEqual(name_hs_code(question, "71069221"), expected)


class VectorServiceTests(SimpleTestCase):

    @patch("api.services.vector_service.connection")
    @patch("api.services.vector_service.VectorService.embed", return_value=[0.0])
    def test_metadata_is_decoded(self, embed, connection):
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchall.return_value = [("1", "text", "p1", '{"title": "Notice"}', 0.2)]
        self.assertEqual(VectorService().find_context("q")[0]["metadata"], {"title": "Notice"})


class PrivacyTests(TestCase):

    def test_every_table_with_user_data_has_row_level_security(self):
        # Without it, Supabase's public role can read the table.
        with connection.cursor() as cur:
            cur.execute("SELECT relname FROM pg_class WHERE relrowsecurity")
            protected = {name for (name,) in cur.fetchall()}
        self.assertLessEqual({m._meta.db_table for m in apps.get_app_config("api").get_models()}, protected)

    @override_settings(CORS_ALLOWED_ORIGINS=["https://nirnayo.in"])
    @patch("api.authentication.get_jwks_client")
    @patch("api.authentication.jwt.decode")
    def test_tokens_made_for_another_site_are_refused(self, decode, jwks):
        client = APIClient(HTTP_AUTHORIZATION="Bearer token")
        for site, status in (("https://nirnayo.in", 200), ("https://evil.example", 401)):
            decode.return_value = {"sub": "user_1", "azp": site}
            self.assertEqual(client.get("/api/v1/history").status_code, status, site)


class AskViewTests(TestCase):

    def test_sign_in_is_required(self):
        response = APIClient().post("/api/v1/ask", {"query": "hello"}, format="json")
        self.assertEqual(response.status_code, 401)

    @override_settings(CLERK_ISSUER="https://clerk.invalid")
    def test_malformed_token_is_401(self):
        client = APIClient(HTTP_AUTHORIZATION="Bearer nonsense")
        response = client.post("/api/v1/ask", {"query": "hello"}, format="json")
        self.assertEqual(response.status_code, 401)

    def test_top_k_is_limited(self):
        response = signed_in_client().post(
            "/api/v1/ask", {"query": "hello", "top_k": 500}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    @patch("api.views.rag_views.LLMService.get_reasoning", return_value="Yes [1].")
    @patch("api.views.rag_views.VectorService.find_context", return_value=[SOURCE])
    def test_answer_includes_sources(self, find, llm):
        response = signed_in_client().post("/api/v1/ask", {"query": "hello"}, format="json")
        self.assertEqual(response.json(), {"answer": "Yes [1].", "sources": [SOURCE], "next_questions": []})

    @patch("api.views.rag_views.LLMService.get_reasoning", side_effect=LLMUnavailable)
    @patch("api.views.rag_views.VectorService.find_context", return_value=[SOURCE])
    def test_llm_failure_is_503(self, find, llm):
        response = signed_in_client().post("/api/v1/ask", {"query": "hello"}, format="json")
        self.assertEqual(response.status_code, 503)
        self.assertIn("detail", response.json())
