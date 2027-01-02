from rest_framework import serializers


class CodeReviewOverviewQuerySerializer(serializers.Serializer):
    days = serializers.ChoiceField(choices=(7, 14, 30), default=14)
