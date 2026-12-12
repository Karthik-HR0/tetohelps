"""Foreground real-time multimodal inference engine and per-project session state."""

from __future__ import annotations

import asyncio
import base64
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from google.genai import types
from pydantic import ValidationError

from backend import config, memory_store
from backend.prompts import (
    RESUME_BRIEFING_USER_PROMPT,
    build_foreground_stream_system_prompt,
    build_foreground_system_prompt,
)
from backend.schemas import ForegroundResponse

logger = logging.getLogger(__name__)

_PIN_TAG_RE = re.compile(r"\[\[\s*PIN\s*:\s*([^\]]+?)\s*\]\]", re.IGNORECASE)
_GEN_IMAGE_TAG_RE = re.compile(r"\[\[\s*GEN_IMAGE\s*:\s*([^\]]+?)\s*\]\]", re.IGNORECASE)
_SET_TAG_RE = re.compile(r"\[\[\s*SET\s*:\s*([^\]]+?)\s*\]\]", re.IGNORECASE)
_CLEAR_WARNINGS_TAG_RE = re.compile(r"\[\[\s*CLEAR_WARNINGS\s*\]\]", re.IGNORECASE)
_CKPT_TAG_RE = re.compile(r"\[\[\s*CHECKPOINT\s*\]\]", re.IGNORECASE)
_DEEP_TAG_RE = re.compile(r"\[\[\s*DEEP_VERIFY\s*\]\]", re.IGNORECASE)
_SNIP_TAG_RE = re.compile(r"\[\[\s*SNIP_SCREEN\s*\]\]", re.IGNORECASE)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


@dataclass
class SessionState:
    history: list[dict] = field(default_factory=list)
    uncompiled_turns: list[dict] = field(default_factory=list)
    latest_frames: dict[str, str] = field(default_factory=dict)
    latest_frame_b64: str | None = None
    latest_frame_source: str | None = None
    dirty: bool = False
    last_dirty_at: float = 0.0
    is_compiling: bool = False
    generation: int = 0
    pending_btw_notes: list[str] = field(default_factory=list)
    sensor_orientation: dict[str, Any] | None = None


project_sessions: dict[str, SessionState] = {}


def get_session(project_id: str) -> SessionState:
    """Return or initialize the in-memory SessionState for a project."""
    session = project_sessions.get(project_id)
    if session is None:
        session = SessionState()
        project_sessions[project_id] = session
    return session


def update_latest_frame(
    project_id: str, frame_b64: str, source_role: str = "sensor"
) -> str:
    """Strip data URI header, cache per-role JPEG frame, and keep sensor priority."""
    raw_b64 = frame_b64.split(",", 1)[-1].strip()
    session = get_session(project_id)
    role_key = source_role if source_role in {"sensor", "desktop", "screen"} else "sensor"
    if raw_b64:
        session.latest_frames[role_key] = raw_b64
        # Prefer dedicated phone sensor frame over desktop webcam when both exist
        if role_key == "screen" and not session.latest_frames.get("sensor"):
            session.latest_frame_b64 = raw_b64
            session.latest_frame_source = "screen"
        elif session.latest_frames.get("sensor"):
            session.latest_frame_b64 = session.latest_frames["sensor"]
            session.latest_frame_source = "sensor"
        else:
            session.latest_frame_b64 = raw_b64
            session.latest_frame_source = role_key
    return raw_b64


def get_frame_for_source(
    project_id: str, preferred_source: str | None = None
) -> str | None:
    """Return the active frame for pin/query, respecting preferred_source if present."""
    session = get_session(project_id)
    if preferred_source in {"sensor", "desktop", "screen"}:
        chosen = session.latest_frames.get(preferred_source)
        if chosen:
            return chosen
    return (
        session.latest_frames.get("sensor")
        or session.latest_frames.get("desktop")
        or session.latest_frames.get("screen")
        or session.latest_frame_b64
    )


