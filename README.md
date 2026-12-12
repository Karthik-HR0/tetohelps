# TetoHelps — PARALLAX Field Co-Pilot

A real-time multimodal engineering workbench co-pilot built with FastAPI, WebSockets, Google Gemini (`google-genai`), local `faster-whisper` STT, neural `edge-tts`, and an interactive PTY terminal.

Pair a mobile phone over LAN (via QR code) as a wireless camera/mic sensor while working on your desktop workbench, inspect screens/schematics, execute commands in an embedded interactive terminal, and automatically compile engineering facts into persistent Markdown project memory.

---

## Features

- **Dual-Device Desktop & Mobile Sensor Sync**
  - Real-time WebSocket rooms (`/ws/{project_id}`) linking a **Desktop Workbench** view and a **Mobile Sensor Mode** HUD via one-scan QR pairing.
  - Supports phone camera frames, desktop webcam frames, Wayland/Hyprland screen/window auto-snip (`grim` + `hyprctl`), and adaptive viewport rotation/fit controls.
- **Voice-First Hands-Free Interaction**
  - Client-side Voice Activity Detection (VAD) with speech-band filtering, noise-floor calibration, pre-roll WAV capture, and echo-safe barge-in protection.
  - Local speech-to-text via `faster-whisper` (`base.en`, `int8` CPU) and neural text-to-speech via `edge-tts` (`en-US-AriaNeural`) with browser `speechSynthesis` fallback.
- **Two-Tier Gemini Architecture & Key Failover**
  - **Foreground Engine** (`gemini-3.5-flash-lite`): low-latency streaming responses with inline control tags (`[[PIN]]`, `[[CHECKPOINT]]`, `[[SET]]`, `[[GEN_IMAGE]]`, `[[SNIP_SCREEN]]`, `[[DEEP_VERIFY]]`).
  - **Verifier Engine**: multi-step reasoning loop with tool declarations for read-only inspection, command proposals, screen capture, runtime settings, and diagram generation.
  - **Background Memory Compiler**: watchdog loop + manual checkpoints that extract non-duplicated facts, pinouts, warnings, and snapshots into Markdown.
  - Automatic `429 RESOURCE_EXHAUSTED` failover from primary FG/BG keys to `GEMINI_KEY_BACKUP`.
- **Interactive PTY Terminal & Safety Guardrails**
  - Live pseudo-terminal (`pty.openpty()`) streaming output, `Ctrl+C` (`SIGINT`), and masked password/sudo stdin prompts directly in the UI.
  - Read-only command allowlist (`run_safe_command`), user-approved command execution (`[Y/n]`), optional auto-approve with destructive command confirmation guard, and native OS terminal routing for TUI/GUI apps.
- **Persistent Markdown Memory & Visual Guides**
  - Atomic per-project Markdown storage (`projects/<project-id>.md`) with Rendered, Raw, and Live Edit views, collapsible sections, snapshot gallery + lightbox, and `.md` import/export.
  - On-demand visual guide generation (`gemini-2.5-flash-image` with sanitized SVG diagram fallback).

---

## Project Structure

```text
.
├── backend/
│   ├── agent_tools.py         # Safe command runner & Gemini tool declarations
│   ├── config.py              # Environment config, Gemini clients & 429 failover
│   ├── foreground_engine.py   # Low-latency streaming multimodal co-pilot
│   ├── image_generator.py     # Visual guide generator (raster + SVG fallback)
│   ├── main.py                # FastAPI server, REST API & WebSocket room hub
│   ├── memory_compiler.py     # Background Markdown fact extraction watchdog
│   ├── memory_store.py        # Atomic Markdown CRUD, snapshots & merger
│   ├── prompts.py             # System & compiler prompt builders
│   ├── pty_manager.py         # Interactive PTY runner with live stdin/SIGINT
│   ├── schemas.py             # Pydantic REST & structured output schemas
│   ├── screen_capture.py      # Hyprland/Wayland auto window & screen capture
│   ├── stt_engine.py          # Local faster-whisper speech-to-text
│   ├── tts_engine.py          # Neural edge-tts speech synthesis
│   └── verifier_engine.py     # Multi-step agentic reasoning & tool loop
├── frontend/
│   ├── index.html             # Desktop Workbench & Mobile Sensor HUD UI
│   ├── app.js                 # WebSocket client, terminal, memory & settings logic
│   └── media.js               # VAD, camera capture, Web Audio & TTS queue
├── scripts/
│   ├── gen_certs.sh           # Self-signed LAN HTTPS certificate generator
│   └── verify_backend.py      # Offline mocked & live integration test suite
├── .env.example               # Environment variable template
├── requirements.txt           # Python dependencies
└── README.md
```

