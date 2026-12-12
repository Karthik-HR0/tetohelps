"""Safe agentic command runner and Gemini tool declarations for PARALLAX."""

from __future__ import annotations

import asyncio
import logging
import os
import shlex
import shutil
import subprocess
from typing import Any

from google.genai import types

logger = logging.getLogger(__name__)

_SAFE_READONLY_BINS = {
    "ls",
    "pwd",
    "whoami",
    "id",
    "uname",
    "hostname",
    "date",
    "echo",
    "which",
    "whereis",
    "python",
    "python3",
    "pip",
    "pip3",
    "uv",
    "node",
    "npm",
    "pnpm",
    "git",
    "pacman",
    "yay",
    "paru",
    "lsusb",
    "lspci",
    "lsblk",
    "lsmod",
    "lscpu",
    "ip",
    "ss",
    "ps",
    "df",
    "free",
    "uptime",
    "find",
    "rg",
    "grep",
    "cat",
    "head",
    "tail",
    "wc",
    "sort",
    "uniq",
    "cut",
    "tr",
    "file",
    "stat",
    "readlink",
    "hyprctl",
    "pactl",
    "wpctl",
    "nmcli",
    "systemctl",
    "journalctl",
    "dmesg",
}

_BLOCKED_SHELL_TOKENS = ("&&", "||", ";", ">", "<", "`", "$(", "\n", "\r")
_BLOCKED_SECRET_PATHS = (".env", "certs/key.pem", "id_rsa", "id_ed25519")
_SYSTEM_TERMINAL_BINS = {
    "cmatrix",
    "htop",
    "btop",
    "nvtop",
    "top",
    "vim",
    "nvim",
    "vi",
    "nano",
    "emacs",
    "less",
    "more",
    "man",
    "alsamixer",
    "ncdu",
    "mc",
    "ranger",
    "yazi",
    "lazygit",
    "lazydocker",
    "tmux",
    "screen",
    "cava",
    "pipes",
    "pipes.sh",
    "sl",
    "nyancat",
    "watch",
    "nmtui",
    "pacseek",
}
_TERMINAL_CANDIDATES = (
    ("foot", lambda cmd, cwd, title: ["foot", "-T", title, "-D", cwd, "bash", "-lc", cmd]),
    ("kitty", lambda cmd, cwd, title: ["kitty", "--title", title, "-d", cwd, "bash", "-lc", cmd]),
    ("alacritty", lambda cmd, cwd, title: ["alacritty", "--title", title, "--working-directory", cwd, "-e", "bash", "-lc", cmd]),
    ("wezterm", lambda cmd, cwd, title: ["wezterm", "start", "--cwd", cwd, "--", "bash", "-lc", cmd]),
    ("konsole", lambda cmd, cwd, title: ["konsole", "--workdir", cwd, "-e", "bash", "-lc", cmd]),
    ("gnome-terminal", lambda cmd, cwd, title: ["gnome-terminal", "--working-directory", cwd, "--", "bash", "-lc", cmd]),
    ("xterm", lambda cmd, cwd, title: ["xterm", "-T", title, "-e", "bash", "-lc", cmd]),
)
_SAFE_SUBCOMMANDS = {
    "git": {"status", "log", "diff", "branch", "show", "remote"},
    "systemctl": {"status", "is-active", "list-units", "list-unit-files"},
    "pip": {"list", "show", "--version"},
    "pip3": {"list", "show", "--version"},
    "uv": {"--version", "pip"},
    "hyprctl": {"activewindow", "activeworkspace", "clients", "monitors", "version"},
}


def _truncate_output(text: str, limit: int = 3500) -> str:
    clean = (text or "").strip()
    if len(clean) <= limit:
        return clean
    return clean[:limit] + f"\n... [truncated {len(clean) - limit} chars]"


