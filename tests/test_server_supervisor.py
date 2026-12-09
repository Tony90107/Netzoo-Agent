"""Supervisor, HTTP surface, and the isolation the process model exists for.

The interesting test here is the last one.  Fourteen names in
``runtime.MUTABLE_RUNTIME_NAMES`` are process-wide, ``EXECUTE_TOOLS`` and
``TEST_DATA_MODE`` among them.  One process per session is the whole reason
approving execution in one window cannot hand execution authority to another,
so that claim is tested with real processes rather than assumed.
"""

from __future__ import annotations

import asyncio
import json
import queue
import sys
import threading
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from netzoo_agent_core.server.app import create_app  # noqa: E402
from netzoo_agent_core.server.channel import QueueChannel  # noqa: E402
from netzoo_agent_core.server.protocol import Envelope  # noqa: E402
from netzoo_agent_core.server.supervisor import SessionHandle, SessionSupervisor  # noqa: E402

TOKEN = "test-token"
DESKTOP_ORIGIN_FOR_TEST = "tauri://localhost"
TIMEOUT = 15.0


def test_message_replay_preserves_original_time_and_system_errors_get_a_time():
    supervisor = SessionSupervisor(worker_target=lambda: None)
    handle = SessionHandle("time-test", None, None, None)
    at = "2026-09-26T16:11:08.599212+00:00"
    supervisor._publish(handle, Envelope(type="message", payload={"text": "Earlier", "occurred_at": at}))
    supervisor._publish(handle, Envelope(type="error", payload={"message": "System error"}))
    assert handle.snapshot(0)[0].payload["occurred_at"] == at
    assert handle.snapshot(0)[1].payload["occurred_at"].endswith("+00:00")
    assert handle.snapshot(0)[0].payload["occurred_at"] == at


# ---------------------------------------------------------------------------
# Worker targets.  Module level so ``multiprocessing`` with the spawn start
# method can import them in the child.
# ---------------------------------------------------------------------------


def echo_worker(request: dict, inbox, outbox) -> int:
    """A worker that speaks the protocol but runs no agent."""
    channel = QueueChannel(inbox, outbox)
    session_id = str(request.get("session_id", ""))
    channel.send(Envelope(type="ready", session_id=session_id))
    while True:
        envelope = channel.receive()
        if envelope is None:
            continue
        if envelope.type == "cancel":
            channel.send(
                Envelope(
                    type="stopped", session_id=session_id, payload={"exit_code": 0}
                )
            )
            return 0
        channel.send(
            Envelope(
                type="notice",
                session_id=session_id,
                payload={"text": f"echo:{envelope.payload.get('text', '')}"},
            )
        )


def runtime_probe_worker(request: dict, inbox, outbox) -> int:
    """Report and mutate this process's copy of the global runtime flags."""
    from netzoo_agent_core import settings
    from netzoo_agent_core.runtime import configure_runtime

    channel = QueueChannel(inbox, outbox)
    session_id = str(request.get("session_id", ""))

    def report(kind: str) -> None:
        channel.send(
            Envelope(
                type=kind,
                session_id=session_id,
                payload={
                    "execute_tools": settings.EXECUTE_TOOLS,
                    "test_data_mode": settings.TEST_DATA_MODE,
                },
            )
        )

    report("ready")
    while True:
        envelope = channel.receive()
        if envelope is None:
            continue
        if envelope.type == "cancel":
            channel.send(
                Envelope(
                    type="stopped", session_id=session_id, payload={"exit_code": 0}
                )
            )
            return 0
        command = envelope.payload.get("text", "")
        if command == "enable":
            configure_runtime(EXECUTE_TOOLS=True, TEST_DATA_MODE=True)
        report("notice")


# ---------------------------------------------------------------------------
# A thread-backed stand-in for a worker process, so the HTTP and fan-out tests
# stay fast and do not depend on the spawn start method.
# ---------------------------------------------------------------------------


class _ThreadWorker:
    def __init__(self, target, args):
        self._thread = threading.Thread(target=target, args=args, daemon=True)
        self.pid = None

    def start(self) -> None:
        self._thread.start()

    def is_alive(self) -> bool:
        return self._thread.is_alive()

    def join(self, timeout=None) -> None:
        self._thread.join(timeout)

    def terminate(self) -> None:
        return None


