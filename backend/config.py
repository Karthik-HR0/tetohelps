"""Environment configuration, Gemini SDK clients, and 429 failover helper."""

from __future__ import annotations

import logging
import os
from typing import Any, Literal

from dotenv import load_dotenv, set_key
from google import genai
from google.genai import types

load_dotenv()

logger = logging.getLogger(__name__)

APP_MODE: str = os.getenv("APP_MODE", "dev").strip().lower()
LIVE_MODEL: str = os.getenv("LIVE_MODEL", "gemini-3.5-flash-lite").strip()
MEMORY_MODEL: str = os.getenv("MEMORY_MODEL", "gemini-3.5-flash-lite").strip()
IMAGE_MODEL: str = os.getenv("IMAGE_MODEL", "gemini-2.5-flash-image").strip()

BUFFER_FLUSH_TURNS: int = int(os.getenv("BUFFER_FLUSH_TURNS", "4"))
BUFFER_FLUSH_SECONDS: int = int(os.getenv("BUFFER_FLUSH_SECONDS", "45"))
MAX_HISTORY_TURNS: int = int(os.getenv("MAX_HISTORY_TURNS", "6"))

PROJECTS_DIR: str = os.getenv("PROJECTS_DIR", "projects").strip()
ASSETS_DIR: str = os.path.join(PROJECTS_DIR, "assets")

AUTO_APPROVE_COMMANDS: bool = (
    os.getenv("AUTO_APPROVE_COMMANDS", "false").strip().lower() == "true"
)
CONFIRM_DESTRUCTIVE_COMMANDS: bool = (
    os.getenv("CONFIRM_DESTRUCTIVE_COMMANDS", "true").strip().lower() != "false"
)
AUTO_SCREEN_SNIP: bool = (
    os.getenv("AUTO_SCREEN_SNIP", "true").strip().lower() != "false"
)

os.makedirs(ASSETS_DIR, exist_ok=True)

_fg_key: str = ""
_bg_key: str = ""
_backup_key: str = ""

fg_client: genai.Client | None = None
bg_client: genai.Client | None = None
backup_client: genai.Client | None = None


def _load_keys_from_env() -> None:
    global _fg_key, _bg_key, _backup_key
    if APP_MODE == "live":
        _fg_key = os.getenv("GEMINI_KEY_LIVE_FG", "").strip()
        _bg_key = os.getenv("GEMINI_KEY_LIVE_BG", "").strip() or _fg_key
    else:
        _fg_key = os.getenv("GEMINI_KEY_DEV", "").strip()
        _bg_key = _fg_key
    _backup_key = os.getenv("GEMINI_KEY_BACKUP", "").strip()


def _rebuild_clients() -> None:
    global fg_client, bg_client, backup_client
    fg_client = genai.Client(api_key=_fg_key) if _fg_key else None
    bg_client = genai.Client(api_key=_bg_key) if _bg_key else None
    backup_client = (
        genai.Client(api_key=_backup_key)
        if (_backup_key and _backup_key not in {_fg_key, _bg_key})
        else None
    )


_load_keys_from_env()
_rebuild_clients()


def get_api_key_status() -> dict[str, Any]:
    """Return boolean configuration status without exposing any raw secrets."""
    return {
        "mode": APP_MODE,
        "fg_configured": fg_client is not None,
        "bg_configured": bg_client is not None,
        "backup_configured": backup_client is not None,
        "failover_enabled": backup_client is not None,
    }


def get_preferences() -> dict[str, Any]:
    """Return runtime automation & behavior preferences."""
    return {
        "auto_approve_commands": AUTO_APPROVE_COMMANDS,
        "confirm_destructive_commands": CONFIRM_DESTRUCTIVE_COMMANDS,
        "auto_screen_snip": AUTO_SCREEN_SNIP,
    }


def configure_preferences(
    *,
    auto_approve_commands: bool | None = None,
    confirm_destructive_commands: bool | None = None,
    auto_screen_snip: bool | None = None,
    persist_env: bool = True,
    env_path: str = ".env",
) -> dict[str, Any]:
    """Update runtime automation preferences (and optionally persist to .env)."""
    global AUTO_APPROVE_COMMANDS, CONFIRM_DESTRUCTIVE_COMMANDS, AUTO_SCREEN_SNIP

    if auto_approve_commands is not None:
        AUTO_APPROVE_COMMANDS = bool(auto_approve_commands)
    if confirm_destructive_commands is not None:
        CONFIRM_DESTRUCTIVE_COMMANDS = bool(confirm_destructive_commands)
    if auto_screen_snip is not None:
        AUTO_SCREEN_SNIP = bool(auto_screen_snip)

    if persist_env:
        if not os.path.exists(env_path):
            fd = os.open(env_path, os.O_WRONLY | os.O_CREAT, 0o600)
            os.close(fd)
        set_key(env_path, "AUTO_APPROVE_COMMANDS", "true" if AUTO_APPROVE_COMMANDS else "false")
        set_key(
            env_path,
            "CONFIRM_DESTRUCTIVE_COMMANDS",
            "true" if CONFIRM_DESTRUCTIVE_COMMANDS else "false",
        )
        set_key(env_path, "AUTO_SCREEN_SNIP", "true" if AUTO_SCREEN_SNIP else "false")

    return get_preferences()


