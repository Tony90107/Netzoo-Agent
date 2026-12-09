"""Bounded local process execution and dry-run command rendering."""

from __future__ import annotations

import os
import shlex
import signal
import subprocess
import tempfile
import time
from pathlib import Path


from .activity import report
from .contracts import (
    EXECUTE_TOOLS,
    TOOL_RAW_MAX_CHARS,
    TOOL_TIMEOUT_SECONDS,
)

__all__ = [
    "_quote_command",
    "_read_bounded_process_output",
    "_run_command",
    "_terminate_process_tree",
]


def _quote_command(command: list[str]) -> str:
    return " ".join(shlex.quote(part) for part in command)


def _read_bounded_process_output(handle, label: str) -> str:
    """Read bounded UTF-8 process output from a disk-backed temporary stream."""
    handle.flush()
    handle.seek(0, 2)
    size = handle.tell()
    handle.seek(0)
    if size <= TOOL_RAW_MAX_CHARS:
        return handle.read().decode("utf-8", errors="replace").strip()

    head_size = TOOL_RAW_MAX_CHARS * 2 // 3
    tail_size = TOOL_RAW_MAX_CHARS - head_size
    head = handle.read(head_size)
    handle.seek(-tail_size, 2)
    tail = handle.read(tail_size)
    return (
        head.decode("utf-8", errors="replace").strip()
        + f"\n[{label} truncated; {size} bytes total]\n"
        + tail.decode("utf-8", errors="replace").strip()
    )


def _terminate_process_tree(
    process: subprocess.Popen,
    grace_seconds: float = 1.0,
) -> None:
    """Terminate a timed-out process and every descendant in its process group."""
    if os.name == "posix":
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            process.wait()
            return

        deadline = time.monotonic() + grace_seconds
        while time.monotonic() < deadline:
            try:
                os.killpg(process.pid, 0)
            except ProcessLookupError:
                break
            except PermissionError:
                break
            time.sleep(min(0.02, max(0.0, deadline - time.monotonic())))
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (PermissionError, ProcessLookupError):
            pass
    else:
        try:
            process.terminate()
            process.wait(timeout=grace_seconds)
        except ProcessLookupError:
            pass
        except subprocess.TimeoutExpired:
            process.kill()
    process.wait()


OUTPUT_REPORT_SECONDS = 1.5


def _shown_command(rendered: str) -> dict:
    """The command as the person can follow it: run from the project folder, its paths in it are shown
    relative to it (the same command there), and the folder is not named; elsewhere it is shown as is."""
    from .activity import shown_path
    from .settings import PROJECT_ROOT

    cwd = os.getcwd()
    root = str(PROJECT_ROOT.resolve())
    if os.path.realpath(cwd) == root:
        return {"command": rendered.replace(root + "/", "")[:2000], "cwd": "", "dry_run": not EXECUTE_TOOLS}
    return {"command": rendered[:2000], "cwd": shown_path(cwd), "dry_run": not EXECUTE_TOOLS}


def _last_line(handle) -> str:
    """The last non-empty line written so far to a disk-backed output stream (its last 4 KiB).

    `os.pread` reads without moving the file offset, which the child shares and writes at.
    """
    try:
        size = os.fstat(handle.fileno()).st_size
        chunk = os.pread(handle.fileno(), 4096, max(0, size - 4096)) if size else b""
    except (OSError, AttributeError):  # no pread (Windows): no live output, the result is unchanged
        return ""
    lines = [line.strip() for line in chunk.decode("utf-8", errors="replace").replace("\r", "\n").splitlines()]
    lines = [line for line in lines if line]
    return lines[-1][:300] if lines else ""


def _wait_reporting_output(process: subprocess.Popen, timeout, stdout_handle, stderr_handle) -> int:
    """`process.wait(timeout)`, reporting the newest output line (activity `tool.output`) as it runs."""
    deadline = None if timeout is None else time.monotonic() + timeout
    shown = ""
    while True:
        remaining = None if deadline is None else deadline - time.monotonic()
        if remaining is not None and remaining <= 0:
            raise subprocess.TimeoutExpired(process.args, timeout)
        step = OUTPUT_REPORT_SECONDS if remaining is None else min(OUTPUT_REPORT_SECONDS, remaining)
        try:
            return process.wait(timeout=step)
        except subprocess.TimeoutExpired:
            if remaining is not None and remaining <= step:
                raise subprocess.TimeoutExpired(process.args, timeout) from None
        for stream, handle in (("stdout", stdout_handle), ("stderr", stderr_handle)):
            line = _last_line(handle)
            if line and line != shown:
                shown = line
                report("tool.output", {"line": line, "stream": stream})
                break


OUTPUT_TAIL_LINES = 40
OUTPUT_TAIL_CHARS = 4000


