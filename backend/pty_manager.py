"""Interactive pseudo-terminal (PTY) runner with live streaming output and stdin."""

from __future__ import annotations

import asyncio
import fcntl
import logging
import os
import pty
import re
import signal
import struct
import termios
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07|\x1b[@-_]")
_PASSWORD_PROMPT_RE = re.compile(
    r"(?:password(?:\s+for\s+\S+)?\s*:|passphrase[^:]*:|\[sudo\]\s*password[^:]*:)\s*$",
    re.IGNORECASE,
)
_BLOCKED_SECRET_PATHS = (".env", "certs/key.pem", "id_rsa", "id_ed25519")


def _clean_ansi(text: str) -> str:
    cleaned = _ANSI_RE.sub("", text)
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    return cleaned


@dataclass
class ActivePtySession:
    cmd_id: str
    project_id: str
    command: str
    master_fd: int
    proc: asyncio.subprocess.Process
    output_chunks: list[str]


class PtyManager:
    """Manages one active interactive PTY process per project."""

    def __init__(self) -> None:
        self.active: dict[str, ActivePtySession] = {}

    def is_running(self, project_id: str) -> bool:
        sess = self.active.get(project_id)
        return sess is not None and sess.proc.returncode is None

    async def write_stdin(self, project_id: str, data: str, append_newline: bool = True) -> bool:
        sess = self.active.get(project_id)
        if sess is None or sess.proc.returncode is not None:
            return False
        payload = (data + ("\n" if append_newline else "")).encode("utf-8", errors="replace")
        try:
            os.write(sess.master_fd, payload)
            return True
        except OSError as exc:
            logger.warning("PTY write failed for %s: %s", project_id, exc)
            return False

    async def send_interrupt(self, project_id: str) -> bool:
        sess = self.active.get(project_id)
        if sess is None or sess.proc.returncode is not None:
            return False
        try:
            os.killpg(os.getpgid(sess.proc.pid), signal.SIGINT)
            return True
        except Exception:
            try:
                sess.proc.terminate()
                return True
            except Exception:
                return False

    async def run_command(
        self,
        project_id: str,
        cmd_id: str,
        command: str,
        broadcast_fn: Callable[[str, dict[str, Any]], Awaitable[None]],
        cwd: str | None = None,
        timeout_seconds: int = 120,
    ) -> dict[str, Any]:
        """Run a command inside a real PTY, streaming chunks and accepting stdin."""
        raw = (command or "").strip()
        if not raw:
            return {"ok": False, "returncode": -1, "output": "Empty command"}
        if any(secret in raw.lower() for secret in _BLOCKED_SECRET_PATHS):
            return {"ok": False, "returncode": -1, "output": "Blocked access to secret/key files"}

        if self.is_running(project_id):
            return {
                "ok": False,
                "returncode": -1,
                "output": "Another terminal command is already running. Wait or press Ctrl+C.",
            }

        master_fd, slave_fd = pty.openpty()
        # Set reasonable PTY window size (100x30)
        try:
            fcntl.ioctl(slave_fd, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
        except Exception:
            pass

        try:
            proc = await asyncio.create_subprocess_exec(
                "bash",
                "-lc",
                raw,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                cwd=cwd or os.getcwd(),
                start_new_session=True,
            )
        finally:
            os.close(slave_fd)

        sess = ActivePtySession(
            cmd_id=cmd_id,
            project_id=project_id,
            command=raw,
            master_fd=master_fd,
            proc=proc,
            output_chunks=[],
        )
        self.active[project_id] = sess

        await broadcast_fn(
            project_id,
            {"type": "pty_started", "id": cmd_id, "command": raw},
        )

        loop = asyncio.get_running_loop()
        read_done = asyncio.Event()
        tail_buf = ""

        def _on_readable() -> None:
            nonlocal tail_buf
            try:
                chunk_bytes = os.read(master_fd, 4096)
            except OSError:
                loop.remove_reader(master_fd)
                read_done.set()
                return

            if not chunk_bytes:
                loop.remove_reader(master_fd)
                read_done.set()
                return

            text = _clean_ansi(chunk_bytes.decode("utf-8", errors="replace"))
            if not text:
                return
            sess.output_chunks.append(text)
            tail_buf = (tail_buf + text)[-240:]
            is_pw = bool(_PASSWORD_PROMPT_RE.search(tail_buf))
            asyncio.create_task(
                broadcast_fn(
                    project_id,
                    {
                        "type": "pty_output",
                        "id": cmd_id,
                        "chunk": text,
                        "is_password_prompt": is_pw,
                    },
                )
            )

        loop.add_reader(master_fd, _on_readable)

        timed_out = False
        try:
            await asyncio.wait_for(proc.wait(), timeout=timeout_seconds)
        except asyncio.TimeoutError:
            timed_out = True
            await self.send_interrupt(project_id)
            try:
                await asyncio.wait_for(proc.wait(), timeout=3)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()

        # Drain brief trailing PTY output
        try:
            await asyncio.wait_for(read_done.wait(), timeout=0.35)
        except asyncio.TimeoutError:
            try:
                loop.remove_reader(master_fd)
            except Exception:
                pass

        try:
            os.close(master_fd)
        except OSError:
            pass

        self.active.pop(project_id, None)

        full_output = "".join(sess.output_chunks).strip()
        if timed_out:
            full_output = (full_output + f"\n[Timed out after {timeout_seconds}s]").strip()
        if len(full_output) > 4000:
            full_output = full_output[-4000:]

        rc = proc.returncode if proc.returncode is not None else -1
        ok = (rc == 0) and not timed_out

        await broadcast_fn(
            project_id,
            {
                "type": "pty_exit",
                "id": cmd_id,
                "command": raw,
                "ok": ok,
                "returncode": rc,
                "output": full_output,
            },
        )
        return {
            "ok": ok,
            "returncode": rc,
            "output": full_output,
        }


pty_manager = PtyManager()