def _threaded_supervisor(target=echo_worker) -> SessionSupervisor:
    return SessionSupervisor(
        worker_target=target,
        process_factory=lambda t, a: _ThreadWorker(t, a),
        queue_factory=queue.Queue,
    )


@pytest.fixture
def client():
    from starlette.testclient import TestClient

    app = create_app(token=TOKEN, supervisor=_threaded_supervisor())
    with TestClient(app) as test_client:
        yield test_client


def _auth() -> dict:
    return {"Authorization": f"Bearer {TOKEN}"}


def _open_session(client, session_id: str = "s1") -> str:
    response = client.post(
        "/v1/sessions", json={"session_id": session_id}, headers=_auth()
    )
    assert response.status_code == 201
    return response.json()["session_id"]


# ---------------------------------------------------------------------------
# HTTP surface
# ---------------------------------------------------------------------------


def test_health_needs_no_token_but_everything_else_does(client):
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/v1/sessions").status_code == 401
    assert client.post("/v1/sessions", json={}).status_code == 401
    assert client.get("/v1/sessions", headers=_auth()).status_code == 200


def test_a_wrong_token_is_rejected(client):
    response = client.get("/v1/sessions", headers={"Authorization": "Bearer nope"})
    assert response.status_code == 401


def test_creating_the_same_session_twice_is_a_conflict(client):
    _open_session(client, "dup")
    assert client.post(
        "/v1/sessions", json={"session_id": "dup"}, headers=_auth()
    ).status_code == 409


def test_sessions_are_listed_and_can_be_closed(client):
    _open_session(client, "listed")
    listed = client.get("/v1/sessions", headers=_auth()).json()["sessions"]
    assert [entry["session_id"] for entry in listed] == ["listed"]
    assert client.delete("/v1/sessions/listed", headers=_auth()).status_code == 204
    assert client.get("/v1/sessions", headers=_auth()).json()["sessions"] == []


# ---------------------------------------------------------------------------
# WebSocket
# ---------------------------------------------------------------------------


def _receive(socket, *types: str) -> Envelope:
    while True:
        envelope = Envelope.from_json(socket.receive_text())
        if not types or envelope.type in types:
            return envelope


def test_a_websocket_round_trip_reaches_the_worker(client):
    _open_session(client, "ws")
    with client.websocket_connect("/ws/session/ws", headers=_auth()) as socket:
        assert _receive(socket, "ready").session_id == "ws"
        socket.send_text(
            Envelope(type="answer", payload={"text": "hello"}).to_json()
        )
        assert _receive(socket, "notice").payload["text"] == "echo:hello"


def test_the_daemon_numbers_events_so_a_client_can_resume(client):
    _open_session(client, "seq")
    with client.websocket_connect("/ws/session/seq", headers=_auth()) as socket:
        _receive(socket, "ready")
        for word in ("one", "two"):
            socket.send_text(
                Envelope(type="answer", payload={"text": word}).to_json()
            )
            _receive(socket, "notice")
    with client.websocket_connect("/ws/session/seq?since=2", headers=_auth()) as socket:
        replayed = Envelope.from_json(socket.receive_text())
        assert replayed.seq == 3
        assert replayed.payload["text"] == "echo:two"


def test_a_websocket_without_a_token_is_closed(client):
    _open_session(client, "noauth")
    with pytest.raises(Exception):
        with client.websocket_connect("/ws/session/noauth") as socket:
            socket.receive_text()


def test_a_websocket_for_an_unknown_session_is_closed(client):
    with pytest.raises(Exception):
        with client.websocket_connect("/ws/session/missing", headers=_auth()) as socket:
            socket.receive_text()


def test_a_malformed_client_message_is_reported_not_forwarded(client):
    _open_session(client, "bad")
    with client.websocket_connect("/ws/session/bad", headers=_auth()) as socket:
        _receive(socket, "ready")
        socket.send_text(Envelope(type="not_a_command").to_json())
        error = _receive(socket, "error")
        assert error.payload["error_type"] == "InvalidMessage"
        socket.send_text(Envelope(type="ping").to_json())
        assert _receive(socket, "pong").type == "pong"


# ---------------------------------------------------------------------------
# The reason for the process model
# ---------------------------------------------------------------------------


