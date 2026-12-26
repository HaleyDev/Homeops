from django.urls import path
from mozilla_django_oidc.views import (
    OIDCAuthenticationRequestView,
    OIDCLogoutView,
)

from .views import (
    CodesView,
    GitLabOIDCCallbackView,
    LoginView,
    LogoutView,
    MeView,
    RefreshView,
    UserApiKeyViewSet,
    UserInfoView,
)

app_name = 'accounts'

urlpatterns = [
    path('auth/login', LoginView.as_view(), name='auth-login'),
    path('auth/refresh', RefreshView.as_view(), name='auth-refresh'),
    path('auth/logout', LogoutView.as_view(), name='auth-logout'),
    path('auth/codes', CodesView.as_view(), name='auth-codes'),
    path('auth/me', MeView.as_view(), name='auth-me'),
    path('user/info', UserInfoView.as_view(), name='user-info'),
    # API Key 管理（仅超管 JWT；显式动作映射，未映射方法由 ViewSet 返回 405）
    path(
        'auth/api-keys',
        UserApiKeyViewSet.as_view({'get': 'list', 'post': 'create'}),
        name='api-key-list-create',
    ),
    path(
        'auth/api-keys/<str:prefix>',
        UserApiKeyViewSet.as_view({'get': 'retrieve'}),
        name='api-key-detail',
    ),
    path(
        'auth/api-keys/<str:prefix>/reveal',
        UserApiKeyViewSet.as_view({'get': 'reveal'}),
        name='api-key-reveal',
    ),
    path(
        'auth/api-keys/<str:prefix>/status',
        UserApiKeyViewSet.as_view({'post': 'status'}),
        name='api-key-status',
    ),
    path(
        'auth/api-keys/<str:prefix>/renew',
        UserApiKeyViewSet.as_view({'post': 'renew'}),
        name='api-key-renew',
    ),
    # GitLab OIDC 登录
    path(
        'oidc/authenticate',
        OIDCAuthenticationRequestView.as_view(),
        name='oidc_authentication_init',
    ),
    path(
        'oidc/callback',
        GitLabOIDCCallbackView.as_view(),
        name='oidc_authentication_callback',
    ),
    path('oidc/logout', OIDCLogoutView.as_view(), name='oidc_logout'),
]
