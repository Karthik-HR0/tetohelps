"""Auto screen/window capture helper for Wayland/Hyprland (grim + hyprctl)."""

from __future__ import annotations

import base64
import json
import logging
import shutil
import subprocess
from typing import Literal

logger = logging.getLogger(__name__)


def _run_json(cmd: list[str]) -> dict | list | None:
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, timeout=3)
        return json.loads(out.decode("utf-8", errors="replace"))
    except Exception:
        return None


def _pick_geometry(
    target: Literal["auto", "active_window", "other_window", "full"],
    hint: str = "",
) -> tuple[str | None, str]:
    if target == "full" or not shutil.which("hyprctl"):
        return None, "full screen"

    active_win = _run_json(["hyprctl", "activewindow", "-j"])
    active_ws = _run_json(["hyprctl", "activeworkspace", "-j"])
    clients = _run_json(["hyprctl", "clients", "-j"])

    ws_id = active_ws.get("id") if isinstance(active_ws, dict) else None
    active_addr = active_win.get("address") if isinstance(active_win, dict) else None
    active_title = (active_win.get("title") or "") if isinstance(active_win, dict) else ""

    hint_low = (hint or "").lower()
    hint_keywords = [
        kw
        for kw in (
            "terminal",
            "kitty",
            "alacritty",
            "foot",
            "wezterm",
            "konsole",
            "code",
            "vscode",
            "cursor",
            "editor",
            "browser",
            "brave",
            "firefox",
            "chrome",
        )
        if kw in hint_low
    ]

    if isinstance(clients, list):
        visible_on_ws = [
            c
            for c in clients
            if isinstance(c, dict)
            and c.get("mapped")
            and not c.get("hidden")
            and (ws_id is None or (c.get("workspace") or {}).get("id") == ws_id)
            and isinstance(c.get("at"), list)
            and isinstance(c.get("size"), list)
            and len(c["at"]) == 2
            and len(c["size"]) == 2
            and c["size"][0] > 40
            and c["size"][1] > 40
        ]

        if hint_keywords:
            for c in visible_on_ws:
                hay = f"{c.get('class', '')} {c.get('title', '')}".lower()
                if any(kw in hay for kw in hint_keywords):
                    x, y = c["at"]
                    w, h = c["size"]
                    return f"{x},{y} {w}x{h}", f"window '{c.get('title', c.get('class', 'app'))[:40]}'"

        def _is_own_ui(title: str) -> bool:
            low = (title or "").lower()
            return "tetohelps" in low or "parallax" in low

        if target == "other_window" or (
            target == "auto" and _is_own_ui(active_title)
        ):
            others = [
                c
                for c in visible_on_ws
                if c.get("address") != active_addr
                and not _is_own_ui(str(c.get("title", "")))
            ]
            if others:
                # Pick the largest visible non-TetoHelps window on the workspace
                best = max(others, key=lambda c: c["size"][0] * c["size"][1])
                x, y = best["at"]
                w, h = best["size"]
                return f"{x},{y} {w}x{h}", f"window '{best.get('title', best.get('class', 'app'))[:40]}'"

    if isinstance(active_win, dict):
        at = active_win.get("at")
        size = active_win.get("size")
        if (
            isinstance(at, list)
            and isinstance(size, list)
            and len(at) == 2
            and len(size) == 2
            and size[0] > 40
            and size[1] > 40
        ):
            return f"{at[0]},{at[1]} {size[0]}x{size[1]}", f"active window '{active_title[:40]}'"

    return None, "full screen"


def _downscale_jpeg(jpeg_bytes: bytes, max_width: int = 1280) -> bytes:
    if not shutil.which("ffmpeg"):
        return jpeg_bytes
    try:
        proc = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                "pipe:0",
                "-vf",
                f"scale='min({max_width},iw)':-2",
                "-f",
                "image2",
                "-vcodec",
                "mjpeg",
                "-q:v",
                "4",
                "pipe:1",
            ],
            input=jpeg_bytes,
            capture_output=True,
            timeout=5,
            check=True,
        )
        return proc.stdout or jpeg_bytes
    except Exception:
        return jpeg_bytes


def capture_screen_snip(
    target: Literal["auto", "active_window", "other_window", "full"] = "auto",
    hint: str = "",
) -> tuple[str | None, str]:
    """Capture screen/window JPEG via grim+hyprctl and return (raw_b64, label)."""
    if not shutil.which("grim"):
        return None, "grim screen-capture binary not available"

    geom, label = _pick_geometry(target, hint=hint)
    cmd = ["grim"]
    if geom:
        cmd.extend(["-g", geom])
    cmd.extend(["-t", "jpeg", "-q", "82", "-"])

    try:
        raw_jpeg = subprocess.check_output(cmd, stderr=subprocess.PIPE, timeout=5)
    except Exception as exc:
        logger.warning("grim failed (%s); retrying full screen", exc)
        if geom:
            try:
                raw_jpeg = subprocess.check_output(
                    ["grim", "-t", "jpeg", "-q", "82", "-"],
                    stderr=subprocess.PIPE,
                    timeout=5,
                )
                label = "full screen"
            except Exception as exc2:
                return None, f"Screen capture failed: {exc2}"
        else:
            return None, f"Screen capture failed: {exc}"

    if not raw_jpeg:
        return None, "Captured screen frame was empty"

    final_jpeg = _downscale_jpeg(raw_jpeg, max_width=1280)
    return base64.b64encode(final_jpeg).decode("ascii"), label
