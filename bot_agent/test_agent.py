import sys
import ssl
import tempfile
import types
import unittest
from unittest.mock import patch, MagicMock
from pathlib import Path

from agent import Agent, BroadcastApi, DeliveryState, WeChatGuiSender


class BroadcastApiTlsTests(unittest.TestCase):
    def test_tls_requires_valid_certificate_and_hostname(self):
        api = BroadcastApi("https://example.com/", "test-token")
        self.assertEqual(api.ssl_context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(api.ssl_context.check_hostname)
        self.assertGreater(api.ssl_context.cert_store_stats()["x509_ca"], 0)

    @patch("agent.urlopen")
    def test_api_requests_use_explicit_tls_context(self, urlopen):
        response = MagicMock()
        response.status = 204
        urlopen.return_value.__enter__.return_value = response
        api = BroadcastApi("https://example.com/", "test-token")
        self.assertIsNone(api.claim())
        self.assertIs(urlopen.call_args.kwargs["context"], api.ssl_context)


class FakeApi:
    def __init__(self, message):
        self.message = message
        self.acks = []

    def claim(self):
        message, self.message = self.message, None
        return message

    def acknowledge(self, message, success, error=""):
        self.acks.append((message["id"], success, error))


class FakeResponse(dict):
    def __init__(self, success, message=""):
        super().__init__(message=message)
        self.is_success = success


class FakeSender:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def send(self, content, target):
        self.calls.append((content, target))
        return self.response


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.state = DeliveryState(Path(self.temp_dir.name) / "delivery.sqlite3")
        self.message = {
            "id": "message-1",
            "lease_token": "lease-1",
            "event_type": "CHECK_IN",
            "target_group": "Bot 测试群",
            "content": "测试消息",
        }

    def tearDown(self):
        self.state.close()
        self.temp_dir.cleanup()
        sys.modules.pop("wechatauto", None)
        sys.modules.pop("wechatauto.guia", None)

    def test_success_is_persisted_before_ack(self):
        api = FakeApi(self.message)
        sender = FakeSender(FakeResponse(True))

        self.assertTrue(Agent(api, self.state, sender=sender).run_once())

        self.assertTrue(self.state.was_sent("message-1"))
        self.assertEqual(api.acks, [("message-1", True, "")])
        self.assertEqual(sender.calls, [("测试消息", "Bot 测试群")])

    def test_locally_sent_message_only_replays_ack(self):
        self.state.mark_sent("message-1")
        api = FakeApi(self.message)

        self.assertTrue(Agent(api, self.state, sender=FakeSender(None)).run_once())

        self.assertEqual(api.acks, [("message-1", True, "")])

    def test_send_failure_returns_failed_ack(self):
        api = FakeApi(self.message)
        sender = FakeSender(FakeResponse(False, "发送失败"))

        self.assertTrue(Agent(api, self.state, sender=sender).run_once())

        self.assertFalse(self.state.was_sent("message-1"))
        self.assertEqual(api.acks, [("message-1", False, "发送失败")])

    def test_wechat_gui_sender_reuses_client(self):
        package = types.ModuleType("wechatauto")
        package.__path__ = []
        module = types.ModuleType("wechatauto.guia")
        instances = []

        class FakeWeChatGUI:
            def __init__(self):
                instances.append(self)

            def send_msg(self, content, target, verify):
                return FakeResponse(True)

        module.WeChatGUI = FakeWeChatGUI
        sys.modules["wechatauto"] = package
        sys.modules["wechatauto.guia"] = module

        sender = WeChatGuiSender(verify=False)
        sender.send("第一条", "Bot 测试群")
        sender.send("第二条", "Bot 测试群")

        self.assertEqual(len(instances), 1)


if __name__ == "__main__":
    unittest.main()
