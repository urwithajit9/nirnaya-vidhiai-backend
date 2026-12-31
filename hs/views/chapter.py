from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from api.services.usage_service import DailyLimitMixin
from hs.serializers import HSChapterSerializer
from hs.services.chapter_service import HSChapterService


class HSChapterView(DailyLimitMixin, APIView):

    permission_classes = [IsAuthenticated]

    def get(self, request, chapter_num):

        serializer = HSChapterSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        schedule_type = serializer.validated_data["schedule_type"]

        service = HSChapterService()

        records, overview = service.get_chapter(chapter_num, schedule_type)

        return Response(
            {
                "chapter": chapter_num,
                "overview": overview,
                "codes": [
                    {
                        "hs_code": r.hs_code,
                        "description": r.description,
                        "policy": r.policy,
                    }
                    for r in records
                ],
            }
        )
