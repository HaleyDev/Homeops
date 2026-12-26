from rest_framework.exceptions import ValidationError
from rest_framework.views import APIView
from backend.api import ok
from ..models import LLMModelSelection, SelectionCategory
from ..permissions import IsSuperuser
from ..serializers import LLMModelSerializer, SelectionSerializer
from ..services import SelectionError, clear_selection, select_model


class SelectionListView(APIView):
    permission_classes = [IsSuperuser]

    def get(self, request):
        selection_map = {
            selection.category: selection
            for selection in LLMModelSelection.objects.select_related(
                "model__provider"
            ).prefetch_related("model__selections")
        }
        selections = []
        for category in SelectionCategory:
            selection = selection_map.get(category.value)
            selections.append(
                {
                    "category": category.value,
                    "label": category.label,
                    "model": (
                        LLMModelSerializer(selection.model).data if selection else None
                    ),
                }
            )
        return ok(selections)


class SelectionDetailView(APIView):
    permission_classes = [IsSuperuser]

    @staticmethod
    def _validate_category(category):
        if category not in SelectionCategory.values:
            raise ValidationError("Unsupported model category.")

    def put(self, request, category):
        self._validate_category(category)
        serializer = SelectionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            model = select_model(category, serializer.validated_data["model_id"])
        except SelectionError as exc:
            raise ValidationError(str(exc)) from exc
        return ok(
            LLMModelSerializer(model).data,
            message="当前模型已更新，将从下一轮对话开始生效。",
        )

    def delete(self, request, category):
        self._validate_category(category)
        try:
            clear_selection(category)
        except SelectionError as exc:
            raise ValidationError(str(exc)) from exc
        return ok(message="当前模型选择已清除。")