def _format_recent_history(history: list[dict]) -> str:
    lines: list[str] = []
    for turn in history:
        role_label = "User" if turn.get("role") == "user" else "Teto"
        text = str(turn.get("text", "")).strip()
        if text:
            lines.append(f"{role_label}: {text}")
    return "\n".join(lines)


def _parse_foreground_response(response: Any) -> ForegroundResponse:
    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, ForegroundResponse):
        return parsed
    raw_text = (getattr(response, "text", None) or "").strip()
    if raw_text:
        try:
            return ForegroundResponse.model_validate_json(raw_text)
        except ValidationError:
            return ForegroundResponse(reply=raw_text)
    return ForegroundResponse(
        reply="I processed your request, but no response text was returned."
    )


def _build_turn_contents(
    project_id: str,
    session: SessionState,
    *,
    user_text: str | None = None,
    frame_b64: str | None = None,
    audio_b64: str | None = None,
    audio_mime: str = "audio/webm",
    source_role: str = "desktop",
    preferred_source: str | None = None,
) -> list[Any]:
    if frame_b64 and frame_b64.strip():
        update_latest_frame(project_id, frame_b64, source_role=source_role)

    contents: list[Any] = []
    if config.MAX_HISTORY_TURNS > 0 and session.history:
        history_block = _format_recent_history(
            session.history[-config.MAX_HISTORY_TURNS :]
        )
        if history_block:
            contents.append(f"Recent conversation:\n{history_block}")

    active_frame = get_frame_for_source(project_id, preferred_source=preferred_source)
    if active_frame:
        try:
            frame_bytes = base64.b64decode(active_frame)
            contents.append(
                types.Part.from_bytes(data=frame_bytes, mime_type="image/jpeg")
            )
        except Exception as exc:
            logger.warning("Failed to decode cached frame for %s: %s", project_id, exc)

    if audio_b64:
        raw_audio_b64 = audio_b64.split(",", 1)[-1].strip()
        audio_bytes = base64.b64decode(raw_audio_b64)
        contents.append(
            types.Part.from_bytes(
                data=audio_bytes,
                mime_type=(audio_mime or "audio/webm").strip(),
            )
        )
        contents.append(
            "Understand the user's spoken request in this audio and respond directly."
        )

    if user_text and user_text.strip():
        contents.append(user_text.strip())

    if not contents:
        raise ValueError("Query must include text, audio, or a workspace frame")
    return contents


def _record_turn(
    session: SessionState, user_text: str | None, reply_text: str
) -> None:
    user_entry = {"role": "user", "text": (user_text or "").strip() or "[Voice query]"}
    assistant_entry = {"role": "assistant", "text": reply_text}
    session.history.append(user_entry)
    session.history.append(assistant_entry)
    session.uncompiled_turns.append(user_entry)
    session.uncompiled_turns.append(assistant_entry)
    session.dirty = True
    session.last_dirty_at = time.time()


async def generate_reply(
    project_id: str,
    user_text: str | None = None,
    frame_b64: str | None = None,
    audio_b64: str | None = None,
    audio_mime: str = "audio/webm",
    source_role: str = "desktop",
    preferred_source: str | None = None,
) -> ForegroundResponse:
    """Run low-latency foreground multimodal inference and update session buffers."""
    current_md = await memory_store.read_markdown(project_id)
    session = get_session(project_id)
    start_gen = session.generation
    contents = _build_turn_contents(
        project_id,
        session,
        user_text=user_text,
        frame_b64=frame_b64,
        audio_b64=audio_b64,
        audio_mime=audio_mime,
        source_role=source_role,
        preferred_source=preferred_source,
    )

    t0 = time.perf_counter()
    response = await config.generate_with_failover(
        "fg",
        model=config.LIVE_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=build_foreground_system_prompt(current_md),
            thinking_config=config.build_thinking_config(config.LIVE_MODEL, role="fg"),
            response_mime_type="application/json",
            response_schema=ForegroundResponse,
            temperature=0.3,
            max_output_tokens=400,
        ),
    )

    if session.generation != start_gen:
        raise asyncio.CancelledError("Interrupted by user")

    parsed = _parse_foreground_response(response)
    logger.info(
        "[FG_TIMING] model=%s streamed=False total=%.2fs audio=%s",
        config.LIVE_MODEL,
        time.perf_counter() - t0,
        bool(audio_b64),
    )
    _record_turn(session, user_text, parsed.reply)
    return parsed