def _validate_single_segment(segment: str) -> tuple[bool, list[str], str]:
    try:
        argv = shlex.split(segment)
    except ValueError as exc:
        return False, [], f"Invalid shell syntax: {exc}"
    if not argv:
        return False, [], "Empty command"

    binary = os.path.basename(argv[0])
    if binary not in _SAFE_READONLY_BINS:
        return False, [], f"Command '{binary}' requires user approval"

    allowed_subs = _SAFE_SUBCOMMANDS.get(binary)
    if allowed_subs is not None:
        sub = argv[1] if len(argv) > 1 else ""
        if sub not in allowed_subs:
            return False, [], f"Subcommand '{binary} {sub}' requires user approval"
        if binary == "uv" and sub == "pip" and (len(argv) < 3 or argv[2] not in {"list", "show"}):
            return False, [], "Mutating 'uv pip' commands require user approval"

    if binary in {"pacman", "yay", "paru"}:
        flags = " ".join(argv[1:])
        if not any(f in flags for f in ("-Q", "-S -i", "-Si", "-Ss", "-F", "--version")):
            return False, [], f"Mutating '{binary}' flags require user approval"

    if binary in {"python", "python3"} and (len(argv) < 2 or argv[1] not in {"--version", "-V"}):
        return False, [], "Executing Python scripts requires user approval"

    return True, argv, ""


def _validate_safe_readonly(command: str) -> tuple[bool, list[list[str]], str]:
    raw = (command or "").strip()
    if not raw:
        return False, [], "Empty command"
    if any(tok in raw for tok in _BLOCKED_SHELL_TOKENS):
        return False, [], "Chained or redirected shell commands require user approval"
    low = raw.lower()
    if any(secret in low for secret in _BLOCKED_SECRET_PATHS):
        return False, [], "Access to secret/key files is blocked"

    segments = [seg.strip() for seg in raw.split("|")]
    if len(segments) > 4:
        return False, [], "Complex pipelines require user approval"
    parsed_segments: list[list[str]] = []
    for seg in segments:
        ok, argv, err = _validate_single_segment(seg)
        if not ok:
            return False, [], err
        parsed_segments.append(argv)
    return True, parsed_segments, ""


def run_safe_command_sync(command: str, cwd: str | None = None) -> dict[str, Any]:
    """Execute an allowlisted read-only command (or safe read-only pipe) without shell=True."""
    ok, segments, err = _validate_safe_readonly(command)
    if not ok:
        return {"ok": False, "requires_approval": True, "error": err, "command": command}
    try:
        work_dir = cwd or os.getcwd()
        prev_stdout: str | None = None
        last_proc: subprocess.CompletedProcess[str] | None = None
        for argv in segments:
            last_proc = subprocess.run(
                argv,
                shell=False,
                input=prev_stdout,
                capture_output=True,
                text=True,
                timeout=8,
                cwd=work_dir,
            )
            prev_stdout = last_proc.stdout
        assert last_proc is not None
        return {
            "ok": last_proc.returncode == 0,
            "returncode": last_proc.returncode,
            "stdout": _truncate_output(last_proc.stdout),
            "stderr": _truncate_output(last_proc.stderr),
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


async def run_safe_command(command: str, cwd: str | None = None) -> dict[str, Any]:
    return await asyncio.to_thread(run_safe_command_sync, command, cwd)


def run_approved_command_sync(
    command: str,
    cwd: str | None = None,
    sudo_password: str | None = None,
) -> dict[str, Any]:
    """Execute a user-approved shell command safely with optional stdin sudo password."""
    raw = (command or "").strip()
    if not raw:
        return {"ok": False, "returncode": -1, "error": "Empty command"}
    low = raw.lower()
    if any(secret in low for secret in _BLOCKED_SECRET_PATHS):
        return {"ok": False, "returncode": -1, "error": "Blocked access to secret/key files"}

    exec_cmd = raw
    stdin_data: str | None = None
    if sudo_password is not None and "sudo " in raw:
        # Inject -S so sudo reads password from stdin rather than failing without TTY
        exec_cmd = raw.replace("sudo ", "sudo -S -p '' ", 1)
        stdin_data = f"{sudo_password}\n"
    elif "sudo " in raw and " -n" not in raw and " -S" not in raw:
        # Non-interactive sudo probe first so it fails fast instead of hanging for TTY
        exec_cmd = raw.replace("sudo ", "sudo -n ", 1)

    try:
        proc = subprocess.run(
            ["bash", "-lc", exec_cmd],
            input=stdin_data,
            capture_output=True,
            text=True,
            timeout=30,
            cwd=cwd or os.getcwd(),
        )
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": _truncate_output(proc.stdout),
            "stderr": _truncate_output(proc.stderr),
        }
    except Exception as exc:
        return {"ok": False, "returncode": -1, "error": str(exc)}


