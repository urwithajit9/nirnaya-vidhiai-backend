from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from hs.serializers import HSPredictSerializer
from hs.services.predict_service import HSPredictService


class HSPredictView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):

        serializer = HSPredictSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        return Response(HSPredictService().predict(**serializer.validated_data))
