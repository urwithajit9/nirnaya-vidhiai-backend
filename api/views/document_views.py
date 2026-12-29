from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from api.models import UserDocument
from api.services.document_service import add_document

FIELDS = ("id", "filename", "page_count", "created_at")


class DocumentListView(APIView):
    parser_classes = [MultiPartParser]

    def get(self, request):
        return Response(list(UserDocument.objects.filter(user_id=request.user.id).values(*FIELDS)))

    def post(self, request):
        file = request.FILES.get("file")
        if not file:
            raise ValidationError("Choose a PDF to upload.")
        document = add_document(request.user.id, file)
        return Response({field: getattr(document, field) for field in FIELDS}, status=201)

    def delete(self, request):
        UserDocument.objects.filter(user_id=request.user.id).delete()
        return Response(status=204)


class DocumentDetailView(APIView):
    def delete(self, request, document_id):
        get_object_or_404(UserDocument, id=document_id, user_id=request.user.id).delete()
        return Response(status=204)