---

## Prerequisites

- **Python** 3.10+ (tested with `uv` / Python 3.14)
- **OpenSSL** (for generating self-signed LAN HTTPS certificates required by mobile browsers for camera/mic access)
- **Google Gemini API Key(s)** from Google AI Studio
- *Optional (Linux/Arch features):*
  - `grim` and `hyprctl` for automatic Wayland/Hyprland screen & window capture
  - `ffmpeg` for non-WAV browser audio transcoding fallback

---

## Setup & Running

### 1. Create a virtual environment and install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

*(Or with `uv`: `uv venv && source .venv/bin/activate && uv pip install -r requirements.txt`)*

### 2. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env` and add your Gemini API key(s):

- **`APP_MODE=dev`**: Uses `GEMINI_KEY_DEV` for both foreground and background inference.
- **`APP_MODE=live`**: Isolates `GEMINI_KEY_LIVE_FG` and `GEMINI_KEY_LIVE_BG`.
- **`GEMINI_KEY_BACKUP`**: Optional failover key (use a separate Google Cloud project for independent quota).

> **Tip:** You can also enter or update API keys directly in the browser via the **API Keys** / **Settings** modal without restarting the server.

### 3. Generate LAN HTTPS certificates (recommended for mobile pairing)

Mobile browsers require HTTPS for WebRTC `getUserMedia` (camera & microphone) over LAN:

```bash
./scripts/gen_certs.sh
```

This creates `certs/cert.pem` and `certs/key.pem` with Subject Alternative Names for `localhost` and your local LAN IP.

### 4. Start the server

**HTTPS (recommended for desktop + phone over LAN):**

```bash
.venv/bin/python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --ssl-keyfile certs/key.pem --ssl-certfile certs/cert.pem
```

**HTTP (local desktop only):**

```bash
.venv/bin/python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

Open `https://127.0.0.1:8000` (or the LAN URL shown in the QR pairing modal on your phone; accept the self-signed certificate warning on first visit).

---

## Verification

Run the offline verification suite (uses a temporary `PROJECTS_DIR` and mocked Gemini responses so your workspace and API quota are untouched):

```bash
.venv/bin/python scripts/verify_backend.py
```

Run against a live running server:

```bash
.venv/bin/python scripts/verify_backend.py --live https://127.0.0.1:8000
```

---

## Key Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `APP_MODE` | `dev` | `dev` (single key) or `live` (separate FG/BG keys) |
| `GEMINI_KEY_DEV` | — | Gemini API key used in `dev` mode |
| `GEMINI_KEY_LIVE_FG` | — | Foreground Gemini key in `live` mode |
| `GEMINI_KEY_LIVE_BG` | — | Background Memory Compiler key in `live` mode |
| `GEMINI_KEY_BACKUP` | — | Failover key triggered on `429 RESOURCE_EXHAUSTED` |
| `LIVE_MODEL` | `gemini-3.5-flash-lite` | Model used for foreground replies & verification |
| `MEMORY_MODEL` | `gemini-3.5-flash-lite` | Model used for background Markdown compilation |
| `IMAGE_MODEL` | `gemini-2.5-flash-image` | Model used for raster visual guides |
| `WHISPER_MODEL` | `base.en` | Local `faster-whisper` model size |
| `PROJECTS_DIR` | `projects` | Directory for workspace `.md` files and pinned assets |
| `AUTO_APPROVE_COMMANDS` | `false` | Auto-run non-destructive commands without prompt |
| `CONFIRM_DESTRUCTIVE_COMMANDS` | `true` | Always ask before destructive commands |
| `AUTO_SCREEN_SNIP` | `true` | Allow automatic screen capture on screen-related queries |