def _parse_settings_tag_pairs(raw: str) -> dict[str, Any] | None:
    updates: dict[str, Any] = {}
    for part in raw.split(","):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        key = k.strip().lower().replace("-", "_").replace(" ", "_")
        val_raw = v.strip().strip("\"'")
        if not key or not val_raw:
            continue
        low = val_raw.lower()
        if low in {"true", "on", "yes", "1"}:
            updates[key] = True
        elif low in {"false", "off", "no", "0"}:
            updates[key] = False
        else:
            try:
                updates[key] = float(val_raw) if "." in val_raw else int(val_raw)
            except ValueError:
                updates[key] = low
    return updates or None


def _parse_stream_control_tags(raw_text: str) -> ForegroundResponse:
    pin_match = _PIN_TAG_RE.search(raw_text)
    pin_frame = pin_match is not None
    pin_label = pin_match.group(1).strip() if pin_match else None
    gen_img_match = _GEN_IMAGE_TAG_RE.search(raw_text)
    gen_image_prompt = gen_img_match.group(1).strip() if gen_img_match else None

    merged_settings: dict[str, Any] = {}
    for m in _SET_TAG_RE.finditer(raw_text):
        parsed = _parse_settings_tag_pairs(m.group(1))
        if parsed:
            merged_settings.update(parsed)

    clear_warnings = _CLEAR_WARNINGS_TAG_RE.search(raw_text) is not None
    trigger_checkpoint = _CKPT_TAG_RE.search(raw_text) is not None
    deep_verify = _DEEP_TAG_RE.search(raw_text) is not None
    snip_screen = _SNIP_TAG_RE.search(raw_text) is not None

    clean_reply = _PIN_TAG_RE.sub("", raw_text)
    clean_reply = _GEN_IMAGE_TAG_RE.sub("", clean_reply)
    clean_reply = _SET_TAG_RE.sub("", clean_reply)
    clean_reply = _CLEAR_WARNINGS_TAG_RE.sub("", clean_reply)
    clean_reply = _CKPT_TAG_RE.sub("", clean_reply)
    clean_reply = _DEEP_TAG_RE.sub("", clean_reply)
    clean_reply = _SNIP_TAG_RE.sub("", clean_reply).strip()
    if not clean_reply:
        if gen_image_prompt:
            clean_reply = "Generating visual guide."
        elif clear_warnings:
            clean_reply = "Cleared warnings."
        elif merged_settings:
            clean_reply = "Updated."
        elif deep_verify:
            clean_reply = "Checking."
        else:
            clean_reply = "Done."
    return ForegroundResponse(
        reply=clean_reply,
        trigger_checkpoint=trigger_checkpoint,
        pin_frame=pin_frame,
        pin_label=pin_label,
        gen_image_prompt=gen_image_prompt,
        clear_warnings=clear_warnings,
        settings_updates=merged_settings or None,
        deep_verify=deep_verify,
        snip_screen=snip_screen,
    )


def record_assistant_followup(project_id: str, reply_text: str) -> None:
    """Append a verified follow-up reply to session history & uncompiled turns."""
    session = get_session(project_id)
    entry = {"role": "assistant", "text": reply_text}
    session.history.append(entry)
    session.uncompiled_turns.append(entry)
    session.dirty = True
    session.last_dirty_at = time.time()


