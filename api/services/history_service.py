import json
import logging

from django.core.serializers.json import DjangoJSONEncoder
from django.db import DatabaseError

from api.models import HistoryEntry

logger = logging.getLogger(__name__)


def save_history(request, kind, title, result):
    """Save a result for the user. A failure here must not lose the answer they waited for."""
    try:
        HistoryEntry.objects.create(
            user_id=request.user.id,
            kind=kind,
            title=title,
            result=json.loads(json.dumps(result, cls=DjangoJSONEncoder)),
        )
    except DatabaseError:
        logger.exception("Could not save history")
