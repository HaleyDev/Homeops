from unittest.mock import Mock, call, patch

from django.test import SimpleTestCase
from google.adk.events import Event
from google.genai import types

from apps.system_setting.services import EffectiveModelConfig, ModelConfigurationError

from .services import chat_stream, get_runner, get_session_service
from .streaming import TurnStreamCollector


class SessionServiceTests(SimpleTestCase):
    @patch("google.adk.sessions.DatabaseSessionService")
    def test_uses_postgresql_asyncpg_url(self, service_class):
        database = {
            "NAME": "homeops",
            "USER": "homeops",
            "PASSWORD": "secret",
            "HOST": "db",
            "PORT": "5432",
        }
        with (
            patch("apps.ai_assistant.services.chat._session_service", None),
            patch("django.conf.settings.DATABASES", {"default": database}),
        ):
            result = get_session_service()

        self.assertIs(result, service_class.return_value)
        args, kwargs = service_class.call_args
        self.assertEqual(
            args[0],
            "postgresql+asyncpg://homeops:secret@db:5432/homeops",
        )
        self.assertEqual(kwargs["poolclass"].__name__, "NullPool")


class PerTurnRunnerTests(SimpleTestCase):
    def setUp(self):
        self.first_config = EffectiveModelConfig(
            model_id=1,
            provider_id=1,
            model_key="model-a",
            model_type="text",
            protocol="openai_compatible",
            base_url="https://a.example.com/v1",
            dimensions=None,
            api_key="secret-a",
            parameters={"temperature": 0.1},
        )
        self.second_config = EffectiveModelConfig(
            model_id=2,
            provider_id=2,
            model_key="model-b",
            model_type="text",
            protocol="openai_compatible",
            base_url="https://b.example.com/v1",
            dimensions=None,
            api_key="secret-b",
            parameters={"temperature": 0.9},
        )

    @patch("google.adk.runners.Runner")
    @patch("apps.ai_assistant.services.chat.create_agent")
    @patch("apps.ai_assistant.services.chat.get_session_service")
    @patch("apps.ai_assistant.services.chat.get_effective_model_config")
    def test_every_turn_reloads_config_and_creates_new_runner(
        self,
        get_config,
        get_session_service,
        create_agent,
        runner_class,
    ):
        get_config.side_effect = [self.first_config, self.second_config]
        session_service = Mock()
        get_session_service.return_value = session_service
        first_agent, second_agent = Mock(), Mock()
        create_agent.side_effect = [first_agent, second_agent]
        first_runner, second_runner = Mock(), Mock()
        runner_class.side_effect = [first_runner, second_runner]

        first_result = get_runner()
        second_result = get_runner()

        self.assertEqual(get_config.call_count, 2)
        self.assertEqual(
            create_agent.call_args_list,
            [call(self.first_config), call(self.second_config)],
        )
        self.assertIs(first_result[0], first_runner)
        self.assertIs(second_result[0], second_runner)
        self.assertIs(first_result[1], session_service)
        self.assertIs(second_result[1], session_service)
        runner_class.assert_has_calls(
            [
                call(
                    agent=first_agent,
                    app_name="homeops_assistant",
                    session_service=session_service,
                ),
                call(
                    agent=second_agent,
                    app_name="homeops_assistant",
                    session_service=session_service,
                ),
            ]
        )

    @patch("apps.ai_assistant.services.chat.get_runner")
    def test_missing_config_returns_safe_sse_error(self, get_turn_runner):
        get_turn_runner.side_effect = ModelConfigurationError(
            "Text model is not configured. Contact an administrator."
        )

        frames = list(
            chat_stream(
                "user-id",
                "session-id",
                "hello",
                on_complete=Mock(),
            )
        )

        self.assertIn("event: session", frames[0])
        self.assertIn("event: error", frames[1])
        self.assertIn("Text model is not configured. Contact an administrator.", frames[1])
        self.assertEqual(len(frames), 2)

    @patch("apps.ai_assistant.agent.agent.create_skill_hub_agent")
    @patch("apps.ai_assistant.agent.agent.Agent")
    @patch("apps.ai_assistant.agent.agent.LiteLlm")
    def test_agent_uses_configuration_snapshot(
        self,
        lite_llm,
        agent_class,
        create_skill_hub_agent,
    ):
        from .agent.agent import create_agent

        create_agent(self.first_config)

        lite_llm.assert_called_once_with(
            model="openai/model-a",
            api_key="secret-a",
            base_url="https://a.example.com/v1",
            temperature=0.1,
        )
        self.assertEqual(agent_class.call_args.kwargs["model"], lite_llm.return_value)
        self.assertEqual(
            [tool.__name__ for tool in agent_class.call_args.kwargs["tools"]],
            [
                "get_server_status",
                "list_knowledge_bases",
                "knowledge_search",
                "list_mcp_apps",
                "list_mcp_app_methods",
            ],
        )
        self.assertIn(
            "必须先调用 list_knowledge_bases",
            agent_class.call_args.kwargs["instruction"],
        )
        self.assertIn(
            "list_mcp_apps",
            agent_class.call_args.kwargs["instruction"],
        )
        create_skill_hub_agent.assert_called_once_with(lite_llm.return_value)
        self.assertEqual(
            agent_class.call_args.kwargs["sub_agents"],
            [create_skill_hub_agent.return_value],
        )
        self.assertIn(
            "skill_hub_assistant",
            agent_class.call_args.kwargs["instruction"],
        )


class TurnStreamCollectorTests(SimpleTestCase):
    def test_partial_tool_calls_only_emit_final_aggregate(self):
        collector = TurnStreamCollector()
        call_id = "call-transfer"

        for partial, args in [
            (True, {}),
            (True, {}),
            (False, {"agent_name": "skill_hub_assistant"}),
        ]:
            emitted = collector.process(
                Event(
                    author="homeops_assistant",
                    partial=partial,
                    content=types.Content(
                        role="model",
                        parts=[
                            types.Part(
                                function_call=types.FunctionCall(
                                    id=call_id,
                                    name="transfer_to_agent",
                                    args=args,
                                )
                            )
                        ],
                    ),
                )
            )
            self.assertEqual(len(emitted), 0 if partial else 1)

        response_events = collector.process(
            Event(
                author="homeops_assistant",
                content=types.Content(
                    role="user",
                    parts=[
                        types.Part(
                            function_response=types.FunctionResponse(
                                id=call_id,
                                name="transfer_to_agent",
                                response={"result": None},
                            )
                        )
                    ],
                ),
            )
        )
        result = collector.finish()

        self.assertEqual(response_events[0].name, "tool_response")
        self.assertEqual(
            result.tool_calls,
            [
                {
                    "id": call_id,
                    "name": "transfer_to_agent",
                    "args": {"agent_name": "skill_hub_assistant"},
                    "status": "success",
                    "result": {"result": None},
                }
            ],
        )
