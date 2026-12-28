from rest_framework.views import APIView
from rest_framework.response import Response
from api.serializers import AskRequestSerializer
from api.services.vector_service import VectorService
from api.services.llm_service import LLMService, format_sources


class AskView(APIView):
    def post(self, request):
        serializer = AskRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        query = serializer.validated_data["query"]
        top_k = serializer.validated_data["top_k"]

        sources = VectorService().find_context(query, top_k)
        if not sources:
            return Response({
                "answer": "No relevant information found in the knowledge base.",
                "sources": []
            })
        answer = LLMService().get_reasoning(query, format_sources(sources))

        return Response({"answer": answer, "sources": sources})
