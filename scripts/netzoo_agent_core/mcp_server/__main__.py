"""Run NetZoo as a local MCP server: ``python -m netzoo_agent_core.mcp_server``.

It speaks MCP over stdio, which is how a desktop client starts a local server:
the client launches this process and owns both ends of the pipe, so there is
no port to protect and no token to pass. A network transport is not offered,
because it would need its own authentication before it could be allowed to
start analyses.
"""

from __future__ import annotations

import argparse
import os
import sys
from io import TextIOWrapper

from ..switches import on
from .stdio_guard import protect_stdout


def _seconds(name: str, default: float) -> float:
    try:
        return max(float(os.environ.get(name, "") or default), 1.0)
    except ValueError:
        return default


IDLE_EXIT_CODE = 75
"""Exit status after an idle stop (EX_TEMPFAIL): the relay starts a new server on the next call."""


def _idle_seconds() -> float:
    """``NETZOO_MCP_IDLE_SECONDS``: stop after this long with nothing to do; 0 or unset never stops."""
    try:
        return max(float(os.environ.get("NETZOO_MCP_IDLE_SECONDS", "") or 0), 0.0)
    except ValueError:
        return 0.0


class _Activity:
    """When the protocol last moved, and which client requests are still unanswered."""

    def __init__(self, clock):
        self._clock = clock
        self.last = clock()
        self.open_requests: set = set()

    def incoming(self, message) -> None:
        self.last = self._clock()
        root = getattr(getattr(message, "message", None), "root", None)
        if getattr(root, "method", None) is not None and getattr(root, "id", None) is not None:
            self.open_requests.add(root.id)

    def outgoing(self, message) -> None:
        self.last = self._clock()
        root = getattr(getattr(message, "message", None), "root", None)
        if getattr(root, "method", None) is None and getattr(root, "id", None) is not None:
            self.open_requests.discard(root.id)

    def idle_for(self) -> float:
        return self._clock() - self.last if not self.open_requests else 0.0


async def _serve(server, protocol_fd: int, service=None, idle_seconds: float = 0.0) -> bool:
    """Serve until stdin closes. After an idle stop the process exits with ``IDLE_EXIT_CODE``."""
    import anyio
    from mcp.server.stdio import stdio_server

    stdout = anyio.wrap_file(TextIOWrapper(os.fdopen(protocol_fd, "wb"), encoding="utf-8"))
    async with stdio_server(stdout=stdout) as (read_stream, write_stream):
        lowlevel = server._mcp_server  # the server FastMCP.run_stdio_async drives
        options = lowlevel.create_initialization_options()
        if idle_seconds <= 0 or service is None:
            await lowlevel.run(read_stream, write_stream, options)
            return False

        # Between the pipe and the server, note every message, so a stop only
        # ever happens with no request open and no turn running. Stopping is
        # ending the input, exactly as when the client goes away: the server
        # finishes cleanly and closes its workers.
        activity = _Activity(anyio.current_time)
        to_server, server_in = anyio.create_memory_object_stream(0)
        server_out, from_server = anyio.create_memory_object_stream(0)
        reading = anyio.CancelScope()
        watching = anyio.CancelScope()
        stopped_idle = False

        async def pump_in() -> None:
            async with to_server:
                with reading:
                    async for message in read_stream:
                        activity.incoming(message)
                        await to_server.send(message)

        async def pump_out() -> None:
            # Closing the transport's stream when the server's ends lets its
            # stdout writer finish, as it does when the server holds it itself.
            async with from_server, write_stream:
                async for message in from_server:
                    activity.outgoing(message)
                    await write_stream.send(message)

        async def watch() -> None:
            nonlocal stopped_idle
            step = min(30.0, max(idle_seconds / 4, 0.05))
            with watching:
                while True:
                    await anyio.sleep(step)
                    if activity.idle_for() >= idle_seconds and not service.busy():
                        stopped_idle = True
                        reading.cancel()
                        return

        async with anyio.create_task_group() as tasks:
            tasks.start_soon(pump_in)
            tasks.start_soon(pump_out)
            tasks.start_soon(watch)
            async with server_out:
                await lowlevel.run(server_in, server_out, options)
            # The server is done; pump_out drains what it said and then ends.
            watching.cancel()
            reading.cancel()
        if stopped_idle:
            # The server has shut down and closed its workers. What is left is
            # the transport's stdin reader, blocked in a thread until the client
            # writes again, so leaving the context would wait for the client.
            # No request is open, so no answer is still on its way out.
            await anyio.sleep(0.1)
            sys.stderr.flush()
            os._exit(IDLE_EXIT_CODE)
        return False


def run(make_service) -> int:
    """Serve the service ``make_service()`` returns over this process's stdio."""
    # First, before anything is imported or built that could print.
    protocol_fd = protect_stdout()

    import anyio

    from .tools import build_server

    service = make_service()
    anyio.run(_serve, build_server(service), protocol_fd, service, _idle_seconds())
    return 0


def _default_service():
    from .backend import EmbeddedBackend
    from .service import NetzooService

    return NetzooService(
        EmbeddedBackend(),
        execute_enabled=on("NETZOO_MCP_EXECUTE"),
        wait_seconds=_seconds("NETZOO_MCP_WAIT_SECONDS", 45.0),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="NetZoo agent as a local MCP server.")
    parser.add_argument("--transport", choices=["stdio"], default="stdio")
    parser.parse_args(argv)
    from ..switches import check_environment

    check_environment()
    return run(_default_service)


if __name__ == "__main__":
    raise SystemExit(main())
