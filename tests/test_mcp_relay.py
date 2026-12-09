"""The relay keeps one MCP connection while the server behind it stops and starts.

The first tests put a scripted stand-in behind the relay, so each case (an
idle stop between calls, an idle stop with a call unread, a crash) happens on
cue. The last one runs the real stdio server with a short idle limit.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).parents[1] / "scripts"
RELAY = SCRIPTS_DIR / "netzoo_agent_core" / "mcp_server" / "relay.py"
TIMEOUT = 30.0

# Answers every request with its pid and the methods it has seen. On cue it
# exits 75 (an idle stop) after answering, 75 once before answering, or 1 (a
# failure) without answering.
FAKE_SERVER = textwrap.dedent(
    """
    import json, os, sys
    seen = []
    for line in sys.stdin:
        message = json.loads(line)
        seen.append(message.get("method"))
        method = message.get("method")
        if method == "test/idle-after":
            print(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": {"pid": os.getpid(), "seen": seen}}), flush=True)
            sys.exit(75)
        if method == "test/idle-unread" and not os.path.exists(sys.argv[0] + ".stopped"):
            open(sys.argv[0] + ".stopped", "w").close()
            sys.exit(75)
        if method == "test/crash":
            sys.exit(1)
        if "id" in message and method is not None:
            if method == "initialize":
                result = {"protocolVersion": "2025-06-18", "serverInfo": {"name": "fake", "version": "0"}, "capabilities": {}}
            else:
                result = {"pid": os.getpid(), "seen": seen}
            print(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}), flush=True)
    """
)


class _Client:
    def __init__(self, command: list[str], env: dict | None = None):
        self.process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**os.environ, "PYTHONPATH": str(SCRIPTS_DIR), **(env or {})},
        )
        self.lines: list[str] = []
        self._queue: queue.Queue = queue.Queue()
        self._stderr: list[str] = []
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=lambda: self._stderr.extend(self.process.stderr), daemon=True).start()

    def _read(self) -> None:
        for line in self.process.stdout:
            self.lines.append(line)
            self._queue.put(line)
        self._queue.put(None)

    def send(self, payload: dict) -> None:
        self.process.stdin.write(json.dumps(payload) + "\n")
        self.process.stdin.flush()

    def call(self, request_id, method: str, params: dict | None = None) -> dict:
        self.send({"jsonrpc": "2.0", "id": request_id, "method": method, **({"params": params} if params else {})})
        while True:
            line = self._queue.get(timeout=TIMEOUT)
            assert line is not None, f"closed before answering {request_id}: {self.stderr}"
            message = json.loads(line)
            if message.get("id") == request_id:
                return message

    def initialize(self) -> dict:
        answer = self.call(1, "initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"},
        })
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return answer

    def close(self) -> int:
        self.process.stdin.close()
        return self.process.wait(timeout=TIMEOUT)

    @property
    def stderr(self) -> str:
        return "".join(self._stderr)


@pytest.fixture
def relay(tmp_path):
    fake = tmp_path / "fake_server.py"
    fake.write_text(FAKE_SERVER)
    client = _Client([sys.executable, str(RELAY), "--", sys.executable, str(fake)])
    yield client
    if client.process.poll() is None:
        client.process.kill()


def _wait_for(predicate, seconds: float = 10.0) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.05)
    raise AssertionError("timed out")


def test_after_an_idle_stop_the_next_call_reaches_a_fresh_server_that_was_initialized(relay):
    relay.initialize()
    first = relay.call(2, "test/idle-after")["result"]
    _wait_for(lambda: "stopped while idle" in relay.stderr)

    second = relay.call(3, "tools/list")["result"]

    assert second["pid"] != first["pid"]
    # The new server heard the handshake before the call, as the client sent it the first time.
    assert second["seen"] == ["initialize", "notifications/initialized", "tools/list"]
    # The client saw one answer to initialize, not two.
    assert sum(1 for line in relay.lines if json.loads(line).get("result", {}).get("serverInfo")) == 1
    assert relay.close() == 0


def test_a_call_the_server_stopped_before_reading_is_sent_again(relay):
    relay.initialize()
    before = relay.call(2, "tools/list")["result"]["pid"]

    answer = relay.call(3, "test/idle-unread")["result"]

    assert answer["pid"] != before
    assert answer["seen"] == ["initialize", "notifications/initialized", "test/idle-unread"]
    assert relay.close() == 0


def test_a_call_lost_to_a_crash_gets_an_error_and_the_next_call_still_works(relay):
    relay.initialize()
    lost = relay.call(2, "test/crash")
    assert lost["error"]["message"].startswith("The NetZoo server stopped")

    after = relay.call(3, "tools/list")["result"]
    assert after["seen"] == ["initialize", "notifications/initialized", "tools/list"]
    assert relay.close() == 0


def test_notifications_do_not_wake_a_stopped_server(relay):
    relay.initialize()
    relay.call(2, "test/idle-after")
    _wait_for(lambda: "stopped while idle" in relay.stderr)

    relay.send({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 2}})
    time.sleep(0.3)
    assert "starting the server again" not in relay.stderr
    assert relay.close() == 0


def test_the_real_server_stops_when_idle_and_the_relay_brings_it_back(tmp_path):
    pytest.importorskip("mcp")
    server = Path(__file__).with_name("mcp_stdio_server.py")
    client = _Client(
        [sys.executable, str(RELAY), "--", sys.executable, str(server)],
        env={"NETZOO_TEST_SESSION_ROOT": str(tmp_path), "NETZOO_MCP_IDLE_SECONDS": "0.5"},
    )
    try:
        assert client.initialize()["result"]["serverInfo"]["name"] == "netzoo"
        asked = client.call(2, "tools/call", {"name": "netzoo_ask", "arguments": {"message": "hello"}})
        assert asked["result"]["_meta"]["netzoo/turn"]["reply"] == "heard: hello"

        _wait_for(lambda: "stopped while idle" in client.stderr, seconds=20)

        names = [tool["name"] for tool in client.call(3, "tools/list")["result"]["tools"]]
        assert "netzoo_ask" in names
        again = client.call(4, "tools/call", {"name": "netzoo_ask", "arguments": {"message": "again"}})
        assert again["result"]["_meta"]["netzoo/turn"]["reply"] == "heard: again"
        assert client.close() == 0, client.stderr
    finally:
        if client.process.poll() is None:
            client.process.kill()

    for line in client.lines:
        assert json.loads(line)["jsonrpc"] == "2.0", f"not protocol: {line!r}"
