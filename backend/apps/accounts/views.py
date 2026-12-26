from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.http import Http404
from django.shortcuts import redirect
from mozilla_django_oidc.views import OIDCAuthenticationCallbackView
from rest_framework import status, viewsets
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
import structlog

from backend.api import ApiResponseMixin, ok as api_ok

from .api_key_services import create_user_api_key, decrypt_user_api_key
from .models import UserApiKey
from .serializers import (
    UserApiKeyCreateSerializer,
    UserApiKeyRenewSerializer,
    UserApiKeySerializer,
    UserApiKeyStatusSerializer,
)

REFRESH_TOKEN_COOKIE = 'homeops_refresh_token'

logger = structlog.get_logger(__name__) 

def ok(data=None, message='OK'):
    """成功响应：{"code": 0, "data": ..., "message": "OK"}"""
    return Response({'code': 0, 'data': data, 'message': message})


def fail(message='Operation failed.', code=1):
    """业务失败响应（HTTP 200，前端直接展示 message）"""
    return Response({'code': code, 'data': None, 'message': message})


def set_refresh_cookie(response, refresh_token):
    """将 refresh token 写入 HttpOnly Cookie，只随 /api/auth/* 请求发送"""
    response.set_cookie(
        REFRESH_TOKEN_COOKIE,
        refresh_token,
        max_age=int(
            settings.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME'].total_seconds()
        ),
        httponly=True,
        samesite='Lax',
        path='/api/auth',
    )


class LoginView(APIView):
    """
    登录接口

    POST /api/auth/login
    请求体: {"username": "admin", "password": "xxx"}
    成功: {"code": 0, "data": {"accessToken": "..."}, "message": "OK"}
    失败: {"code": 1, "data": null, "message": "Invalid username or password."}
    """

    # 登录接口本身不需要认证和权限
    authentication_classes = []
    permission_classes = []

    def post(self, request):
        username = request.data.get('username')
        password = request.data.get('password')

        if not username or not password:
            return fail('Username and password are required.')

        user = authenticate(request, username=username, password=password)
        if user is None:
            return fail('Invalid username or password.')

        refresh = RefreshToken.for_user(user)
        response = ok({'accessToken': str(refresh.access_token)})
        # refresh token 放入 HttpOnly Cookie，供 /api/auth/refresh 使用
        set_refresh_cookie(response, str(refresh))
        return response


class RefreshView(APIView):
    """
    刷新 accessToken

    POST /api/auth/refresh
    从 HttpOnly Cookie 中读取 refresh token，
    响应体直接返回新的 accessToken 字符串（Vben 前端约定）。
    """

    authentication_classes = []
    permission_classes = []

    def post(self, request):
        token = request.COOKIES.get(REFRESH_TOKEN_COOKIE)
        if not token:
            return Response(status=status.HTTP_401_UNAUTHORIZED)
        try:
            refresh = RefreshToken(token)
        except TokenError:
            return Response(status=status.HTTP_401_UNAUTHORIZED)
        return Response(str(refresh.access_token))


class LogoutView(APIView):
    """
    退出登录

    POST /api/auth/logout
    清除 refresh token Cookie。
    """

    authentication_classes = []
    permission_classes = []

    def post(self, request):
        response = ok(message='已退出登录')
        response.delete_cookie(REFRESH_TOKEN_COOKIE, path='/api/auth')
        return response


class UserInfoView(APIView):
    """
    获取当前用户信息

    GET /api/user/info
    需要请求头: Authorization: Bearer <accessToken>
    返回 Vben Admin 的 UserInfo 结构（camelCase）。
    """

    def get(self, request):
        user = request.user
        roles = ['super'] if user.is_superuser else ['user']
        return ok({
            'userId': str(user.id),
            'username': user.username,
            'realName': user.username,
            'avatar': '',
            'desc': 'HomeOps 管理员' if user.is_superuser else '普通用户',
            'roles': roles,
            'homePath': '/home',
        })


class CodesView(APIView):
    """
    获取当前用户权限码

    GET /api/auth/codes
    用于前端 v-access 指令按权限码控制按钮/组件显隐，暂无权限码体系，返回空数组。
    """

    def get(self, request):
        logger.info(
            'codes_requested',
            username=request.user.username,
            is_superuser=request.user.is_superuser,
        )
        logger.debug('codes_empty_response', reason='permission code system is not configured')
        return ok([])


class MeView(APIView):
    """
    获取当前用户信息（调试用，非 Vben Admin 必需接口）

    GET /api/auth/me
    """

    def get(self, request):
        user = request.user
        return ok({
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'is_superuser': user.is_superuser,
        })


class GitLabOIDCCallbackView(OIDCAuthenticationCallbackView):
    """
    GitLab OIDC 回调（对接现有 JWT 签发逻辑）

    GET /api/oidc/callback?code=xxx&state=xxx
    浏览器从 GitLab 重定向回来时命中此视图。到这一步 self.user 已经是
    OIDC 认证通过、按 GitLabOIDCBackend 逻辑创建/更新完毕的本地 User，
    签发逻辑与 LoginView 完全一致：RefreshToken.for_user(user)，
    refresh token 写入 HttpOnly Cookie，再 302 回前端中转页。

    成功/失败统一 302 到前端中转页（hash 路由地址 /#/auth/redirect）：
    - 成功：不带参数，前端用 refresh cookie 换 accessToken
    - 失败：带 ?error=oidc_failed（参数置于 # 之前），前端展示错误后引导回登录页

    注意：此处不使用 Django session 登录态（auth.login），
    本系统后续所有鉴权走 SimpleJWT，与现有 LoginView 保持一致。
    """

    def login_success(self):
        logger.info(
            'oidc_login_success',
            user_id=self.user.id,
            username=self.user.username,
        )
        refresh = RefreshToken.for_user(self.user)
        response = redirect(self._frontend_redirect_url())
        set_refresh_cookie(response, str(refresh))
        return response

    def login_failure(self):
        logger.error(
            'oidc_login_failure',
            error=self.request.GET.get('error', 'unknown'),
            error_description=self.request.GET.get('error_description', ''),
        )
        return redirect(self._frontend_redirect_url(error='oidc_failed'))

    @staticmethod
    def _frontend_redirect_url(error=None):
        """前端 OIDC 中转页地址（由 FRONTEND_URL 拼接）。

        前端使用 hash 路由（createWebHashHistory）：
        - 中转页路由必须放在 # 之后，vue-router 才能匹配到 AuthRedirect；
        - error 参数放在 # 之前，中转页才能通过 window.location.search 读到。
        """
        base = settings.FRONTEND_URL.rstrip('/')
        if error:
            return f'{base}/?error={error}#/auth/redirect'
        return f'{base}/#/auth/redirect'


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
