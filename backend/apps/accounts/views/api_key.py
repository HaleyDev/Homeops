from django.contrib.auth import get_user_model
from django.http import Http404
from rest_framework import status, viewsets
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.authentication import JWTAuthentication
import structlog
from backend.api import ApiResponseMixin, ok as api_ok
from ..models import UserApiKey
from ..serializers import (
    UserApiKeyCreateSerializer,
    UserApiKeyRenewSerializer,
    UserApiKeySerializer,
    UserApiKeyStatusSerializer,
)
from ..services import create_user_api_key, decrypt_user_api_key


logger = structlog.get_logger(__name__) 


class UserApiKeyViewSet(ApiResponseMixin, viewsets.ModelViewSet):
    """API Key 管理 ViewSet（JWT 登录可调）

    超管可管理全部用户的 Key（列表支持 user_id 过滤，创建需指定 user_id）；
    普通用户仅能申请、查看、启停、续签本人名下的 Key，操作他人 Key 返回 404。
    路由在 urls.py 中通过显式 as_view({...}) 映射，只暴露列表、创建、详情、
    reveal、启停（status）与续签（renew）；未映射的 PUT/PATCH/DELETE 返回 405。
    """

    serializer_class = UserApiKeySerializer
    lookup_field = 'prefix'
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        mapping = {
            'create': UserApiKeyCreateSerializer,
            'status': UserApiKeyStatusSerializer,
            'renew': UserApiKeyRenewSerializer,
        }
        return mapping.get(self.action, UserApiKeySerializer)

    def get_queryset(self):
        queryset = UserApiKey.objects.select_related('user').order_by('-created')
        # 普通用户强制限定为本人数据，跨用户访问详情/动作由 get_object 统一转为 404
        if not self.request.user.is_superuser:
            queryset = queryset.filter(user=self.request.user)
        user_id = self.request.query_params.get('user_id')
        if user_id is not None:
            if not user_id.isdigit() or int(user_id) <= 0:
                raise ValidationError(
                    {'user_id': ['user_id must be a positive integer.']}
                )
            queryset = queryset.filter(user_id=int(user_id))
        return queryset

    def get_object(self):
        try:
            return super().get_object()
        except Http404 as exc:
            raise NotFound('API key not found.') from exc

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data

        target_user_id = validated.get('user_id')
        if request.user.is_superuser:
            if target_user_id is None:
                raise ValidationError({'user_id': ['This field is required.']})
            # Serializer 已校验存在性，这里兜底处理并发删除用户的极端情况
            user = get_user_model().objects.filter(pk=target_user_id).first()
            if user is None:
                raise ValidationError({'user_id': ['User does not exist.']})
        else:
            if target_user_id is not None and target_user_id != request.user.id:
                raise ValidationError(
                    {'user_id': ['You can only create API keys for yourself.']}
                )
            user = request.user

        obj, plaintext = create_user_api_key(
            user=user,
            name=validated['name'],
            expiry_date=validated.get('expiry_date'),
        )
        response_data = dict(UserApiKeySerializer(obj).data)
        response_data['api_key'] = plaintext
        return api_ok(response_data, status_code=status.HTTP_201_CREATED)

    def reveal(self, request, *args, **kwargs):
        obj = self.get_object()
        plaintext = decrypt_user_api_key(obj)
        return api_ok({'prefix': obj.prefix, 'api_key': plaintext})

    def status(self, request, *args, **kwargs):
        obj = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        obj.is_active = serializer.validated_data['is_active']
        obj.save(update_fields=['is_active'])
        logger.info(
            'user_api_key_status_changed',
            key_prefix=obj.prefix,
            user_id=obj.user_id,
            is_active=obj.is_active,
        )
        return api_ok(UserApiKeySerializer(obj).data)

    def renew(self, request, *args, **kwargs):
        obj = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # 只改 expiry_date 单列，不覆盖并发的启停开关，也不改变明文 Key
        obj.expiry_date = serializer.validated_data['expiry_date']
        obj.save(update_fields=['expiry_date'])
        logger.info(
            'user_api_key_renewed',
            key_prefix=obj.prefix,
            user_id=obj.user_id,
        )
        return api_ok(UserApiKeySerializer(obj).data)
