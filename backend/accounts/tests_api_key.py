import os
from datetime import timedelta
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from .models import UserApiKey

User = get_user_model()


class UserApiKeyManagementTests(APITestCase):
    """API Key 管理接口、鉴权类与权限边界测试"""

    def setUp(self):
        self.admin = User.objects.create_user(
            username='key_admin', password='Pass12345!', is_superuser=True
        )
        self.normal_user = User.objects.create_user(
            username='key_normal', password='Pass12345!'
        )
        self.client = APIClient()
        self.admin_token = str(RefreshToken.for_user(self.admin).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.admin_token}')

    def _create_key(self, name='ci-bot-key', expiry_date=None, user=None):
        resp = self.client.post(
            '/api/auth/api-keys',
            {'user_id': (user or self.normal_user).id, 'name': name, 'expiry_date': expiry_date},
            format='json',
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        return resp.data['data']

    def test_create_list_detail_reveal_and_storage(self):
        future = (timezone.now() + timedelta(days=30)).isoformat()
        created = self._create_key(expiry_date=future)
        raw_key = created['api_key']
        prefix = created['prefix']

        self.assertEqual(len(prefix), 8)
        self.assertTrue(created['is_active'])
        self.assertTrue(created['is_usable'])
        self.assertEqual(created['username'], self.normal_user.username)

        obj = UserApiKey.objects.get(prefix=prefix)
        self.assertNotEqual(obj.key_ciphertext, raw_key)
        self.assertNotEqual(obj.hashed_key, raw_key)
        self.assertTrue(obj.is_valid(raw_key))
        self.assertFalse(obj.revoked)

        # 列表/详情不泄露敏感字段
        for resp in (
            self.client.get('/api/auth/api-keys'),
            self.client.get(f'/api/auth/api-keys/{prefix}'),
        ):
            self.assertEqual(resp.status_code, 200)
            payload = resp.data['data']
            item = payload[0] if isinstance(payload, list) else payload
            for forbidden in ('api_key', 'id', 'hashed_key', 'key_ciphertext', 'revoked'):
                self.assertNotIn(forbidden, item)

        # reveal 可还原原始明文
        reveal = self.client.get(f'/api/auth/api-keys/{prefix}/reveal')
        self.assertEqual(reveal.status_code, 200)
        self.assertEqual(reveal.data['data']['api_key'], raw_key)

        # 列表按 user_id 过滤与非法参数
        filtered = self.client.get(f'/api/auth/api-keys?user_id={self.admin.id}')
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(filtered.data['data'], [])
        self.assertEqual(self.client.get('/api/auth/api-keys?user_id=abc').status_code, 400)
        self.assertEqual(self.client.get('/api/auth/api-keys?user_id=0').status_code, 400)

    def test_create_validation_errors(self):
        resp_user = self.client.post(
            '/api/auth/api-keys', {'user_id': 999999, 'name': 'x'}, format='json'
        )
        self.assertEqual(resp_user.status_code, 400)
        self.assertIn('user_id', resp_user.data)

        resp_name = self.client.post(
            '/api/auth/api-keys', {'user_id': self.normal_user.id, 'name': '  '}, format='json'
        )
        self.assertEqual(resp_name.status_code, 400)

        past = (timezone.now() - timedelta(hours=1)).isoformat()
        resp_past = self.client.post(
            '/api/auth/api-keys',
            {'user_id': self.normal_user.id, 'name': 'x', 'expiry_date': past},
            format='json',
        )
        self.assertEqual(resp_past.status_code, 400)

        # expiry_date 显式为 null 表示永不过期
        permanent = self.client.post(
            '/api/auth/api-keys',
            {'user_id': self.normal_user.id, 'name': 'forever', 'expiry_date': None},
            format='json',
        )
        self.assertEqual(permanent.status_code, 201)
        self.assertIsNone(permanent.data['data']['expiry_date'])
        self.assertTrue(permanent.data['data']['is_usable'])

    def test_permissions_and_jwt_only_anti_bootstrap(self):
        # 未登录 401
        anon = APIClient()
        self.assertEqual(anon.get('/api/auth/api-keys').status_code, 401)

        # 超管名下的 API Key 也不能调管理接口（防自举）
        key_data = self._create_key(user=self.admin)
        key_client = APIClient()
        key_client.credentials(HTTP_AUTHORIZATION=f"Api-Key {key_data['api_key']}")
        self.assertEqual(key_client.get('/api/auth/api-keys').status_code, 401)
        self.assertEqual(
            key_client.post(
                f"/api/auth/api-keys/{key_data['prefix']}/status",
                {'is_active': False},
                format='json',
            ).status_code,
            401,
        )

    def test_normal_user_self_service_scope(self):
        # 超管创建一把绑定自己的 Key 和一把绑定普通用户的 Key
        admin_key = self._create_key(name='admin-key', user=self.admin)
        own_key = self._create_key(name='own-key', user=self.normal_user)
        admin_prefix = admin_key['prefix']
        own_prefix = own_key['prefix']

        normal_client = APIClient()
        normal_token = str(RefreshToken.for_user(self.normal_user).access_token)
        normal_client.credentials(HTTP_AUTHORIZATION=f'Bearer {normal_token}')

        # 普通用户列表只能看到自己的 Key（即使显式传他人 user_id 也不泄露）
        listed = normal_client.get('/api/auth/api-keys')
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(
            {item['prefix'] for item in listed.data['data']},
            {own_prefix},
        )
        other_filtered = normal_client.get(
            f'/api/auth/api-keys?user_id={self.admin.id}'
        )
        self.assertEqual(other_filtered.status_code, 200)
        self.assertEqual(other_filtered.data['data'], [])

        # 普通用户创建时省略 user_id 默认绑定自己
        self_created = normal_client.post(
            '/api/auth/api-keys', {'name': 'my-self-key'}, format='json'
        )
        self.assertEqual(self_created.status_code, 201)
        self.assertEqual(self_created.data['data']['user_id'], self.normal_user.id)

        # 显式传本人 user_id 可创建；传他人 user_id 返回 400
        self.assertEqual(
            normal_client.post(
                '/api/auth/api-keys',
                {'user_id': self.normal_user.id, 'name': 'explicit-self'},
                format='json',
            ).status_code,
            201,
        )
        forbidden_create = normal_client.post(
            '/api/auth/api-keys',
            {'user_id': self.admin.id, 'name': 'for-other'},
            format='json',
        )
        self.assertEqual(forbidden_create.status_code, 400)
        self.assertIn('user_id', forbidden_create.data)

        # 普通用户操作他人 Key 的详情/reveal/启停/续签一律 404（不泄露存在性）
        future = (timezone.now() + timedelta(days=10)).isoformat()
        for method, url, body in (
            ('get', f'/api/auth/api-keys/{admin_prefix}', None),
            ('get', f'/api/auth/api-keys/{admin_prefix}/reveal', None),
            ('post', f'/api/auth/api-keys/{admin_prefix}/status', {'is_active': False}),
            ('post', f'/api/auth/api-keys/{admin_prefix}/renew', {'expiry_date': future}),
        ):
            resp = (
                normal_client.get(url)
                if method == 'get'
                else normal_client.post(url, body, format='json')
            )
            self.assertEqual(resp.status_code, 404)
            self.assertEqual(str(resp.data['detail']), 'API key not found.')
        # 确认他人 Key 未被停用
        self.assertTrue(UserApiKey.objects.get(prefix=admin_prefix).is_active)

        # 普通用户可对自己名下 Key 完整执行详情/reveal/启停/续签
        self.assertEqual(normal_client.get(f'/api/auth/api-keys/{own_prefix}').status_code, 200)
        own_reveal = normal_client.get(f'/api/auth/api-keys/{own_prefix}/reveal')
        self.assertEqual(own_reveal.data['data']['api_key'], own_key['api_key'])
        self.assertEqual(
            normal_client.post(
                f'/api/auth/api-keys/{own_prefix}/status', {'is_active': False}, format='json'
            ).status_code,
            200,
        )
        self.assertEqual(
            normal_client.post(
                f'/api/auth/api-keys/{own_prefix}/renew',
                {'expiry_date': future},
                format='json',
            ).status_code,
            200,
        )

        # 超管仍保留全局管理能力；省略 user_id 创建返回 400
        self.assertEqual(self.client.get('/api/auth/api-keys').status_code, 200)
        self.assertEqual(
            len(self.client.get('/api/auth/api-keys').data['data']),
            UserApiKey.objects.count(),
        )
        self.assertEqual(
            self.client.post('/api/auth/api-keys', {'name': 'no-user'}, format='json').status_code,
            400,
        )

    def test_status_toggle_and_key_auth_lifecycle(self):
        created = self._create_key()
        raw_key = created['api_key']
        prefix = created['prefix']

        key_client = APIClient()
        # 初始可用，request.user 为绑定用户
        r_ok = key_client.get('/api/auth/me', HTTP_AUTHORIZATION=f'Api-Key {raw_key}')
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(r_ok.data['data']['username'], self.normal_user.username)

        # 停用 → 401 API key is disabled.
        r_off = self.client.post(
            f'/api/auth/api-keys/{prefix}/status', {'is_active': False}, format='json'
        )
        self.assertEqual(r_off.status_code, 200)
        self.assertFalse(r_off.data['data']['is_active'])
        self.assertFalse(r_off.data['data']['is_usable'])

        r_401 = key_client.get('/api/auth/me', HTTP_AUTHORIZATION=f'Api-Key {raw_key}')
        self.assertEqual(r_401.status_code, 401)
        self.assertEqual(str(r_401.data['detail']), 'API key is disabled.')

        # 幂等重复停用
        self.assertEqual(
            self.client.post(
                f'/api/auth/api-keys/{prefix}/status', {'is_active': False}, format='json'
            ).status_code,
            200,
        )

        # 重新启用 → 原 Key 恢复可用
        r_on = self.client.post(
            f'/api/auth/api-keys/{prefix}/status', {'is_active': True}, format='json'
        )
        self.assertEqual(r_on.status_code, 200)
        self.assertTrue(r_on.data['data']['is_usable'])
        self.assertEqual(
            key_client.get('/api/auth/me', HTTP_AUTHORIZATION=f'Api-Key {raw_key}').status_code,
            200,
        )

        # 入参缺失或 null 返回 400
        self.assertEqual(
            self.client.post(f'/api/auth/api-keys/{prefix}/status', {}, format='json').status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                f'/api/auth/api-keys/{prefix}/status', {'is_active': None}, format='json'
            ).status_code,
            400,
        )

        # 绑定用户被停用后同样 401
        self.normal_user.is_active = False
        self.normal_user.save(update_fields=['is_active'])
        r_user_off = key_client.get('/api/auth/me', HTTP_AUTHORIZATION=f'Api-Key {raw_key}')
        self.assertEqual(r_user_off.status_code, 401)
        self.assertEqual(str(r_user_off.data['detail']), 'User account is disabled.')

    def test_renew_expired_key_and_preserves_manual_switch(self):
        created = self._create_key(
            expiry_date=(timezone.now() + timedelta(days=1)).isoformat()
        )
        raw_key = created['api_key']
        prefix = created['prefix']
        obj = UserApiKey.objects.get(prefix=prefix)
        original_ciphertext = obj.key_ciphertext
        original_hashed = obj.hashed_key

        # 模拟已过期
        obj.expiry_date = timezone.now() - timedelta(hours=1)
        obj.save(update_fields=['expiry_date'])
        key_client = APIClient()
        r_exp = key_client.get('/api/auth/me', HTTP_AUTHORIZATION=f'Api-Key {raw_key}')
        self.assertEqual(r_exp.status_code, 401)
        self.assertEqual(str(r_exp.data['detail']), 'API key has expired.')

        # 续签后原 Key 立即恢复可用，密文与哈希不变
        future = (timezone.now() + timedelta(days=90)).isoformat()
        r_renew = self.client.post(
            f'/api/auth/api-keys/{prefix}/renew', {'expiry_date': future}, format='json'
        )
        self.assertEqual(r_renew.status_code, 200)
        self.assertTrue(r_renew.data['data']['is_usable'])
        self.assertEqual(
            key_client.get('/api/auth/me', HTTP_AUTHORIZATION=f'Api-Key {raw_key}').status_code,
            200,
        )
        obj.refresh_from_db()
        self.assertEqual(obj.key_ciphertext, original_ciphertext)
        self.assertEqual(obj.hashed_key, original_hashed)

        # 手动停用的 Key 续签只改过期时间，不自动开启 is_active
        self.client.post(
            f'/api/auth/api-keys/{prefix}/status', {'is_active': False}, format='json'
        )
        later = (timezone.now() + timedelta(days=120)).isoformat()
        r_renew_disabled = self.client.post(
            f'/api/auth/api-keys/{prefix}/renew', {'expiry_date': later}, format='json'
        )
        self.assertEqual(r_renew_disabled.status_code, 200)
        self.assertFalse(r_renew_disabled.data['data']['is_active'])
        self.assertFalse(r_renew_disabled.data['data']['is_usable'])
        self.assertEqual(
            key_client.get('/api/auth/me', HTTP_AUTHORIZATION=f'Api-Key {raw_key}').status_code,
            401,
        )

        # 过去时间或 null 返回 400
        past = (timezone.now() - timedelta(hours=1)).isoformat()
        self.assertEqual(
            self.client.post(
                f'/api/auth/api-keys/{prefix}/renew', {'expiry_date': past}, format='json'
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                f'/api/auth/api-keys/{prefix}/renew', {'expiry_date': None}, format='json'
            ).status_code,
            400,
        )

    def test_not_found_and_unmapped_methods(self):
        prefix = self._create_key()['prefix']
        future = (timezone.now() + timedelta(days=5)).isoformat()
        for method, url, body in (
            ('get', '/api/auth/api-keys/unknown1', None),
            ('get', '/api/auth/api-keys/unknown1/reveal', None),
            ('post', '/api/auth/api-keys/unknown1/status', {'is_active': True}),
            ('post', '/api/auth/api-keys/unknown1/renew', {'expiry_date': future}),
        ):
            if method == 'get':
                resp = self.client.get(url)
            else:
                resp = self.client.post(url, body, format='json')
            self.assertEqual(resp.status_code, 404)
            self.assertEqual(str(resp.data['detail']), 'API key not found.')

        # 未通过 as_view 映射的 HTTP 方法返回 405
        self.assertEqual(
            self.client.put(f'/api/auth/api-keys/{prefix}', {}, format='json').status_code,
            405,
        )
        self.assertEqual(
            self.client.patch(f'/api/auth/api-keys/{prefix}', {'name': 'new'}, format='json').status_code,
            405,
        )
        self.assertEqual(self.client.delete(f'/api/auth/api-keys/{prefix}').status_code, 405)
        self.assertEqual(UserApiKey.objects.filter(prefix=prefix).count(), 1)

    def test_reveal_decrypt_failure_is_safe(self):
        created = self._create_key()
        raw_key = created['api_key']
        prefix = created['prefix']
        ciphertext = UserApiKey.objects.get(prefix=prefix).key_ciphertext
        wrong_key = Fernet.generate_key().decode('ascii')

        with patch.dict(os.environ, {'SYSTEM_SETTING_ENCRYPTION_KEY': wrong_key}):
            resp = self.client.get(f'/api/auth/api-keys/{prefix}/reveal')
            body = resp.content.decode('utf-8')
            self.assertEqual(resp.status_code, 500)
            self.assertNotIn(raw_key, body)
            self.assertNotIn(ciphertext, body)

    def test_invalid_key_and_user_deletion_cascade(self):
        created = self._create_key()
        raw_key = created['api_key']
        prefix = created['prefix']

        r_bad = APIClient().get(
            '/api/auth/me', HTTP_AUTHORIZATION=f'Api-Key {prefix}.wrongsecret'
        )
        self.assertEqual(r_bad.status_code, 401)
        self.assertEqual(str(r_bad.data['detail']), 'Invalid API key.')

        self.normal_user.delete()
        self.assertFalse(UserApiKey.objects.filter(prefix=prefix).exists())
        self.assertEqual(
            APIClient().get('/api/auth/me', HTTP_AUTHORIZATION=f'Api-Key {raw_key}').status_code,
            401,
        )
