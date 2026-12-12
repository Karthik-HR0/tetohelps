"""Shared REST API schemas and Gemini structured output schemas."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    template: Literal["general", "hardware"] = "hardware"


class ProjectImport(BaseModel):
    filename: str = Field(..., min_length=1, max_length=120)
    content: str = Field(..., min_length=1, max_length=250_000)


class ProjectMarkdownUpdate(BaseModel):
    markdown: str = Field(..., min_length=1, max_length=250_000)


class PinFrameRequest(BaseModel):
    frame_b64: Optional[str] = None
    label: str = Field(default="Workspace snapshot", max_length=100)


class ProjectSummary(BaseModel):
    id: str
    title: str
    updated_at: float


class ProjectDetail(BaseModel):
    id: str
    title: str
    markdown: str


class PinFrameResponse(BaseModel):
    markdown: str
    snapshot_url: str


class CheckpointResponse(BaseModel):
    updated: bool
    markdown: str


class ResetResponse(BaseModel):
    status: Literal["reset"] = "reset"
    markdown: str


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    mode: str
    live_model: str
    memory_model: str
    failover_enabled: bool


class NetworkInfoResponse(BaseModel):
    lan_ip: str
    scheme: str
    port: int
    base_url: str


class ErrorResponse(BaseModel):
    detail: str


class ApiKeysConfigRequest(BaseModel):
    api_key: Optional[str] = Field(
        default=None,
        description="Single Gemini API key (sets both foreground and background in dev mode, or foreground+background if separate keys are omitted).",
    )
    mode: Optional[Literal["dev", "live"]] = None
    fg_key: Optional[str] = None
    bg_key: Optional[str] = None
    backup_key: Optional[str] = None
    persist_env: bool = True


class ApiKeysStatusResponse(BaseModel):
    mode: str
    fg_configured: bool
    bg_configured: bool
    backup_configured: bool
    failover_enabled: bool


class PreferencesConfigRequest(BaseModel):
    auto_approve_commands: Optional[bool] = None
    confirm_destructive_commands: Optional[bool] = None
    auto_screen_snip: Optional[bool] = None
    persist_env: bool = True


class PreferencesStatusResponse(BaseModel):
    auto_approve_commands: bool
    confirm_destructive_commands: bool
    auto_screen_snip: bool


class GenerateImageRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=1200)
    title: Optional[str] = Field(default=None, max_length=120)
    pin_to_memory: bool = Field(default=False)


class GeneratedImageResponse(BaseModel):
    url: str
    title: str
    prompt: str
    generator: str
    mime_type: str
    markdown: Optional[str] = None


class PinAssetRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=300)
    label: Optional[str] = Field(default="Visual Guide", max_length=120)


class TtsRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1200)
    preset: str = "natural"
    rate: float = Field(default=1.05, ge=0.75, le=1.6)


class ForegroundResponse(BaseModel):
    reply: str = Field(
        description="Terse, direct answer (1 short spoken sentence; 2 max; no Markdown or filler)."
    )
    trigger_checkpoint: bool = Field(
        default=False,
        description="True ONLY if the user explicitly asks to save, remember, log, lock in, or checkpoint facts/progress right now.",
    )
    pin_frame: bool = Field(
        default=False,
        description="True ONLY if the user explicitly asks to save, pin, snap, or keep the current camera photo/image in project memory.",
    )
    pin_label: Optional[str] = Field(
        default=None,
        description="Short 3-8 word caption for the pinned photo if pin_frame is true; otherwise null.",
    )
    gen_image_prompt: Optional[str] = Field(
        default=None,
        description="Concise visual guide/diagram prompt ONLY when the user asks to generate, draw, or show an image; otherwise null.",
    )
    clear_warnings: bool = Field(
        default=False,
        description="True ONLY when the user asks to clear Warnings & Quirks.",
    )
    settings_updates: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Optional runtime setting updates requested by user (e.g. tts_enabled, tts_rate, tts_voice_preset, auto_approve_commands, vad_enabled, vad_sensitivity, vad_barge_in_mode, accent, density, terminal_expanded).",
    )
    deep_verify: bool = Field(
        default=False,
        description="Internal flag set when the backend thinking/agentic verifier should follow up.",
    )
    snip_screen: bool = Field(
        default=False,
        description="Internal flag set when the screen/window should be auto-snipped.",
    )


class MemoryUpdate(BaseModel):
    has_new_facts: bool = Field(
        description="True ONLY if new concrete facts, pinouts, specs, decisions, completed steps, warnings, or a changed next step emerged that are not already in the existing Markdown."
    )
    goal_summary: Optional[str] = Field(
        default=None,
        description="Updated 1-2 sentence goal only if clarified or changed; otherwise null.",
    )
    components_and_specs: List[str] = Field(
        default_factory=list,
        description="New hardware components, pin mappings, software modules, or exact specs discovered.",
    )
    completed_steps: List[str] = Field(
        default_factory=list,
        description="New tasks, verifications, or milestones concretely completed.",
    )
    warnings_and_quirks: List[str] = Field(
        default_factory=list,
        description="New pitfalls, wiring constraints, bugs, or rules to avoid.",
    )
    next_immediate_step: Optional[str] = Field(
        default=None,
        description="Single concrete next action to take next, if updated; otherwise null.",
    )
    pin_snapshot: bool = Field(
        default=False,
        description="True if the attached workspace frame captures an important milestone, verified wiring/circuit state, or visual reference worth embedding in the Markdown.",
    )
    snapshot_label: Optional[str] = Field(
        default=None,
        description="Short 3-8 word caption describing what the pinned frame shows if pin_snapshot is true.",
    )