async def _two_real_sessions() -> tuple[dict, dict]:
    supervisor = SessionSupervisor(worker_target=runtime_probe_worker)
    await supervisor.start()
    try:
        await supervisor.create("alpha", {})
        await supervisor.create("beta", {})
        alpha, _ = supervisor.subscribe("alpha")
        beta, _ = supervisor.subscribe("beta")

        assert (await asyncio.wait_for(alpha.get(), TIMEOUT)).type == "ready"
        assert (await asyncio.wait_for(beta.get(), TIMEOUT)).type == "ready"

        supervisor.send("alpha", Envelope(type="answer", payload={"text": "enable"}))
        alpha_state = await asyncio.wait_for(alpha.get(), TIMEOUT)

        supervisor.send("beta", Envelope(type="answer", payload={"text": "report"}))
        beta_state = await asyncio.wait_for(beta.get(), TIMEOUT)
        return alpha_state.payload, beta_state.payload
    finally:
        await supervisor.shutdown()


def test_execution_authority_does_not_leak_between_sessions():
    alpha, beta = asyncio.run(_two_real_sessions())

    assert alpha["execute_tools"] is True
    assert alpha["test_data_mode"] is True
    # Same daemon, same moment, untouched.
    assert beta["execute_tools"] is False
    assert beta["test_data_mode"] is False


# ---------------------------------------------------------------------------
# Cross-origin access
# ---------------------------------------------------------------------------


def test_the_desktop_window_is_allowed_to_call_the_daemon(client):
    """A Tauri window is a browser, so its requests are cross-origin.

    Without this the shell can start the container over IPC and then be unable
    to talk to it, which looks to the user like the daemon never came up.
    """
    from netzoo_agent_core.server.app import DESKTOP_ORIGINS

    for origin in DESKTOP_ORIGINS:
        response = client.get("/health", headers={"Origin": origin})
        assert response.headers.get("access-control-allow-origin") == origin


def test_an_unknown_origin_gets_no_cors_grant(client):
    response = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in response.headers


def test_cors_never_allows_credentials(client):
    """Loopback plus a bearer token is the boundary; ambient credentials are not."""
    response = client.get("/health", headers={"Origin": DESKTOP_ORIGIN_FOR_TEST})
    assert "access-control-allow-credentials" not in response.headers


def test_a_browser_authenticates_over_the_subprotocol(client):
    """Browsers cannot set Authorization on a WebSocket."""
    from netzoo_agent_core.server.app import WS_TOKEN_SUBPROTOCOL

    _open_session(client, "subproto")
    with client.websocket_connect(
        "/ws/session/subproto",
        subprotocols=[WS_TOKEN_SUBPROTOCOL, TOKEN],
    ) as socket:
        assert _receive(socket, "ready").session_id == "subproto"


def test_a_token_in_the_query_string_no_longer_authenticates(client):
    """It used to, and uvicorn wrote it straight into the access log."""
    _open_session(client, "queryauth")
    with pytest.raises(Exception):
        with client.websocket_connect(
            f"/ws/session/queryauth?token={TOKEN}"
        ) as socket:
            socket.receive_text()


def test_a_wrong_token_in_the_subprotocol_is_rejected(client):
    from netzoo_agent_core.server.app import WS_TOKEN_SUBPROTOCOL

    _open_session(client, "badsub")
    with pytest.raises(Exception):
        with client.websocket_connect(
            "/ws/session/badsub", subprotocols=[WS_TOKEN_SUBPROTOCOL, "nope"]
        ) as socket:
            socket.receive_text()


# ---------------------------------------------------------------------------
# Browsing what a run produced
# ---------------------------------------------------------------------------


def test_the_outputs_tree_is_browsable(client):
    body = client.get("/v1/files", headers=_auth()).json()
    assert body["path"] == "outputs"
    assert all(entry["path"].startswith("outputs") for entry in body["entries"])


def test_browsing_needs_a_token(client):
    assert client.get("/v1/files").status_code == 401
    assert client.get("/v1/files/preview?path=outputs").status_code == 401


def test_a_path_outside_outputs_is_refused_over_http(client):
    for requested in ("../.env", "scripts/netzoo_agent.py", "/etc/passwd"):
        response = client.get(
            "/v1/files/preview", params={"path": requested}, headers=_auth()
        )
        assert response.status_code == 403, requested


