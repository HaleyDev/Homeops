from django.db import transaction
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from backend.api import ApiResponseMixin

from .models import CodeReviewRun
from .serializers import (
    CodeReviewRunCreateSerializer,
    CodeReviewRunResultSerializer,
    CodeReviewRunSerializer,
)
from .tasks import dispatch_code_review


class CodeReviewRunViewSet(
    ApiResponseMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.ListModelMixin,
    viewsets.GenericViewSet,
):
    """Code Review 任务创建、列表、状态查询和结果查询的基础接口。"""

    queryset = CodeReviewRun.objects.all()
    serializer_class = CodeReviewRunSerializer
    permission_classes = [AllowAny]
    http_method_names = ['get', 'post', 'head', 'options']

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            run = serializer.save()
            transaction.on_commit(lambda: dispatch_code_review(run.id))
        return Response(serializer.data, status=status.HTTP_202_ACCEPTED)

    def get_serializer_class(self):
        if self.action == 'create':
            return CodeReviewRunCreateSerializer
        if self.action == 'result':
            return CodeReviewRunResultSerializer
        return super().get_serializer_class()

    @action(detail=True, methods=['get'])
    def result(self, request, *args, **kwargs):
        run = self.get_object()
        serializer = self.get_serializer(run)
        return Response(serializer.data)
