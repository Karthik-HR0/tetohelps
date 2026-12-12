"""Background agentic thinking verifier with PTY terminal loop and screen auto-snip."""

from __future__ import annotations

import asyncio
import base64
import logging
import re
import time
import uuid
from typing import Any, Awaitable, Callable

from google.genai import types

from backend import (
    agent_tools,
    config,
    foreground_engine,
    image_generator,
    memory_store,
    pty_manager,
    screen_capture,
)
from backend.prompts import VERIFIER_SYSTEM_PROMPT

logger = logging.getLogger(__name__)

_SCREEN_INTENT_RE = re.compile(
    r"\b(screen|monitor|display|window|terminal|console|ide|vscode|editor|browser|tab|error|traceback|snip|screenshot|on my laptop|on my pc)\b",
    re.IGNORECASE,
)
_DEEP_INTENT_RE = re.compile(
    r"\b(check|verify|run|execute|command|install|setup|set up|dependency|dependencies|package|pacman|pip|uv|debug|why|fix|inspect|read|pinout|schematic|voltage|resistor|capacitor|file|directory|ls|usb|port|status)\b",
    re.IGNORECASE,
)

pending_commands: dict[str, dict[str, Any]] = {}

_APPROVE_EXACT = {
    "y",
    "yes",
    "yeah",
    "yep",
    "yup",
    "ok",
    "okay",
    "sure",
    "approve",
    "approved",
    "confirm",
    "confirmed",
    "run it",
    "execute",
    "go ahead",
    "do it",
    "proceed",
    "accept",
    "allow",
}
_REJECT_EXACT = {
    "n",
    "no",
    "nope",
    "nah",
    "reject",
    "rejected",
    "deny",
    "denied",
    "cancel",
    "abort",
    "stop",
    "dont",
    "don't",
}


def get_latest_pending_for_project(project_id: str) -> str | None:
    """Return the most recently queued pending command ID for a project, if any."""
    for cmd_id in reversed(list(pending_commands.keys())):
        if pending_commands[cmd_id].get("project_id") == project_id:
            return cmd_id
    return None


def parse_approval_intent(text: str | None) -> bool | None:
    """Return True/False if a short utterance clearly approves or rejects a pending command."""
    cleaned = re.sub(r"[^\w\s']", " ", (text or "").lower()).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        return None
    if cleaned in _APPROVE_EXACT:
        return True
    if cleaned in _REJECT_EXACT:
        return False
    words = cleaned.split()
    if len(words) <= 4:
        if any(
            w in {"yes", "yeah", "yep", "approve", "approved", "confirm", "confirmed", "accept", "allow"}
            for w in words
        ) and not any(
            w in {"no", "not", "don't", "dont", "cancel", "reject", "deny", "abort"} for w in words
        ):
            return True
        if any(w in {"no", "nope", "reject", "rejected", "deny", "denied", "cancel", "abort"} for w in words):
            return False
    return None


def should_auto_snip_screen(user_text: str | None) -> bool:
    return bool(user_text and _SCREEN_INTENT_RE.search(user_text))


def should_run_verifier(user_text: str | None, tier1_deep_flag: bool) -> bool:
    if tier1_deep_flag:
        return True
    if not user_text:
        return False
    return bool(_SCREEN_INTENT_RE.search(user_text) or _DEEP_INTENT_RE.search(user_text))


def _extract_text_from_response(response: Any) -> str:
    raw = (getattr(response, "text", None) or "").strip()
    if raw:
        return raw
    cands = getattr(response, "candidates", None) or []
    for cand in cands:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        texts = [getattr(p, "text", "") for p in parts if getattr(p, "text", None)]
        if texts:
            return " ".join(texts).strip()
    return ""


def _extract_function_calls(response: Any) -> list[Any]:
    calls: list[Any] = []
    cands = getattr(response, "candidates", None) or []
    if not cands:
        return calls
    content = getattr(cands[0], "content", None)
    parts = getattr(content, "parts", None) or []
    for part in parts:
        fc = getattr(part, "function_call", None)
        if fc is not None:
            calls.append(fc)
    return calls


