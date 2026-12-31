import base64
import hashlib
import hmac
import io
import json
import time
from datetime import date
from unittest.mock import patch

import numpy as np
from django.core.cache import cache
from django.db import DatabaseError
from django.test import TestCase, override_settings
from pypdf import PdfWriter
from rest_framework.test import APIClient

from api.authentication import ClerkUser
from api.models import DailyUsage, HistoryEntry, UserDocument, UserPassage
from api.services.llm_service import LLMUnavailable
from api.services.vector_service import VectorService


def client_for(user_id):
    cache.clear()  # the limit for each minute would otherwise count all tests together
    client = APIClient()
    client.force_authenticate(user=ClerkUser({"sub": user_id}))
    return client


def vector(position):
    values = np.zeros(384)
    values[position] = 1
    return values


def add_history(user_id):
    return HistoryEntry.objects.create(user_id=user_id, kind="chat", title="q", result={"answer": "a"})


def add_document(user_id, content="secret price"):
    document = UserDocument.objects.create(user_id=user_id, filename="deal.pdf", page_count=1)
    UserPassage.objects.create(document=document, page=1, content=content, embedding=vector(0))
    return document


class OwnershipTests(TestCase):
    """One user must never read or delete another user's data."""

    def setUp(self):
        self.entry, self.document = add_history("alice"), add_document("alice")
        self.bob = client_for("bob")

    def test_lists_and_export_are_empty_for_others(self):
        for path in ("/api/v1/history", "/api/v1/history?export=1", "/api/v1/documents"):
            self.assertEqual(self.bob.get(path).json(), [], path)
            self.assertEqual(len(client_for("alice").get(path).json()), 1, path)

    def test_others_cannot_open_or_delete(self):
        self.assertEqual(self.bob.get(f"/api/v1/history/{self.entry.id}").status_code, 404)
        self.assertEqual(self.bob.delete(f"/api/v1/history/{self.entry.id}").status_code, 404)
        self.assertEqual(self.bob.delete(f"/api/v1/documents/{self.document.id}").status_code, 404)
        self.bob.delete("/api/v1/history")
        self.bob.delete("/api/v1/documents")
        self.assertEqual((HistoryEntry.objects.count(), UserPassage.objects.count()), (1, 1))

    @patch.object(VectorService, "embed", return_value=vector(0).tolist())
    def test_search_returns_only_own_passages(self, embed):
        self.assertEqual(VectorService().find_user_context("bob", "price"), [])
        found = VectorService().find_user_context("alice", "price")
        self.assertEqual(found[0]["content"], "secret price")
        self.assertEqual(found[0]["metadata"], {"title": "deal.pdf", "page": 1})

    def test_sign_in_is_required(self):
        for path in ("/api/v1/history", "/api/v1/documents", "/api/v1/hs/compliance/"):
            self.assertEqual(APIClient().get(path).status_code, 401, path)

    def test_owner_can_delete_document_and_its_text(self):
        self.assertEqual(client_for("alice").delete(f"/api/v1/documents/{self.document.id}").status_code, 204)
        self.assertEqual(UserPassage.objects.count(), 0)


class UploadTests(TestCase):

    def upload(self, content, name="a.pdf"):
        file = io.BytesIO(content)
        file.name = name
        return client_for("alice").post("/api/v1/documents", {"file": file}, format="multipart")

    def test_unusable_files_are_explained(self):
        blank = io.BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(100, 100)
        writer.write(blank)
        for content, message in ((b"not a pdf", "could not be read"), (blank.getvalue(), "No text")):
            response = self.upload(content)
            self.assertEqual(response.status_code, 400)
            self.assertIn(message, response.json()[0])
        self.assertEqual(UserDocument.objects.count(), 0)

    @patch.object(VectorService, "get_model")
    @patch("api.services.document_service.read_passages", return_value=(2, [(1, "one"), (2, "two")]))
    def test_document_is_stored_with_pages(self, read, model):
        model.return_value.encode.return_value = [vector(0), vector(1)]
        response = self.upload(b"x")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(list(UserPassage.objects.order_by("page").values_list("page", "content")), [(1, "one"), (2, "two")])