def configure_api_keys(
    *,
    api_key: str | None = None,
    mode: Literal["dev", "live"] | None = None,
    fg_key: str | None = None,
    bg_key: str | None = None,
    backup_key: str | None = None,
    persist_env: bool = True,
    env_path: str = ".env",
) -> dict[str, Any]:
    """Update Gemini API keys at runtime (and optionally persist to .env)."""
    global APP_MODE, _fg_key, _bg_key, _backup_key

    if (
        api_key is None
        and mode is None
        and fg_key is None
        and bg_key is None
        and backup_key is None
    ):
        raise ValueError("At least one key or mode setting must be provided")

    if mode is not None:
        APP_MODE = mode

    if api_key is not None:
        clean_key = api_key.strip()
        if not clean_key:
            raise ValueError("API key cannot be empty")
        _fg_key = clean_key
        if APP_MODE != "live" or bg_key is None:
            _bg_key = clean_key

    if fg_key is not None:
        clean_fg = fg_key.strip()
        if not clean_fg:
            raise ValueError("fg_key cannot be empty")
        _fg_key = clean_fg
        if APP_MODE != "live" and bg_key is None:
            _bg_key = clean_fg

    if bg_key is not None:
        clean_bg = bg_key.strip()
        _bg_key = clean_bg or _fg_key

    if backup_key is not None:
        _backup_key = backup_key.strip()

    _rebuild_clients()

    if persist_env:
        if not os.path.exists(env_path):
            fd = os.open(env_path, os.O_WRONLY | os.O_CREAT, 0o600)
            os.close(fd)
        set_key(env_path, "APP_MODE", APP_MODE)
        if APP_MODE == "live":
            if _fg_key:
                set_key(env_path, "GEMINI_KEY_LIVE_FG", _fg_key)
            if _bg_key:
                set_key(env_path, "GEMINI_KEY_LIVE_BG", _bg_key)
        elif _fg_key:
            set_key(env_path, "GEMINI_KEY_DEV", _fg_key)
        if backup_key is not None:
            set_key(env_path, "GEMINI_KEY_BACKUP", _backup_key)

    return get_api_key_status()


def _is_rate_limit_error(exc: Exception) -> bool:
    """Detect Gemini 429 / RESOURCE_EXHAUSTED errors across SDK exception types."""
    if getattr(exc, "code", None) == 429:
        return True
    msg = str(exc)
    return "429" in msg or "RESOURCE_EXHAUSTED" in msg.upper()


def build_thinking_config(
    model: str, role: Literal["fg", "bg"] = "fg"
) -> types.ThinkingConfig | None:
    """Select minimal latency thinking for FG and reasoning thinking for BG."""
    low = (model or "").lower()
    if role == "bg":
        if "2.5" in low:
            return types.ThinkingConfig(thinking_budget=2048)
        if "lite" in low and ("3." in low or "3-" in low):
            return types.ThinkingConfig(thinking_level=types.ThinkingLevel.HIGH)
        if "3." in low or "3-" in low:
            return types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)
        return None
    if "2.5" in low:
        return types.ThinkingConfig(thinking_budget=0)
    if "3.7" in low or "3.8" in low:
        return types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)
    if "3." in low or "3-" in low:
        return types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL)
    return None


async def generate_with_failover(
    role: Literal["fg", "bg"],
    *,
    model: str,
    contents: Any,
    config: types.GenerateContentConfig,
) -> Any:
    """Call Gemini async generate_content with automatic 429 failover to backup_client."""
    primary = fg_client if role == "fg" else bg_client
    if primary is None:
        raise RuntimeError(f"Gemini API key not configured for role={role}")

    try:
        return await primary.aio.models.generate_content(
            model=model,
            contents=contents,
            config=config,
        )
    except Exception as exc:
        if _is_rate_limit_error(exc) and backup_client is not None:
            logger.warning(f"[FAILOVER] {role} hit 429 -> retrying on backup key")
            return await backup_client.aio.models.generate_content(
                model=model,
                contents=contents,
                config=config,
            )
        raise


async def generate_stream_with_failover(
    role: Literal["fg", "bg"],
    *,
    model: str,
    contents: Any,
    config: types.GenerateContentConfig,
) -> Any:
    """Call Gemini async generate_content_stream with 429 failover to backup_client."""
    primary = fg_client if role == "fg" else bg_client
    if primary is None:
        raise RuntimeError(f"Gemini API key not configured for role={role}")

    try:
        return await primary.aio.models.generate_content_stream(
            model=model,
            contents=contents,
            config=config,
        )
    except Exception as exc:
        if _is_rate_limit_error(exc) and backup_client is not None:
            logger.warning(f"[FAILOVER] {role} stream hit 429 -> retrying on backup key")
            return await backup_client.aio.models.generate_content_stream(
                model=model,
                contents=contents,
                config=config,
            )
        raise