async def _call_reasoning_model(contents: list[Any]) -> Any:
    active_model = config.MEMORY_MODEL
    role: str = "bg"
    gen_cfg = types.GenerateContentConfig(
        system_instruction=VERIFIER_SYSTEM_PROMPT,
        thinking_config=config.build_thinking_config(active_model, role="bg"),
        tools=[agent_tools.VERIFIER_TOOLS],
        temperature=0.2,
        max_output_tokens=500,
    )
    try:
        return await config.generate_with_failover(
            "bg", model=active_model, contents=contents, config=gen_cfg
        )
    except Exception as exc:
        if config._is_rate_limit_error(exc) and active_model != config.LIVE_MODEL:
            logger.warning(
                "[VERIFIER_FALLBACK] %s hit 429 -> retrying on %s",
                active_model,
                config.LIVE_MODEL,
            )
            active_model = config.LIVE_MODEL
            gen_cfg = types.GenerateContentConfig(
                system_instruction=VERIFIER_SYSTEM_PROMPT,
                thinking_config=config.build_thinking_config(active_model, role="bg"),
                tools=[agent_tools.VERIFIER_TOOLS],
                temperature=0.2,
                max_output_tokens=500,
            )
            return await config.generate_with_failover(
                "fg" if role else "bg",
                model=active_model,
                contents=contents,
                config=gen_cfg,
            )
        raise


async def _queue_pending_command(
    *,
    project_id: str,
    cmd: str,
    reason: str,
    requested_target: str | None,
    fn_name: str,
    fc_id: Any,
    contents: list[Any],
    fn_response_parts: list[Any],
    extra_image_parts: list[Any],
    user_text: str,
    preferred_source: str | None,
    start_gen: int,
    broadcast_fn: Callable[[str, dict], Awaitable[None]],
    speak_prompt: bool,
) -> None:
    """Record pending approval, emit command_approval event, and optionally notify via TTS."""
    cmd_id = uuid.uuid4().hex[:8]
    terminal_target = agent_tools.classify_terminal_target(cmd, requested_target)
    res_payload = {
        "ok": True,
        "status": "awaiting_user_approval",
        "command_id": cmd_id,
        "terminal_target": terminal_target,
    }
    fn_response_parts.append(
        types.Part.from_function_response(name=fn_name, response=res_payload, id=fc_id)
    )
    contents.append(types.Content(role="user", parts=fn_response_parts + extra_image_parts))
    pending_commands[cmd_id] = {
        "project_id": project_id,
        "command": cmd,
        "reason": reason,
        "terminal_target": terminal_target,
        "user_text": user_text,
        "preferred_source": preferred_source,
        "start_gen": start_gen,
        "contents": contents,
    }
    await broadcast_fn(
        project_id,
        {
            "type": "command_approval",
            "id": cmd_id,
            "command": cmd,
            "reason": reason,
            "needs_sudo": "sudo" in cmd.lower(),
            "terminal_target": terminal_target,
        },
    )
    if speak_prompt:
        if terminal_target == "system":
            ask_text = (
                f"I queued {cmd} to open in a native system terminal window. "
                "Press Y or say approve to launch it."
            )
        else:
            ask_text = (
                f"I queued {cmd} in the terminal. "
                "Press Y or say approve to run it."
            )
        foreground_engine.record_assistant_followup(project_id, ask_text)
        await broadcast_fn(
            project_id,
            {
                "type": "reply",
                "text": ask_text,
                "user_text": "",
                "source_role": "verifier",
                "streamed": False,
            },
        )


