from rest_framework.response import Response
from rest_framework.views import APIView

from api.services.history_service import save_history
from api.services.usage_service import DailyLimitMixin
from hs.serializers import ComplianceSerializer
from hs.services.compliance_service import ComplianceService


class ComplianceView(DailyLimitMixin, APIView):

    def post(self, request):
        serializer = ComplianceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        report = ComplianceService().report(**serializer.validated_data)
        if not report:
            return Response(
                {"detail": "No matching eight-digit HS code was found in this schedule."}, status=404
            )
        save_history(request, "compliance", serializer.validated_data["description"], report)
        return Response(report)
