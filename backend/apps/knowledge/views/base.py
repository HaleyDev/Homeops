from rest_framework.exceptions import APIException, ValidationError


class TaskDispatchFailed(APIException):
    status_code = 503
    default_detail = "向量化任务投递失败，请重试。"
    default_code = "knowledge_dispatch_failed"


def _validate_path_ids(kwargs):
    for field in ("pk", "knowledge_base_id", "document_id"):
        value = kwargs.get(field)
        if value is None:
            continue
        try:
            value = int(value)
        except (TypeError, ValueError) as exc:
            raise ValidationError({field: "ID 必须是正整数。"}) from exc
        if value < 1:
            raise ValidationError({field: "ID 必须是正整数。"})