async def _auto_execute_in_loop(
    project_id: str,
    *,
    cmd: str,
    requested_target: str | None,
    broadcast_fn: Callable[[str, dict], Awaitable[None]],
) -> dict[str, Any]:
    """Execute a command automatically inside the loop when auto-approve is enabled."""
    cmd_id = uuid.uuid4().hex[:8]
    terminal_target = agent_tools.classify_terminal_target(cmd, requested_target)
    if terminal_target == "system":
        res = await agent_tools.launch_system_terminal(cmd)
    else:
        res = await pty_manager.pty_manager.run_command(project_id, cmd_id, cmd, broadcast_fn)

    out = res.get("output") or res.get("error") or "(no output)"
    ok = bool(res.get("ok"))
    rc = res.get("returncode", 0 if ok else 1)
    await broadcast_fn(
        project_id,
        {
            "type": "command_result",
            "id": cmd_id,
            "command": cmd,
            "approved": True,
            "auto_approved": True,
            "terminal_target": terminal_target,
            "ok": ok,
            "returncode": rc,
            "output": out,
        },
    )
    return {
        "ok": ok,
        "returncode": rc,
        "terminal_target": terminal_target,
        "output": out,
    }


def _as_bool(val: Any) -> bool | None:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        low = val.strip().lower()
        if low in {"true", "on", "yes", "1"}:
            return True
        if low in {"false", "off", "no", "0"}:
            return False
    return None


async def apply_runtime_settings(
    project_id: str,
    raw_updates: dict[str, Any],
    broadcast_fn: Callable[[str, dict], Awaitable[None]],
    *,
    persist_env: bool = True,
) -> dict[str, Any]:
    """Normalize and apply backend/client settings requested via voice or tools."""
    if not raw_updates:
        return {"ok": False, "error": "No settings provided"}

    backend_kwargs: dict[str, Any] = {}
    client_updates: dict[str, Any] = {}

    if "auto_approve_commands" in raw_updates:
        b = _as_bool(raw_updates["auto_approve_commands"])
        if b is not None:
            backend_kwargs["auto_approve_commands"] = b
    if "confirm_destructive_commands" in raw_updates:
        b = _as_bool(raw_updates["confirm_destructive_commands"])
        if b is not None:
            backend_kwargs["confirm_destructive_commands"] = b
    if "auto_screen_snip" in raw_updates:
        b = _as_bool(raw_updates["auto_screen_snip"])
        if b is not None:
            backend_kwargs["auto_screen_snip"] = b

    for bool_key in ("tts_enabled", "vad_enabled", "terminal_expanded"):
        if bool_key in raw_updates:
            b = _as_bool(raw_updates[bool_key])
            if b is not None:
                client_updates[bool_key] = b

    if "tts_rate" in raw_updates:
        try:
            rate = float(raw_updates["tts_rate"])
            client_updates["tts_rate"] = round(max(0.75, min(1.6, rate)), 2)
        except (TypeError, ValueError):
            pass

    enum_rules = {
        "tts_voice_preset": {"natural", "browser"},
        "vad_sensitivity": {"quiet", "balanced", "noisy"},
        "vad_barge_in_mode": {"safe", "pause", "open"},
        "accent": {"rose", "cyan", "emerald", "violet", "amber"},
        "density": {"comfortable", "compact"},
    }
    for k, allowed in enum_rules.items():
        if k in raw_updates and isinstance(raw_updates[k], str):
            val = raw_updates[k].strip().lower()
            if val in allowed:
                client_updates[k] = val

    backend_status: dict[str, Any] = {}
    if backend_kwargs:
        backend_status = config.configure_preferences(
            **backend_kwargs, persist_env=persist_env
        )

    if not backend_status and not client_updates:
        return {"ok": False, "error": "No valid setting values recognized"}

    await broadcast_fn(
        project_id,
        {
            "type": "settings_updated",
            "backend": backend_status,
            "client": client_updates,
        },
    )
    return {"ok": True, "backend": backend_status, "client": client_updates}


def _should_auto_approve(cmd: str) -> bool:
    if not config.AUTO_APPROVE_COMMANDS:
        return False
    if config.CONFIRM_DESTRUCTIVE_COMMANDS and agent_tools.is_destructive_command(cmd):
        return False
    return True


