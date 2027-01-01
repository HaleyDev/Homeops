from django.db.models import Q
from django.http import HttpResponse
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView
from backend.api import ApiResponseMixin, ok
from .. import builtin, services, storage, validators
from ..models import Skill, SkillVersion
from ..pagination import SkillHubPagination
from ..permissions import can_manage_skill
from ..serializers import SkillListSerializer, SkillVersionSerializer
from .base import (
    Conflict,
    PayloadTooLarge,
    _get_skill,
    _get_upload,
    _parse_tags,
    _reject_builtin,
    _upload_errors,
)


class SkillListView(ApiResponseMixin, APIView):
    parser_classes = [MultiPartParser, FormParser]

    def get(self, request):
        kind = request.query_params.get('kind', '').strip()
        if kind and kind not in {'builtin', 'custom'}:
            raise ValidationError({'kind': 'Only builtin or custom is supported.'})
        keyword = request.query_params.get('keyword', '').strip()
        tags = [
            tag.strip()
            for tag in request.query_params.getlist('tag')
            if tag.strip()
        ]

        builtin_items = (
            builtin.list_builtin_list_items(keyword=keyword, tags=tags)
            if kind != 'custom'
            else []
        )
        paginator = SkillHubPagination()
        if kind == 'builtin':
            page = paginator.paginate_queryset(builtin_items, request)
            return paginator.get_paginated_response(page)

        queryset = (
            Skill.objects.select_related('owner', 'published_version')
            .prefetch_related('versions')
            .order_by('-updated_at', '-id')
        )
        if keyword:
            queryset = queryset.filter(
                Q(name__icontains=keyword)
                | Q(versions__description__icontains=keyword)
            ).distinct()
        for tag in tags:
            queryset = queryset.filter(tags__contains=[tag])

        if not builtin_items:
            page = paginator.paginate_queryset(queryset, request)
            serializer = SkillListSerializer(
                page, many=True, context={'request': request}
            )
            return paginator.get_paginated_response(serializer.data)

        custom_items = SkillListSerializer(
            queryset, many=True, context={'request': request}
        ).data
        page = paginator.paginate_queryset(
            [*builtin_items, *custom_items], request
        )
        return paginator.get_paginated_response(page)

    def post(self, request):
        uploaded = _get_upload(request)
        raw_tags = _parse_tags(request)
        try:
            version = services.upload_skill(
                uploaded,
                request.data.get('version', ''),
                raw_tags,
                request.user,
            )
        except services.InvalidUploadError as exc:
            _upload_errors(exc)
        except services.PayloadTooLargeError as exc:
            raise PayloadTooLarge(str(exc)) from exc
        except services.ConflictError as exc:
            raise Conflict(str(exc)) from exc
        except services.OwnerPermissionError as exc:
            raise PermissionDenied(str(exc)) from exc
        return ok(
            SkillVersionSerializer(
                version, context={'published_version_id': version.id}
            ).data,
            message='上传成功。',
            status_code=status.HTTP_201_CREATED,
        )


class SkillValidateView(ApiResponseMixin, APIView):
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        uploaded = _get_upload(request)
        try:
            report = services.dry_run(uploaded)
        except services.InvalidUploadError as exc:
            return ok(exc.report)
        except services.PayloadTooLargeError as exc:
            raise PayloadTooLarge(str(exc)) from exc
        return ok(report)


class SkillTagsView(ApiResponseMixin, APIView):
    def get(self, request):
        return ok({'items': services.tag_summary()})


