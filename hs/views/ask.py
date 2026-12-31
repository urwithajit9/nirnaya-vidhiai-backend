from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from api.services.history_service import save_history
from api.services.usage_service import DailyLimitMixin
from hs.serializers import HSAskSerializer
from hs.services.ask_service import HSAskService


class HSAskView(DailyLimitMixin, APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):

        serializer = HSAskSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        question = serializer.validated_data["question"]

        service = HSAskService()
        schedule_type = serializer.validated_data["schedule_type"]
        answer, sources, next_questions = service.ask(question, schedule_type)

        result = {
            "answer": answer,
            "sources": sources,
            "policies": service.get_policies(question, schedule_type),
            "next_questions": next_questions,
        }
        save_history(request, "hs_ask", question, result)
        return Response(result)