async def _run_reasoning_loop(
    project_id: str,
    *,
    user_text: str,
    contents: list[Any],
    start_gen: int,
    broadcast_fn: Callable[[str, dict], Awaitable[None]],
    preferred_source: str | None = None,
) -> bool:
    """Execute bounded tool-calling reasoning steps until final answer or approval pause."""
    session = foreground_engine.get_session(project_id)
    t0 = time.perf_counter()
    final_text = ""

    for _step in range(5):
        if session.generation != start_gen:
            return False
        btw_notes = foreground_engine.pop_btw_notes(project_id)
        if btw_notes:
            contents.append(
                "SIDE NOTE (BTW) FROM USER WHILE PROCESSING:\n"
                + "\n".join(f"- {n}" for n in btw_notes)
                + "\nKeep processing the active task while incorporating this new detail."
            )

        response = await _call_reasoning_model(contents)
        if session.generation != start_gen:
            return False

        fn_calls = _extract_function_calls(response)
        if not fn_calls:
            late_btw = foreground_engine.pop_btw_notes(project_id)
            if late_btw and _step < 4:
                cands = getattr(response, "candidates", None) or []
                if cands and getattr(cands[0], "content", None) is not None:
                    contents.append(cands[0].content)
                contents.append(
                    "SIDE NOTE (BTW) FROM USER WHILE YOU WERE FINISHING:\n"
                    + "\n".join(f"- {n}" for n in late_btw)
                    + "\nUpdate your answer to incorporate this note without discarding your work."
                )
                continue
            final_text = _extract_text_from_response(response)
            break

        contents.append(response.candidates[0].content)
        fn_response_parts: list[Any] = []
        extra_image_parts: list[Any] = []
        paused_for_approval = False

        for fc in fn_calls:
            if session.generation != start_gen:
                return False
            fn_name = getattr(fc, "name", "")
            fn_args = dict(getattr(fc, "args", None) or {})
            fc_id = getattr(fc, "id", None)

            if fn_name == "capture_screen":
                target = fn_args.get("target") or "auto"
                hint = fn_args.get("hint") or user_text
                snip_b64, desc = await asyncio.to_thread(
                    screen_capture.capture_screen_snip, target, hint
                )
                if snip_b64:
                    foreground_engine.update_latest_frame(
                        project_id, snip_b64, source_role="screen"
                    )
                    await broadcast_fn(
                        project_id,
                        {"type": "frame_sync", "frame_b64": snip_b64, "source": "screen"},
                    )
                    extra_image_parts.append(
                        types.Part.from_bytes(
                            data=base64.b64decode(snip_b64), mime_type="image/jpeg"
                        )
                    )
                    res_payload = {"ok": True, "captured": desc}
                else:
                    res_payload = {"ok": False, "error": desc}

            elif fn_name == "run_safe_command":
                cmd = str(fn_args.get("command") or "")
                res_payload = await agent_tools.run_safe_command(cmd)
                if res_payload.get("requires_approval"):
                    if _should_auto_approve(cmd):
                        res_payload = await _auto_execute_in_loop(
                            project_id,
                            cmd=cmd,
                            requested_target=None,
                            broadcast_fn=broadcast_fn,
                        )
                    else:
                        reason = res_payload.get("error") or "Requires user approval"
                        await _queue_pending_command(
                            project_id=project_id,
                            cmd=cmd,
                            reason=reason,
                            requested_target=None,
                            fn_name=fn_name,
                            fc_id=fc_id,
                            contents=contents,
                            fn_response_parts=fn_response_parts,
                            extra_image_parts=extra_image_parts,
                            user_text=user_text,
                            preferred_source=preferred_source,
                            start_gen=start_gen,
                            broadcast_fn=broadcast_fn,
                            speak_prompt=False,
                        )
                        return True
                else:
                    await broadcast_fn(
                        project_id,
                        {
                            "type": "tool_event",
                            "tool": "run_safe_command",
                            "command": cmd,
                            "ok": bool(res_payload.get("ok")),
                            "returncode": res_payload.get("returncode", 0 if res_payload.get("ok") else 1),
                            "output": res_payload.get("stdout") or res_payload.get("stderr") or res_payload.get("error") or "",
                        },
                    )

            elif fn_name == "propose_shell_command":
                cmd = str(fn_args.get("command") or "").strip()
                reason = str(fn_args.get("reason") or "Install or verify step")
                requested_target = fn_args.get("target")
                req_target_str = str(requested_target) if requested_target else None
                if _should_auto_approve(cmd):
                    res_payload = await _auto_execute_in_loop(
                        project_id,
                        cmd=cmd,
                        requested_target=req_target_str,
                        broadcast_fn=broadcast_fn,
                    )
                else:
                    await _queue_pending_command(
                        project_id=project_id,
                        cmd=cmd,
                        reason=reason,
                        requested_target=req_target_str,
                        fn_name=fn_name,
                        fc_id=fc_id,
                        contents=contents,
                        fn_response_parts=fn_response_parts,
                        extra_image_parts=extra_image_parts,
                        user_text=user_text,
                        preferred_source=preferred_source,
                        start_gen=start_gen,
                        broadcast_fn=broadcast_fn,
                        speak_prompt=False,
                    )
                    return True

            elif fn_name == "generate_guide_image":
                img_prompt = str(fn_args.get("prompt") or user_text or "").strip()
                img_title = str(fn_args.get("title") or "Visual Guide").strip()
                pin_mem = bool(fn_args.get("pin_to_memory", False))
                try:
                    md_ctx = await memory_store.read_markdown(project_id)
                    img_bytes, mime, gen_kind = await image_generator.generate_visual_guide(
                        img_prompt, context_md=md_ctx
                    )
                    asset_url, updated_md = await memory_store.save_generated_asset(
                        project_id,
                        img_bytes,
                        mime,
                        label=img_title,
                        pin_to_memory=pin_mem,
                    )
                    await broadcast_fn(
                        project_id,
                        {
                            "type": "generated_image",
                            "url": asset_url,
                            "title": img_title,
                            "prompt": img_prompt,
                            "generator": gen_kind,
                            "mime_type": mime,
                        },
                    )
                    if updated_md is not None:
                        await broadcast_fn(
                            project_id,
                            {
                                "type": "memory_updated",
                                "markdown": updated_md,
                                "reason": "generated_image_pin",
                                "snapshot_url": asset_url,
                            },
                        )
                    res_payload = {"ok": True, "url": asset_url, "generator": gen_kind}
                except Exception as exc:
                    res_payload = {"ok": False, "error": str(exc)}

            elif fn_name == "update_settings":
                res_payload = await apply_runtime_settings(
                    project_id, fn_args, broadcast_fn
                )

            elif fn_name == "clear_project_warnings":
                updated_md = await memory_store.clear_warnings(project_id)
                await broadcast_fn(
                    project_id,
                    {
                        "type": "memory_updated",
                        "markdown": updated_md,
                        "reason": "clear_warnings",
                    },
                )
                res_payload = {"ok": True}

            elif fn_name == "pin_workspace_frame":
                label = str(fn_args.get("label") or "Verified snapshot")
                frame_to_pin = foreground_engine.get_frame_for_source(
                    project_id, preferred_source=preferred_source
                )
                if frame_to_pin:
                    updated_md, url = await memory_store.save_and_pin_snapshot(
                        project_id, frame_to_pin, label
                    )
                    await broadcast_fn(
                        project_id,
                        {
                            "type": "memory_updated",
                            "markdown": updated_md,
                            "reason": "voice_pin",
                            "snapshot_url": url,
                        },
                    )
                    res_payload = {"ok": True, "snapshot_url": url}
                else:
                    res_payload = {"ok": False, "error": "No frame available"}
            else:
                res_payload = {"ok": False, "error": f"Unknown tool: {fn_name}"}

            if not paused_for_approval:
                fn_response_parts.append(
                    types.Part.from_function_response(
                        name=fn_name,
                        response=res_payload,
                        id=fc_id,
                    )
                )

        if not paused_for_approval:
            contents.append(types.Content(role="user", parts=fn_response_parts + extra_image_parts))

    if session.generation != start_gen or not final_text:
        return False

    logger.info(
        "[VERIFIER_TIMING] model=%s total=%.2fs",
        config.MEMORY_MODEL,
        time.perf_counter() - t0,
    )
    foreground_engine.record_assistant_followup(project_id, final_text)
    await broadcast_fn(
        project_id,
        {
            "type": "reply",
            "text": final_text,
            "user_text": "",
            "source_role": "verifier",
            "streamed": False,
        },
    )
    return True