def test_an_output_image_is_served_for_inline_previews(client, monkeypatch, tmp_path):
    from netzoo_agent_core.server import files

    monkeypatch.setattr(files, "PROJECT_ROOT", tmp_path)
    (tmp_path / "outputs" / "run").mkdir(parents=True)
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    (tmp_path / "outputs" / "run" / "pca.png").write_bytes(png)
    (tmp_path / "outputs" / "run" / "table.tsv").write_text("a\tb\n")
    (tmp_path / "outputs" / "run" / "plot.svg").write_text("<svg/>")

    assert client.get("/v1/files/image?path=outputs/run/pca.png").status_code == 401
    response = client.get("/v1/files/image", params={"path": "outputs/run/pca.png"}, headers=_auth())
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == png
    for requested, status in (("outputs/run/table.tsv", 400), ("outputs/run/plot.svg", 400),
                              ("outputs/run/missing.png", 404), ("../.env", 403)):
        assert client.get("/v1/files/image", params={"path": requested}, headers=_auth()).status_code == status, requested


def test_a_listing_reports_the_path_a_person_can_find(client, monkeypatch):
    """Without a host root the daemon must not invent one."""
    body = client.get("/v1/files", headers=_auth()).json()
    assert body["host_path"].endswith("outputs")


# ---------------------------------------------------------------------------
# History and settings
# ---------------------------------------------------------------------------


def test_history_needs_a_token_and_lists_newest_first(client):
    assert client.get("/v1/history").status_code == 401

    rows = client.get("/v1/history", params={"limit": 5}, headers=_auth()).json()[
        "sessions"
    ]
    assert len(rows) <= 5
    assert [row["updated_at"] for row in rows] == sorted(
        (row["updated_at"] for row in rows), reverse=True
    )


def test_history_says_which_sessions_can_be_resumed(client):
    rows = client.get("/v1/history", headers=_auth()).json()["sessions"]
    for row in rows:
        # history.RESUMABLE also holds "awaiting_answer" (unanswered clarifications, harness repair P3).
        assert row["resumable"] == (
            row["status"] in {"needs_input", "needs_confirmation", "awaiting_answer"}
        )


def test_settings_are_reported_and_carry_no_secret(client):
    assert client.get("/v1/settings").status_code == 401

    body = client.get("/v1/settings", headers=_auth()).json()
    assert set(body) == {
        "switches",
        "models",
        "allowlists",
        "limits",
        "paths",
        "retention_days",
        "storage",
        "api_key_present",
        "provider",
        "model_choices",
    }
    assert "api_key" not in body["provider"]
    # The key's presence is useful; the key itself must never leave the daemon.
    assert isinstance(body["api_key_present"], bool)
    assert "sk-" not in json.dumps(body)
    # Repair phase 2: every behaviour switch's value this daemon runs with.
    from netzoo_agent_core.switches import SWITCHES

    assert set(body["switches"]) == set(SWITCHES) and body["switches"]["NETZOO_LEAN_SCOPE"] == "six"


def test_settings_report_what_retention_will_and_will_not_remove(client):
    body = client.get("/v1/settings", headers=_auth()).json()

    assert body["retention_days"]["sessions"] > 0
    assert body["retention_days"]["traces"] > 0
    traces = body["storage"]["traces"]
    # Interrupted runs are never pruned, so the count that retention cannot
    # touch has to be visible next to the one it can.
    assert traces["unsealed_runs"] <= traces["runs"]
    assert body["storage"]["sessions"]["bytes"] >= 0


def test_settings_cannot_be_written(client):
    """A window that could edit the allowlist could remove the limit."""
    assert client.post("/v1/settings", json={}, headers=_auth()).status_code == 405


def test_a_transcript_can_be_read_back(client):
    rows = client.get("/v1/history", params={"limit": 1}, headers=_auth()).json()[
        "sessions"
    ]
    if not rows:
        pytest.skip("no checkpoints on this machine")
    body = client.get(
        f"/v1/history/{rows[0]['session_id']}", headers=_auth()
    ).json()
    assert body["session_id"] == rows[0]["session_id"]
    assert all({"role", "content"} <= set(m) for m in body["messages"])


def test_a_transcript_needs_a_token(client):
    assert client.get("/v1/history/anything").status_code == 401


def test_an_unknown_session_is_a_404_not_an_empty_transcript(client):
    response = client.get("/v1/history/doesnotexist", headers=_auth())
    assert response.status_code == 404


@pytest.mark.parametrize("bad", ["../../etc/passwd", "a/b", "..", "a b"])
def test_a_session_id_that_is_not_one_is_refused(client, bad):
    """Only a bare id names a checkpoint."""
    response = client.get(f"/v1/history/{bad}", headers=_auth())
    assert response.status_code in {400, 404}