async def generate_reply_stream(
    project_id: str,
    user_text: str | None = None,
    frame_b64: str | None = None,
    audio_b64: str | None = None,
    audio_mime: str = "audio/webm",
    source_role: str = "desktop",
    preferred_source: str | None = None,
    on_sentence: Callable[[str], Awaitable[None]] | None = None,
) -> tuple[ForegroundResponse, bool]:
    """Stream spoken foreground reply sentence-by-sentence when streaming is supported."""
    primary = config.fg_client
    if primary is None:
        raise RuntimeError("Gemini API key not configured for role=fg")

    # Fall back gracefully for unit-test mocks that only mock generate_content
    if not hasattr(primary.aio.models, "generate_content_stream"):
        res = await generate_reply(
            project_id,
            user_text=user_text,
            frame_b64=frame_b64,
            audio_b64=audio_b64,
            audio_mime=audio_mime,
            source_role=source_role,
            preferred_source=preferred_source,
        )
        return res, False

    current_md = await memory_store.read_markdown(project_id)
    session = get_session(project_id)
    start_gen = session.generation
    contents = _build_turn_contents(
        project_id,
        session,
        user_text=user_text,
        frame_b64=frame_b64,
        audio_b64=audio_b64,
        audio_mime=audio_mime,
        source_role=source_role,
        preferred_source=preferred_source,
    )

    t0 = time.perf_counter()
    first_chunk_t: float | None = None
    stream = await config.generate_stream_with_failover(
        "fg",
        model=config.LIVE_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=build_foreground_stream_system_prompt(current_md),
            thinking_config=config.build_thinking_config(config.LIVE_MODEL, role="fg"),
            temperature=0.3,
            max_output_tokens=400,
        ),
    )

    raw_accum = ""
    emitted_len = 0

    async for chunk in stream:
        if session.generation != start_gen:
            raise asyncio.CancelledError("Interrupted by user")
        delta = getattr(chunk, "text", None) or ""
        if not delta:
            continue
        raw_accum += delta

        # Stop emitting spoken sentences once trailing control tag block begins
        tag_idx = raw_accum.find("[[")
        safe_text = raw_accum[:tag_idx] if tag_idx >= 0 else raw_accum
        if tag_idx < 0 and safe_text.endswith("["):
            safe_text = safe_text[:-1]

        unemitted = safe_text[emitted_len:]
        parts = _SENTENCE_SPLIT_RE.split(unemitted)
        if len(parts) > 1:
            for sentence in parts[:-1]:
                clean_s = sentence.strip()
                if clean_s and on_sentence is not None:
                    if first_chunk_t is None:
                        first_chunk_t = time.perf_counter() - t0
                    await on_sentence(clean_s)
            consumed = len(unemitted) - len(parts[-1])
            emitted_len += consumed

    if session.generation != start_gen:
        raise asyncio.CancelledError("Interrupted by user")

    parsed = _parse_stream_control_tags(raw_accum)
    remaining = parsed.reply[emitted_len:].strip()
    if remaining and on_sentence is not None:
        if first_chunk_t is None:
            first_chunk_t = time.perf_counter() - t0
        await on_sentence(remaining)

    logger.info(
        "[FG_TIMING] model=%s streamed=True first=%.2fs total=%.2fs audio=%s",
        config.LIVE_MODEL,
        first_chunk_t if first_chunk_t is not None else (time.perf_counter() - t0),
        time.perf_counter() - t0,
        bool(audio_b64),
    )
    _record_turn(session, user_text, parsed.reply)
    return parsed, True