async def run_deep_verification(
    project_id: str,
    *,
    user_text: str,
    tier1_reply: str,
    broadcast_fn: Callable[[str, dict], Awaitable[None]],
    preferred_source: str | None = None,
    force_snip: bool = False,
) -> bool:
    """Run background thinking + agentic tool loop and broadcast verified follow-up."""
    if config.bg_client is None:
        return False

    session = foreground_engine.get_session(project_id)
    start_gen = session.generation

    try:
        current_md = await memory_store.read_markdown(project_id)
        contents: list[Any] = [
            f"PROJECT MARKDOWN:\n{current_md}\n\n"
            f"USER REQUEST:\n{user_text}\n\n"
            f"FAST CONVERSATIONAL AI ACKNOWLEDGEMENT ALREADY SPOKEN TO USER:\n{tier1_reply}"
        ]

        screen_b64: str | None = None
        if (
            force_snip or (config.AUTO_SCREEN_SNIP and should_auto_snip_screen(user_text))
        ) and preferred_source != "screen":
            snip_b64, label = await asyncio.to_thread(
                screen_capture.capture_screen_snip, "auto", user_text
            )
            if snip_b64:
                screen_b64 = snip_b64
                foreground_engine.update_latest_frame(
                    project_id, snip_b64, source_role="screen"
                )
                await broadcast_fn(
                    project_id,
                    {"type": "frame_sync", "frame_b64": snip_b64, "source": "screen"},
                )
                contents.append(f"[Auto-snipped {label}]")
                contents.append(
                    types.Part.from_bytes(
                        data=base64.b64decode(snip_b64), mime_type="image/jpeg"
                    )
                )

        if screen_b64 is None:
            active_frame = foreground_engine.get_frame_for_source(
                project_id, preferred_source=preferred_source
            )
            if active_frame:
                try:
                    contents.append(
                        types.Part.from_bytes(
                            data=base64.b64decode(active_frame), mime_type="image/jpeg"
                        )
                    )
                except Exception:
                    pass

        return await _run_reasoning_loop(
            project_id,
            user_text=user_text,
            contents=contents,
            start_gen=start_gen,
            broadcast_fn=broadcast_fn,
            preferred_source=preferred_source,
        )
    except asyncio.CancelledError:
        logger.info("Background verifier cancelled for %s", project_id)
        return False
    except Exception as exc:
        logger.warning("Background verifier failed for %s: %s", project_id, exc)
        return False


