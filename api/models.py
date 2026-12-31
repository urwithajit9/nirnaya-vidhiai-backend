import uuid

from django.db import models
from pgvector.django import VectorField


class HistoryEntry(models.Model):
    """A question or lookup and its result, visible only to the user who made it."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user_id = models.CharField(max_length=64)
    kind = models.CharField(max_length=20)  # chat, hs_ask, hs_predict or compliance
    title = models.TextField()
    result = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "user_history"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user_id", "-created_at"], name="idx_history_user")]


class UserDocument(models.Model):
    """A user's private PDF. Only its text is stored, not the file."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user_id = models.CharField(max_length=64, db_index=True)
    filename = models.CharField(max_length=200)
    page_count = models.IntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "user_document"
        ordering = ["-created_at"]


class UserPassage(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document = models.ForeignKey(UserDocument, on_delete=models.CASCADE, related_name="passages")
    page = models.IntegerField()
    content = models.TextField()
    embedding = VectorField(dimensions=384)

    class Meta:
        db_table = "user_passage"


class DailyUsage(models.Model):
    """How many AI requests a user made on the last day they used the AI. One row for each user."""

    user_id = models.CharField(max_length=64, primary_key=True)
    day = models.DateField()
    requests = models.IntegerField()

    class Meta:
        db_table = "user_daily_usage"
