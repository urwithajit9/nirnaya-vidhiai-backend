import io
from unittest.mock import patch

import numpy as np
from django.db import DatabaseError
from django.test import TestCase
from pypdf import PdfWriter
from rest_framework.test import APIClient

from api.authentication import ClerkUser
from api.models import HistoryEntry, UserDocument, UserPassage
from api.services.vector_service import VectorService


def client_for(user_id):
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