def is_tui_or_fullscreen_command(command: str) -> bool:
    """Return True if command invokes a full-screen TUI or interactive ncurses app."""
    raw = (command or "").strip()
    if not raw:
        return False
    for sep_chunk in raw.replace("&&", "|").replace(";", "|").split("|"):
        part = sep_chunk.strip()
        if not part:
            continue
        try:
            tokens = shlex.split(part)
        except ValueError:
            tokens = part.split()
        idx = 0
        while idx < len(tokens) and tokens[idx] in {"sudo", "env"}:
            idx += 1
        while idx < len(tokens) and tokens[idx].startswith("-"):
            idx += 1
        if idx < len(tokens):
            base = os.path.basename(tokens[idx]).lower()
            if base in _SYSTEM_TERMINAL_BINS:
                return True
    return False


def is_destructive_command(command: str) -> bool:
    """Return True for high-risk destructive commands that should always ask confirmation."""
    low = (command or "").strip().lower()
    if not low:
        return False
    dangerous_patterns = (
        "rm -rf",
        "rm -fr",
        "mkfs",
        "dd if=",
        "wipefs",
        "parted",
        "fdisk",
        "shutdown",
        "reboot",
        "poweroff",
        "chmod -r 777 /",
        "chown -r ",
        ":(){",
    )
    return any(pat in low for pat in dangerous_patterns)


def classify_terminal_target(command: str, requested_target: str | None = None) -> str:
    """Decide whether a command should run in the embedded 'web' PTY or a 'system' terminal."""
    if is_tui_or_fullscreen_command(command):
        return "system"
    if str(requested_target or "").strip().lower() == "system":
        return "system"
    return "web"


