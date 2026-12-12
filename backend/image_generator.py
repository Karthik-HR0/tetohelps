"""Visual guide & image generation (Gemini raster image with automatic SVG diagram fallback)."""

from __future__ import annotations

import base64
import logging
import re
from typing import Any

from google.genai import types

from backend import config

logger = logging.getLogger(__name__)

_SVG_START_RE = re.compile(r"<svg\b[\s\S]*", re.IGNORECASE)
_SVG_RE = re.compile(r"<svg\b[\s\S]*?</svg>", re.IGNORECASE)
_SCRIPT_RE = re.compile(r"<script\b[\s\S]*?</script>", re.IGNORECASE)
_EVENT_ATTR_RE = re.compile(r"\s+on[a-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)", re.IGNORECASE)
_JS_HREF_RE = re.compile(r"(?:href|xlink:href)\s*=\s*[\"']\s*javascript:[^\"']*[\"']", re.IGNORECASE)


def _sanitize_svg(raw_text: str) -> str:
    """Extract and sanitize a self-contained <svg> block (closing truncated tails safely)."""
    text = raw_text or ""
    match = _SVG_RE.search(text)
    if match:
        svg = match.group(0)
    else:
        start_match = _SVG_START_RE.search(text)
        if not start_match:
            return ""
        svg = start_match.group(0)
        # Drop any partial trailing tag if output hit MAX_TOKENS
        last_gt = svg.rfind(">")
        if last_gt == -1:
            return ""
        svg = svg[: last_gt + 1]
        open_g = len(re.findall(r"<g\b[^>]*>", svg, re.IGNORECASE))
        close_g = len(re.findall(r"</g\s*>", svg, re.IGNORECASE))
        if open_g > close_g:
            svg += "</g>" * (open_g - close_g)
        svg += "\n</svg>"
    svg = _SCRIPT_RE.sub("", svg)
    svg = _EVENT_ATTR_RE.sub("", svg)
    svg = _JS_HREF_RE.sub("", svg)
    if "xmlns=" not in svg[:160]:
        svg = svg.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
    return svg.strip()


def _extract_inline_image(response: Any) -> tuple[bytes, str] | None:
    """Extract raw image bytes and MIME type from a Gemini generate_content response."""
    cands = getattr(response, "candidates", None) or []
    for cand in cands:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            inline = getattr(part, "inline_data", None)
            if inline is None:
                continue
            data = getattr(inline, "data", None)
            mime = (getattr(inline, "mime_type", None) or "image/png").strip()
            if isinstance(data, bytes) and data:
                return data, mime
            if isinstance(data, str) and data.strip():
                try:
                    return base64.b64decode(data.strip()), mime
                except Exception:
                    continue
    return None


async def _try_raster_gemini_image(full_prompt: str) -> tuple[bytes, str] | None:
    """Attempt native Gemini image generation if configured model/tier has quota."""
    model = (config.IMAGE_MODEL or "").strip()
    if not model or config.fg_client is None:
        return None
    try:
        resp = await config.generate_with_failover(
            "fg",
            model=model,
            contents=full_prompt,
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"],
            ),
        )
        return _extract_inline_image(resp)
    except Exception as exc:
        logger.info("[IMAGE_GEN] Raster model %s unavailable (%s) -> using SVG guide", model, exc)
        return None


async def _generate_svg_guide(prompt: str, context_md: str = "") -> tuple[bytes, str]:
    """Generate a crisp dark-workbench SVG diagram/guide using the text model."""
    svg_instruction = (
        "You create crystal-clear, dark-mode engineering/visual SVG diagrams to guide a user.\n"
        "RULES:\n"
        "- Output ONLY valid, self-contained <svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 960 540\">...</svg> XML.\n"
        "- Keep it compact and clean (under 140 lines, NO XML comments, NO filters/blur/gradients). Always finish with </svg>.\n"
        "- Do NOT output Markdown fences, prose, explanations, <script>, or external URLs.\n"
        "- Use dark background (#0b1120), panels (#111827, stroke #1e293b), high-contrast labels "
        "(#f8fafc, #22d3ee cyan, #34d399 emerald, #f59e0b amber, #f87171 red).\n"
        "- Include clear boxes, labeled pins/wires/arrows, component values, step numbers, or callouts.\n"
        "- Ensure text never overlaps: font-family=\"ui-sans-serif, system-ui, sans-serif\", font-size 13-22."
    )
    user_content = f"VISUAL REQUEST:\n{prompt.strip()}"
    if context_md.strip():
        user_content += f"\n\nPROJECT CONTEXT (for accurate pins/components):\n{context_md[:2500]}"

    resp = await config.generate_with_failover(
        "fg",
        model=config.LIVE_MODEL,
        contents=user_content,
        config=types.GenerateContentConfig(
            system_instruction=svg_instruction,
            thinking_config=config.build_thinking_config(config.LIVE_MODEL, role="fg"),
            temperature=0.25,
            max_output_tokens=8192,
        ),
    )
    raw = (getattr(resp, "text", None) or "").strip()
    svg = _sanitize_svg(raw)
    if not svg:
        raise RuntimeError("Visual guide generator did not return valid SVG content.")
    return svg.encode("utf-8"), "image/svg+xml"


async def generate_visual_guide(
    prompt: str, *, context_md: str = ""
) -> tuple[bytes, str, str]:
    """Generate a guiding image (native Gemini raster image if available, else SVG diagram)."""
    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        raise ValueError("Image prompt cannot be empty")

    raster_prompt = clean_prompt
    if context_md.strip():
        raster_prompt = f"{clean_prompt}\n\nReference engineering context:\n{context_md[:1200]}"

    raster = await _try_raster_gemini_image(raster_prompt)
    if raster is not None:
        img_bytes, mime = raster
        return img_bytes, mime, "gemini-image"

    svg_bytes, svg_mime = await _generate_svg_guide(clean_prompt, context_md=context_md)
    return svg_bytes, svg_mime, "svg-guide"
