from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from api.models import HistoryEntry

LIST_FIELDS = ("id", "kind", "title", "created_at")


class HistoryListView(APIView):
    def get(self, request):
        entries = HistoryEntry.objects.filter(user_id=request.user.id)
        if request.query_params.get("export"):
            return Response(list(entries.values(*LIST_FIELDS, "result")))
        # shortcut: newest 100 only, add paging when someone needs older entries
        return Response(list(entries.values(*LIST_FIELDS)[:100]))

    def delete(self, request):
        HistoryEntry.objects.filter(user_id=request.user.id).delete()
        return Response(status=204)


class HistoryDetailView(APIView):
    def get(self, request, entry_id):
        entry = get_object_or_404(HistoryEntry, id=entry_id, user_id=request.user.id)
        return Response({field: getattr(entry, field) for field in (*LIST_FIELDS, "result")})

    def delete(self, request, entry_id):
        get_object_or_404(HistoryEntry, id=entry_id, user_id=request.user.id).delete()
        return Response(status=204)
