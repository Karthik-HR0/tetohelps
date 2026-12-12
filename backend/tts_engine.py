"""Neural Text-to-Speech synthesizer (edge-tts) with clean natural assistant voice."""

from __future__ import annotations

import logging

import edge_tts

logger = logging.getLogger(__name__)

_DEFAULT_VOICE = "en-US-AriaNeural"
_BASE_RATE_PCT = 2


def _rate_to_edge_str(rate: float) -> str:
    clamped = max(0.75, min(1.6, float(rate)))
    pct = round((clamped - 1.0) * 100) + _BASE_RATE_PCT
    pct = max(-40, min(70, pct))
    return f"+{pct}%" if pct >= 0 else f"{pct}%"


async def synthesize_tts_mp3(
    text: str,
    *,
    preset: str = "natural",
    rate: float = 1.05,
) -> bytes:
    """Synthesize spoken MP3 audio bytes via edge-tts using a clean natural voice."""
    _ = preset
    clean_text = (text or "").strip()
    if not clean_text:
        raise ValueError("TTS text cannot be empty")
    if len(clean_text) > 1200:
        clean_text = clean_text[:1200]

    comm = edge_tts.Communicate(
        clean_text,
        _DEFAULT_VOICE,
        pitch="+0Hz",
        rate=_rate_to_edge_str(rate),
    )
    buf = bytearray()
    async for chunk in comm.stream():
        if chunk.get("type") == "audio":
            data = chunk.get("data")
            if data:
                buf.extend(data)

    if not buf:
        raise RuntimeError("TTS synthesis returned empty audio")
    return bytes(buf)
