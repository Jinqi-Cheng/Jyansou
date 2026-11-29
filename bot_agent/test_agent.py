import sys
import ssl
import ctypes
import tempfile
import types
import unittest
from unittest.mock import patch, MagicMock
from pathlib import Path

from agent import Agent, BroadcastApi, DeliveryState, WeChatGuiSender


class WindowReadinessTests(unittest.TestCase):
    def setUp(self):
        self.sender = WeChatGuiSender()
        self.client = MagicMock(main_hwnd=100, render_hwnd=100, pid=20)
        self.sender.client = self.client
        self.client._get_pid.return_value = 20
        self.client._find_render_window.return_value = 0
        self.u = self.client._input._user32
        def rect(hwnd, pointer):
            from ctypes import wintypes
            value = ctypes.cast(pointer, ctypes.POINTER(wintypes.RECT)).contents
            value.right, value.bottom = 951, 640
            return 1
        self.u.GetClientRect.side_effect = rect

    def test_qt_only_window_remains_ready_without_reinitialization(self):
        self.assertEqual(self.sender.readiness(), (20, 100, 100))
        self.assertEqual(self.sender.readiness(), (20, 100, 100))
        self.assertIs(self.sender.client, self.client)

    def test_native_render_window_still_supported(self):
        self.client.render_hwnd = 200
        self.client._find_render_window.return_value = 200
        self.assertEqual(self.sender.readiness(), (20, 100, 200))

    def test_invisible_window_is_not_ready(self):
        self.u.IsWindowVisible.return_value = False
        self.assertIsNone(self.sender.readiness())
        self.assertIsNone(self.sender.client)

    def test_reused_handle_is_not_ready(self):
        self.client._get_pid.return_value = 21
        self.assertIsNone(self.sender.readiness())

    def test_render_change_rebuilds_client(self):
        self.client._find_render_window.return_value = 200
        self.assertIsNone(self.sender.readiness())
        self.assertIsNone(self.sender.client)

    def test_small_login_window_is_not_ready(self):
        self.u.GetClientRect.side_effect = None
        self.assertIsNone(self.sender.readiness())


class BroadcastApiTlsTests(unittest.TestCase):
    def test_resume_rejects_old_protocol(self):
        api = BroadcastApi("https://example.com/", "test-token")
        with patch.object(api, "request", return_value={"skipped": 1}):
            with self.assertRaises(RuntimeError):
                api.resume()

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
        self.resumes = 0

    def resume(self):
        self.resumes += 1
        return {"skipped": 0}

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
        self.identity = (1, 2, 3)

    def readiness(self):
        return self.identity

    def send(self, content, target):
        self.calls.append((content, target))
        return self.response


