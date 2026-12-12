"""Fast local Speech-to-Text helper via faster-whisper (base.en CPU int8) + WAV/ffmpeg."""

from __future__ import annotations

import asyncio
import base64
import io
import logging
import os
import subprocess
import threading
import time
import wave
from typing import Literal, Optional

import numpy as np

logger = logging.getLogger(__name__)

_MODEL_LOCK = threading.Lock()
_whisper_model = None
_stt_unavailable = False

_TECH_INITIAL_PROMPT = (
    "PARALLAX electronics engineering workbench: ESP32, Arduino, Raspberry Pi, "
    "GPIO, SDA, SCL, I2C, SPI, UART, PWM, MOSFET, resistor, capacitor, "
    "multimeter, voltage, current, pinout, breadboard, circuit, solder."
)
_NOISE_HALLUCINATIONS = {"you", "you.", "thank you", "thank you.", "thanks", "thanks.", "bye", "bye."}

try:
    from faster_whisper import WhisperModel  # type: ignore
except Exception:  # pragma: no cover - optional fallback
    WhisperModel = None
    _stt_unavailable = True


def is_available() -> bool:
    return not _stt_unavailable and WhisperModel is not None


def active_model_name() -> str:
    return os.getenv("WHISPER_MODEL", "base.en").strip() or "base.en"


def _get_model():
    global _whisper_model, _stt_unavailable
    if _stt_unavailable or WhisperModel is None:
        return None
    if _whisper_model is not None:
        return _whisper_model
    with _MODEL_LOCK:
        if _whisper_model is not None:
            return _whisper_model
        t0 = time.perf_counter()
        model_name = active_model_name()
        for local_only in (True, False):
            try:
                _whisper_model = WhisperModel(
                    model_name,
                    device="cpu",
                    compute_type="int8",
                    local_files_only=local_only,
                )
                logger.info(
                    "[STT] Loaded faster-whisper '%s' in %.2fs (local_only=%s)",
                    model_name,
                    time.perf_counter() - t0,
                    local_only,
                )
                return _whisper_model
            except Exception as exc:
                if not local_only:
                    logger.warning("[STT] Could not load faster-whisper: %s", exc)
                    _stt_unavailable = True
        return None


def warmup() -> None:
    """Preload WhisperModel at startup so first voice turn has zero model-load delay."""
    _get_model()


def _decode_wav_fast(audio_bytes: bytes) -> Optional[np.ndarray]:
    """Decode standard PCM WAV directly in-memory without spawning ffmpeg."""
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            if wf.getsampwidth() != 2 or wf.getnchannels() != 1 or wf.getframerate() != 16000:
                return None
            frames = wf.readframes(wf.getnframes())
            if not frames:
                return None
            return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    except Exception:
        return None


def _decode_to_float32_16k(audio_bytes: bytes, audio_mime: str = "") -> Optional[np.ndarray]:
    """Decode WAV in-memory or arbitrary browser audio (webm/opus/mp4) via ffmpeg."""
    if "wav" in (audio_mime or "").lower() or audio_bytes[:4] == b"RIFF":
        fast_arr = _decode_wav_fast(audio_bytes)
        if fast_arr is not None:
            return fast_arr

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
                "-f",
                "f32le",
                "-acodec",
                "pcm_f32le",
                "-ac",
                "1",
                "-ar",
                "16000",
                "pipe:1",
            ],
            input=audio_bytes,
            capture_output=True,
            timeout=10,
            check=True,
        )
        if not proc.stdout:
            return None
        return np.frombuffer(proc.stdout, dtype=np.float32).copy()
    except Exception as exc:
        logger.debug("[STT] audio decode failed (%s)", exc)
        return None


def _transcribe_bytes_sync(
    audio_bytes: bytes, audio_mime: str = "audio/webm"
) -> tuple[Optional[str], Literal["ok", "no_speech", "unavailable"]]:
    model = _get_model()
    if model is None:
        return None, "unavailable"
    if not audio_bytes:
        return None, "no_speech"

    t0 = time.perf_counter()
    audio_f32 = _decode_to_float32_16k(audio_bytes, audio_mime)
    if audio_f32 is None:
        return None, "unavailable"
    if audio_f32.size < 1600:
        return None, "no_speech"

    try:
        segments, _ = model.transcribe(
            audio_f32,
            beam_size=1,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 400, "speech_pad_ms": 200},
            condition_on_previous_text=False,
            initial_prompt=_TECH_INITIAL_PROMPT,
            language="en",
        )
        kept: list[str] = []
        for seg in segments:
            seg_text = (seg.text or "").strip()
            if not seg_text:
                continue
            no_speech_prob = getattr(seg, "no_speech_prob", 0.0) or 0.0
            avg_logprob = getattr(seg, "avg_logprob", 0.0) or 0.0
            if no_speech_prob > 0.80 or avg_logprob < -1.35:
                continue
            if seg_text.lower() in _NOISE_HALLUCINATIONS and (no_speech_prob > 0.45 or avg_logprob < -0.8):
                continue
            kept.append(seg_text)

        text = " ".join(kept).strip()
        logger.info(
            "[STT_TIMING] model=%s mime=%s total=%.2fs chars=%d text=%r",
            active_model_name(),
            audio_mime,
            time.perf_counter() - t0,
            len(text),
            text[:80],
        )
        if not text:
            return None, "no_speech"
        return text, "ok"
    except Exception as exc:
        logger.warning("[STT] transcribe failed (%s)", exc)
        return None, "unavailable"


async def transcribe_audio_detailed(
    audio_b64: str, audio_mime: str = "audio/webm"
) -> tuple[Optional[str], Literal["ok", "no_speech", "unavailable"]]:
    """Decode base64 audio and return (transcript, status)."""
    if not audio_b64:
        return None, "no_speech"
    cleaned = audio_b64.split(",", 1)[-1].strip()
    if not cleaned:
        return None, "no_speech"
    try:
        audio_bytes = base64.b64decode(cleaned)
    except Exception:
        return None, "unavailable"
    return await asyncio.to_thread(_transcribe_bytes_sync, audio_bytes, audio_mime)


async def transcribe_audio_b64(
    audio_b64: str, audio_mime: str = "audio/webm"
) -> Optional[str]:
    """Convenience helper returning only transcript text or None."""
    text, _ = await transcribe_audio_detailed(audio_b64, audio_mime)
    return text