async def generate_resume_briefing(project_id: str) -> ForegroundResponse:
    """Generate a spoken-friendly briefing when switching to or importing a project."""
    current_md = await memory_store.read_markdown(project_id)
    session = get_session(project_id)

    contents: list[Any] = []
    for snap_path in memory_store.get_recent_snapshot_paths(project_id, limit=2):
        try:
            with open(snap_path, "rb") as f:
                img_bytes = f.read()
            contents.append(
                types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg")
            )
        except OSError as exc:
            logger.warning("Could not read snapshot %s: %s", snap_path, exc)

    contents.append(RESUME_BRIEFING_USER_PROMPT)

    response = await config.generate_with_failover(
        "fg",
        model=config.LIVE_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=build_foreground_system_prompt(current_md),
            thinking_config=config.build_thinking_config(config.LIVE_MODEL, role="fg"),
            response_mime_type="application/json",
            response_schema=ForegroundResponse,
            temperature=0.3,
            max_output_tokens=400,
        ),
    )

    parsed = _parse_foreground_response(response)
    session.history.append({"role": "assistant", "text": parsed.reply})
    return parsed


def reset_session(project_id: str) -> None:
    """Reset in-memory session state and invalidate any in-flight compiler tasks."""
    session = get_session(project_id)
    session.generation += 1
    session.history.clear()
    session.uncompiled_turns.clear()
    session.pending_btw_notes.clear()
    session.sensor_orientation = None
    session.latest_frames.clear()
    session.latest_frame_b64 = None
    session.latest_frame_source = None
    session.dirty = False
    session.last_dirty_at = 0.0


_LEADING_BTW_RE = re.compile(
    r"^(?:(?:oh|hey|and|also|just)\s+)?(?:btw|b\.?\s*t\.?\s*w\.?|by\s+the\s+way)(?:[\s,!.:;—-]+(.*))?$",
    re.IGNORECASE,
)
_TRAILING_BTW_RE = re.compile(
    r"^(.*?)[\s,;—-]+(?:btw|b\.?\s*t\.?\s*w\.?|by\s+the\s+way)[.!?]*$",
    re.IGNORECASE,
)
_EXACT_INTERRUPT_PHRASES = {
    "stop",
    "please stop",
    "stop talking",
    "stop speaking",
    "stop it",
    "stop that",
    "stop now",
    "stop please",
    "hold on",
    "hang on",
    "wait",
    "wait up",
    "wait a sec",
    "wait a second",
    "wait a minute",
    "wait a moment",
    "pause",
    "pause that",
    "quiet",
    "be quiet",
    "shut up",
    "never mind",
    "nevermind",
    "cancel that",
    "abort",
    "freeze",
    "enough",
}
_LEADING_MULTI_INTERRUPT_RE = re.compile(
    r"^(?:(?:hey\s+teto|teto|hey\s+parallax|parallax|ok|okay|uh|um|please)[\s,]+)*"
    r"(hold\s+on|hang\s+on|wait\s+a\s+sec(?:ond)?|wait\s+a\s+min(?:ute)?|"
    r"wait\s+a\s+moment|wait\s+up|stop\s+(?:talking|speaking|it|that|now)|"
    r"never\s*mind|cancel\s+that|be\s+quiet|shut\s+up)"
    r"(?:[\s,!.:;—-]+(.*))?$",
    re.IGNORECASE,
)
_PUNCT_SINGLE_INTERRUPT_RE = re.compile(
    r"^(?:(?:hey\s+teto|teto|hey\s+parallax|parallax|ok|okay|uh|um|please)[\s,]+)*"
    r"(stop|wait|pause)[,:;!—-]+\s*(.+)$",
    re.IGNORECASE,
)
_BARE_SINGLE_INTERRUPT_RE = re.compile(
    r"^(?:(?:hey\s+teto|teto|hey\s+parallax|parallax|ok|okay|uh|um|please)[\s,]+)*"
    r"(stop|wait|pause)\s+(.+)$",
    re.IGNORECASE,
)
_NON_INTERRUPT_NEXT_WORDS = {
    "the",
    "a",
    "an",
    "my",
    "this",
    "these",
    "those",
    "all",
    "for",
    "until",
    "till",
    "to",
    "running",
    "uvicorn",
    "server",
    "service",
    "process",
    "command",
    "it",
}