class AgentTests(unittest.TestCase):
    def ready_agent(self, api, sender):
        agent = Agent(api, self.state, sender=sender)
        self.assertFalse(agent.run_once())
        return agent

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

        self.assertTrue(self.ready_agent(api, sender).run_once())

        self.assertTrue(self.state.was_sent("message-1"))
        self.assertEqual(api.acks, [("message-1", True, "")])
        self.assertEqual(sender.calls, [("测试消息", "Bot 测试群")])

    def test_locally_sent_message_only_replays_ack(self):
        self.state.mark_sent("message-1")
        api = FakeApi(self.message)

        self.assertTrue(self.ready_agent(api, FakeSender(None)).run_once())

        self.assertEqual(api.acks, [("message-1", True, "")])

    def test_send_failure_returns_failed_ack(self):
        api = FakeApi(self.message)
        sender = FakeSender(FakeResponse(False, "发送失败"))

        self.assertTrue(self.ready_agent(api, sender).run_once())

        self.assertFalse(self.state.was_sent("message-1"))
        self.assertEqual(api.acks, [("message-1", False, "发送失败")])

    def test_startup_recovers_before_claiming(self):
        api = FakeApi(self.message)
        sender = FakeSender(FakeResponse(True))
        agent = Agent(api, self.state, sender)
        self.assertFalse(agent.run_once())
        self.assertEqual(api.resumes, 1)
        self.assertEqual(api.message, self.message)
        self.assertEqual(sender.calls, [])

    def test_network_failure_requires_recovery_before_next_claim(self):
        api = FakeApi(self.message)
        sender = FakeSender(FakeResponse(True))
        agent = self.ready_agent(api, sender)
        with patch.object(api, "claim", side_effect=OSError("offline")):
            with self.assertRaises(OSError):
                agent.run_once()
        self.assertFalse(agent.run_once())
        self.assertEqual(api.resumes, 2)
        self.assertEqual(sender.calls, [])

    def test_wechat_offline_and_relogin_resets_queue(self):
        api = FakeApi(self.message)
        sender = FakeSender(FakeResponse(True))
        agent = self.ready_agent(api, sender)
        sender.identity = None
        with patch.object(api, "claim") as claim:
            self.assertFalse(agent.run_once())
            claim.assert_not_called()
        sender.identity = (1, 2, 3)
        self.assertFalse(agent.run_once())
        self.assertEqual(api.resumes, 2)
        sender.identity = (4, 5, 6)  # Restart between polls, without observing offline.
        self.assertFalse(agent.run_once())
        self.assertEqual(api.resumes, 3)
        self.assertEqual(sender.calls, [])

    def test_resume_failure_fails_closed(self):
        api = FakeApi(self.message)
        sender = FakeSender(FakeResponse(True))
        agent = Agent(api, self.state, sender)
        with patch.object(api, "resume", side_effect=OSError("unsupported")):
            with self.assertRaises(OSError):
                agent.run_once()
        self.assertTrue(agent.needs_recovery)
        self.assertEqual(sender.calls, [])

    def test_sleep_gap_requires_recovery(self):
        api = FakeApi(self.message)
        sender = FakeSender(FakeResponse(True))
        agent = self.ready_agent(api, sender)
        agent.last_cycle = 0
        self.assertFalse(agent.run_once())
        self.assertEqual(api.resumes, 2)
        self.assertEqual(sender.calls, [])

    def test_attempt_survives_restart_and_is_not_sent_again(self):
        self.state.mark_attempted("message-1")
        self.state.close()
        self.state = DeliveryState(Path(self.temp_dir.name) / "delivery.sqlite3")
        api = FakeApi(self.message)
        sender = FakeSender(FakeResponse(True))
        self.ready_agent(api, sender).run_once()
        self.assertEqual(sender.calls, [])
        self.assertFalse(api.acks[0][1])

    def test_gui_failure_requires_recovery(self):
        api = FakeApi(self.message)
        sender = FakeSender(FakeResponse(False, "offline"))
        agent = self.ready_agent(api, sender)
        agent.run_once()
        self.assertTrue(self.state.was_attempted("message-1"))
        self.assertFalse(agent.run_once())
        self.assertEqual(api.resumes, 2)

    def test_ack_failure_does_not_resend(self):
        api = FakeApi(self.message)
        sender = FakeSender(FakeResponse(True))
        agent = self.ready_agent(api, sender)
        with patch.object(api, "acknowledge", side_effect=OSError("offline")):
            agent.run_once()
        self.assertTrue(self.state.was_sent("message-1"))
        agent.run_once()  # Recovery barrier.
        api.message = self.message
        agent.run_once()
        self.assertEqual(len(sender.calls), 1)

    def test_reconnect_discards_backlog_and_sends_new_event(self):
        class QueueApi(FakeApi):
            def resume(self):
                result = super().resume()
                self.message = None
                return result

        api = QueueApi(self.message)
        sender = FakeSender(FakeResponse(True))
        agent = self.ready_agent(api, sender)
        self.assertFalse(agent.run_once())  # Startup backlog discarded.
        with patch.object(api, "claim", side_effect=OSError("offline")):
            with self.assertRaises(OSError):
                agent.run_once()
        api.message = dict(self.message, id="during-outage")
        self.assertFalse(agent.run_once())
        self.assertFalse(agent.run_once())
        self.assertEqual(sender.calls, [])
        api.message = dict(self.message, id="after-recovery")
        self.assertTrue(agent.run_once())
        self.assertTrue(self.state.was_sent("after-recovery"))
        self.assertEqual(len(sender.calls), 1)

    def test_window_changes_during_claim_prevents_send(self):
        api = FakeApi(self.message)
        sender = FakeSender(FakeResponse(True))
        agent = self.ready_agent(api, sender)
        with patch.object(sender, "readiness", side_effect=[(1, 2, 3), None]):
            agent.run_once()
        self.assertEqual(sender.calls, [])
        self.assertTrue(agent.needs_recovery)

    def test_slow_claim_prevents_send(self):
        api = FakeApi(self.message)
        sender = FakeSender(FakeResponse(True))
        agent = self.ready_agent(api, sender)
        with patch("agent.time.time", side_effect=[0, 0, 31, 31]):
            agent.run_once()
        self.assertEqual(sender.calls, [])
        self.assertTrue(agent.needs_recovery)

    def test_sender_exception_does_not_retry_message(self):
        api = FakeApi(self.message)
        sender = FakeSender(FakeResponse(True))
        agent = self.ready_agent(api, sender)
        with patch.object(sender, "send", side_effect=OSError("uncertain send")) as send:
            agent.run_once()
            self.assertEqual(send.call_count, 1)
        self.assertTrue(self.state.was_attempted("message-1"))
        agent.run_once()
        api.message = self.message
        agent.run_once()
        self.assertEqual(sender.calls, [])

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