def launch_system_terminal_sync(command: str, cwd: str | None = None) -> dict[str, Any]:
    """Launch an interactive command in a native desktop terminal window (Hyprland/Wayland/X11)."""
    raw = (command or "").strip()
    if not raw:
        return {"ok": False, "error": "Empty command"}
    if any(secret in raw.lower() for secret in _BLOCKED_SECRET_PATHS):
        return {"ok": False, "error": "Blocked access to secret/key files"}

    work_dir = cwd or os.getcwd()
    is_tui = is_tui_or_fullscreen_command(raw)
    shell_payload = raw if is_tui else f"{raw}; echo ''; read -n 1 -s -r -p 'Press any key to close...'"
    win_title = f"TetoHelps: {raw[:40]}"

    for bin_name, argv_builder in _TERMINAL_CANDIDATES:
        bin_path = shutil.which(bin_name)
        if not bin_path:
            continue
        term_argv = argv_builder(shell_payload, work_dir, win_title)
        try:
            if shutil.which("hyprctl"):
                hypr_cmd = " ".join(shlex.quote(tok) for tok in term_argv)
                res = subprocess.run(
                    ["hyprctl", "dispatch", "exec", hypr_cmd],
                    capture_output=True,
                    text=True,
                    timeout=3,
                )
                if res.returncode == 0:
                    return {
                        "ok": True,
                        "returncode": 0,
                        "terminal": bin_name,
                        "output": f"Opened `{raw}` in native system terminal ({bin_name}).",
                    }
            subprocess.Popen(
                term_argv,
                cwd=work_dir,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return {
                "ok": True,
                "returncode": 0,
                "terminal": bin_name,
                "output": f"Opened `{raw}` in native system terminal ({bin_name}).",
            }
        except Exception as exc:
            logger.warning("Failed launching %s terminal: %s", bin_name, exc)

    return {
        "ok": False,
        "returncode": 1,
        "error": "No supported desktop terminal emulator (foot, kitty, alacritty, wezterm, konsole, xterm) found.",
    }


async def launch_system_terminal(command: str, cwd: str | None = None) -> dict[str, Any]:
    return await asyncio.to_thread(launch_system_terminal_sync, command, cwd)


async def run_approved_command(
    command: str,
    cwd: str | None = None,
    sudo_password: str | None = None,
) -> dict[str, Any]:
    return await asyncio.to_thread(run_approved_command_sync, command, cwd, sudo_password)


VERIFIER_TOOLS = types.Tool(
    function_declarations=[
        types.FunctionDeclaration(
            name="capture_screen",
            description=(
                "Snip the user's desktop screen or active/other window (terminal, IDE, browser) "
                "when the user asks about something on their screen, an error message, or code."
            ),
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "target": {
                        "type": "string",
                        "enum": ["auto", "other_window", "active_window", "full"],
                        "description": "Use 'auto' (prefers non-TetoHelps app window on workspace), 'other_window', 'active_window', or 'full'.",
                    },
                    "hint": {
                        "type": "string",
                        "description": "Optional app/window hint such as 'terminal', 'vscode', 'browser'.",
                    },
                },
                "required": ["target"],
            },
        ),
        types.FunctionDeclaration(
            name="run_safe_command",
            description=(
                "Run a safe read-only inspection command on the user's Linux workbench "
                "(e.g. 'ls', 'lsusb', 'git status', 'python3 --version', 'ip addr', 'cat <file>', 'rg <pattern>'). "
                "Do NOT chain with && or pipes."
            ),
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "Single read-only shell command to execute.",
                    }
                },
                "required": ["command"],
            },
        ),
        types.FunctionDeclaration(
            name="propose_shell_command",
            description=(
                "Propose a shell command for the user to approve ([Y/n]) before execution. "
                "Automatically set target='system' for full-screen TUI/ncurses apps (cmatrix, htop, btop, "
                "vim, nvim, nano, alsamixer, tmux, lazygit) or GUI/windowed tools that fail inside a web log, "
                "and target='web' for package installs (sudo pacman -S, pip, uv), scripts, and CLI builds."
            ),
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "Exact bash command to propose.",
                    },
                    "reason": {
                        "type": "string",
                        "description": "Brief 1-sentence explanation of why this command is needed.",
                    },
                    "target": {
                        "type": "string",
                        "enum": ["web", "system"],
                        "description": "Execution target: 'web' (embedded PTY log) or 'system' (opens new OS terminal window).",
                    },
                },
                "required": ["command", "reason"],
            },
        ),
        types.FunctionDeclaration(
            name="pin_workspace_frame",
            description="Pin the current camera or snipped screen image into project Markdown memory.",
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "label": {
                        "type": "string",
                        "description": "Short 3-8 word label describing what the pinned image shows.",
                    }
                },
                "required": ["label"],
            },
        ),
        types.FunctionDeclaration(
            name="generate_guide_image",
            description=(
                "Generate a visual diagram, wiring schematic, layout, or illustration to guide the user "
                "based on their request and project context."
            ),
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "prompt": {
                        "type": "string",
                        "description": "Detailed visual prompt describing components, pin labels, arrows, or steps to depict.",
                    },
                    "title": {
                        "type": "string",
                        "description": "Short 3-6 word title for the generated guide image.",
                    },
                    "pin_to_memory": {
                        "type": "boolean",
                        "description": "Set true only if the user asked to save/pin the generated image into Project Memory.",
                    },
                },
                "required": ["prompt", "title"],
            },
        ),
        types.FunctionDeclaration(
            name="update_settings",
            description=(
                "Change TetoHelps runtime settings when asked by the user via voice or text "
                "(TTS, voice preset, speech speed, Auto Mic, echo guard, auto-approve, auto screen-snip, theme, terminal size)."
            ),
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "tts_enabled": {"type": "boolean"},
                    "tts_rate": {"type": "number"},
                    "tts_voice_preset": {"type": "string", "enum": ["natural", "browser"]},
                    "vad_enabled": {"type": "boolean"},
                    "vad_sensitivity": {"type": "string", "enum": ["quiet", "balanced", "noisy"]},
                    "vad_barge_in_mode": {"type": "string", "enum": ["safe", "pause", "open"]},
                    "auto_approve_commands": {"type": "boolean"},
                    "confirm_destructive_commands": {"type": "boolean"},
                    "auto_screen_snip": {"type": "boolean"},
                    "accent": {"type": "string", "enum": ["rose", "cyan", "emerald", "violet", "amber"]},
                    "density": {"type": "string", "enum": ["comfortable", "compact"]},
                    "terminal_expanded": {"type": "boolean"},
                },
            },
        ),
        types.FunctionDeclaration(
            name="clear_project_warnings",
            description="Clear all recorded items under ## Warnings & Quirks in Project Memory.",
            parameters_json_schema={"type": "object", "properties": {}},
        ),
    ]
)
