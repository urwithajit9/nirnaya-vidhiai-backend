from rest_framework import serializers


class AskRequestSerializer(serializers.Serializer):
    query = serializers.CharField(max_length=1000)
    use_my_documents = serializers.BooleanField(default=False)
    top_k = serializers.IntegerField(default=8, min_value=1, max_value=10)
