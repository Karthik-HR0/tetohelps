"""FastAPI server, WebSocket room hub, REST endpoints, and LAN discovery."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import os
import socket
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from backend import (
    agent_tools,
    config,
    foreground_engine,
    image_generator,
    memory_compiler,
    memory_store,
    pty_manager,
    stt_engine,
    tts_engine,
    verifier_engine,
)
from backend.schemas import (
    ApiKeysConfigRequest,
    ApiKeysStatusResponse,
    CheckpointResponse,
    ErrorResponse,
    GeneratedImageResponse,
    GenerateImageRequest,
    HealthResponse,
    NetworkInfoResponse,
    PinAssetRequest,
    PinFrameRequest,
    PinFrameResponse,
    PreferencesConfigRequest,
    PreferencesStatusResponse,
    ProjectCreate,
    ProjectDetail,
    ProjectImport,
    ProjectMarkdownUpdate,
    ProjectSummary,
    ResetResponse,
    TtsRequest,
)

logger = logging.getLogger(__name__)

FRONTEND_DIR = "frontend"


@dataclass
class _ClientConn:
    ws: WebSocket
    role: str


class ConnectionManager:
    """Manages per-project WebSocket rooms, roles, and broadcasts."""

    def __init__(self) -> None:
        self.rooms: dict[str, list[_ClientConn]] = {}

    async def connect(self, project_id: str, ws: WebSocket, role: str) -> _ClientConn:
        conn = _ClientConn(ws=ws, role=role)
        self.rooms.setdefault(project_id, []).append(conn)
        return conn

    def disconnect(self, project_id: str, ws: WebSocket) -> None:
        room = self.rooms.get(project_id)
        if not room:
            return
        self.rooms[project_id] = [c for c in room if c.ws is not ws]
        if not self.rooms[project_id]:
            self.rooms.pop(project_id, None)

    def set_role(self, project_id: str, ws: WebSocket, role: str) -> bool:
        for conn in self.rooms.get(project_id, []):
            if conn.ws is ws:
                conn.role = role
                return True
        return False

    async def send_personal(self, ws: WebSocket, payload: dict[str, Any]) -> None:
        await ws.send_json(payload)

    async def broadcast(
        self,
        project_id: str,
        payload: dict[str, Any],
        exclude: WebSocket | None = None,
    ) -> None:
        room = list(self.rooms.get(project_id, []))
        stale: list[WebSocket] = []
        for conn in room:
            if exclude is not None and conn.ws is exclude:
                continue
            try:
                await conn.ws.send_json(payload)
            except Exception:
                stale.append(conn.ws)
        for ws in stale:
            self.disconnect(project_id, ws)

    async def broadcast_bytes(
        self,
        project_id: str,
        data: bytes,
        exclude: WebSocket | None = None,
    ) -> None:
        room = list(self.rooms.get(project_id, []))
        stale: list[WebSocket] = []
        for conn in room:
            if exclude is not None and conn.ws is exclude:
                continue
            try:
                await conn.ws.send_bytes(data)
            except Exception:
                stale.append(conn.ws)
        for ws in stale:
            self.disconnect(project_id, ws)

    async def broadcast_presence(self, project_id: str) -> None:
        room = self.rooms.get(project_id, [])
        sensors = sum(1 for c in room if c.role == "sensor")
        desktops = sum(1 for c in room if c.role == "desktop")
        await self.broadcast(
            project_id,
            {"type": "presence", "sensors": sensors, "desktops": desktops},
        )


manager = ConnectionManager()
active_fg_tasks: dict[str, asyncio.Task[None]] = {}
active_verifier_tasks: dict[str, asyncio.Task[None]] = {}
active_streaming_text: dict[str, str] = {}


def _is_project_processing(project_id: str) -> bool:
    fg = active_fg_tasks.get(project_id)
    ver = active_verifier_tasks.get(project_id)
    return (
        (fg is not None and not fg.done())
        or (ver is not None and not ver.done())
        or pty_manager.pty_manager.is_running(project_id)
    )


async def _cancel_active_processing(
    project_id: str, *, reason: str = "user_interrupt", user_text: str | None = None
) -> None:
    foreground_engine.interrupt_session(project_id)
    fg = active_fg_tasks.pop(project_id, None)
    if fg is not None and not fg.done() and fg is not asyncio.current_task():
        fg.cancel()
    ver = active_verifier_tasks.pop(project_id, None)
    if ver is not None and not ver.done():
        ver.cancel()
    await manager.broadcast(
        project_id,
        {
            "type": "interrupted",
            "reason": reason,
            "user_text": user_text or "",
        },
    )
    await manager.broadcast(project_id, {"type": "status", "state": "listening"})


@asynccontextmanager
async def lifespan(_: FastAPI):
    os.makedirs(config.ASSETS_DIR, exist_ok=True)
    os.makedirs(FRONTEND_DIR, exist_ok=True)
    await memory_store.list_projects()
    if os.getenv("PARALLAX_SKIP_STT_WARMUP") != "1":
        asyncio.create_task(asyncio.to_thread(stt_engine.warmup))
    watchdog_task = asyncio.create_task(
        memory_compiler.memory_watchdog_loop(manager.broadcast)
    )
    try:
        yield
    finally:
        watchdog_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await watchdog_task


app = FastAPI(title="TetoHelps Field Co-Pilot", lifespan=lifespan)

os.makedirs(config.ASSETS_DIR, exist_ok=True)
os.makedirs(FRONTEND_DIR, exist_ok=True)
app.mount("/project-assets", StaticFiles(directory=config.ASSETS_DIR), name="project-assets")
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.post("/api/tts")
async def synthesize_tts(payload: TtsRequest) -> Response:
    try:
        audio_bytes = await tts_engine.synthesize_tts_mp3(
            payload.text, preset=payload.preset, rate=payload.rate
        )
        return Response(content=audio_bytes, media_type="audio/mpeg")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning("Neural TTS synthesis failed: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.exception_handler(ValueError)
async def _value_error_handler(_: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(FileNotFoundError)
async def _not_found_handler(_: Request, exc: FileNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


def _discover_lan_ip() -> str:
    """Resolve the active non-loopback LAN IP with offline-safe fallbacks."""
    for target in (("8.8.8.8", 80), ("192.168.1.1", 80), ("10.0.0.1", 80)):
        sock: socket.socket | None = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.connect(target)
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
        except OSError:
            continue
        finally:
            if sock is not None:
                sock.close()

    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass

    return "127.0.0.1"


@app.get("/")
async def root() -> Any:
    index_path = os.path.join(FRONTEND_DIR, "index.html")
    if os.path.isfile(index_path):
        return FileResponse(index_path)
    return JSONResponse(
        status_code=404,
        content={"detail": "Frontend entrypoint frontend/index.html not found"},
    )


@app.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        mode=config.APP_MODE,
        live_model=config.LIVE_MODEL,
        memory_model=config.MEMORY_MODEL,
        failover_enabled=config.backup_client is not None,
    )


@app.get("/api/diagnostics")
async def diagnostics() -> dict[str, Any]:
    """Return live backend diagnostics for debugging models, STT, rooms, and sessions."""
    return {
        "status": "ok",
        "mode": config.APP_MODE,
        "live_model": config.LIVE_MODEL,
        "memory_model": config.MEMORY_MODEL,
        "api_keys": config.get_api_key_status(),
        "stt": {
            "available": stt_engine.is_available(),
            "model": stt_engine.active_model_name(),
            "loaded": stt_engine._whisper_model is not None,
        },
        "rooms": {
            pid: {
                "clients": len(conns),
                "sensors": sum(1 for c in conns if c.role == "sensor"),
                "desktops": sum(1 for c in conns if c.role == "desktop"),
            }
            for pid, conns in manager.rooms.items()
        },
        "sessions": {
            pid: {
                "history_len": len(s.history),
                "uncompiled_turns": len(s.uncompiled_turns),
                "dirty": s.dirty,
                "is_compiling": s.is_compiling,
                "generation": s.generation,
                "cached_frame_sources": list(s.latest_frames.keys()),
            }
            for pid, s in foreground_engine.project_sessions.items()
        },
    }


@app.get("/api/settings/api-keys", response_model=ApiKeysStatusResponse)
async def get_api_keys_status() -> ApiKeysStatusResponse:
    return ApiKeysStatusResponse(**config.get_api_key_status())


@app.get("/api/settings/preferences", response_model=PreferencesStatusResponse)
async def get_preferences_status() -> PreferencesStatusResponse:
    return PreferencesStatusResponse(**config.get_preferences())


@app.post("/api/settings/preferences", response_model=PreferencesStatusResponse)
async def update_preferences(payload: PreferencesConfigRequest) -> PreferencesStatusResponse:
    updated = config.configure_preferences(
        auto_approve_commands=payload.auto_approve_commands,
        confirm_destructive_commands=payload.confirm_destructive_commands,
        auto_screen_snip=payload.auto_screen_snip,
        persist_env=payload.persist_env,
    )
    return PreferencesStatusResponse(**updated)


@app.post(
    "/api/settings/api-keys",
    response_model=ApiKeysStatusResponse,
    responses={400: {"model": ErrorResponse}},
)
async def update_api_keys(payload: ApiKeysConfigRequest) -> ApiKeysStatusResponse:
    status = config.configure_api_keys(
        api_key=payload.api_key,
        mode=payload.mode,
        fg_key=payload.fg_key,
        bg_key=payload.bg_key,
        backup_key=payload.backup_key,
        persist_env=payload.persist_env,
    )
    return ApiKeysStatusResponse(**status)


@app.get("/api/network-info", response_model=NetworkInfoResponse)
async def network_info(request: Request) -> NetworkInfoResponse:
    lan_ip = _discover_lan_ip()
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
    scheme = forwarded_proto or request.url.scheme or "http"

    port = request.url.port
    if port is None:
        forwarded_port = request.headers.get("x-forwarded-port", "").strip()
        if forwarded_port.isdigit():
            port = int(forwarded_port)
        else:
            host_header = request.headers.get("host", "")
            if host_header.endswith(":443"):
                port = 443
            elif host_header.endswith(":80"):
                port = 80
            else:
                port = 8000

    base_url = f"{scheme}://{lan_ip}:{port}"
    return NetworkInfoResponse(
        lan_ip=lan_ip,
        scheme=scheme,
        port=port,
        base_url=base_url,
    )


@app.get("/api/projects", response_model=list[ProjectSummary])
async def list_projects() -> list[ProjectSummary]:
    return await memory_store.list_projects()


@app.post(
    "/api/projects",
    response_model=ProjectDetail,
    responses={400: {"model": ErrorResponse}},
)
async def create_project(payload: ProjectCreate) -> ProjectDetail:
    return await memory_store.create_project(payload.name, payload.template)


@app.post(
    "/api/projects/import",
    response_model=ProjectDetail,
    responses={400: {"model": ErrorResponse}},
)
async def import_project(payload: ProjectImport) -> ProjectDetail:
    return await memory_store.import_project(payload.filename, payload.content)


@app.get(
    "/api/projects/{project_id}",
    response_model=ProjectDetail,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def get_project(project_id: str) -> ProjectDetail:
    return await memory_store.get_project(project_id)


@app.put(
    "/api/projects/{project_id}",
    response_model=ProjectDetail,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def update_project(
    project_id: str, payload: ProjectMarkdownUpdate
) -> ProjectDetail:
    updated_md = await memory_store.write_markdown(
        project_id, payload.markdown, must_exist=True
    )
    await manager.broadcast(
        project_id,
        {"type": "memory_updated", "markdown": updated_md, "reason": "manual_edit"},
    )
    return await memory_store.get_project(project_id)


@app.post(
    "/api/projects/{project_id}/pin-frame",
    response_model=PinFrameResponse,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def pin_frame(project_id: str, payload: PinFrameRequest) -> PinFrameResponse:
    await memory_store.read_markdown(project_id)
    session = foreground_engine.get_session(project_id)
    frame_to_pin = (payload.frame_b64 or "").strip() or session.latest_frame_b64
    if not frame_to_pin:
        raise HTTPException(status_code=400, detail="No camera frame available to pin")

    updated_md, snapshot_url = await memory_store.save_and_pin_snapshot(
        project_id, frame_to_pin, payload.label
    )
    await manager.broadcast(
        project_id,
        {
            "type": "memory_updated",
            "markdown": updated_md,
            "reason": "pin_frame",
            "snapshot_url": snapshot_url,
        },
    )
    return PinFrameResponse(markdown=updated_md, snapshot_url=snapshot_url)


async def _generate_and_broadcast_image(
    project_id: str,
    *,
    prompt: str,
    title: str | None = None,
    pin_to_memory: bool = False,
) -> GeneratedImageResponse:
    current_md = await memory_store.read_markdown(project_id)
    img_bytes, mime, gen_kind = await image_generator.generate_visual_guide(
        prompt, context_md=current_md
    )
    clean_title = (title or "").strip() or prompt.strip()[:60]
    asset_url, updated_md = await memory_store.save_generated_asset(
        project_id,
        img_bytes,
        mime,
        label=clean_title,
        pin_to_memory=pin_to_memory,
    )
    await manager.broadcast(
        project_id,
        {
            "type": "generated_image",
            "url": asset_url,
            "title": clean_title,
            "prompt": prompt,
            "generator": gen_kind,
            "mime_type": mime,
        },
    )
    if updated_md is not None:
        await manager.broadcast(
            project_id,
            {
                "type": "memory_updated",
                "markdown": updated_md,
                "reason": "generated_image_pin",
                "snapshot_url": asset_url,
            },
        )
    return GeneratedImageResponse(
        url=asset_url,
        title=clean_title,
        prompt=prompt,
        generator=gen_kind,
        mime_type=mime,
        markdown=updated_md,
    )


@app.post(
    "/api/projects/{project_id}/generate-image",
    response_model=GeneratedImageResponse,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def generate_project_image(
    project_id: str, payload: GenerateImageRequest
) -> GeneratedImageResponse:
    try:
        return await _generate_and_broadcast_image(
            project_id,
            prompt=payload.prompt,
            title=payload.title,
            pin_to_memory=payload.pin_to_memory,
        )
    except (ValueError, FileNotFoundError):
        raise
    except Exception as exc:
        logger.exception("Image generation failed for %s", project_id)
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post(
    "/api/projects/{project_id}/pin-asset",
    response_model=PinFrameResponse,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def pin_existing_asset(
    project_id: str, payload: PinAssetRequest
) -> PinFrameResponse:
    updated_md = await memory_store.pin_asset_url(
        project_id, payload.url, label=payload.label
    )
    await manager.broadcast(
        project_id,
        {
            "type": "memory_updated",
            "markdown": updated_md,
            "reason": "pin_asset",
            "snapshot_url": payload.url,
        },
    )
    return PinFrameResponse(snapshot_url=payload.url, markdown=updated_md)


@app.post(
    "/api/projects/{project_id}/clear-warnings",
    response_model=ProjectDetail,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def clear_project_warnings(project_id: str) -> ProjectDetail:
    updated_md = await memory_store.clear_warnings(project_id)
    await manager.broadcast(
        project_id,
        {
            "type": "memory_updated",
            "markdown": updated_md,
            "reason": "clear_warnings",
        },
    )
    return await memory_store.get_project(project_id)


@app.post(
    "/api/projects/{project_id}/checkpoint",
    response_model=CheckpointResponse,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def checkpoint_project(project_id: str) -> CheckpointResponse:
    await memory_store.read_markdown(project_id)
    updated = await memory_compiler.compile_memory_now(project_id, manager.broadcast)
    current_md = await memory_store.read_markdown(project_id)
    return CheckpointResponse(updated=updated, markdown=current_md)


@app.post(
    "/api/projects/{project_id}/reset",
    response_model=ResetResponse,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def reset_project_session(project_id: str) -> ResetResponse:
    current_md = await memory_store.read_markdown(project_id)
    foreground_engine.reset_session(project_id)
    fg = active_fg_tasks.pop(project_id, None)
    if fg is not None and not fg.done():
        fg.cancel()
    ver = active_verifier_tasks.pop(project_id, None)
    if ver is not None and not ver.done():
        ver.cancel()
    await manager.broadcast(
        project_id,
        {"type": "session_reset", "markdown": current_md},
    )
    return ResetResponse(status="reset", markdown=current_md)


async def _sync_attached_frame(
    project_id: str, ws: WebSocket, source_role: str, frame_b64: str | None
) -> None:
    if frame_b64 and frame_b64.strip():
        raw_b64 = foreground_engine.update_latest_frame(
            project_id, frame_b64, source_role=source_role
        )
        if raw_b64:
            await manager.broadcast(
                project_id,
                {"type": "frame_sync", "frame_b64": raw_b64, "source": source_role},
                exclude=ws,
            )


async def _handle_foreground_turn(
    project_id: str,
    ws: WebSocket,
    source_role: str,
    *,
    user_text: str | None = None,
    frame_b64: str | None = None,
    audio_b64: str | None = None,
    audio_mime: str = "audio/webm",
    preferred_source: str | None = None,
    quiet_no_speech: bool = False,
    during_tts: bool = False,
) -> None:
    await _sync_attached_frame(project_id, ws, source_role, frame_b64)
    effective_text = user_text
    effective_audio_b64 = audio_b64
    if audio_b64 and not effective_text:
        local_transcript, stt_status = await stt_engine.transcribe_audio_detailed(
            audio_b64, audio_mime
        )
        if stt_status == "ok" and local_transcript:
            effective_text = local_transcript
            effective_audio_b64 = None
        elif stt_status == "no_speech":
            if not quiet_no_speech:
                await manager.send_personal(
                    ws,
                    {
                        "type": "error",
                        "message": "No clear speech detected — please try again.",
                    },
                )
            return

    directive, remainder = foreground_engine.parse_utterance_directive(effective_text)

    if (
        during_tts
        and directive == "normal"
        and foreground_engine.is_likely_tts_echo(
            project_id,
            effective_text,
            extra_text=active_streaming_text.get(project_id, ""),
        )
    ):
        logger.debug("Dropped likely TTS echo for %s: %r", project_id, effective_text)
        return

    if directive == "interrupt":
        pending_cmd_id = verifier_engine.get_latest_pending_for_project(project_id)
        if (
            not remainder
            and pending_cmd_id is not None
            and verifier_engine.parse_approval_intent(effective_text) is False
        ):
            cancelled_entry = verifier_engine.pending_commands.pop(pending_cmd_id, None)
            if cancelled_entry:
                await manager.broadcast(
                    project_id,
                    {
                        "type": "command_result",
                        "id": pending_cmd_id,
                        "command": cancelled_entry["command"],
                        "approved": False,
                        "ok": False,
                        "returncode": -1,
                        "output": "Cancelled by user.",
                    },
                )
        await _cancel_active_processing(
            project_id, reason="voice_interrupt", user_text=effective_text
        )
        if not remainder:
            return
        effective_text = remainder

    elif directive == "btw":
        note = remainder.strip()
        still_processing = _is_project_processing(project_id) or during_tts
        if still_processing:
            if note:
                foreground_engine.record_btw_note(project_id, note)
            await manager.broadcast(
                project_id,
                {
                    "type": "btw_noted",
                    "user_text": effective_text or "[BTW]",
                    "note": note,
                    "still_processing": True,
                },
            )
            session = foreground_engine.get_session(project_id)
            if len(session.uncompiled_turns) >= config.BUFFER_FLUSH_TURNS:
                asyncio.create_task(
                    memory_compiler.compile_memory_now(project_id, manager.broadcast)
                )
            return
        if not note:
            await manager.broadcast(
                project_id,
                {
                    "type": "btw_noted",
                    "user_text": effective_text or "btw",
                    "note": "",
                    "still_processing": False,
                },
            )
            return
        effective_text = note

    # Fast voice/text approval handler ("approve" / "yes" / "y" / "reject" / "no" / "n")
    pending_cmd_id = verifier_engine.get_latest_pending_for_project(project_id)
    approval_intent = verifier_engine.parse_approval_intent(effective_text)
    if pending_cmd_id is not None and approval_intent is not None:
        asyncio.create_task(
            verifier_engine.execute_approved_command(
                project_id,
                pending_cmd_id,
                approval_intent,
                manager.broadcast,
            )
        )
        return

    # Supersede any prior in-flight foreground turn cleanly before starting a new turn
    prev_fg = active_fg_tasks.pop(project_id, None)
    if prev_fg is not None and not prev_fg.done():
        foreground_engine.interrupt_session(project_id)
        prev_fg.cancel()

    async def _run_fg_body() -> None:
        session = foreground_engine.get_session(project_id)
        start_gen = session.generation
        active_streaming_text[project_id] = ""
        await manager.broadcast(project_id, {"type": "status", "state": "thinking"})
        try:
            async def _emit_sentence(sentence: str) -> None:
                if session.generation != start_gen:
                    raise asyncio.CancelledError("Interrupted by user")
                prev = active_streaming_text.get(project_id, "")
                active_streaming_text[project_id] = (prev + " " + sentence).strip()
                await manager.broadcast(
                    project_id,
                    {
                        "type": "reply_chunk",
                        "text": sentence,
                        "source_role": source_role,
                    },
                )

            fg_res, streamed = await foreground_engine.generate_reply_stream(
                project_id,
                user_text=effective_text,
                frame_b64=frame_b64,
                audio_b64=effective_audio_b64,
                audio_mime=audio_mime,
                source_role=source_role,
                preferred_source=preferred_source,
                on_sentence=_emit_sentence,
            )
            if session.generation != start_gen:
                return
            await manager.broadcast(
                project_id,
                {
                    "type": "reply",
                    "text": fg_res.reply,
                    "user_text": effective_text or "[Voice query]",
                    "source_role": source_role,
                    "streamed": streamed,
                },
            )
            pin_source_frame = foreground_engine.get_frame_for_source(
                project_id, preferred_source=preferred_source
            )
            if fg_res.pin_frame and pin_source_frame:
                updated_md, url = await memory_store.save_and_pin_snapshot(
                    project_id,
                    pin_source_frame,
                    fg_res.pin_label or "Voice-pinned snapshot",
                )
                await manager.broadcast(
                    project_id,
                    {
                        "type": "memory_updated",
                        "markdown": updated_md,
                        "reason": "voice_pin",
                        "snapshot_url": url,
                    },
                )
            if fg_res.gen_image_prompt:
                async def _bg_gen_image(p: str = fg_res.gen_image_prompt) -> None:
                    try:
                        await _generate_and_broadcast_image(
                            project_id,
                            prompt=p,
                            title=effective_text or p,
                            pin_to_memory=False,
                        )
                    except Exception as exc:
                        logger.warning("Background image generation failed: %s", exc)
                        await manager.broadcast(
                            project_id,
                            {"type": "error", "message": f"Image generation failed: {exc}"},
                        )

                asyncio.create_task(_bg_gen_image())
            if fg_res.clear_warnings:
                cleared_md = await memory_store.clear_warnings(project_id)
                await manager.broadcast(
                    project_id,
                    {
                        "type": "memory_updated",
                        "markdown": cleared_md,
                        "reason": "clear_warnings",
                    },
                )
            if fg_res.settings_updates:
                await verifier_engine.apply_runtime_settings(
                    project_id, fg_res.settings_updates, manager.broadcast
                )
            if (
                fg_res.trigger_checkpoint
                or len(session.uncompiled_turns) >= config.BUFFER_FLUSH_TURNS
            ):
                asyncio.create_task(
                    memory_compiler.compile_memory_now(project_id, manager.broadcast)
                )
            if os.getenv("PARALLAX_SKIP_VERIFIER") != "1" and (
                fg_res.deep_verify
                or verifier_engine.should_run_verifier(effective_text, fg_res.deep_verify)
            ):
                prev_ver = active_verifier_tasks.pop(project_id, None)
                if prev_ver is not None and not prev_ver.done():
                    prev_ver.cancel()
                ver_task = asyncio.create_task(
                    verifier_engine.run_deep_verification(
                        project_id,
                        user_text=effective_text or "[Voice query]",
                        tier1_reply=fg_res.reply,
                        broadcast_fn=manager.broadcast,
                        preferred_source=preferred_source,
                        force_snip=fg_res.snip_screen,
                    )
                )
                active_verifier_tasks[project_id] = ver_task
        except asyncio.CancelledError:
            logger.info("Foreground turn cancelled for %s", project_id)
        except Exception as exc:
            logger.exception("Foreground turn failed for %s", project_id)
            await manager.broadcast(project_id, {"type": "error", "message": str(exc)})
        finally:
            if active_fg_tasks.get(project_id) is asyncio.current_task():
                active_fg_tasks.pop(project_id, None)
                active_streaming_text.pop(project_id, None)
            if session.generation == start_gen:
                await manager.broadcast(project_id, {"type": "status", "state": "idle"})

    fg_task = asyncio.create_task(_run_fg_body())
    active_fg_tasks[project_id] = fg_task
    with contextlib.suppress(asyncio.CancelledError):
        await fg_task


@app.websocket("/ws/{project_id}")
async def websocket_endpoint(
    ws: WebSocket, project_id: str, role: str = "desktop"
) -> None:
    await ws.accept()
    try:
        current_md = await memory_store.read_markdown(project_id)
    except (ValueError, FileNotFoundError):
        await ws.close(code=1008, reason="Project not found")
        return

    normalized_role = role if role in {"sensor", "desktop"} else "desktop"
    conn = await manager.connect(project_id, ws, normalized_role)

    try:
        await manager.send_personal(
            ws,
            {"type": "memory_updated", "markdown": current_md, "reason": "init"},
        )
        session = foreground_engine.get_session(project_id)
        if session.latest_frame_b64:
            await manager.send_personal(
                ws,
                {
                    "type": "frame_sync",
                    "frame_b64": session.latest_frame_b64,
                    "source": "cache",
                },
            )
        if session.sensor_orientation:
            await manager.send_personal(ws, session.sensor_orientation)
        await manager.broadcast_presence(project_id)

        while True:
            raw_msg = await ws.receive()
            if raw_msg.get("type") == "websocket.disconnect":
                break

            raw_bytes = raw_msg.get("bytes")
            if raw_bytes:
                raw_b64 = base64.b64encode(raw_bytes).decode("ascii")
                foreground_engine.update_latest_frame(
                    project_id, raw_b64, source_role=conn.role
                )
                await manager.broadcast_bytes(project_id, raw_bytes, exclude=ws)
                continue

            raw_text = raw_msg.get("text")
            if not raw_text:
                continue
            data = json.loads(raw_text)
            msg_type = data.get("type")

            if msg_type == "set_role":
                new_role = data.get("role")
                if new_role in {"sensor", "desktop"}:
                    manager.set_role(project_id, ws, new_role)
                    await manager.broadcast_presence(project_id)
                else:
                    await manager.send_personal(
                        ws, {"type": "error", "message": f"Invalid role: {new_role}"}
                    )

            elif msg_type in {"rtc_offer", "rtc_answer", "rtc_ice", "rtc_request"}:
                relay_payload = dict(data)
                relay_payload["from_role"] = conn.role
                await manager.broadcast(project_id, relay_payload, exclude=ws)

            elif msg_type == "frame":
                frame_b64 = data.get("frame_b64")
                if isinstance(frame_b64, str) and frame_b64.strip():
                    await _sync_attached_frame(project_id, ws, conn.role, frame_b64)

            elif msg_type == "sensor_orientation":
                orient_payload = {
                    "type": "sensor_orientation",
                    "orientation": "portrait" if data.get("orientation") == "portrait" else "landscape",
                    "angle": int(data.get("angle") or 0),
                    "width": int(data.get("width") or 0),
                    "height": int(data.get("height") or 0),
                    "source_role": conn.role,
                }
                foreground_engine.get_session(project_id).sensor_orientation = orient_payload
                await manager.broadcast(project_id, orient_payload, exclude=ws)

            elif msg_type == "generate_image":
                img_prompt = str(data.get("prompt") or "").strip()
                if not img_prompt:
                    await manager.send_personal(
                        ws, {"type": "error", "message": "Image prompt cannot be empty"}
                    )
                    continue
                img_title = data.get("title")
                pin_mem = bool(data.get("pin_to_memory", False))

                async def _ws_gen_image() -> None:
                    try:
                        await _generate_and_broadcast_image(
                            project_id,
                            prompt=img_prompt,
                            title=str(img_title) if img_title else None,
                            pin_to_memory=pin_mem,
                        )
                    except Exception as exc:
                        await manager.broadcast(
                            project_id,
                            {"type": "error", "message": f"Image generation failed: {exc}"},
                        )

                asyncio.create_task(_ws_gen_image())

            elif msg_type == "interrupt":
                await _cancel_active_processing(
                    project_id,
                    reason=str(data.get("reason") or "client_interrupt"),
                    user_text=data.get("text"),
                )

            elif msg_type == "query":
                text = (data.get("text") or "").strip()
                if not text:
                    await manager.send_personal(
                        ws, {"type": "error", "message": "Query text cannot be empty"}
                    )
                    continue
                asyncio.create_task(
                    _handle_foreground_turn(
                        project_id,
                        ws,
                        conn.role,
                        user_text=text,
                        frame_b64=data.get("frame_b64"),
                        preferred_source=data.get("frame_source"),
                        during_tts=bool(data.get("during_tts")),
                    )
                )

            elif msg_type == "audio_query":
                audio_b64 = (data.get("audio_b64") or "").strip()
                if not audio_b64:
                    await manager.send_personal(
                        ws, {"type": "error", "message": "audio_b64 cannot be empty"}
                    )
                    continue
                asyncio.create_task(
                    _handle_foreground_turn(
                        project_id,
                        ws,
                        conn.role,
                        frame_b64=data.get("frame_b64"),
                        audio_b64=audio_b64,
                        audio_mime=data.get("mime_type") or "audio/webm",
                        preferred_source=data.get("frame_source"),
                        quiet_no_speech=bool(data.get("vad")),
                        during_tts=bool(data.get("during_tts")),
                    )
                )

            elif msg_type == "pin_frame":
                try:
                    session = foreground_engine.get_session(project_id)
                    frame_to_pin = (data.get("frame_b64") or "").strip() or session.latest_frame_b64
                    if not frame_to_pin:
                        await manager.broadcast(
                            project_id,
                            {"type": "error", "message": "No camera frame available to pin"},
                        )
                        continue
                    label = data.get("label") or "Workspace snapshot"
                    updated_md, url = await memory_store.save_and_pin_snapshot(
                        project_id, frame_to_pin, label
                    )
                    await manager.broadcast(
                        project_id,
                        {
                            "type": "memory_updated",
                            "markdown": updated_md,
                            "reason": "pin_frame",
                            "snapshot_url": url,
                        },
                    )
                except Exception as exc:
                    await manager.broadcast(
                        project_id, {"type": "error", "message": str(exc)}
                    )

            elif msg_type == "command_approval_response":
                cmd_id = str(data.get("id") or "")
                approved = bool(data.get("approved"))
                asyncio.create_task(
                    verifier_engine.execute_approved_command(
                        project_id,
                        cmd_id,
                        approved,
                        manager.broadcast,
                    )
                )

            elif msg_type == "pty_input":
                stdin_text = str(data.get("data") or "")
                await pty_manager.pty_manager.write_stdin(project_id, stdin_text, append_newline=True)

            elif msg_type == "pty_signal":
                await pty_manager.pty_manager.send_interrupt(project_id)

            elif msg_type == "terminal_exec":
                raw_cmd = str(data.get("command") or "").strip()
                if raw_cmd:
                    cmd_id = f"manual-{int(asyncio.get_running_loop().time() * 1000)}"
                    if agent_tools.is_tui_or_fullscreen_command(raw_cmd):
                        res = await agent_tools.launch_system_terminal(raw_cmd)
                        await manager.broadcast(
                            project_id,
                            {
                                "type": "command_result",
                                "id": cmd_id,
                                "command": raw_cmd,
                                "approved": True,
                                "terminal_target": "system",
                                "ok": bool(res.get("ok")),
                                "returncode": res.get("returncode", 0 if res.get("ok") else 1),
                                "output": res.get("output") or res.get("error") or "",
                            },
                        )
                    else:
                        asyncio.create_task(
                            pty_manager.pty_manager.run_command(
                                project_id, cmd_id, raw_cmd, manager.broadcast
                            )
                        )

            elif msg_type == "resume_briefing":
                await manager.broadcast(project_id, {"type": "status", "state": "thinking"})
                try:
                    fg_res = await foreground_engine.generate_resume_briefing(project_id)
                    await manager.broadcast(
                        project_id,
                        {
                            "type": "reply",
                            "text": fg_res.reply,
                            "user_text": "Resume briefing",
                            "source_role": "system",
                        },
                    )
                except Exception as exc:
                    logger.exception("Resume briefing failed for %s", project_id)
                    await manager.broadcast(
                        project_id, {"type": "error", "message": str(exc)}
                    )
                finally:
                    await manager.broadcast(project_id, {"type": "status", "state": "idle"})

            else:
                await manager.send_personal(
                    ws,
                    {"type": "error", "message": f"Unknown message type: {msg_type}"},
                )

    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(project_id, ws)
        await manager.broadcast_presence(project_id)
