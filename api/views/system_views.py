import logging

from django.core.cache import cache
from django.db import DatabaseError, connection
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny

logger = logging.getLogger(__name__)

DATA_STATUS_SQL = """
    SELECT
        (SELECT count(DISTINCT metadata->>'file') FROM knowledge_base),
        (SELECT count(*) FROM knowledge_base WHERE embedding IS NOT NULL),
        (SELECT max(effective_date) FROM knowledge_base),
        (SELECT count(DISTINCT hs_code) FROM itc_hs_master WHERE hs_level = 8),
        (SELECT max(updated_at)::date FROM itc_hs_master)
"""


def get_data_status():
    # Cached because the endpoint is public and the counts read whole tables.
    data = cache.get("data_status")
    if data is None:
        with connection.cursor() as cur:
            cur.execute(DATA_STATUS_SQL)
            row = cur.fetchone()
        data = dict(zip(
            ("documents", "passages", "latest_document_date", "hs_codes", "hs_data_last_updated"), row
        ))
        cache.set("data_status", data, 300)
    return data


class SystemStatusView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    def get(self, request):
        try:
            return Response({"status": "ok", "database": "ok", **get_data_status()})
        except DatabaseError:
            logger.exception("Could not read the data status")
            return Response({"status": "degraded", "database": "unavailable"})


class HealthCheckView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    def get(self, request):
        return Response({"status": "ok", "message": "Nirnayo backend running"})
