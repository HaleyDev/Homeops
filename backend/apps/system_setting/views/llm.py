from django.db.models import ProtectedError
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.viewsets import ModelViewSet
from backend.api import ApiResponseMixin, ok
from ..models import LLMModel, LLMProvider
from ..permissions import IsSuperuser
from ..serializers import LLMModelSerializer, LLMProviderSerializer


class ModelInUse(APIException):
    status_code = 409
    default_detail = "该模型配置已被知识库向量使用，不能删除。"
    default_code = "model_in_use"


def delete_model_configuration(instance):
    try:
        instance.delete()
    except ProtectedError as exc:
        raise ModelInUse() from exc


class LLMProviderViewSet(ApiResponseMixin, ModelViewSet):
    queryset = LLMProvider.objects.all()
    serializer_class = LLMProviderSerializer
    permission_classes = [IsSuperuser]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user, updated_by=self.request.user)

    def perform_update(self, serializer):
        serializer.save(updated_by=self.request.user)

    def perform_destroy(self, instance):
        if instance.models.filter(selections__isnull=False).exists():
            raise ValidationError(
                "This provider contains the currently selected model. "
                "Change the selection first."
            )
        delete_model_configuration(instance)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        self.perform_destroy(instance)
        return ok(message="供应商已删除。")


class LLMModelViewSet(ApiResponseMixin, ModelViewSet):
    queryset = (
        LLMModel.objects.select_related("provider").prefetch_related("selections").all()
    )
    serializer_class = LLMModelSerializer
    permission_classes = [IsSuperuser]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def perform_destroy(self, instance):
        if instance.selections.exists():
            raise ValidationError(
                "The currently selected model cannot be deleted. "
                "Change the selection first."
            )
        delete_model_configuration(instance)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        self.perform_destroy(instance)
        return ok(message="模型已删除。")
