import json
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from .. import builtin
from ..models import Skill


class Conflict(APIException):
    status_code = 409
    default_detail = 'Resource conflict.'
    default_code = 'skill_hub_conflict'


class PayloadTooLarge(APIException):
    status_code = 413
    default_detail = 'Uploaded file is too large.'
    default_code = 'skill_hub_payload_too_large'


def _get_skill(name):
    return get_object_or_404(Skill, name=name)


def _reject_builtin(name):
    if builtin.is_builtin_name(name):
        raise PermissionDenied('Built-in Skills are read-only and managed in Git.')


def _get_upload(request):
    files = request.FILES.getlist('file')
    if len(files) != 1:
        raise ValidationError({'file': 'Exactly one file must be uploaded.'})
    return files[0]


def _parse_tags(request):
    """tags 支持重复表单字段或 JSON 字符串数组；未携带返回 None。"""
    if 'tags' not in request.data:
        return None
    if not hasattr(request.data, 'getlist'):
        return request.data['tags']
    values = request.data.getlist('tags')
    if len(values) == 1:
        text = values[0].strip()
        if not text:
            return []
        if text.startswith('['):
            try:
                return json.loads(text)
            except json.JSONDecodeError as exc:
                raise ValidationError(
                    {'tags': 'Tags must be a JSON array or repeated form fields.'}
                ) from exc
    return values


def _upload_errors(exc):
    raise ValidationError(exc.report)