def _tail(text: str, lines: int = OUTPUT_TAIL_LINES) -> str:
    """The last lines of a command's output, as the expanded command in the app shows them."""
    kept = [line.rstrip() for line in text.replace("\r", "\n").splitlines() if line.strip()][-lines:]
    joined = "\n".join(kept)
    return joined[-OUTPUT_TAIL_CHARS:]


def _report_exit(started: float, exit_code, stdout: str, stderr: str, timed_out: bool = False) -> None:
    """Activity `tool.exited`: how the command ended and the end of what it printed."""
    report("tool.exited", {
        "exit_code": exit_code,
        "duration_ms": round((time.monotonic() - started) * 1000),
        "output": _tail(stdout),
        "errors": _tail(stderr, OUTPUT_TAIL_LINES // 2),
        "timed_out": timed_out,
    })


def _run_command(
    command: list[str],
    output_file: str | None = None,
    additional_output_files: list[str] | None = None,
) -> str:
    if not command:
        return "- error: local command is empty."
    rendered = _quote_command(command)
    report("tool.command", _shown_command(rendered))
    if not EXECUTE_TOOLS:
        return (
            "Dry run only. The agent selected this command but did not execute it.\n\n"
            f"```bash\n{rendered}\n```\n\n"
            "Enter `/execute` in an interactive `./netzoo-chat` session before "
            "submitting the task to run the tool."
        )

    expected_outputs = [
        path for path in [output_file, *(additional_output_files or [])] if path
    ]
    output_state_before: dict[str, tuple[int, int] | None] = {}
    for expected_output in expected_outputs:
        expected_path = Path(expected_output)
        expected_path.parent.mkdir(parents=True, exist_ok=True)
        if expected_path.exists():
            stat = expected_path.stat()
            output_state_before[expected_output] = (stat.st_mtime_ns, stat.st_size)
        else:
            output_state_before[expected_output] = None

    timeout = TOOL_TIMEOUT_SECONDS if TOOL_TIMEOUT_SECONDS > 0 else None
    started = time.monotonic()
    with (
        tempfile.TemporaryFile() as stdout_handle,
        tempfile.TemporaryFile() as stderr_handle,
    ):
        try:
            process = subprocess.Popen(
                command,
                stdout=stdout_handle,
                stderr=stderr_handle,
                start_new_session=os.name == "posix",
                # Python tools print as they go, so the live view can show their latest line.
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
            )
        except FileNotFoundError:
            return (
                f"Command: `{rendered}`\n"
                f"- error: local executable was not found: {command[0]}"
            )
        except PermissionError:
            return (
                f"Command: `{rendered}`\n"
                f"- error: local executable is not permitted: {command[0]}"
            )
        except OSError as error:
            return (
                f"Command: `{rendered}`\n"
                "- error: local command could not be started: "
                f"{type(error).__name__}: {error}"
            )

        try:
            returncode = _wait_reporting_output(process, timeout, stdout_handle, stderr_handle)
        except subprocess.TimeoutExpired:
            _terminate_process_tree(process)
            rendered_timeout = f"{timeout:g}" if timeout is not None else "unknown"
            result = [
                f"Command: `{rendered}`",
                f"- error: local command timed out after {rendered_timeout} seconds.",
            ]
            stdout = _read_bounded_process_output(stdout_handle, "STDOUT")
            stderr = _read_bounded_process_output(stderr_handle, "STDERR")
            _report_exit(started, None, stdout, stderr, timed_out=True)
            if stdout:
                result.append("\nSTDOUT before timeout:\n" + stdout)
            if stderr:
                result.append("\nSTDERR before timeout:\n" + stderr)
            return "\n".join(result)
        except BaseException:
            # A cancelled graph turn interrupts the worker while it waits here.
            # The child has its own process group, so it must be stopped before
            # the interruption is propagated to the session driver.
            _terminate_process_tree(process)
            raise
        stdout = _read_bounded_process_output(stdout_handle, "STDOUT")
        stderr = _read_bounded_process_output(stderr_handle, "STDERR")
    _report_exit(started, returncode, stdout, stderr)

    result = [
        f"Command: `{rendered}`",
        f"Exit code: {returncode}",
    ]
    if stdout:
        result.append("\nSTDOUT:\n" + stdout)
    if stderr:
        result.append("\nSTDERR:\n" + stderr)
    if returncode == 0:
        missing_or_stale_outputs = []
        for path in expected_outputs:
            current_path = Path(path)
            if not current_path.exists():
                missing_or_stale_outputs.append(path)
                continue
            stat = current_path.stat()
            current_state = (stat.st_mtime_ns, stat.st_size)
            if output_state_before[path] == current_state:
                missing_or_stale_outputs.append(path)
        if missing_or_stale_outputs:
            result.append(
                "\nERROR: command exited successfully but did not create or update "
                "expected output(s): "
                + ", ".join(f"`{path}`" for path in missing_or_stale_outputs)
            )
        for expected_output in expected_outputs:
            if Path(expected_output).exists():
                result.append(f"\nOutput file: `{expected_output}`")
    return "\n".join(result)