def parse_utterance_directive(text: str | None) -> tuple[str, str]:
    """Classify an utterance as ('interrupt', remainder), ('btw', note), or ('normal', text)."""
    raw = (text or "").strip()
    if not raw:
        return "normal", ""

    m_btw = _LEADING_BTW_RE.match(raw)
    if m_btw:
        return "btw", (m_btw.group(1) or "").strip()

    cleaned_exact = re.sub(r"[.!?\s]+$", "", raw).strip().lower()
    cleaned_exact = re.sub(r"^(?:hey\s+teto|teto|hey\s+parallax|parallax|ok|okay|uh|um)[,\s]+", "", cleaned_exact)
    if cleaned_exact in _EXACT_INTERRUPT_PHRASES:
        return "interrupt", ""

    m_multi = _LEADING_MULTI_INTERRUPT_RE.match(raw)
    if m_multi:
        keyword = m_multi.group(1).lower()
        remainder = (m_multi.group(2) or "").strip()
        if keyword in {"hold on", "hang on"} and remainder.lower().startswith("to "):
            return "normal", raw
        return "interrupt", remainder

    m_punct = _PUNCT_SINGLE_INTERRUPT_RE.match(raw)
    if m_punct:
        return "interrupt", m_punct.group(2).strip()

    m_bare = _BARE_SINGLE_INTERRUPT_RE.match(raw)
    if m_bare:
        keyword = m_bare.group(1).lower()
        remainder = m_bare.group(2).strip()
        first_word = re.split(r"[\s,.:;!?]+", remainder.lower())[0]
        if keyword == "stop" and first_word == "that":
            return "normal", raw
        if first_word not in _NON_INTERRUPT_NEXT_WORDS:
            return "interrupt", remainder

    m_trail_btw = _TRAILING_BTW_RE.match(raw)
    if m_trail_btw:
        note = (m_trail_btw.group(1) or "").strip()
        if note:
            return "btw", note

    return "normal", raw


def interrupt_session(project_id: str) -> int:
    """Invalidate in-flight foreground/verifier turns without erasing conversation memory."""
    session = get_session(project_id)
    session.generation += 1
    return session.generation


def record_btw_note(project_id: str, note: str) -> None:
    """Append a non-interrupting BTW side-note to session history and pending verifier queue."""
    clean = (note or "").strip()
    if not clean:
        return
    session = get_session(project_id)
    entry = {"role": "user", "text": f"[BTW] {clean}"}
    session.history.append(entry)
    session.uncompiled_turns.append(entry)
    session.pending_btw_notes.append(clean)
    session.dirty = True
    session.last_dirty_at = time.time()


def pop_btw_notes(project_id: str) -> list[str]:
    """Drain and return pending BTW notes injected while a task was processing."""
    session = get_session(project_id)
    if not session.pending_btw_notes:
        return []
    notes = list(session.pending_btw_notes)
    session.pending_btw_notes.clear()
    return notes


def is_likely_tts_echo(
    project_id: str, transcript: str | None, *, extra_text: str = ""
) -> bool:
    """Detect whether a barge-in transcript is speaker echo of TetoHelps's current/recent TTS."""
    clean = re.sub(r"[^\w\s]", " ", (transcript or "").lower()).strip()
    words = [w for w in clean.split() if len(w) > 1]
    if not words:
        return False
    session = get_session(project_id)
    recent_assistant: list[str] = []
    if extra_text:
        recent_assistant.append(extra_text.lower())
    for turn in reversed(session.history):
        if turn.get("role") == "assistant":
            recent_assistant.append(str(turn.get("text") or "").lower())
            if len(recent_assistant) >= 3:
                break
    if not recent_assistant:
        return False
    reply_words = set(re.sub(r"[^\w\s]", " ", " ".join(recent_assistant)).split())
    if not reply_words:
        return False
    if len(words) == 1:
        return len(words[0]) >= 4 and words[0] in reply_words
    overlap = sum(1 for w in words if w in reply_words)
    return (overlap / len(words)) >= 0.42
