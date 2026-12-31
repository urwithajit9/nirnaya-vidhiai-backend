from datetime import datetime
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import connection
from django.db.models import F
from rest_framework.exceptions import APIException

from api.models import DailyUsage

# One statement, so that requests sent at the same time cannot pass the limit together.
TAKE_SQL = """
    INSERT INTO user_daily_usage AS used (user_id, day, requests) VALUES (%(user)s, %(day)s, 1)
    ON CONFLICT (user_id) DO UPDATE
        SET day = excluded.day, requests = CASE WHEN used.day = excluded.day THEN used.requests + 1 ELSE 1 END
        WHERE used.day <> excluded.day OR used.requests < %(limit)s
    RETURNING requests
"""


class DailyLimitReached(APIException):
    status_code = 429
    default_code = "daily_limit"

    def __init__(self):
        super().__init__(
            f"You have used your {settings.DAILY_AI_LIMIT} AI requests for today. "
            "You can ask again after midnight, Indian time."
        )


def today():
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


class DailyLimitMixin:
    """For views that use the AI: counts each request, and gives it back when no result was returned."""

    _counted_on = None

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        day = today()
        with connection.cursor() as cur:
            cur.execute(TAKE_SQL, {"user": request.user.id, "day": day, "limit": settings.DAILY_AI_LIMIT})
            if not cur.fetchone():
                raise DailyLimitReached()
        self._counted_on = day

    def finalize_response(self, request, response, *args, **kwargs):
        if self._counted_on and response.status_code >= 400:
            DailyUsage.objects.filter(user_id=request.user.id, day=self._counted_on).update(requests=F("requests") - 1)
        return super().finalize_response(request, response, *args, **kwargs)
