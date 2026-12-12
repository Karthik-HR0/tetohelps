"""Asynchronous background memory compiler and periodic watchdog loop."""

from __future__ import annotations

import asyncio
import base64
import logging
import time
from typing import Any, Awaitable, Callable

from google.genai import types
from pydantic import ValidationError

from backend import config, memory_store
from backend.foreground_engine import get_session, project_sessions
from backend.prompts import MEMORY_COMPILER_SYSTEM_PROMPT
from backend.schemas import MemoryUpdate

logger = logging.getLogger(__name__)


def _format_turns_for_compiler(turns: list[dict]) -> str:
    lines: list[str] = []
    for turn in turns:
        role_label = "User" if turn.get("role") == "user" else "Teto"
        text = str(turn.get("text", "")).strip()
        if text:
            lines.append(f"{role_label}: {text}")
    return "\n".join(lines)


def _parse_memory_update(response: Any) -> MemoryUpdate:
    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, MemoryUpdate):
        return parsed
    raw_text = (getattr(response, "text", None) or "").strip()
    if not raw_text:
        return MemoryUpdate(has_new_facts=False)
    try:
        return MemoryUpdate.model_validate_json(raw_text)
    except ValidationError as exc:
        logger.warning("Failed to parse MemoryUpdate JSON: %s", exc)
        return MemoryUpdate(has_new_facts=False)


async def compile_memory_now(
    project_id: str,
    broadcast_fn: Callable[[str, dict], Awaitable[None]],
) -> bool:
    """Compile buffered uncompiled turns into project Markdown using bg_client."""
    session = get_session(project_id)
    if session.is_compiling or not session.uncompiled_turns:
        return False

    session.is_compiling = True
    try:
        start_gen = session.generation
        turns_snapshot = list(session.uncompiled_turns)
        frame_snapshot = session.latest_frame_b64

        current_md = await memory_store.read_markdown(project_id)
        turns_text = _format_turns_for_compiler(turns_snapshot)

        contents: list[Any] = [
            f"EXISTING PROJECT MARKDOWN:\n{current_md}\n\n"
            f"RECENT UNCOMPILED CONVERSATION TURNS:\n{turns_text}"
        ]
        if frame_snapshot:
            try:
                frame_bytes = base64.b64decode(frame_snapshot)
                contents.append(
                    types.Part.from_bytes(data=frame_bytes, mime_type="image/jpeg")
                )
            except Exception as exc:
                logger.warning("Failed to attach snapshot in compiler: %s", exc)

        t0 = time.perf_counter()
        active_model = config.MEMORY_MODEL
        try:
            response = await config.generate_with_failover(
                "bg",
                model=active_model,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=MEMORY_COMPILER_SYSTEM_PROMPT,
                    thinking_config=config.build_thinking_config(active_model, role="bg"),
                    response_mime_type="application/json",
                    response_schema=MemoryUpdate,
                    temperature=0.1,
                ),
            )
        except Exception as exc:
            if config._is_rate_limit_error(exc) and active_model != config.LIVE_MODEL:
                logger.warning(
                    "[COMPILER_FALLBACK] %s hit 429 -> retrying on %s",
                    active_model,
                    config.LIVE_MODEL,
                )
                active_model = config.LIVE_MODEL
                response = await config.generate_with_failover(
                    "fg",
                    model=active_model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=MEMORY_COMPILER_SYSTEM_PROMPT,
                        thinking_config=config.build_thinking_config(active_model, role="bg"),
                        response_mime_type="application/json",
                        response_schema=MemoryUpdate,
                        temperature=0.1,
                    ),
                )
            else:
                raise
        logger.info(
            "[BG_TIMING] model=%s total=%.2fs",
            active_model,
            time.perf_counter() - t0,
        )

        update = _parse_memory_update(response)

        # Prevent stale writes if reset_session() ran while awaiting Gemini
        if session.generation != start_gen:
            logger.info(
                "Discarding stale memory compilation for %s (gen %d != %d)",
                project_id,
                start_gen,
                session.generation,
            )
            return False

        did_update = False
        if update.has_new_facts or (update.pin_snapshot and frame_snapshot):
            updated_md = await memory_store.merge_memory_update(
                project_id, update, frame_snapshot
            )
            did_update = True
            await broadcast_fn(
                project_id,
                {
                    "type": "memory_updated",
                    "markdown": updated_md,
                    "reason": "compiler",
                },
            )

        # Pop processed turns ONLY after successful disk commit (or confirmed no-op)
        if session.generation == start_gen:
            pop_count = min(len(turns_snapshot), len(session.uncompiled_turns))
            del session.uncompiled_turns[:pop_count]
            session.dirty = len(session.uncompiled_turns) > 0

        return did_update
    finally:
        session.is_compiling = False


async def memory_watchdog_loop(
    broadcast_fn: Callable[[str, dict], Awaitable[None]],
) -> None:
    """Periodically flush dirty project sessions after BUFFER_FLUSH_SECONDS."""
    while True:
        try:
            await asyncio.sleep(5)
            now = time.time()
            for pid, session in list(project_sessions.items()):
                if (
                    session.dirty
                    and not session.is_compiling
                    and (now - session.last_dirty_at) >= config.BUFFER_FLUSH_SECONDS
                ):
                    asyncio.create_task(compile_memory_now(pid, broadcast_fn))
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Watchdog loop error (continuing): %s", exc)
