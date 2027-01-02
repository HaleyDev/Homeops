import os
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.test import APIClient

from .crypto import encrypt_api_key
from .models import (
    LLMModel,
    LLMModelSelection,
    LLMProvider,
    ModelType,
    Notification,
    NotificationReadStatus,
    SelectionCategory,
)
from .services import (
    EVENT_TYPE_KNOWLEDGE_DOCUMENT_UPLOADED,
    EVENT_TYPE_MEMORY_CREATED,
    ModelConfigurationError,
    SelectionError,
    clear_selection,
    create_notification,
    get_effective_model_config,
    select_model,
)


class LLMConfigurationTestCase(TestCase):
    def setUp(self):
        key_patch = patch.dict(
            os.environ,
            {
                "SYSTEM_SETTING_ENCRYPTION_KEY": Fernet.generate_key().decode(),
                "SYSTEM_SETTING_ENCRYPTION_KEY_VERSION": "test",
            },
        )
        key_patch.start()
        self.addCleanup(key_patch.stop)
        self.admin = get_user_model().objects.create_superuser(
            username="admin",
            password="password",
        )
        self.user = get_user_model().objects.create_user(
            username="user",
            password="password",
        )
        self.client = APIClient()
        self.provider = self.create_provider("primary")

    def create_provider(
        self,
        slug,
        api_key="test-secret",
        protocol=LLMProvider.Protocol.OPENAI_COMPATIBLE,
    ):
        ciphertext, version = encrypt_api_key(api_key)
        return LLMProvider.objects.create(
            name=slug,
            slug=slug,
            protocol=protocol,
            base_url="https://llm.example.com/v1",
            api_key_ciphertext=ciphertext,
            api_key_version=version,
        )

    def create_model(self, provider=None, model_key="model-a", **kwargs):
        values = {
            "provider": provider or self.provider,
            "model_key": model_key,
            "display_name": model_key,
            "model_type": ModelType.TEXT,
            "parameters": {"temperature": 0.2},
        }
        values.update(kwargs)
        if values["model_type"] == ModelType.EMBEDDING:
            values.setdefault("dimensions", 2048)
        return LLMModel.objects.create(**values)

    def test_selection_switches_provider_and_clears_old_label(self):
        first = self.create_model()
        other_provider = self.create_provider("secondary")
        second = self.create_model(other_provider, "model-b")

        select_model(ModelType.TEXT, first.id)
        select_model(ModelType.TEXT, second.id)

        selection = LLMModelSelection.objects.get(category=SelectionCategory.TEXT)
        self.assertEqual(selection.model, second)

        clear_selection(ModelType.TEXT)
        self.assertFalse(
            LLMModelSelection.objects.filter(category=SelectionCategory.TEXT).exists()
        )

    def test_code_selection_reuses_text_models_independently(self):
        model = self.create_model()
        select_model(ModelType.TEXT, model.id)
        select_model(SelectionCategory.CODE, model.id)

        self.assertEqual(
            LLMModelSelection.objects.get(category=SelectionCategory.TEXT).model,
            model,
        )
        code_config = get_effective_model_config(SelectionCategory.CODE)
        self.assertEqual(code_config.model_key, model.model_key)
        self.assertEqual(code_config.api_key, "test-secret")

        clear_selection(SelectionCategory.CODE)
        self.assertTrue(
            LLMModelSelection.objects.filter(category=SelectionCategory.TEXT).exists()
        )
        self.assertFalse(
            LLMModelSelection.objects.filter(category=SelectionCategory.CODE).exists()
        )

    def test_code_selection_rejects_embedding_models(self):
        embedding = self.create_model(
            model_key="embedding",
            model_type=ModelType.EMBEDDING,
        )
        with self.assertRaises(SelectionError):
            select_model(SelectionCategory.CODE, embedding.id)

    def test_anthropic_provider_can_only_be_selected_for_code(self):
        provider = self.create_provider(
            "anthropic",
            protocol=LLMProvider.Protocol.ANTHROPIC_COMPATIBLE,
        )
        model = self.create_model(provider, "claude-code")

        select_model(SelectionCategory.CODE, model.id)

        config = get_effective_model_config(SelectionCategory.CODE)
        self.assertEqual(
            config.protocol,
            LLMProvider.Protocol.ANTHROPIC_COMPATIBLE,
        )
        self.assertEqual(config.base_url, provider.base_url)
        with self.assertRaisesMessage(
            SelectionError,
            "The provider protocol does not support the selection category.",
        ):
            select_model(ModelType.TEXT, model.id)

        embedding = self.create_model(
            provider,
            "embedding-anthropic",
            model_type=ModelType.EMBEDDING,
        )
        with self.assertRaisesMessage(
            SelectionError,
            "The provider protocol does not support the selection category.",
        ):
            select_model(ModelType.EMBEDDING, embedding.id)

    def test_selection_api_supports_independent_code_category(self):
        self.client.force_authenticate(self.admin)
        model = self.create_model()

        response = self.client.get("/api/system-setting/llm/selections/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["category"] for item in response.data["data"]],
            ["text", "embedding", "code"],
        )

        response = self.client.put(
            "/api/system-setting/llm/selections/code/",
            {"model_id": model.id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data"]["selection_categories"], ["code"])
        self.assertEqual(
            LLMModelSelection.objects.get(category=SelectionCategory.CODE).model,
            model,
        )

    def test_selection_rejects_type_mismatch_and_inactive_provider(self):
        model = self.create_model()
        with self.assertRaises(SelectionError):
            select_model(ModelType.EMBEDDING, model.id)

        self.provider.is_active = False
        self.provider.save(update_fields=["is_active"])
        with self.assertRaises(SelectionError):
            select_model(ModelType.TEXT, model.id)

    def test_unique_provider_model_type_constraint(self):
        self.create_model(model_key="shared")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.create_model(model_key="shared")
        embedding = self.create_model(
            model_key="shared",
            model_type=ModelType.EMBEDDING,
        )
        self.assertEqual(embedding.model_type, ModelType.EMBEDDING)

    def test_effective_config_decrypts_key_and_hides_repr(self):
        model = self.create_model()
        select_model(ModelType.TEXT, model.id)

        config = get_effective_model_config(ModelType.TEXT)

        self.assertEqual(config.model_id, model.id)
        self.assertEqual(config.provider_id, self.provider.id)
        self.assertEqual(config.model_key, "model-a")
        self.assertIsNone(config.dimensions)
        self.assertEqual(config.api_key, "test-secret")
        self.assertEqual(config.parameters, {"temperature": 0.2})
        self.assertNotIn("test-secret", repr(config))

    def test_embedding_dimensions_are_validated_and_exposed(self):
        model = self.create_model(
            model_key="embedding-a",
            model_type=ModelType.EMBEDDING,
        )
        select_model(ModelType.EMBEDDING, model.id)
        config = get_effective_model_config(ModelType.EMBEDDING)
        self.assertEqual(config.dimensions, 2048)
        self.assertEqual(config.model_id, model.id)

        self.client.force_authenticate(self.admin)
        response = self.client.post(
            "/api/system-setting/llm/models/",
            {
                "provider": self.provider.id,
                "model_key": "invalid-embedding",
                "display_name": "invalid-embedding",
                "model_type": ModelType.EMBEDDING,
                "dimensions": 1024,
                "parameters": {},
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        response = self.client.patch(
            f"/api/system-setting/llm/models/{model.id}/",
            {"dimensions": 1024},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_missing_effective_config_returns_safe_message(self):
        with self.assertRaisesMessage(
            ModelConfigurationError,
            "Text model is not configured. Contact an administrator.",
        ):
            get_effective_model_config(ModelType.TEXT)

    def test_management_api_requires_superuser(self):
        url = "/api/system-setting/llm/providers/"
        anonymous_response = self.client.get(url)
        self.assertIn(anonymous_response.status_code, {401, 403})

        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get(url).status_code, 403)

        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_provider_create_encrypts_key_and_redacts_response(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            "/api/system-setting/llm/providers/",
            {
                "name": "created",
                "slug": "created",
                "protocol": LLMProvider.Protocol.OPENAI_COMPATIBLE,
                "base_url": "https://created.example.com/v1",
                "api_key": "created-secret",
                "extra_config": {},
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        provider = LLMProvider.objects.get(slug="created")
        self.assertTrue(provider.api_key_ciphertext)
        self.assertNotEqual(provider.api_key_ciphertext, "created-secret")
        self.assertTrue(response.data["data"]["api_key_configured"])
        self.assertNotIn("api_key_ciphertext", response.data["data"])
        self.assertNotIn("created-secret", response.content.decode())

    def test_provider_create_supports_anthropic_protocol(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            "/api/system-setting/llm/providers/",
            {
                "name": "anthropic",
                "slug": "anthropic",
                "protocol": LLMProvider.Protocol.ANTHROPIC_COMPATIBLE,
                "base_url": "https://anthropic.example.com",
                "api_key": "anthropic-secret",
                "extra_config": {},
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.data["data"]["protocol"],
            LLMProvider.Protocol.ANTHROPIC_COMPATIBLE,
        )
        provider = LLMProvider.objects.get(slug="anthropic")
        self.assertEqual(
            provider.protocol,
            LLMProvider.Protocol.ANTHROPIC_COMPATIBLE,
        )
        self.assertNotIn("anthropic-secret", response.content.decode())

    def test_api_key_update_retains_or_clears_without_disclosure(self):
        self.client.force_authenticate(self.admin)
        url = f"/api/system-setting/llm/providers/{self.provider.id}/"
        original_ciphertext = self.provider.api_key_ciphertext

        response = self.client.patch(
            url,
            {"name": "renamed", "api_key": ""},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.provider.refresh_from_db()
        self.assertEqual(self.provider.api_key_ciphertext, original_ciphertext)
        self.assertNotIn("api_key_ciphertext", response.data["data"])
        self.assertNotIn("test-secret", response.content.decode())

        response = self.client.patch(url, {"clear_api_key": True}, format="json")
        self.assertEqual(response.status_code, 200)
        self.provider.refresh_from_db()
        self.assertEqual(self.provider.api_key_ciphertext, "")
        self.assertFalse(response.data["data"]["api_key_configured"])

    def test_selected_model_and_provider_cannot_be_disabled_or_deleted(self):
        model = self.create_model()
        select_model(ModelType.TEXT, model.id)
        self.client.force_authenticate(self.admin)

        model_url = f"/api/system-setting/llm/models/{model.id}/"
        provider_url = f"/api/system-setting/llm/providers/{self.provider.id}/"
        self.assertEqual(
            self.client.patch(model_url, {"is_active": False}, format="json").status_code,
            400,
        )
        self.assertEqual(self.client.delete(model_url).status_code, 400)
        self.assertEqual(
            self.client.patch(
                provider_url,
                {"is_active": False},
                format="json",
            ).status_code,
            400,
        )
        self.assertEqual(self.client.delete(provider_url).status_code, 400)

    def test_invalid_url_and_sensitive_json_are_rejected(self):
        self.client.force_authenticate(self.admin)
        url = "/api/system-setting/llm/providers/"
        payload = {
            "name": "invalid",
            "slug": "invalid",
            "protocol": LLMProvider.Protocol.OPENAI_COMPATIBLE,
            "base_url": "https://user:password@llm.example.com/v1",
            "api_key": "another-secret",
            "extra_config": {},
        }
        self.assertEqual(self.client.post(url, payload, format="json").status_code, 400)

        payload["base_url"] = "https://llm.example.com/v1"
        payload["extra_config"] = {"headers": [{"authorization": "secret"}]}
        response = self.client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("another-secret", response.content.decode())


class OverviewStatsAPITestCase(TestCase):
    urls = [
        "/api/system-setting/overview/skills/",
        "/api/system-setting/overview/mcp/",
        "/api/system-setting/overview/code-review/",
        "/api/system-setting/overview/knowledge/",
        "/api/system-setting/overview/memory/",
    ]

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="overview-user",
            password="password",
        )
        self.client = APIClient()

    def test_anonymous_requests_are_rejected(self):
        for url in self.urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertIn(response.status_code, {401, 403})

    @patch("apps.mcp_gateway.services.list_registered_mcp_apps")
    @patch("apps.skill_hub.services.stats.builtin.iter_builtin_skills")
    def test_authenticated_non_superuser_can_read_all_stats(
        self,
        iter_builtin,
        list_mcp_apps,
    ):
        iter_builtin.return_value = [{"name": "builtin-a"}, {"name": "builtin-b"}]
        list_mcp_apps.return_value = [
            {
                "domain_key": "memory",
                "display_name": "Memory",
                "description": "",
                "url_path": "/mcp/memory",
                "tool_count": 4,
            },
            {
                "domain_key": "knowledge",
                "display_name": "Knowledge",
                "description": "",
                "url_path": "/mcp/knowledge",
                "tool_count": 2,
            },
        ]
        self.client.force_authenticate(self.user)

        skills = self.client.get(self.urls[0])
        self.assertEqual(skills.status_code, 200)
        self.assertEqual(skills.data["code"], 0)
        self.assertEqual(
            skills.data["data"],
            {
                "total_count": 2,
                "custom_count": 0,
                "builtin_count": 2,
                "published_custom_count": 0,
            },
        )

        mcp = self.client.get(self.urls[1])
        self.assertEqual(mcp.status_code, 200)
        self.assertEqual(mcp.data["code"], 0)
        self.assertEqual(mcp.data["data"]["domain_count"], 2)
        self.assertEqual(mcp.data["data"]["tool_count"], 6)
        self.assertEqual(len(mcp.data["data"]["domains"]), 2)

        review = self.client.get(self.urls[2])
        self.assertEqual(review.status_code, 200)
        self.assertEqual(review.data["code"], 0)
        self.assertEqual(review.data["data"]["days"], 14)
        self.assertEqual(len(review.data["data"]["trend"]), 14)

    def test_code_review_days_validation(self):
        self.client.force_authenticate(self.user)
        for invalid in ("15", "abc"):
            with self.subTest(days=invalid):
                response = self.client.get(
                    f"{self.urls[2]}?days={invalid}",
                )
                self.assertEqual(response.status_code, 400)

        response = self.client.get(f"{self.urls[2]}?days=7")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data"]["days"], 7)
        self.assertEqual(len(response.data["data"]["trend"]), 7)

    def test_knowledge_and_memory_endpoints_for_regular_user(self):
        self.client.force_authenticate(self.user)

        knowledge = self.client.get(self.urls[3])
        self.assertEqual(knowledge.status_code, 200)
        self.assertEqual(knowledge.data["code"], 0)
        self.assertEqual(knowledge.data["data"]["knowledge_base_count"], 0)
        self.assertIn("status_counts", knowledge.data["data"])

        memory = self.client.get(self.urls[4])
        self.assertEqual(memory.status_code, 200)
        self.assertEqual(memory.data["code"], 0)
        self.assertEqual(memory.data["data"]["document_count"], 0)
        self.assertIn("platform_counts", memory.data["data"])


class NotificationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="notifier",
            first_name="张三",
            password="password",
        )
        self.client = APIClient()

    def test_create_notification_snapshots_actor_and_validates_input(self):
        item = create_notification(
            event_type="custom.event",
            title="  自定义通知  ",
            content="正文",
            actor=self.user,
            link="/home",
            extra_data={"biz_id": 7},
        )
        self.assertEqual(item.title, "自定义通知")
        self.assertEqual(item.actor_name, "张三")
        self.assertEqual(item.actor, self.user)
        self.assertEqual(item.extra_data, {"biz_id": 7})

        for kwargs in (
            {"event_type": "", "title": "标题"},
            {"event_type": "x.y", "title": "   "},
            {"event_type": "x.y", "title": "标" * 201},
            {"event_type": "x.y", "title": "标题", "content": "长" * 501},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    create_notification(**kwargs)

    def test_list_endpoint_auth_filter_and_limit(self):
        url = "/api/system-setting/notifications/"
        self.assertIn(self.client.get(url).status_code, (401, 403))

        for index in range(5):
            create_notification(
                event_type=EVENT_TYPE_MEMORY_CREATED,
                title=f"记忆 {index}",
                actor=self.user,
            )
        create_notification(
            event_type="knowledge.document_uploaded",
            title="其他类型",
        )

        self.client.force_authenticate(self.user)
        response = self.client.get(
            url,
            {"limit": 3, "event_type": EVENT_TYPE_MEMORY_CREATED},
        )
        self.assertEqual(response.status_code, 200)
        items = response.data["data"]["items"]
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0]["title"], "记忆 4")
        self.assertEqual(items[0]["actor_name"], "张三")

        for bad_limit in ("0", "101", "abc"):
            self.assertEqual(
                self.client.get(url, {"limit": bad_limit}).status_code,
                400,
            )

    def test_notification_status_filter_and_mark_read_endpoints(self):
        first = create_notification(
            event_type=EVENT_TYPE_MEMORY_CREATED,
            title="未读记忆",
            actor=self.user,
        )
        second = create_notification(
            event_type="knowledge.document_uploaded",
            title="未读知识库",
        )
        self.assertIsNone(first.recipient)
        self.assertEqual(
            NotificationReadStatus.objects.filter(notification=first).count(),
            0,
        )

        url = "/api/system-setting/notifications/"
        self.assertIn(
            self.client.post(f"{url}{first.id}/read/").status_code,
            (401, 403),
        )
        self.assertIn(self.client.post(f"{url}read-all/").status_code, (401, 403))

        self.client.force_authenticate(self.user)
        read_resp = self.client.post(f"{url}{first.id}/read/")
        self.assertEqual(read_resp.status_code, 200)
        self.assertEqual(read_resp.data["data"]["item"]["status"], "read")
        self.assertTrue(
            NotificationReadStatus.objects.filter(
                notification=first,
                user=self.user,
            ).exists(),
        )

        unread_resp = self.client.get(url, {"status": "unread"})
        self.assertEqual(unread_resp.status_code, 200)
        unread_ids = [item["id"] for item in unread_resp.data["data"]["items"]]
        self.assertEqual(unread_ids, [second.id])

        self.assertEqual(self.client.get(url, {"status": "bad"}).status_code, 400)
        self.assertEqual(self.client.post(f"{url}99999/read/").status_code, 404)

        all_resp = self.client.post(f"{url}read-all/")
        self.assertEqual(all_resp.status_code, 200)
        self.assertEqual(all_resp.data["data"]["updated"], 1)
        self.assertEqual(
            NotificationReadStatus.objects.filter(user=self.user).count(),
            2,
        )

    def test_read_status_isolated_per_user_and_directed_recipient(self):
        other_user = get_user_model().objects.create_user(
            username="bob",
            first_name="李四",
            password="password",
        )
        broadcast = create_notification(
            event_type=EVENT_TYPE_MEMORY_CREATED,
            title="全员通知",
            actor=self.user,
        )
        for_bob = create_notification(
            event_type=EVENT_TYPE_MEMORY_CREATED,
            title="仅李四可见",
            actor=self.user,
            recipient=other_user,
        )
        for_alice = create_notification(
            event_type=EVENT_TYPE_MEMORY_CREATED,
            title="仅张三可见",
            recipient=self.user,
        )
        url = "/api/system-setting/notifications/"

        # 张三只能看到广播与发给自己的定向通知
        self.client.force_authenticate(self.user)
        alice_list = self.client.get(url).data["data"]["items"]
        self.assertEqual(
            {item["id"] for item in alice_list},
            {broadcast.id, for_alice.id},
        )
        alice_by_id = {item["id"]: item for item in alice_list}
        self.assertEqual(alice_by_id[broadcast.id]["status"], "unread")
        self.assertIsNone(alice_by_id[broadcast.id]["recipient_id"])
        self.assertEqual(alice_by_id[for_alice.id]["recipient_id"], self.user.id)
        self.assertEqual(alice_by_id[for_alice.id]["recipient_name"], "张三")

        # 张三标记已读后，李四看同一广播仍是未读
        read_resp = self.client.post(f"{url}{broadcast.id}/read/")
        self.assertEqual(read_resp.data["data"]["item"]["status"], "read")
        self.assertEqual(self.client.post(f"{url}{broadcast.id}/read/").status_code, 200)
        self.assertEqual(NotificationReadStatus.objects.count(), 1)

        alice_unread = self.client.get(url, {"status": "unread"}).data["data"]["items"]
        self.assertEqual([item["id"] for item in alice_unread], [for_alice.id])

        # 张三尝试标记李四的定向通知返回 404 且不产生已读记录
        self.assertEqual(
            self.client.post(f"{url}{for_bob.id}/read/").status_code,
            404,
        )
        self.assertFalse(
            NotificationReadStatus.objects.filter(notification=for_bob).exists(),
        )

        # 数据库唯一约束兜底：同一用户同一通知不能重复写已读记录
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                NotificationReadStatus.objects.create(
                    notification=broadcast,
                    user=self.user,
                )

        self.client.force_authenticate(other_user)
        bob_list = self.client.get(url).data["data"]["items"]
        self.assertEqual(
            {item["id"] for item in bob_list},
            {broadcast.id, for_bob.id},
        )
        bob_by_id = {item["id"]: item for item in bob_list}
        self.assertEqual(bob_by_id[broadcast.id]["status"], "unread")
        self.assertEqual(
            self.client.post(f"{url}{for_alice.id}/read/").status_code,
            404,
        )

        # 李四 read-all 只更新自己可见的未读，不影响张三
        bob_all = self.client.post(f"{url}read-all/")
        self.assertEqual(bob_all.data["data"]["updated"], 2)
        self.assertEqual(
            self.client.get(url, {"status": "unread"}).data["data"]["items"],
            [],
        )
        self.assertEqual(
            self.client.post(f"{url}read-all/").data["data"]["updated"],
            0,
        )

        self.client.force_authenticate(self.user)
        alice_still_unread = self.client.get(
            url,
            {"status": "unread"},
        ).data["data"]["items"]
        self.assertEqual(
            [item["id"] for item in alice_still_unread],
            [for_alice.id],
        )

        # 未保存的接收人拒绝入库，避免意外退化为全员广播
        unsaved_user = get_user_model()(username="unsaved")
        with self.assertRaises(ValueError):
            create_notification(
                event_type="custom.event",
                title="非法接收人",
                recipient=unsaved_user,
            )

    def test_memory_create_writes_notification_after_commit(self):
        from apps.memory.services import create_memory_document

        with self.captureOnCommitCallbacks(execute=True):
            document = create_memory_document(
                user=self.user,
                validated_data={
                    "title": "Nginx 重启经验",
                    "content": "先 nginx -t",
                    "tags": [],
                    "platform": "qoder",
                },
            )

        item = Notification.objects.get(event_type=EVENT_TYPE_MEMORY_CREATED)
        self.assertEqual(item.actor, self.user)
        self.assertEqual(item.actor_name, "张三")
        self.assertIn("张三", item.content)
        self.assertIn("Nginx 重启经验", item.content)
        self.assertEqual(item.link, "/agent-center/memory")
        self.assertEqual(
            item.extra_data,
            {"memory_id": document.id, "platform": "qoder"},
        )

    def test_memory_create_survives_notification_failure(self):
        from apps.memory.services import create_memory_document
        from apps.memory.models import MemoryDocument

        with patch(
            "apps.system_setting.services.create_notification",
            side_effect=RuntimeError("notification db down"),
        ):
            with self.captureOnCommitCallbacks(execute=True):
                create_memory_document(
                    user=self.user,
                    validated_data={
                        "title": "不中断主流程",
                        "content": "memory content",
                    },
                )

        self.assertTrue(
            MemoryDocument.objects.filter(title="不中断主流程").exists(),
        )
        self.assertFalse(
            Notification.objects.filter(
                event_type=EVENT_TYPE_MEMORY_CREATED,
            ).exists(),
        )

    def test_knowledge_upload_writes_notification_after_commit(self):
        from types import SimpleNamespace

        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.utils.datastructures import MultiValueDict

        from apps.knowledge.models import KnowledgeBase
        from apps.knowledge.services import upload_document

        kb = KnowledgeBase.objects.create(name="运维手册", description="ops")
        fake_storage = Mock()
        fake_storage.clean_original_name.return_value = ("runbook.md", ".md")
        fake_storage.save.return_value = SimpleNamespace(
            content_hash="notif-hash-1",
            storage_key=f"{kb.id}/runbook.md",
            size_bytes=5,
        )
        files = MultiValueDict(
            {"file": [SimpleUploadedFile("runbook.md", b"hello")]},
        )

        with patch("apps.knowledge.tasks.dispatch_vectorization", return_value=True):
            with self.captureOnCommitCallbacks(execute=True):
                document = upload_document(
                    kb.id,
                    files,
                    self.user,
                    storage=fake_storage,
                )

        item = Notification.objects.get(
            event_type=EVENT_TYPE_KNOWLEDGE_DOCUMENT_UPLOADED,
        )
        self.assertEqual(item.actor_name, "张三")
        self.assertIn("运维手册", item.content)
        self.assertIn("runbook.md", item.content)
        self.assertEqual(
            item.extra_data,
            {"document_id": document.id, "knowledge_base_id": kb.id},
        )
