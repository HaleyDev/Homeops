from django.db.models import Q
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from backend.api import ApiResponseMixin, ok

from ..models import MemoryDocument
from ..serializers import MemoryDocumentSerializer
from ..services import (
    acquire_edit_lock,
    create_memory_document,
    delete_memory_document,
    get_edit_locks_map,
    release_edit_lock,
    renew_edit_lock,
    request_memory_vectorization,
    update_memory_document,
)
from .base import MemoryPagination, can_manage_memory

OWNER_REQUIRED_DETAIL = 'Only the owner or a superuser can perform this action.'


def _get_body_lock_token(request):
    token = request.data.get('lock_token')
    if not isinstance(token, str) or not token:
        raise ValidationError({'lock_token': 'lock_token is required.'})
    return token


class MemoryViewSet(ApiResponseMixin, ModelViewSet):
    serializer_class = MemoryDocumentSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = MemoryPagination
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        queryset = (
            MemoryDocument.objects.filter(status='active')
            .select_related('owner_user')
            .order_by('-updated_at', '-id')
        )
        if self.action != 'list':
            return queryset

        params = self.request.query_params
        keyword = params.get('keyword', '').strip()
        if keyword:
            queryset = queryset.filter(
                Q(title__icontains=keyword) | Q(content__icontains=keyword)
            )
        tag = params.get('tag', '').strip()
        if tag:
            queryset = queryset.filter(tags__contains=[tag])
        platform = params.get('platform')
        if platform is not None and platform != '':
            if platform.strip():
                queryset = queryset.filter(platform=platform.strip())
        vec_status = params.get('vectorization_status', '').strip()
        if vec_status in MemoryDocument.VectorizationStatus.values:
            queryset = queryset.filter(vectorization_status=vec_status)
        if params.get('mine', '').strip().lower() in ('1', 'true'):
            queryset = queryset.filter(owner_user=self.request.user)
        return queryset

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            items = list(page)
            context = self.get_serializer_context()
            context['edit_locks'] = get_edit_locks_map([item.id for item in items])
            serializer = self.get_serializer(page, many=True, context=context)
            return self.get_paginated_response(serializer.data)
        context = self.get_serializer_context()
        items = list(queryset)
        context['edit_locks'] = get_edit_locks_map([item.id for item in items])
        return Response(self.get_serializer(items, many=True, context=context).data)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        document = create_memory_document(
            user=request.user,
            validated_data=serializer.validated_data,
        )
        context = self.get_serializer_context()
        context['edit_locks'] = {}
        return ok(
            self.get_serializer(document, context=context).data,
            message='Memory created.',
            status_code=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        if not can_manage_memory(request.user, instance):
            raise PermissionDenied(detail=OWNER_REQUIRED_DETAIL)
        serializer = self.get_serializer(
            instance,
            data=request.data,
            partial=partial,
        )
        serializer.is_valid(raise_exception=True)
        validated_data = dict(serializer.validated_data)
        lock_token = validated_data.pop('lock_token', None)
        document = update_memory_document(
            document=instance,
            validated_data=validated_data,
            lock_token=lock_token,
        )
        context = self.get_serializer_context()
        context['edit_locks'] = {}
        return ok(
            self.get_serializer(document, context=context).data,
            message='Memory updated.',
        )

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if not can_manage_memory(request.user, instance):
            raise PermissionDenied(detail=OWNER_REQUIRED_DETAIL)
        delete_memory_document(instance)
        return ok(message='Memory deleted.')

    @action(detail=True, methods=['post'], url_path='vectorize')
    def vectorize(self, request, pk=None):
        instance = self.get_object()
        if not can_manage_memory(request.user, instance):
            raise PermissionDenied(detail=OWNER_REQUIRED_DETAIL)
        document = request_memory_vectorization(instance.id)
        context = self.get_serializer_context()
        context['edit_locks'] = {}
        return ok(
            self.get_serializer(document, context=context).data,
            message='Memory vectorization dispatched.',
            status_code=status.HTTP_202_ACCEPTED,
        )

    @action(detail=True, methods=['post'], url_path='edit-lock')
    def edit_lock(self, request, pk=None):
        instance = self.get_object()
        if not can_manage_memory(request.user, instance):
            raise PermissionDenied(detail=OWNER_REQUIRED_DETAIL)
        result = acquire_edit_lock(document=instance, user=request.user)
        return ok(result, message='Edit lock acquired.')

    @action(detail=True, methods=['post'], url_path='edit-lock/renew')
    def edit_lock_renew(self, request, pk=None):
        instance = self.get_object()
        if not can_manage_memory(request.user, instance):
            raise PermissionDenied(detail=OWNER_REQUIRED_DETAIL)
        token = _get_body_lock_token(request)
        result = renew_edit_lock(document_id=instance.id, token=token)
        return ok(result, message='Edit lock renewed.')

    @action(detail=True, methods=['post'], url_path='edit-lock/release')
    def edit_lock_release(self, request, pk=None):
        instance = self.get_object()
        if not can_manage_memory(request.user, instance):
            raise PermissionDenied(detail=OWNER_REQUIRED_DETAIL)
        token = _get_body_lock_token(request)
        release_edit_lock(document_id=instance.id, token=token)
        return ok(message='Edit lock released.')
