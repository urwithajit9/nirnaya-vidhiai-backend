from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from api.services.history_service import save_history
from api.services.usage_service import DailyLimitMixin
from hs.serializers import HSPredictSerializer
from hs.services.predict_service import HSPredictService


class HSPredictView(DailyLimitMixin, APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):

        serializer = HSPredictSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        result = HSPredictService().predict(**serializer.validated_data)
        if result["predictions"]:
            save_history(request, "hs_predict", serializer.validated_data["description"], result)
        return Response(result)
