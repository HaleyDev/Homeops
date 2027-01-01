from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.memory.models import MemoryDocument

from .fake_redis import FakeRedis


class MemoryEditLockTests(TestCase):
    def setUp(self):
        self.fake_redis = FakeRedis()
        patcher = patch(
            'apps.memory.services.edit_lock._get_redis_client',
            return_value=self.fake_redis,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        User = get_user_model()
        self.owner = User.objects.create_user(username='owner', password='pw')
        self.other = User.objects.create_user(username='bob', password='pw')
        self.admin = User.objects.create_superuser(username='root', password='pw')
        self.owner_client = APIClient()
        self.other_client = APIClient()
        self.admin_client = APIClient()
        self.owner_client.force_authenticate(self.owner)
        self.other_client.force_authenticate(self.other)
        self.admin_client.force_authenticate(self.admin)

        created = self.owner_client.post(
            '/api/memories/',
            {'title': 'Runbook', 'content': 'Initial content', 'tags': ['ops']},
            format='json',
        )
        self.doc_id = created.data['data']['id']
        self.detail_url = f'/api/memories/{self.doc_id}/'
        self.lock_url = f'{self.detail_url}edit-lock/'

    def acquire(self, client=None):
        client = client or self.owner_client
        return client.post(self.lock_url, {}, format='json')

    def test_exclusive_edit_and_visibility_without_token_leak(self):
        first = self.acquire(self.owner_client)
        self.assertEqual(first.status_code, 200)
        token = first.data['data']['lock_token']
        self.assertTrue(token)
        self.assertEqual(first.data['data']['expires_in'], 60)

        second = self.acquire(self.owner_client)
        self.assertEqual(second.status_code, 409)
        self.assertIn('error', second.data)

        self.assertEqual(self.acquire(self.other_client).status_code, 403)
        admin_lock = self.acquire(self.admin_client)
        self.assertEqual(admin_lock.status_code, 409)

        other_view = self.other_client.get(self.detail_url)
        self.assertEqual(other_view.status_code, 200)
        self.assertEqual(other_view.data['data']['is_editing'], True)
        self.assertEqual(other_view.data['data']['editing_by'], 'owner')
        self.assertEqual(other_view.data['data']['editing_by_user_id'], self.owner.id)
        self.assertNotIn('token', str(other_view.data))

        list_data = self.other_client.get('/api/memories/').data['data']
        item = next(i for i in list_data['items'] if i['id'] == self.doc_id)
        self.assertTrue(item['is_editing'])
        self.assertEqual(item['editing_by'], 'owner')
        self.assertNotIn('lock_token', item)

        hack = self.other_client.patch(
            self.detail_url,
            {'title': 'hack', 'lock_token': token},
            format='json',
        )
        self.assertEqual(hack.status_code, 403)
        self.assertEqual(self.other_client.delete(self.detail_url).status_code, 403)

    def test_save_requires_valid_token_and_releases_on_success(self):
        token = self.acquire().data['data']['lock_token']

        missing = self.owner_client.patch(
            self.detail_url, {'title': 'no token'}, format='json'
        )
        self.assertEqual(missing.status_code, 400)

        wrong = self.owner_client.patch(
            self.detail_url,
            {'title': 'bad token', 'lock_token': 'wrong-token'},
            format='json',
        )
        self.assertEqual(wrong.status_code, 409)
        self.assertIn('expired', wrong.data['error'])

        saved = self.owner_client.patch(
            self.detail_url,
            {'content': 'Saved content', 'lock_token': token},
            format='json',
        )
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.data['data']['content'], 'Saved content')
        self.assertEqual(saved.data['data']['version'], 2)
        self.assertEqual(saved.data['data']['is_editing'], False)

        replay = self.owner_client.patch(
            self.detail_url,
            {'title': 'replay', 'lock_token': token},
            format='json',
        )
        self.assertEqual(replay.status_code, 409)

        again = self.acquire()
        self.assertEqual(again.status_code, 200)

    def test_renew_and_release_only_match_own_token(self):
        token = self.acquire().data['data']['lock_token']

        bad_renew = self.owner_client.post(
            f'{self.lock_url}renew/',
            {'lock_token': 'bad'},
            format='json',
        )
        self.assertEqual(bad_renew.status_code, 409)

        renewed = self.owner_client.post(
            f'{self.lock_url}renew/',
            {'lock_token': token},
            format='json',
        )
        self.assertEqual(renewed.status_code, 200)
        self.assertEqual(renewed.data['data']['expires_in'], 60)

        wrong_release = self.owner_client.post(
            f'{self.lock_url}release/',
            {'lock_token': 'bad'},
            format='json',
        )
        self.assertEqual(wrong_release.status_code, 200)
        self.assertTrue(self.owner_client.get(self.detail_url).data['data']['is_editing'])

        released = self.owner_client.post(
            f'{self.lock_url}release/',
            {'lock_token': token},
            format='json',
        )
        self.assertEqual(released.status_code, 200)
        self.assertFalse(self.owner_client.get(self.detail_url).data['data']['is_editing'])
        self.assertEqual(self.acquire(self.admin_client).status_code, 200)

    def test_expired_lock_cannot_save_or_be_deleted_by_token_mismatch(self):
        token = self.acquire().data['data']['lock_token']
        self.fake_redis.data.clear()
        self.fake_redis.ttls.clear()

        renew = self.owner_client.post(
            f'{self.lock_url}renew/',
            {'lock_token': token},
            format='json',
        )
        self.assertEqual(renew.status_code, 409)

        save = self.owner_client.patch(
            self.detail_url,
            {'content': 'stale', 'lock_token': token},
            format='json',
        )
        self.assertEqual(save.status_code, 409)
        self.assertEqual(
            MemoryDocument.objects.get(pk=self.doc_id).content,
            'Initial content',
        )

        # Stale holder tries to release while someone else now holds the lock.
        new_token = self.acquire(self.admin_client).data['data']['lock_token']
        self.owner_client.post(
            f'{self.lock_url}release/',
            {'lock_token': token},
            format='json',
        )
        still_locked = self.admin_client.get(self.detail_url).data['data']
        self.assertTrue(still_locked['is_editing'])
        self.assertEqual(still_locked['editing_by'], 'root')
        self.assertTrue(new_token)

    def test_processing_blocks_acquire_and_save(self):
        token = self.acquire().data['data']['lock_token']
        MemoryDocument.objects.filter(pk=self.doc_id).update(
            vectorization_status='processing'
        )
        self.assertEqual(self.acquire().status_code, 409)
        save = self.owner_client.patch(
            self.detail_url,
            {'content': 'should fail', 'lock_token': token},
            format='json',
        )
        self.assertEqual(save.status_code, 409)
        self.assertEqual(
            MemoryDocument.objects.get(pk=self.doc_id).content,
            'Initial content',
        )

        MemoryDocument.objects.filter(pk=self.doc_id).update(
            vectorization_status='pending'
        )
        self.fake_redis.data.clear()
        self.assertEqual(self.acquire().status_code, 200)

    def test_edit_lock_blocks_vectorize_and_delete(self):
        self.acquire()
        vectorize = self.owner_client.post(f'{self.detail_url}vectorize/')
        self.assertEqual(vectorize.status_code, 409)
        delete = self.owner_client.delete(self.detail_url)
        self.assertEqual(delete.status_code, 409)
        self.assertEqual(MemoryDocument.objects.filter(pk=self.doc_id).count(), 1)

    def test_redis_outage_fails_closed_for_writes_and_open_for_reads(self):
        self.fake_redis.fail = True
        acquire = self.acquire()
        self.assertEqual(acquire.status_code, 503)
        self.assertEqual(
            acquire.data['error'],
            'Memory edit lock service is temporarily unavailable. Please retry.',
        )

        doc = MemoryDocument.objects.get(pk=self.doc_id)
        with patch('apps.memory.tasks.vectorize_memory_document.apply_async'):
            vectorize = self.owner_client.post(f'{self.detail_url}vectorize/')
        self.assertEqual(vectorize.status_code, 503)
        delete = self.owner_client.delete(self.detail_url)
        self.assertEqual(delete.status_code, 503)
        self.assertTrue(MemoryDocument.objects.filter(pk=self.doc_id).exists())
        self.assertIsNotNone(doc)

        listed = self.owner_client.get('/api/memories/')
        self.assertEqual(listed.status_code, 200)
        self.assertFalse(listed.data['data']['items'][0]['is_editing'])
