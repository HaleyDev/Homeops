from rest_framework import serializers


class SelectionSerializer(serializers.Serializer):
    model_id = serializers.IntegerField(min_value=1)
