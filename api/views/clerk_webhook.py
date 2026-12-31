import base64
import hashlib
import hmac
import json
import logging
import time

from django.conf import settings
from django.db import transaction
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from api.models import DailyUsage, HistoryEntry, UserDocument

logger = logging.getLogger(__name__)

MAX_AGE = 300  # seconds, so that a recorded message cannot be sent again later


def is_from_clerk(headers, body):
    """Check the signature that Clerk (through Svix) puts on each message."""
    sent = headers.get("svix-timestamp", "")
    if not (sent.isascii() and sent.isdigit()) or abs(time.time() - int(sent)) > MAX_AGE:
        return False
    key = base64.b64decode(settings.CLERK_WEBHOOK_SECRET.removeprefix("whsec_"))
    message = f"{headers.get('svix-id', '')}.{sent}.".encode() + body
    expected = b"v1," + base64.b64encode(hmac.new(key, message, hashlib.sha256).digest())
    # Several signatures arrive while the secret is being changed.
    return any(hmac.compare_digest(expected, given.encode()) for given in headers.get("svix-signature", "").split())


class ClerkWebhookView(APIView):
    """Deletes a user's data after their account is deleted, in the app or in the Clerk dashboard."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    def post(self, request):
        if not settings.CLERK_WEBHOOK_SECRET:
            logger.error("CLERK_WEBHOOK_SECRET is not set, so deleted accounts keep their data")
            return Response(status=503)  # Clerk tries again later
        if not is_from_clerk(request.headers, request.body):
            return Response(status=401)

        event = json.loads(request.body)
        user_id = event.get("data", {}).get("id")
        if event.get("type") == "user.deleted" and user_id:
            with transaction.atomic():
                for model in (HistoryEntry, UserDocument, DailyUsage):
                    model.objects.filter(user_id=user_id).delete()
            logger.info("Deleted the data of a deleted account")
        return Response(status=204)
