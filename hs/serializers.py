from rest_framework import serializers

SCHEDULE_TYPES = ["import", "export"]


class HSPredictSerializer(serializers.Serializer):
    description = serializers.CharField(max_length=1000)
    schedule_type = serializers.ChoiceField(choices=SCHEDULE_TYPES)


class ComplianceSerializer(HSPredictSerializer):
    hs_code = serializers.CharField(max_length=10, required=False, allow_blank=True)


class HSAnalyzeSerializer(serializers.Serializer):
    hs_code = serializers.CharField(max_length=10)
    schedule_type = serializers.ChoiceField(choices=SCHEDULE_TYPES)


class HSSearchSerializer(serializers.Serializer):
    query = serializers.CharField(max_length=500)
    schedule_type = serializers.ChoiceField(choices=SCHEDULE_TYPES)


class HSAskSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=1000)
    schedule_type = serializers.ChoiceField(choices=SCHEDULE_TYPES, default="import")


class HSChapterSerializer(serializers.Serializer):
    schedule_type = serializers.ChoiceField(choices=SCHEDULE_TYPES, default="import")