async def execute_approved_command(
    project_id: str,
    cmd_id: str,
    approved: bool,
    broadcast_fn: Callable[[str, dict], Awaitable[None]],
) -> None:
    """Run approved command in live PTY and feed output back to the reasoning model."""
    entry = pending_commands.pop(cmd_id, None)
    if not entry or entry.get("project_id") != project_id:
        await broadcast_fn(
            project_id, {"type": "error", "message": "Command request expired or not found."}
        )
        return

    cmd = entry["command"]
    if not approved:
        await broadcast_fn(
            project_id,
            {
                "type": "command_result",
                "id": cmd_id,
                "command": cmd,
                "approved": False,
                "ok": False,
                "returncode": -1,
                "output": "Cancelled by user.",
            },
        )
        return

    terminal_target = agent_tools.classify_terminal_target(
        cmd, entry.get("terminal_target")
    )
    if terminal_target == "system":
        res = await agent_tools.launch_system_terminal(cmd)
        out = res.get("output") or res.get("error") or "Launched system terminal."
        ok = bool(res.get("ok"))
        rc = res.get("returncode", 0 if ok else 1)
        await broadcast_fn(
            project_id,
            {
                "type": "command_result",
                "id": cmd_id,
                "command": cmd,
                "approved": True,
                "terminal_target": "system",
                "ok": ok,
                "returncode": rc,
                "output": out,
            },
        )
        if not ok:
            spoken = f"Failed to open system terminal: {out}"
            foreground_engine.record_assistant_followup(project_id, spoken)
            await broadcast_fn(
                project_id,
                {
                    "type": "reply",
                    "text": spoken,
                    "user_text": "",
                    "source_role": "verifier",
                    "streamed": False,
                },
            )
        return

    res = await pty_manager.pty_manager.run_command(
        project_id, cmd_id, cmd, broadcast_fn
    )
    out = res.get("output") or "(no output)"
    ok = bool(res.get("ok"))
    rc = res.get("returncode", -1)

    await broadcast_fn(
        project_id,
        {
            "type": "command_result",
            "id": cmd_id,
            "command": cmd,
            "approved": True,
            "ok": ok,
            "returncode": rc,
            "output": out,
        },
    )

    # Resume autonomous reasoning model with real PTY output so it can continue fixing/installing!
    saved_contents = entry.get("contents")
    if saved_contents is not None and config.bg_client is not None:
        session = foreground_engine.get_session(project_id)
        start_gen = entry.get("start_gen", session.generation)
        if session.generation == start_gen:
            saved_contents.append(
                f"USER APPROVED AND EXECUTED `{cmd}` IN INTERACTIVE TERMINAL.\n"
                f"Exit code: {rc} (success={ok})\n"
                f"Terminal output:\n{out}\n\n"
                "Continue solving the user's request: if more steps or fixes are needed, call your tools "
                "(or propose the next command); if finished or permanently failed, explain clearly in 1-3 short spoken sentences."
            )
            try:
                resumed = await _run_reasoning_loop(
                    project_id,
                    user_text=entry.get("user_text", ""),
                    contents=saved_contents,
                    start_gen=start_gen,
                    broadcast_fn=broadcast_fn,
                    preferred_source=entry.get("preferred_source"),
                )
                if resumed:
                    return
            except Exception as exc:
                logger.warning("Reasoning continuation failed after command: %s", exc)

    # Fallback spoken narration (always speaks on failure or completion)
    spoken_summary = ""
    if config.fg_client is not None:
        try:
            summary_resp = await config.generate_with_failover(
                "fg",
                model=config.LIVE_MODEL,
                contents=(
                    f"Command executed: `{cmd}`\n"
                    f"Success: {ok} (exit code {rc})\n"
                    f"Output:\n{out}\n\n"
                    "Summarize clearly in 1-2 short spoken sentences (plain prose, no Markdown). "
                    "If it failed, explicitly state that it failed and why."
                ),
                config=types.GenerateContentConfig(
                    thinking_config=config.build_thinking_config(config.LIVE_MODEL, role="fg"),
                    temperature=0.2,
                    max_output_tokens=160,
                ),
            )
            spoken_summary = _extract_text_from_response(summary_resp)
        except Exception as exc:
            logger.warning("Failed to summarize command output: %s", exc)

    if not spoken_summary:
        if ok:
            return
        short_err = out.splitlines()[-1][:140] if out else f"exit code {rc}"
        spoken_summary = f"The command failed: {short_err}"

    foreground_engine.record_assistant_followup(project_id, spoken_summary)
    await broadcast_fn(
        project_id,
        {
            "type": "reply",
            "text": spoken_summary,
            "user_text": f"Ran `{cmd}`",
            "source_role": "verifier",
            "streamed": False,
        },
    )
