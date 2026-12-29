from unittest.mock import Mock, patch

import requests
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from api.authentication import ClerkUser
from api.services.prompt_service import system_prompt
from api.services.vector_service import VectorService
from api.services.llm_service import (
    MAX_CONTEXT_CHARS,
    MAX_PROMPT_CHARS,
    LLMService,
    LLMUnavailable,
    format_sources,
)
from hs.services.prompt_service import QA_SYSTEM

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
        for system in (system_prompt, QA_SYSTEM):
            LLMService().get_reasoning("q" * 999 + "?", "c", system)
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


class VectorServiceTests(SimpleTestCase):

    @patch("api.services.vector_service.connection")
    @patch("api.services.vector_service.VectorService.embed", return_value=[0.0])
    def test_metadata_is_decoded(self, embed, connection):
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchall.return_value = [("1", "text", "p1", '{"title": "Notice"}', 0.2)]
        self.assertEqual(VectorService().find_context("q")[0]["metadata"], {"title": "Notice"})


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
        self.assertEqual(response.json(), {"answer": "Yes [1].", "sources": [SOURCE]})

    @patch("api.views.rag_views.LLMService.get_reasoning", side_effect=LLMUnavailable)
    @patch("api.views.rag_views.VectorService.find_context", return_value=[SOURCE])
    def test_llm_failure_is_503(self, find, llm):
        response = signed_in_client().post("/api/v1/ask", {"query": "hello"}, format="json")
        self.assertEqual(response.status_code, 503)
        self.assertIn("detail", response.json())
