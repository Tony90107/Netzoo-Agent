"""Keep the MCP connection open while the server itself sleeps.

An MCP client starts one server per conversation and keeps it for as long as
the conversation is open, often for days. The full server (the agent, its
libraries, a supervisor) holds about 110 MB while doing nothing. This relay is
what the client talks to instead. It uses the standard library only, so it
holds a few megabytes, and it runs the real server as a child:

- the child stops itself after ``NETZOO_MCP_IDLE_SECONDS`` with no request
  open and no turn running, exiting with ``IDLE_EXIT_CODE``;
- the next message from the client starts a new child, which is first given
  the client's original ``initialize`` request (its answer is not passed on)
  and ``notifications/initialized``, so it is ready without the client knowing.

Saved sessions are kept on disk, so a session the client names again is
reopened from its checkpoint, as after any restart.

Messages are newline-delimited JSON-RPC, as the stdio transport defines them.
A request the child never answered because it stopped for being idle is sent
again to the new child; one it never answered because it failed gets an error.

    python scripts/netzoo_agent_core/mcp_server/relay.py [-- child command ...]

Run it by path, not with ``-m``: ``-m`` imports the package first, and the
package imports the agent, which is the memory this relay exists to free.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading

__all__ = ["IDLE_EXIT_CODE", "Relay", "main"]

IDLE_EXIT_CODE = 75  # the same value as __main__.IDLE_EXIT_CODE, without importing the server
_INIT_ID = "netzoo-relay-initialize"
_START_SECONDS = 180.0


def _parse(line: bytes) -> dict | None:
    try:
        message = json.loads(line)
    except ValueError:
        return None
    return message if isinstance(message, dict) else None


def _is_request(message: dict | None) -> bool:
    return bool(message) and "method" in message and message.get("id") is not None


def _is_response(message: dict | None) -> bool:
    return bool(message) and "method" not in message and message.get("id") is not None


def _log(text: str) -> None:
    print(f"netzoo-mcp relay: {text}", file=sys.stderr, flush=True)


class Relay:
    def __init__(self, child_command: list[str], client_in=None, client_out=None):
        self.child_command = child_command
        self.client_in = client_in or sys.stdin.buffer
        self.client_out = client_out or sys.stdout.buffer
        self._lock = threading.RLock()
        self._write_lock = threading.Lock()
        self._child: subprocess.Popen | None = None
        self._initialize: dict | None = None
        self._initialized = False
        self._open: dict = {}  # request id -> (the child it went to, the line), until answered
        self._ready = threading.Event()
        self._starts = 0

    # -- writing ---------------------------------------------------------------

    def _to_client(self, line: bytes) -> None:
        with self._write_lock:
            self.client_out.write(line if line.endswith(b"\n") else line + b"\n")
            self.client_out.flush()

    def _to_child(self, child: subprocess.Popen, line: bytes) -> bool:
        try:
            child.stdin.write(line if line.endswith(b"\n") else line + b"\n")
            child.stdin.flush()
            return True
        except (BrokenPipeError, OSError, ValueError):
            return False

    # -- the child -------------------------------------------------------------

    def _start(self, replay: bool) -> subprocess.Popen:
        """A new child; with ``replay``, already through the handshake."""
        self._starts += 1
        child = subprocess.Popen(self.child_command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self._ready.clear()
        threading.Thread(target=self._read_child, args=(child,), daemon=True).start()
        if replay and self._initialize is not None:
            _log("starting the server again")
            self._to_child(child, json.dumps({**self._initialize, "id": _INIT_ID}).encode())
            if not self._ready.wait(_START_SECONDS):
                _log("the restarted server did not answer initialize")
            if self._initialized:
                self._to_child(child, b'{"jsonrpc": "2.0", "method": "notifications/initialized"}')
        return child

    def _child_for(self, message: dict | None) -> subprocess.Popen:
        with self._lock:
            if self._child is None or self._child.poll() is not None:
                # The client's own initialize needs no replay: it is about to be sent.
                replay = not (message and message.get("method") == "initialize")
                self._child = self._start(replay)
            return self._child

    def _read_child(self, child: subprocess.Popen) -> None:
        for line in child.stdout:
            message = _parse(line)
            if message is not None and message.get("id") == _INIT_ID and "method" not in message:
                self._ready.set()
                continue
            if _is_response(message):
                with self._lock:
                    self._open.pop(message["id"], None)
            self._to_client(line)
        code = child.wait()
        self._child_gone(child, code)

    def _child_gone(self, child: subprocess.Popen, code: int) -> None:
        with self._lock:
            if self._child is child:
                self._child = None
            unanswered = {key: line for key, (sent_to, line) in self._open.items() if sent_to is child}
            if code == IDLE_EXIT_CODE:
                if not unanswered:
                    _log("server stopped while idle; it starts again on the next call")
                    return
                # It stopped before reading these, so sending them again cannot repeat anything.
                replacement = self._child_for(None)
                for key, line in unanswered.items():
                    self._open[key] = (replacement, line)
                    self._to_child(replacement, line)
                return
            for key in unanswered:
                self._open.pop(key, None)
        _log(f"server exited with status {code}")
        for request_id in unanswered:
            self._to_client(json.dumps({
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32603, "message": "The NetZoo server stopped. Try the same call again."},
            }).encode())

    # -- the client ------------------------------------------------------------

    def serve(self) -> int:
        for line in self.client_in:
            if not line.strip():
                continue
            message = _parse(line)
            if message is not None:
                if message.get("method") == "initialize" and _is_request(message):
                    self._initialize = message
                elif message.get("method") == "notifications/initialized":
                    self._initialized = True
            with self._lock:
                asleep = self._child is None or self._child.poll() is not None
                if asleep and message is not None and not _is_request(message):
                    # A notification or a reply meant for a server that has stopped:
                    # nothing to deliver it to, and no reason to wake one for it.
                    continue
                child = self._child_for(message)
                if _is_request(message):
                    self._open[message["id"]] = (child, line)
                sent = self._to_child(child, line)
            if not sent:
                # It went away between the check and the write; the reader will see the exit.
                child.wait()
        return self.close()

    def close(self) -> int:
        """The client has gone: end the child as the client would have."""
        with self._lock:
            child, self._child = self._child, None
        if child is None or child.poll() is not None:
            return 0
        try:
            child.stdin.close()
        except OSError:
            pass
        try:
            return child.wait(timeout=30) or 0
        except subprocess.TimeoutExpired:
            child.terminate()
            return child.wait(timeout=10) or 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["--"]:
        args = args[1:]
    command = args or [sys.executable, "-m", "netzoo_agent_core.mcp_server"]
    relay = Relay(command)

    def stop(_signum, _frame):
        relay.close()
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    return relay.serve()


if __name__ == "__main__":
    raise SystemExit(main())