class SkillDetailView(ApiResponseMixin, APIView):
    def patch(self, request, name):
        _reject_builtin(name)
        skill = _get_skill(name)
        if not can_manage_skill(request.user, skill):
            raise PermissionDenied('Only the owner or a superuser can modify this Skill.')
        raw_tags = _parse_tags(request)
        if raw_tags is None:
            raise ValidationError({'tags': 'Tags are required.'})
        tags, issues = validators.normalize_tags(raw_tags)
        if issues:
            raise ValidationError({'tags': [issue.message for issue in issues]})
        services.update_tags(skill, tags)
        return ok(
            SkillListSerializer(skill, context={'request': request}).data,
            message='Skill 已更新。',
        )

    def delete(self, request, name):
        _reject_builtin(name)
        skill = _get_skill(name)
        if not can_manage_skill(request.user, skill):
            raise PermissionDenied('Only the owner or a superuser can delete this Skill.')
        services.delete_skill(skill)
        return ok(message='Skill 已删除。')


class SkillVersionListView(ApiResponseMixin, APIView):
    def get(self, request, name):
        if builtin.is_builtin_name(name):
            item = builtin.get_builtin_version_item(name)
            if item is None:
                raise NotFound('Built-in Skill file not found.')
            return ok({'items': [item]})
        skill = _get_skill(name)
        published = services.published_version(skill)
        versions = skill.versions.select_related('uploaded_by', 'skill').order_by(
            '-created_at', '-id'
        )
        return ok(
            {
                'items': SkillVersionSerializer(
                    versions,
                    many=True,
                    context={'published_version_id': published.id if published else None},
                ).data
            }
        )


class SkillVersionDetailView(ApiResponseMixin, APIView):
    def delete(self, request, name, version):
        _reject_builtin(name)
        skill = _get_skill(name)
        if not can_manage_skill(request.user, skill):
            raise PermissionDenied('Only the owner or a superuser can delete this Skill.')
        try:
            services.delete_version(skill, version)
        except SkillVersion.DoesNotExist as exc:
            raise NotFound('Version not found.') from exc
        return ok(message='版本已删除。')


class SkillVersionPublishView(ApiResponseMixin, APIView):
    def post(self, request, name, version):
        _reject_builtin(name)
        skill = _get_skill(name)
        if not can_manage_skill(request.user, skill):
            raise PermissionDenied('Only the owner or a superuser can publish versions.')
        try:
            published = services.publish_version(skill, version)
        except SkillVersion.DoesNotExist as exc:
            raise NotFound('Version not found or cannot be published.') from exc
        return ok(
            SkillVersionSerializer(
                published, context={'published_version_id': published.id}
            ).data,
            message='版本已发布。',
        )


class SkillDownloadView(APIView):
    """ZIP 下载：公开无鉴权；不带 version 时下载发布版本。"""

    permission_classes = [AllowAny]

    def _resolve_version(self, name, version):
        skill = _get_skill(name)
        if version is None:
            target = services.published_version(skill)
        else:
            target = skill.versions.filter(
                version=version, status=SkillVersion.Status.READY
            ).first()
        if target is None:
            raise NotFound('Version not found or cannot be downloaded.')
        return target

    def get(self, request, name, version=None):
        if builtin.is_builtin_name(name):
            item = builtin.get_builtin_skill(name)
            if item is None or (version is not None and version != item['version']):
                raise NotFound('Version not found or cannot be downloaded.')
            response = HttpResponse(
                item['content'], content_type='text/markdown; charset=utf-8'
            )
            response['Content-Disposition'] = f'attachment; filename="{name}.md"'
            response['Content-Length'] = str(item['size_bytes'])
            response['ETag'] = f'"{item["sha256"]}"'
            return response

        target = self._resolve_version(name, version)
        try:
            data = storage.resolve_key(target.storage_key).read_bytes()
        except FileNotFoundError as exc:
            raise NotFound('File not found.') from exc
        response = HttpResponse(data, content_type='application/zip')
        response['Content-Disposition'] = f'attachment; filename="{target.archive_name}"'
        response['Content-Length'] = len(data)
        response['ETag'] = f'"{target.sha256}"'
        return response

    def head(self, request, name, version=None):
        response = self.get(request, name=name, version=version)
        response.content = b''
        return response