class HistoryTests(TestCase):

    @patch("api.views.rag_views.LLMService.get_reasoning", return_value="Yes")
    @patch("api.views.rag_views.VectorService.find_context")
    def test_answer_is_saved_and_survives_a_save_failure(self, find, llm):
        find.return_value = [{"id": "1", "content": "c", "doc_level": "p1", "metadata": {}, "distance": 0.1}]
        client = client_for("alice")
        client.post("/api/v1/ask", {"query": "hello"}, format="json")
        self.assertEqual(HistoryEntry.objects.get().result["answer"], "Yes")
        with patch("api.services.history_service.HistoryEntry.objects.create", side_effect=DatabaseError):
            self.assertEqual(client.post("/api/v1/ask", {"query": "hi"}, format="json").status_code, 200)


SECRET = "whsec_" + base64.b64encode(b"test key").decode()


@override_settings(CLERK_WEBHOOK_SECRET=SECRET)
class AccountDeletionTests(TestCase):

    def setUp(self):
        for user in ("alice", "bob"):
            add_history(user)
            add_document(user)
            DailyUsage.objects.create(user_id=user, day=date.today(), requests=1)

    def send(self, kind="user.deleted", key=b"test key", age=0):
        body = json.dumps({"type": kind, "data": {"id": "alice"}})
        sent = str(int(time.time()) - age)
        signature = base64.b64encode(hmac.new(key, f"msg_1.{sent}.{body}".encode(), hashlib.sha256).digest()).decode()
        return APIClient().post("/api/v1/webhooks/clerk", body, content_type="application/json", headers={
            "svix-id": "msg_1", "svix-timestamp": sent, "svix-signature": f"v1,b2xk v1,{signature}",
        }).status_code

    def owners(self):
        return [set(m.objects.values_list("user_id", flat=True)) for m in (HistoryEntry, UserDocument, DailyUsage)]

    def test_only_the_deleted_user_loses_their_data(self):
        self.assertEqual(self.send(), 204)
        self.assertEqual(self.owners(), [{"bob"}] * 3)
        self.assertEqual(UserPassage.objects.count(), 1)
        self.assertEqual(self.send(), 204)  # Clerk may send it twice

    def test_other_messages_delete_nothing(self):
        self.assertEqual(self.send(kind="user.updated"), 204)
        self.assertEqual(self.send(key=b"wrong key"), 401)
        self.assertEqual(self.send(age=600), 401)
        self.assertEqual(APIClient().post("/api/v1/webhooks/clerk", {}, format="json").status_code, 401)
        with override_settings(CLERK_WEBHOOK_SECRET=""):
            self.assertEqual(self.send(key=b""), 503)
        self.assertEqual(self.owners(), [{"alice", "bob"}] * 3)


@override_settings(DAILY_AI_LIMIT=2)
@patch("api.views.rag_views.VectorService.find_context", return_value=[])
class DailyLimitTests(TestCase):

    def ask(self, user="alice", query="hello"):
        return client_for(user).post("/api/v1/ask", {"query": query}, format="json")

    def test_each_user_has_their_own_limit_that_resets_the_next_day(self, find):
        self.assertEqual([self.ask().status_code for _ in range(3)], [200, 200, 429])
        self.assertIn("2 AI requests", self.ask().json()["detail"])
        self.assertEqual(self.ask("bob").status_code, 200)
        self.assertEqual(client_for("alice").get("/api/v1/history").status_code, 200)
        with patch("api.services.usage_service.today", return_value=date(2100, 1, 1)):
            self.assertEqual(self.ask().status_code, 200)

    def test_failed_requests_do_not_count(self, find):
        find.side_effect = LLMUnavailable
        self.assertEqual([self.ask().status_code for _ in range(3)], [503] * 3)
        self.assertEqual(self.ask(query="").status_code, 400)
        self.assertEqual(DailyUsage.objects.get().requests, 0)

    def test_every_ai_endpoint_counts(self, find):
        DailyUsage.objects.create(user_id="alice", day=date(2100, 1, 1), requests=2)
        with patch("api.services.usage_service.today", return_value=date(2100, 1, 1)):
            client = client_for("alice")
            for path in ("ask", "hs/ask/", "hs/analyze/", "hs/predict/", "hs/compliance/", "hs/search/"):
                self.assertEqual(client.post(f"/api/v1/{path}", {}, format="json").status_code, 429, path)
            self.assertEqual(client.get("/api/v1/hs/chapter/85/").status_code, 429)
