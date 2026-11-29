import argparse
import json
import logging
import os
import sqlite3
import ssl
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

import certifi


ROOT = Path(__file__).resolve().parent


def load_env(path=ROOT / ".env"):
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def required_env(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"缺少环境变量 {name}")
    return value


def env_bool(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise RuntimeError(f"环境变量 {name} 必须是布尔值")


def configure_logging():
    log_dir = ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    file_handler = RotatingFileHandler(
        log_dir / "agent.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    # WeChatAuto clears the root logger's handlers on import. Keep our status
    # and error log attached to our own logger so it survives GUI initialization.
    logger = logging.getLogger("jyansou.bot")
    logger.setLevel(os.getenv("JYANSOU_BOT_LOG_LEVEL", "INFO").upper())
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    logger.propagate = False


class SingleInstance:
    def __init__(self, name="Local\\JyansouWeChatBotAgent"):
        self.handle = None
        if sys.platform != "win32":
            return
        import ctypes

        kernel32 = ctypes.windll.kernel32
        self.handle = kernel32.CreateMutexW(None, False, name)
        if not self.handle or kernel32.GetLastError() == 183:
            raise RuntimeError("Jyansou Bot 已经在运行。")


class DeliveryState:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path)
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sent_messages (
                message_id TEXT PRIMARY KEY,
                sent_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        self.connection.commit()

        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS attempted_messages "
            "(message_id TEXT PRIMARY KEY, attempted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        self.connection.commit()

    def was_attempted(self, message_id):
        return self.connection.execute(
            "SELECT 1 FROM attempted_messages WHERE message_id = ?", (message_id,)
        ).fetchone() is not None

    def mark_attempted(self, message_id):
        # Commit BEFORE touching WeChat: a crash or uncertain send cannot replay.
        self.connection.execute(
            "INSERT OR IGNORE INTO attempted_messages(message_id) VALUES (?)", (message_id,)
        )
        self.connection.commit()

    def was_sent(self, message_id):
        row = self.connection.execute(
            "SELECT 1 FROM sent_messages WHERE message_id = ?", (message_id,)
        ).fetchone()
        return row is not None

    def mark_sent(self, message_id):
        self.connection.execute(
            "INSERT OR IGNORE INTO sent_messages(message_id) VALUES (?)",
            (message_id,),
        )
        self.connection.commit()

    def close(self):
        self.connection.close()


class WeChatGuiSender:
    """Reuse one GUI handle so repeated sends do not reopen WeChat or its DB."""

    def __init__(self, verify=False):
        self.verify = verify
        self.client = None

    def readiness(self):
        """Conservative desktop readiness and identity; never send a probe message."""
        import ctypes
        from ctypes import wintypes

        try:
            if self.client is None:
                from wechatauto.guia import WeChatGUI
                self.client = WeChatGUI()
            client = self.client
            u = client._input._user32
            hwnd = client.main_hwnd
            rect = wintypes.RECT()
            if not u.IsWindow(hwnd) or not u.IsWindowVisible(hwnd):
                raise RuntimeError("微信主窗口不可用")
            pid = client._get_pid(hwnd)
            if not pid or pid != client.pid:
                raise RuntimeError("微信窗口所属进程已变化")
            if not u.GetClientRect(hwnd, ctypes.byref(rect)):
                raise RuntimeError("无法读取微信窗口尺寸")
            if max(rect.right, rect.bottom) < 800:
                raise RuntimeError("微信窗口未处于可播报状态")
            # WeChatGUI itself falls back to the main HWND on Qt-only layouts.
            # Requiring MMUIRenderSubWindow here rejected valid relogin windows.
            render = client._find_render_window(hwnd) or hwnd
            if render != client.render_hwnd:
                self.client = None
                return None  # Rebuild geometry/cached controls on the next poll.
            return (pid, hwnd, render)
        except Exception:
            self.client = None
            return None

    def send(self, content, target):
        if self.client is None:
            from wechatauto.guia import WeChatGUI

            self.client = WeChatGUI()
        try:
            response = self.client.send_msg(content, target, verify=self.verify)
            if not response.is_success:
                self.client = None
            return response
        except Exception:
            # UI handles can become stale after WeChat restarts. Recreate them on retry.
            self.client = None
            raise


class BroadcastApi:
    def __init__(self, base_url, token, timeout=30):
        self.base_url = base_url.rstrip("/") + "/"
        self.token = token
        self.timeout = timeout
        # Windows CA stores can include cross-signed intermediates that make
        # older OpenSSL choose an incomplete chain. Use a maintained root bundle.
        self.ssl_context = ssl.create_default_context(cafile=certifi.where())

    def request(self, method, path, payload=None):
        body = None
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
        }
        if payload is not None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        request = Request(
            urljoin(self.base_url, path.lstrip("/")),
            data=body,
            headers=headers,
            method=method,
        )
        try:
            with urlopen(request, timeout=self.timeout, context=self.ssl_context) as response:
                if response.status == 204:
                    return None
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Bot API 返回 HTTP {exc.code}: {detail}") from exc
        except URLError as exc:
            raise RuntimeError(f"无法连接 Bot API: {exc.reason}") from exc

    def claim(self):
        return self.request("POST", "bot/messages/claim/", {})

    def resume(self):
        result = self.request("POST", "bot/messages/resume/", {})
        if not isinstance(result, dict) or result.get("recovery_protocol") != 1:
            raise RuntimeError("后端尚不支持断线跳过积压协议，暂停播报。")
        return result

    def acknowledge(self, message, success, error=""):
        return self.request(
            "POST",
            f"bot/messages/{message['id']}/ack/",
            {
                "lease_token": message["lease_token"],
                "success": success,
                "error": error,
            },
        )


class Agent:
    def __init__(self, api, state, sender=None):
        self.api = api
        self.state = state
        self.sender = sender or WeChatGuiSender()
        self.log = logging.getLogger("jyansou.bot")
        self.needs_recovery = True
        self.sender_identity = None
        self.last_cycle = None

    def run_once(self):
        now = time.time()
        if self.last_cycle is not None and now - self.last_cycle > 30:
            self.needs_recovery = True
        try:
            result = self._run_once()
            self.last_cycle = time.time()
            return result
        except Exception:
            self.needs_recovery = True
            raise

    def _run_once(self):
        identity = self.sender.readiness()
        if identity is None:
            self.needs_recovery = True
            return False
        if identity != self.sender_identity:
            self.needs_recovery = True
            self.sender_identity = identity
        if self.needs_recovery:
            result = self.api.resume()
            self.needs_recovery = False
            self.log.info("恢复播报，已跳过 %s 条积压消息。", result["skipped"])
            return False

        claim_started = time.time()
        message = self.api.claim()
        if message is None:
            return False

        message_id = message["id"]
        if self.state.was_sent(message_id):
            self.log.info("消息 %s 已在本机发送，补交成功回执。", message_id)
            self.api.acknowledge(message, True)
            return True

        if self.state.was_attempted(message_id):
            self.api.acknowledge(message, False, "本机曾尝试发送，结果不确定，不再重发。")
            return True

        try:
            # Login/window can change while the HTTP request is in flight.
            if self.sender.readiness() != identity or time.time() - claim_started > 30:
                self.needs_recovery = True
                self.api.acknowledge(message, False, "微信连接状态变化或领取超时，跳过该消息。")
                return True
            self.state.mark_attempted(message_id)
            started_at = time.monotonic()
            response = self.sender.send(
                message["content"], message["target_group"]
            )
            send_seconds = time.monotonic() - started_at
            if not response.is_success:
                self.needs_recovery = True
                error = response.get("message") or "微信发送失败"
                self.api.acknowledge(message, False, error)
                self.log.error(
                    "消息 %s 发送失败（%.2f 秒）：%s",
                    message_id,
                    send_seconds,
                    error,
                )
                return True

            # 本地落盘必须先于服务端 ACK。ACK 丢失时，下次领取同一 ID 只会
            # 补交回执，不会重复操作微信。
            self.state.mark_sent(message_id)
            self.api.acknowledge(message, True)
            self.log.info(
                "消息 %s 已发送到 %s（事件 %s，GUI %.2f 秒）。",
                message_id,
                message["target_group"],
                message["event_type"],
                send_seconds,
            )
            return True
        except Exception as exc:
            self.needs_recovery = True
            self.log.exception("消息 %s 处理异常。", message_id)
            try:
                self.api.acknowledge(message, False, str(exc))
            except Exception:
                self.log.exception("消息 %s 的失败回执提交失败。", message_id)
            return True


def parse_args():
    parser = argparse.ArgumentParser(description="Jyansou Windows WeChat Bot")
    parser.add_argument("--once", action="store_true", help="只轮询一次后退出")
    return parser.parse_args()


def main():
    args = parse_args()
    load_env()
    configure_logging()
    SingleInstance()

    api = BroadcastApi(
        base_url=required_env("JYANSOU_API_BASE_URL"),
        token=required_env("JYANSOU_BOT_API_TOKEN"),
        timeout=int(os.getenv("JYANSOU_BOT_HTTP_TIMEOUT", "30")),
    )
    state = DeliveryState(ROOT / "state" / "delivery.sqlite3")
    sender = WeChatGuiSender(
        verify=env_bool("JYANSOU_BOT_VERIFY_SEND", default=False)
    )
    agent = Agent(api, state, sender=sender)
    poll_seconds = max(2, int(os.getenv("JYANSOU_BOT_POLL_SECONDS", "5")))

    while True:
        try:
            handled = agent.run_once()
            if args.once:
                return
            time.sleep(1 if handled else poll_seconds)
        except KeyboardInterrupt:
            return
        except Exception:
            logging.getLogger("jyansou.bot").exception("Bot 主循环异常。")
            if args.once:
                raise
            time.sleep(min(60, poll_seconds * 2))


if __name__ == "__main__":
    main()
