"""End-to-end verification suite for PARALLAX Field Co-Pilot backend."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import shutil
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import AsyncMock

TEST_ROOT = tempfile.mkdtemp(prefix="parallax_verify_")
TEST_PROJECTS_DIR = os.path.join(TEST_ROOT, "projects")
os.environ["PROJECTS_DIR"] = TEST_PROJECTS_DIR
os.environ["APP_MODE"] = "dev"
os.environ["GEMINI_KEY_DEV"] = "test-dev-key"
os.environ["GEMINI_KEY_BACKUP"] = "test-backup-key"
os.environ["PARALLAX_SKIP_STT_WARMUP"] = "1"
os.environ["PARALLAX_SKIP_VERIFIER"] = "1"

# Ensure backend package is importable when running from repo root or scripts/
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from fastapi.testclient import TestClient  # noqa: E402
from google.genai import types  # noqa: E402

from backend import (  # noqa: E402
    agent_tools,
    config,
    foreground_engine,
    image_generator,
    main,
    memory_compiler,
    memory_store,
    pty_manager,
    verifier_engine,
)
from backend.schemas import ForegroundResponse, MemoryUpdate  # noqa: E402

TINY_JPEG_B64 = base64.b64encode(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9").decode()
TINY_AUDIO_B64 = base64.b64encode(b"webm-audio-bytes").decode()


def _make_fake_client(handler):
    return SimpleNamespace(
        aio=SimpleNamespace(
            models=SimpleNamespace(generate_content=AsyncMock(side_effect=handler))
        )
    )


async def test_failover_and_stale_compiler() -> None:
    # 1. Test 429 failover
    rate_limit_exc = RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")

    async def primary_fail(**kwargs):
        raise rate_limit_exc

    async def backup_ok(**kwargs):
        return SimpleNamespace(
            text=ForegroundResponse(
                reply="Failover succeeded cleanly.",
                trigger_checkpoint=False,
                pin_frame=False,
                pin_label=None,
            ).model_dump_json()
        )

    orig_fg, orig_bg, orig_backup = config.fg_client, config.bg_client, config.backup_client
    try:
        config.fg_client = _make_fake_client(primary_fail)
        config.backup_client = _make_fake_client(backup_ok)
        res = await config.generate_with_failover(
            "fg",
            model=config.LIVE_MODEL,
            contents=["hello"],
            config=types.GenerateContentConfig(),
        )
        parsed = ForegroundResponse.model_validate_json(res.text)
        assert parsed.reply == "Failover succeeded cleanly."
        assert config.fg_client.aio.models.generate_content.await_count == 1
        assert config.backup_client.aio.models.generate_content.await_count == 1

        # 2. Test reset_session invalidates in-flight compile_memory_now
        proj = await memory_store.create_project("Stale Guard Test", "hardware")
        sess = foreground_engine.get_session(proj.id)
        sess.uncompiled_turns.extend(
            [
                {"role": "user", "text": "SDA is GPIO 21"},
                {"role": "assistant", "text": "Got it, SDA on GPIO 21."},
            ]
        )
        sess.dirty = True
        in_flight_started = asyncio.Event()
        allow_finish = asyncio.Event()

        async def slow_bg(**kwargs):
            in_flight_started.set()
            await allow_finish.wait()
            return SimpleNamespace(
                text=MemoryUpdate(
                    has_new_facts=True,
                    components_and_specs=["I2C SDA = GPIO 21"],
                ).model_dump_json()
            )

        config.bg_client = _make_fake_client(slow_bg)
        broadcasts: list[tuple[str, dict]] = []

        async def record_broadcast(pid: str, msg: dict) -> None:
            broadcasts.append((pid, msg))

        task = asyncio.create_task(
            memory_compiler.compile_memory_now(proj.id, record_broadcast)
        )
        await in_flight_started.wait()
        old_gen = sess.generation
        foreground_engine.reset_session(proj.id)
        assert sess.generation == old_gen + 1
        allow_finish.set()
        did_update = await task
        assert did_update is False, "Stale compiler write should be aborted"
        assert not broadcasts, "Stale compiler should not broadcast"
        md_after = await memory_store.read_markdown(proj.id)
        assert "GPIO 21" not in md_after

        # 3. Test smart merger deduplication & custom heading preservation
        imported = await memory_store.import_project(
            "custom-board.md",
            "# Custom Board\n\n## Custom Lab Notes\n- Keep VIN at 5V\n\n```bash\n## not-a-heading\n```\n",
        )
        assert imported.id == "custom-board"
        imported_2 = await memory_store.import_project(
            "custom-board.md",
            "# Custom Board Copy\n\n## Custom Lab Notes\n- Keep VIN at 5V\n",
        )
        assert imported_2.id == "custom-board-2"

        update = MemoryUpdate(
            has_new_facts=True,
            components_and_specs=["Keep VIN at 5V", "ESP32-S3 WROOM-1"],
            completed_steps=["Verified 5V buck regulator output"],
            warnings_and_quirks=["Do not exceed 3.3V on GPIO"],
            next_immediate_step="Flash blink firmware",
        )
        merged = await memory_store.merge_memory_update(imported.id, update)
        assert "## Custom Lab Notes" in merged
        assert "## not-a-heading" in merged
        assert merged.count("Keep VIN at 5V") == 1, "Duplicate bullet should be skipped"
        assert "- ESP32-S3 WROOM-1" in merged
        assert "- [x] Verified 5V buck regulator output" in merged
        assert "- Do not exceed 3.3V on GPIO" in merged
        assert "- Flash blink firmware" in merged

        # 4. Empty markdown rejection
        try:
            await memory_store.write_markdown(imported.id, "   \n  ")
            raise AssertionError("Expected ValueError for empty markdown")
        except ValueError:
            pass

        # 5. Agentic safe-command validator & verifier tool-calling loop
        safe_ok = await agent_tools.run_safe_command("pwd")
        assert safe_ok["ok"] is True and safe_ok["stdout"]
        safe_pipe = await agent_tools.run_safe_command("ls -la | head -n 3")
        assert safe_pipe["ok"] is True and safe_pipe["stdout"]
        safe_blocked = await agent_tools.run_safe_command("ls && whoami")
        assert safe_blocked["ok"] is False and safe_blocked.get("requires_approval") is True
        secret_blocked = await agent_tools.run_safe_command("cat .env")
        assert secret_blocked["ok"] is False

        call_seq = {"n": 0}

        async def fake_verifier_bg(**kwargs):
            call_seq["n"] += 1
            if call_seq["n"] == 1:
                fc = SimpleNamespace(name="run_safe_command", args={"command": "pwd"}, id="call1")
                return SimpleNamespace(
                    text="",
                    candidates=[SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(function_call=fc, text=None)]))],
                )
            return SimpleNamespace(
                text="Verified working directory via pwd.",
                candidates=[SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(function_call=None, text="Verified working directory via pwd.")]))],
            )

        config.bg_client = _make_fake_client(fake_verifier_bg)
        v_events: list[tuple[str, dict]] = []

        async def rec_v(pid: str, msg: dict) -> None:
            v_events.append((pid, msg))

        v_ok = await verifier_engine.run_deep_verification(
            imported.id,
            user_text="Check current directory",
            tier1_reply="Checking now.",
            broadcast_fn=rec_v,
        )
        assert v_ok is True
        assert any(m["type"] == "tool_event" and m["tool"] == "run_safe_command" for _, m in v_events)
        assert any(m["type"] == "reply" and m["source_role"] == "verifier" for _, m in v_events)

        # 6. Auto-escalation of mutating pacman command + guaranteed spoken narration on failure
        esc_seq = {"n": 0}

        async def fake_escalate_bg(**kwargs):
            esc_seq["n"] += 1
            if esc_seq["n"] == 1:
                fc = SimpleNamespace(name="run_safe_command", args={"command": "pacman -S fake-pkg"}, id="c2")
                return SimpleNamespace(
                    text="",
                    candidates=[SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(function_call=fc, text=None)]))],
                )
            return SimpleNamespace(
                text="Approval requested in Terminal.",
                candidates=[SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(function_call=None, text="Approval requested in Terminal.")]))],
            )

        config.bg_client = _make_fake_client(fake_escalate_bg)
        esc_events: list[tuple[str, dict]] = []

        async def rec_esc(pid: str, msg: dict) -> None:
            esc_events.append((pid, msg))

        prev_auto_step6 = config.AUTO_APPROVE_COMMANDS
        config.AUTO_APPROVE_COMMANDS = False
        try:
            await verifier_engine.run_deep_verification(
                imported.id,
                user_text="Install fake-pkg",
                tier1_reply="Checking.",
                broadcast_fn=rec_esc,
            )
        finally:
            config.AUTO_APPROVE_COMMANDS = prev_auto_step6
        approval_msgs = [m for _, m in esc_events if m["type"] == "command_approval"]
        assert len(approval_msgs) == 1

        # Execute failing command and verify spoken verifier failure reply is broadcast even if FG is None
        config.fg_client = None
        fail_events: list[tuple[str, dict]] = []

        async def rec_fail(pid: str, msg: dict) -> None:
            fail_events.append((pid, msg))

        verifier_engine.pending_commands["fail1"] = {
            "project_id": imported.id,
            "command": "false",
            "reason": "test failure",
        }
        await verifier_engine.execute_approved_command(imported.id, "fail1", True, rec_fail)
        assert any(m["type"] == "command_result" and not m["ok"] for _, m in fail_events)
        assert any(m["type"] == "reply" and "failed" in m["text"].lower() for _, m in fail_events)

        # 7. Interactive PTY password-prompt detection, stdin write, and reasoning loop continuation
        pty_events: list[dict] = []

        async def rec_pty(pid: str, msg: dict) -> None:
            pty_events.append(msg)
            if msg.get("type") == "pty_output" and msg.get("is_password_prompt"):
                await pty_manager.pty_manager.write_stdin(pid, "secret123")

        pty_res = await pty_manager.pty_manager.run_command(
            imported.id,
            "pty-pw-test",
            "printf 'Password: '; read -r pw; echo got:$pw",
            rec_pty,
        )
        assert pty_res["ok"] is True
        assert "got:secret123" in pty_res["output"]
        assert any(m.get("type") == "pty_output" and m.get("is_password_prompt") for m in pty_events)

        # Reasoning continuation after approved command completes
        cmd_id = approval_msgs[0]["id"]
        cont_events: list[dict] = []

        async def rec_cont(pid: str, msg: dict) -> None:
            cont_events.append(msg)

        async def fake_cont_bg(**kwargs):
            return SimpleNamespace(
                text="Confirmed output after approved run.",
                candidates=[SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(function_call=None, text="Confirmed output after approved run.")]))],
            )

        config.bg_client = _make_fake_client(fake_cont_bg)
        verifier_engine.pending_commands[cmd_id]["command"] = "echo INSTALL_OK"
        await verifier_engine.execute_approved_command(imported.id, cmd_id, True, rec_cont)
        assert any(m.get("type") == "reply" and "Confirmed output" in m.get("text", "") for m in cont_events)

        # 8. Smart TUI routing classification & voice/text approval intent parsing
        assert agent_tools.classify_terminal_target("cmatrix") == "system"
        assert agent_tools.classify_terminal_target("htop", "web") == "system"
        assert agent_tools.classify_terminal_target("sudo pacman -S fastfetch") == "web"
        assert agent_tools.classify_terminal_target("echo ok", "system") == "system"
        assert verifier_engine.parse_approval_intent("approve") is True
        assert verifier_engine.parse_approval_intent("Yes, go ahead!") is True
        assert verifier_engine.parse_approval_intent("n") is False
        assert verifier_engine.parse_approval_intent("reject") is False
        assert verifier_engine.parse_approval_intent("tell me about gpio") is None

        async def fake_tui_bg(**kwargs):
            fc = SimpleNamespace(
                name="propose_shell_command",
                args={"command": "cmatrix", "reason": "Matrix effect", "target": "web"},
                id="c_tui",
            )
            return SimpleNamespace(
                text="",
                candidates=[SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(function_call=fc, text=None)]))],
            )

        config.bg_client = _make_fake_client(fake_tui_bg)
        tui_events: list[dict] = []

        async def rec_tui(pid: str, msg: dict) -> None:
            tui_events.append(msg)

        prev_auto_tui = config.AUTO_APPROVE_COMMANDS
        config.AUTO_APPROVE_COMMANDS = False
        try:
            await verifier_engine.run_deep_verification(
                imported.id,
                user_text="run cmatrix",
                tier1_reply="Checking.",
                broadcast_fn=rec_tui,
            )
        finally:
            config.AUTO_APPROVE_COMMANDS = prev_auto_tui
        tui_approvals = [m for m in tui_events if m.get("type") == "command_approval"]
        assert len(tui_approvals) == 1
        assert tui_approvals[0].get("terminal_target") == "system"
        verifier_engine.pending_commands.pop(tui_approvals[0]["id"], None)

        # 9. Auto-approve bypasses confirmation for normal commands, keeps guard for destructive ops
        orig_auto = config.AUTO_APPROVE_COMMANDS
        orig_destr = config.CONFIRM_DESTRUCTIVE_COMMANDS
        try:
            config.configure_preferences(
                auto_approve_commands=True,
                confirm_destructive_commands=True,
                persist_env=False,
            )
            auto_seq = {"n": 0}

            async def fake_auto_bg(**kwargs):
                auto_seq["n"] += 1
                if auto_seq["n"] == 1:
                    fc = SimpleNamespace(
                        name="propose_shell_command",
                        args={"command": "echo AUTO_APPROVED_OK", "reason": "Verify auto-approve"},
                        id="c_auto",
                    )
                    return SimpleNamespace(
                        text="",
                        candidates=[SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(function_call=fc, text=None)]))],
                    )
                return SimpleNamespace(
                    text="Auto-ran echo command cleanly.",
                    candidates=[SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(function_call=None, text="Auto-ran echo command cleanly.")]))],
                )

            config.bg_client = _make_fake_client(fake_auto_bg)
            auto_events: list[dict] = []

            async def rec_auto(pid: str, msg: dict) -> None:
                auto_events.append(msg)

            await verifier_engine.run_deep_verification(
                imported.id,
                user_text="Run echo check",
                tier1_reply="Checking.",
                broadcast_fn=rec_auto,
            )
            assert not any(m.get("type") == "command_approval" for m in auto_events)
            assert any(
                m.get("type") == "command_result"
                and m.get("auto_approved") is True
                and "AUTO_APPROVED_OK" in m.get("output", "")
                for m in auto_events
            )
            assert agent_tools.is_destructive_command("rm -rf /tmp/something") is True
            assert verifier_engine._should_auto_approve("rm -rf /tmp/something") is False
            assert verifier_engine._should_auto_approve("sudo pacman -S fastfetch") is True
        finally:
            config.configure_preferences(
                auto_approve_commands=orig_auto,
                confirm_destructive_commands=orig_destr,
                persist_env=False,
            )

        # 9. Directive parser & BTW note mid-verifier injection
        assert foreground_engine.parse_utterance_directive("stop") == ("interrupt", "")
        assert foreground_engine.parse_utterance_directive("Hold on.") == ("interrupt", "")
        assert foreground_engine.parse_utterance_directive("wait a second") == ("interrupt", "")
        assert foreground_engine.parse_utterance_directive("hold on, check GPIO 4") == ("interrupt", "check GPIO 4")
        assert foreground_engine.parse_utterance_directive("stop the server") == ("normal", "stop the server")
        assert foreground_engine.parse_utterance_directive("wait for 5 seconds") == ("normal", "wait for 5 seconds")
        assert foreground_engine.parse_utterance_directive("hold on to that wire") == ("normal", "hold on to that wire")
        assert foreground_engine.parse_utterance_directive("btw I am on Arch Linux") == ("btw", "I am on Arch Linux")
        assert foreground_engine.parse_utterance_directive("By the way, baud is 115200") == ("btw", "baud is 115200")
        assert foreground_engine.parse_utterance_directive("using ESP32 btw") == ("btw", "using ESP32")

        btw_prompts: list[str] = []

        async def fake_btw_bg(**kwargs):
            joined = " ".join(str(c) for c in kwargs.get("contents", []))
            btw_prompts.append(joined)
            if len(btw_prompts) == 1:
                foreground_engine.record_btw_note(imported.id, "baud rate is 115200")
            return SimpleNamespace(
                text="Checked with your baud rate.",
                candidates=[SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(function_call=None, text="Checked with your baud rate.")]))],
            )

        config.bg_client = _make_fake_client(fake_btw_bg)
        btw_events: list[tuple[str, dict]] = []

        async def rec_btw(pid: str, msg: dict) -> None:
            btw_events.append((pid, msg))

        ok_btw = await verifier_engine.run_deep_verification(
            imported.id,
            user_text="Check serial settings",
            tier1_reply="Checking serial.",
            broadcast_fn=rec_btw,
        )
        assert ok_btw is True
        assert len(btw_prompts) == 2
        assert "baud rate is 115200" in btw_prompts[1]

        # 10. Visual guide image generation (raster + 429 SVG fallback + sanitization + GEN_IMAGE tag)
        dirty_svg = 'here <svg onload="alert(1)"><script>bad()</script><rect width="10" height="10"/></svg> done'
        clean_svg = image_generator._sanitize_svg(dirty_svg)
        assert "<script" not in clean_svg and "onload=" not in clean_svg
        assert clean_svg.startswith("<svg") and "xmlns=" in clean_svg

        tag_parsed = foreground_engine._parse_stream_control_tags(
            "Wiring guide. [[GEN_IMAGE: ESP32 GPIO 4 to LED with 220 ohm resistor]]"
        )
        assert tag_parsed.reply == "Wiring guide."
        assert tag_parsed.gen_image_prompt == "ESP32 GPIO 4 to LED with 220 ohm resistor"

        async def fake_img_raster(**kwargs):
            model_name = kwargs.get("model", "")
            if model_name == config.IMAGE_MODEL:
                part = SimpleNamespace(inline_data=SimpleNamespace(data=b"PNGDATA", mime_type="image/png"))
                return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))])
            return SimpleNamespace(text='<svg viewBox="0 0 100 100"><circle cx="50" cy="50" r="20"/></svg>')

        config.fg_client = _make_fake_client(fake_img_raster)
        img_bytes, img_mime, img_kind = await image_generator.generate_visual_guide("LED circuit")
        assert img_bytes == b"PNGDATA" and img_mime == "image/png" and img_kind == "gemini-image"

        async def fake_img_fallback(**kwargs):
            model_name = kwargs.get("model", "")
            if model_name == config.IMAGE_MODEL:
                raise RuntimeError("429 RESOURCE_EXHAUSTED: limit: 0")
            return SimpleNamespace(text='<svg viewBox="0 0 960 540"><rect width="960" height="540"/></svg>')

        config.fg_client = _make_fake_client(fake_img_fallback)
        svg_bytes, svg_mime, svg_kind = await image_generator.generate_visual_guide("ESP32 pinout")
        assert svg_mime == "image/svg+xml" and svg_kind == "svg-guide" and b"<svg" in svg_bytes

        # 11. Command cancel emits command_result without spoken "Cancelled that command." chatter
        cancel_events: list[dict] = []

        async def rec_cancel(pid: str, msg: dict) -> None:
            cancel_events.append(msg)

        verifier_engine.pending_commands["can1"] = {
            "project_id": imported.id,
            "command": "echo hi",
            "reason": "test",
        }
        await verifier_engine.execute_approved_command(imported.id, "can1", False, rec_cancel)
        assert any(m["type"] == "command_result" and not m["approved"] for m in cancel_events)
        assert not any(m["type"] == "reply" for m in cancel_events)

        # 12. Voice SET / CLEAR_WARNINGS tags, TTS echo detection, and runtime settings updates
        set_parsed = foreground_engine._parse_stream_control_tags(
            "Updated. [[SET: tts_enabled=false, tts_rate=1.25, tts_voice_preset=natural, auto_approve_commands=true]] [[CLEAR_WARNINGS]]"
        )
        assert set_parsed.clear_warnings is True
        assert set_parsed.settings_updates == {
            "tts_enabled": False,
            "tts_rate": 1.25,
            "tts_voice_preset": "natural",
            "auto_approve_commands": True,
        }

        foreground_engine.record_assistant_followup(imported.id, "Connect the LED cathode to ground through a resistor.")
        assert foreground_engine.is_likely_tts_echo(imported.id, "cathode to ground") is True
        assert foreground_engine.is_likely_tts_echo(imported.id, "hold on") is False
        assert foreground_engine.is_likely_tts_echo(
            imported.id, "streaming sentence", extra_text="This is a streaming sentence test"
        ) is True

        set_events: list[dict] = []

        async def rec_set(pid: str, msg: dict) -> None:
            set_events.append(msg)

        prev_auto_s = config.AUTO_APPROVE_COMMANDS
        try:
            res_set = await verifier_engine.apply_runtime_settings(
                imported.id,
                {"tts_voice_preset": "natural", "tts_rate": 1.3, "auto_approve_commands": True},
                rec_set,
                persist_env=False,
            )
            assert res_set["ok"] is True
            assert res_set["client"]["tts_voice_preset"] == "natural"
            assert res_set["backend"]["auto_approve_commands"] is True
            assert any(m["type"] == "settings_updated" for m in set_events)
        finally:
            config.configure_preferences(auto_approve_commands=prev_auto_s, persist_env=False)
    finally:
        config.fg_client, config.bg_client, config.backup_client = orig_fg, orig_bg, orig_backup


def test_rest_and_websocket_flow() -> None:
    shutil.rmtree(TEST_PROJECTS_DIR, ignore_errors=True)
    os.makedirs(os.path.join(TEST_PROJECTS_DIR, "assets"), exist_ok=True)
    foreground_engine.project_sessions.clear()
    orig_fg, orig_bg = config.fg_client, config.bg_client

    async def fake_fg(**kwargs):
        contents_str = " ".join(str(c) for c in kwargs.get("contents", []))
        if "resume briefing" in contents_str.lower():
            return SimpleNamespace(
                text=ForegroundResponse(
                    reply="Project ready. Next step is checking GPIO 21.",
                    trigger_checkpoint=False,
                    pin_frame=False,
                ).model_dump_json()
            )
        if "pin this" in contents_str.lower():
            return SimpleNamespace(
                text=ForegroundResponse(
                    reply="Pinned the current board photo to memory.",
                    trigger_checkpoint=True,
                    pin_frame=True,
                    pin_label="Verified breadboard layout",
                ).model_dump_json()
            )
        return SimpleNamespace(
            text=ForegroundResponse(
                reply="Connect SDA to GPIO 21 and SCL to GPIO 22.",
                trigger_checkpoint=False,
                pin_frame=False,
            ).model_dump_json()
        )

    async def fake_bg(**kwargs):
        return SimpleNamespace(
            text=MemoryUpdate(
                has_new_facts=True,
                components_and_specs=["SDA -> GPIO 21, SCL -> GPIO 22"],
                next_immediate_step="Test I2C scan",
            ).model_dump_json()
        )

    config.fg_client = _make_fake_client(fake_fg)
    config.bg_client = _make_fake_client(fake_bg)

    try:
        with TestClient(main.app) as client:
            # Health & network info
            r = client.get("/api/health")
            assert r.status_code == 200
            h = r.json()
            assert h["status"] == "ok"
            assert h["failover_enabled"] is True

            # Runtime API key configuration endpoints (in-memory & temp .env persistence)
            r_ks = client.get("/api/settings/api-keys")
            assert r_ks.status_code == 200
            assert r_ks.json()["fg_configured"] is True

            r_ks_bad = client.post(
                "/api/settings/api-keys",
                json={"api_key": "   ", "persist_env": False},
            )
            assert r_ks_bad.status_code == 400

            r_ks_set = client.post(
                "/api/settings/api-keys",
                json={
                    "mode": "live",
                    "fg_key": "runtime-fg",
                    "bg_key": "runtime-bg",
                    "backup_key": "runtime-backup",
                    "persist_env": False,
                },
            )
            assert r_ks_set.status_code == 200
            ks_data = r_ks_set.json()
            assert ks_data["mode"] == "live"
            assert ks_data["fg_configured"] is True
            assert ks_data["bg_configured"] is True
            assert ks_data["backup_configured"] is True
            assert "runtime-fg" not in json.dumps(ks_data)

            # Re-restore mocked clients for subsequent WS/REST inference tests
            config.fg_client = _make_fake_client(fake_fg)
            config.bg_client = _make_fake_client(fake_bg)

            r_pref_get = client.get("/api/settings/preferences")
            assert r_pref_get.status_code == 200
            assert "auto_approve_commands" in r_pref_get.json()

            r_pref_set = client.post(
                "/api/settings/preferences",
                json={"auto_approve_commands": True, "auto_screen_snip": False, "persist_env": False},
            )
            assert r_pref_set.status_code == 200
            assert r_pref_set.json()["auto_approve_commands"] is True
            assert r_pref_set.json()["auto_screen_snip"] is False
            config.configure_preferences(auto_approve_commands=False, auto_screen_snip=True, persist_env=False)

            temp_env = os.path.join(TEST_ROOT, ".env")
            persisted = config.configure_api_keys(
                api_key="persisted-dev-key",
                mode="dev",
                persist_env=True,
                env_path=temp_env,
            )
            assert persisted["fg_configured"] is True
            assert os.path.exists(temp_env)
            with open(temp_env, "r", encoding="utf-8") as ef:
                env_text = ef.read()
            assert "GEMINI_KEY_DEV='persisted-dev-key'" in env_text or "GEMINI_KEY_DEV=persisted-dev-key" in env_text
            config.fg_client = _make_fake_client(fake_fg)
            config.bg_client = _make_fake_client(fake_bg)

            r = client.get("/api/network-info")
            assert r.status_code == 200
            net = r.json()
            assert "lan_ip" in net and "base_url" in net

            # List auto-creates default-workspace
            r = client.get("/api/projects")
            assert r.status_code == 200
            projects = r.json()
            assert any(p["id"] == "default-workspace" for p in projects)

            # Create hardware + general projects
            r = client.post(
                "/api/projects",
                json={"name": "ESP32 Sensor Node", "template": "hardware"},
            )
            assert r.status_code == 200
            proj = r.json()
            assert proj["id"] == "esp32-sensor-node"
            assert "## Components & Pinouts" in proj["markdown"]

            r_gen = client.post(
                "/api/projects",
                json={"name": "General Notes", "template": "general"},
            )
            assert r_gen.status_code == 200
            assert "## Key Facts & Specs" in r_gen.json()["markdown"]

            # Path traversal rejections
            r_bad = client.get("/api/projects/..%2Fetc%2Fpasswd")
            assert r_bad.status_code in (400, 404)
            r_bad2 = client.put(
                "/api/projects/Bad_ID!",
                json={"markdown": "# Invalid"},
            )
            assert r_bad2.status_code == 400

            # Pin frame via REST & fetch static asset
            r_pin = client.post(
                f"/api/projects/{proj['id']}/pin-frame",
                json={
                    "frame_b64": f"data:image/jpeg;base64,{TINY_JPEG_B64}",
                    "label": "Initial wiring",
                },
            )
            assert r_pin.status_code == 200
            pin_data = r_pin.json()
            snap_url = pin_data["snapshot_url"]
            assert snap_url.startswith(f"/project-assets/{proj['id']}/frame-")
            assert snap_url in pin_data["markdown"]

            r_img = client.get(snap_url)
            assert r_img.status_code == 200
            assert r_img.content.startswith(b"\xff\xd8\xff")

            # Rapid second pin must not collide and MUST appear above the first pin (newest on top)
            r_pin2 = client.post(
                f"/api/projects/{proj['id']}/pin-frame",
                json={"frame_b64": TINY_JPEG_B64, "label": "Second wiring"},
            )
            assert r_pin2.status_code == 200
            snap_url2 = r_pin2.json()["snapshot_url"]
            md_after_pin2 = r_pin2.json()["markdown"]
            assert snap_url2 != snap_url
            assert md_after_pin2.index(snap_url2) < md_after_pin2.index(snap_url)

            # WebSocket invalid project closes with 1008
            with client.websocket_connect("/ws/nonexistent-project?role=sensor") as bad_ws:
                try:
                    bad_ws.receive_json()
                    raise AssertionError("Expected close 1008")
                except Exception as exc:
                    assert getattr(exc, "code", 1008) == 1008

            # Multi-device WebSocket room test
            with (
                client.websocket_connect(f"/ws/{proj['id']}?role=sensor") as ws_sensor,
                client.websocket_connect(f"/ws/{proj['id']}?role=desktop") as ws_desktop,
            ):
                s_init = ws_sensor.receive_json()
                assert s_init["type"] == "memory_updated" and s_init["reason"] == "init"
                s_pres1 = ws_sensor.receive_json()
                assert s_pres1 == {"type": "presence", "sensors": 1, "desktops": 0}

                d_init = ws_desktop.receive_json()
                assert d_init["type"] == "memory_updated" and d_init["reason"] == "init"
                d_pres2 = ws_desktop.receive_json()
                assert d_pres2 == {"type": "presence", "sensors": 1, "desktops": 1}
                s_pres2 = ws_sensor.receive_json()
                assert s_pres2 == {"type": "presence", "sensors": 1, "desktops": 1}

                # Frame sync from sensor -> desktop only
                ws_sensor.send_json(
                    {
                        "type": "frame",
                        "frame_b64": f"data:image/jpeg;base64,{TINY_JPEG_B64}",
                    }
                )
                d_sync = ws_desktop.receive_json()
                assert d_sync["type"] == "frame_sync"
                assert d_sync["frame_b64"] == TINY_JPEG_B64
                assert d_sync["source"] == "sensor"

                # Query with voice pin + checkpoint trigger
                ws_sensor.send_json(
                    {"type": "query", "text": "Please pin this wiring now"}
                )
                seen_types = []
                for _ in range(5):
                    msg = ws_desktop.receive_json()
                    seen_types.append((msg["type"], msg.get("state") or msg.get("reason")))
                    if msg["type"] == "status" and msg["state"] == "idle":
                        break
                assert ("status", "thinking") in seen_types
                assert any(t[0] == "reply" for t in seen_types)
                assert ("memory_updated", "voice_pin") in seen_types
                assert ("status", "idle") in seen_types

                # Drain sensor messages up to idle
                while True:
                    m = ws_sensor.receive_json()
                    if m["type"] == "status" and m["state"] == "idle":
                        break
                # Drain any compiler broadcast if triggered async
                # Audio query
                ws_sensor.send_json(
                    {
                        "type": "audio_query",
                        "audio_b64": TINY_AUDIO_B64,
                        "mime_type": "audio/webm",
                    }
                )
                audio_reply_seen = False
                while True:
                    m = ws_desktop.receive_json()
                    if m["type"] == "reply" and m["user_text"] == "[Voice query]":
                        audio_reply_seen = True
                    if m["type"] == "status" and m["state"] == "idle":
                        break
                assert audio_reply_seen

                # Drain sensor
                while True:
                    m = ws_sensor.receive_json()
                    if m["type"] == "status" and m["state"] == "idle":
                        break

                # Resume briefing
                ws_desktop.send_json({"type": "resume_briefing"})
                briefing_seen = False
                while True:
                    m = ws_desktop.receive_json()
                    if m["type"] == "reply" and m["source_role"] == "system":
                        briefing_seen = True
                    if m["type"] == "status" and m["state"] == "idle":
                        break
                assert briefing_seen

                # Drain sensor up to idle after resume_briefing
                while True:
                    m = ws_sensor.receive_json()
                    if m["type"] == "status" and m["state"] == "idle":
                        break

                # set_role toggle
                ws_desktop.send_json({"type": "set_role", "role": "sensor"})
                pres_toggle = ws_desktop.receive_json()
                assert pres_toggle == {"type": "presence", "sensors": 2, "desktops": 0}
                # Drain sensor's copy of presence toggle
                assert ws_sensor.receive_json() == {"type": "presence", "sensors": 2, "desktops": 0}

                # Restore desktop role for WebRTC/binary/streaming tests
                ws_desktop.send_json({"type": "set_role", "role": "desktop"})
                assert ws_desktop.receive_json() == {"type": "presence", "sensors": 1, "desktops": 1}
                assert ws_sensor.receive_json() == {"type": "presence", "sensors": 1, "desktops": 1}

                # Per-role frame isolation: desktop webcam must NOT overwrite sensor frame
                sensor_b64 = base64.b64encode(b"SENSOR_FRAME").decode()
                desktop_b64 = base64.b64encode(b"DESKTOP_FRAME").decode()
                foreground_engine.update_latest_frame(proj["id"], sensor_b64, source_role="sensor")
                foreground_engine.update_latest_frame(proj["id"], desktop_b64, source_role="desktop")
                assert foreground_engine.get_frame_for_source(proj["id"]) == sensor_b64
                assert foreground_engine.get_frame_for_source(proj["id"], "desktop") == desktop_b64

                # Binary JPEG frame relay
                ws_sensor.send_bytes(b"\xff\xd8\xff\xd9")
                assert ws_desktop.receive_bytes() == b"\xff\xd8\xff\xd9"

                # WebRTC signaling relay
                ws_desktop.send_json({"type": "rtc_request"})
                rtc_req = ws_sensor.receive_json()
                assert rtc_req["type"] == "rtc_request" and rtc_req["from_role"] == "desktop"
                ws_sensor.send_json({"type": "rtc_offer", "sdp": {"type": "offer", "sdp": "v=0"}})
                rtc_off = ws_desktop.receive_json()
                assert rtc_off["type"] == "rtc_offer" and rtc_off["from_role"] == "sensor"

                # Streaming reply_chunk + trailing [[PIN:]] / [[CHECKPOINT]] tag parsing
                async def fake_stream(**kwargs):
                    async def _gen():
                        for part in ("Connect SDA to GPIO 21. ", "Voltage is 3.3V.\n[[PIN: I2C wiring]] [[CHECKPOINT]]"):
                            yield SimpleNamespace(text=part)
                    return _gen()

                config.fg_client = SimpleNamespace(
                    aio=SimpleNamespace(
                        models=SimpleNamespace(
                            generate_content=AsyncMock(side_effect=fake_fg),
                            generate_content_stream=AsyncMock(side_effect=fake_stream),
                        )
                    )
                )
                ws_sensor.send_json({"type": "query", "text": "Stream test"})
                stream_chunks = []
                stream_final = None
                while True:
                    m = ws_desktop.receive_json()
                    if m["type"] == "reply_chunk":
                        stream_chunks.append(m["text"])
                    elif m["type"] == "reply":
                        stream_final = m
                    elif m["type"] == "status" and m["state"] == "idle":
                        break
                assert len(stream_chunks) == 2
                assert stream_final is not None and stream_final.get("streamed") is True
                assert "[[" not in stream_final["text"]
                # Drain sensor up to idle
                while True:
                    m = ws_sensor.receive_json()
                    if m["type"] == "status" and m["state"] == "idle":
                        break

                # Local STT fast-path on audio_query (ok + no_speech suppression)
                orig_transcribe = main.stt_engine.transcribe_audio_detailed
                main.stt_engine.transcribe_audio_detailed = AsyncMock(
                    return_value=("Check GPIO 21 voltage", "ok")
                )
                try:
                    ws_sensor.send_json(
                        {
                            "type": "audio_query",
                            "audio_b64": TINY_AUDIO_B64,
                            "mime_type": "audio/webm",
                        }
                    )
                    stt_reply = None
                    while True:
                        m = ws_desktop.receive_json()
                        if m["type"] == "reply":
                            stt_reply = m
                        if m["type"] == "status" and m["state"] == "idle":
                            break
                    assert stt_reply is not None
                    assert stt_reply["user_text"] == "Check GPIO 21 voltage"
                    while True:
                        m = ws_sensor.receive_json()
                        if m["type"] == "status" and m["state"] == "idle":
                            break

                    # When STT detects silence/no speech with vad=True, Gemini must NOT be called
                    main.stt_engine.transcribe_audio_detailed = AsyncMock(
                        return_value=(None, "no_speech")
                    )
                    ws_sensor.send_json(
                        {
                            "type": "audio_query",
                            "audio_b64": TINY_AUDIO_B64,
                            "mime_type": "audio/wav",
                            "vad": True,
                        }
                    )
                    # Allow the async WS turn task to invoke the mocked STT before restoring
                    import time
                    time.sleep(0.05)
                finally:
                    main.stt_engine.transcribe_audio_detailed = orig_transcribe

                # Non-blocking BTW while processing + instant Interrupt ("hold on" / "stop")
                slow_gate = asyncio.Event()

                async def fake_slow_fg(**kwargs):
                    prompt_tail = str((kwargs.get("contents") or [""])[-1]).lower()
                    if "slow task" in prompt_tail:
                        await asyncio.sleep(0.35)
                        return SimpleNamespace(
                            text=ForegroundResponse(
                                reply="Finished slow task.",
                                trigger_checkpoint=False,
                                pin_frame=False,
                            ).model_dump_json()
                        )
                    return SimpleNamespace(
                        text=ForegroundResponse(
                            reply="Fast pivot reply.",
                            trigger_checkpoint=False,
                            pin_frame=False,
                        ).model_dump_json()
                    )

                config.fg_client = _make_fake_client(fake_slow_fg)
                ws_sensor.send_json({"type": "query", "text": "Run slow task one"})
                # Wait for status=thinking
                while True:
                    m = ws_sensor.receive_json()
                    if m["type"] == "status" and m["state"] == "thinking":
                        break
                # Send BTW while thinking -> must NOT interrupt; slow task completes
                ws_sensor.send_json({"type": "query", "text": "btw baud rate is 115200"})
                btw_ack = None
                slow_done = None
                while True:
                    m = ws_sensor.receive_json()
                    if m["type"] == "btw_noted":
                        btw_ack = m
                    elif m["type"] == "reply" and m["text"] == "Finished slow task.":
                        slow_done = m
                    elif m["type"] == "status" and m["state"] == "idle" and slow_done is not None:
                        break
                assert btw_ack is not None and btw_ack["still_processing"] is True
                assert slow_done is not None

                # Now start another slow task and interrupt it with "hold on"
                ws_sensor.send_json({"type": "query", "text": "Run slow task two"})
                while True:
                    m = ws_sensor.receive_json()
                    if m["type"] == "status" and m["state"] == "thinking":
                        break
                ws_sensor.send_json({"type": "query", "text": "hold on"})
                interrupted_msg = None
                listening_msg = None
                while True:
                    m = ws_sensor.receive_json()
                    if m["type"] == "interrupted":
                        interrupted_msg = m
                    elif m["type"] == "status" and m["state"] == "listening":
                        listening_msg = m
                    if interrupted_msg and listening_msg:
                        break
                assert interrupted_msg is not None

                # Interrupt + immediate pivot ("stop, check pin 5")
                ws_sensor.send_json({"type": "query", "text": "Run slow task three"})
                while True:
                    m = ws_sensor.receive_json()
                    if m["type"] == "status" and m["state"] == "thinking":
                        break
                ws_sensor.send_json({"type": "query", "text": "stop, check pin 5"})
                got_int = False
                got_pivot = False
                while True:
                    m = ws_sensor.receive_json()
                    if m["type"] == "interrupted":
                        got_int = True
                    elif m["type"] == "reply" and m["text"] == "Fast pivot reply.":
                        got_pivot = True
                    elif m["type"] == "status" and m["state"] == "idle" and got_pivot:
                        break
                assert got_int and got_pivot

                # Phone tilt / sensor_orientation relay to desktop + session caching
                ws_sensor.send_json(
                    {
                        "type": "sensor_orientation",
                        "orientation": "portrait",
                        "angle": 90,
                        "width": 720,
                        "height": 1280,
                    }
                )
                while True:
                    m = ws_desktop.receive_json()
                    if m.get("type") == "sensor_orientation":
                        assert m["orientation"] == "portrait"
                        assert m["width"] == 720 and m["height"] == 1280
                        break

            # Diagnostics endpoint check
            r_diag = client.get("/api/diagnostics")
            assert r_diag.status_code == 200
            assert "stt" in r_diag.json() and "rooms" in r_diag.json()

            # Identity check: prompts introduce assistant as Teto, not PARALLAX
            from backend import prompts as _prompts
            fg_sys = _prompts.build_foreground_system_prompt("# Project")
            fg_stream = _prompts.build_foreground_stream_system_prompt("# Project")
            assert "Your name is Teto" in fg_sys and "Your name is Teto" in fg_stream
            assert "Teto Verifier" in _prompts.VERIFIER_SYSTEM_PROMPT

            # Neural TTS endpoint check (mocked edge-tts synthesis)
            orig_tts = main.tts_engine.synthesize_tts_mp3
            main.tts_engine.synthesize_tts_mp3 = AsyncMock(return_value=b"ID3FAKE_MP3")
            try:
                r_tts = client.post(
                    "/api/tts",
                    json={"text": "Ready at the workbench.", "preset": "natural", "rate": 1.1},
                )
                assert r_tts.status_code == 200
                assert r_tts.headers["content-type"].startswith("audio/mpeg")
                assert r_tts.content == b"ID3FAKE_MP3"
            finally:
                main.tts_engine.synthesize_tts_mp3 = orig_tts

            # Generate visual guide endpoint + pin-asset endpoint
            async def fake_gen_svg(**kwargs):
                if kwargs.get("model") == config.IMAGE_MODEL:
                    raise RuntimeError("429 RESOURCE_EXHAUSTED")
                return SimpleNamespace(text='<svg viewBox="0 0 640 360"><rect width="640" height="360"/></svg>')

            config.fg_client = _make_fake_client(fake_gen_svg)
            r_gen = client.post(
                f"/api/projects/{proj['id']}/generate-image",
                json={"prompt": "ESP32 LED wiring", "title": "LED Diagram", "pin_to_memory": False},
            )
            assert r_gen.status_code == 200
            gen_data = r_gen.json()
            assert gen_data["generator"] == "svg-guide"
            assert gen_data["url"].startswith(f"/project-assets/{proj['id']}/gen-")
            r_asset = client.get(gen_data["url"])
            assert r_asset.status_code == 200 and "<svg" in r_asset.text

            r_pin_asset = client.post(
                f"/api/projects/{proj['id']}/pin-asset",
                json={"url": gen_data["url"], "label": "LED Diagram"},
            )
            assert r_pin_asset.status_code == 200
            assert gen_data["url"] in r_pin_asset.json()["markdown"]

            # Manual edit broadcast & checkpoint & clear-warnings & reset
            r_put = client.put(
                f"/api/projects/{proj['id']}",
                json={"markdown": proj["markdown"] + "\n## Warnings & Quirks\n- Voltage spike warning\n"},
            )
            assert r_put.status_code == 200
            assert "Voltage spike warning" in r_put.json()["markdown"]

            r_clr = client.post(f"/api/projects/{proj['id']}/clear-warnings")
            assert r_clr.status_code == 200
            assert "Voltage spike warning" not in r_clr.json()["markdown"]
            assert "- (None recorded yet)" in r_clr.json()["markdown"]

            r_ckpt = client.post(f"/api/projects/{proj['id']}/checkpoint")
            assert r_ckpt.status_code == 200
            assert "updated" in r_ckpt.json()

            r_rst = client.post(f"/api/projects/{proj['id']}/reset")
            assert r_rst.status_code == 200
            assert r_rst.json()["status"] == "reset"

            # Verify no leftover .tmp_ files exist
            for root_dir, _, files in os.walk(TEST_PROJECTS_DIR):
                for f in files:
                    assert not f.startswith(".tmp_"), f"Orphan temp file found: {f}"
    finally:
        config.fg_client, config.bg_client = orig_fg, orig_bg


def run_live_smoke(base_url: str = "https://127.0.0.1:8000") -> None:
    """Smoke-test a running PARALLAX server (REST + live Gemini + WebSocket)."""
    import ssl
    import urllib.request
    import websockets

    ctx = ssl._create_unverified_context()

    def _get(path: str) -> dict:
        with urllib.request.urlopen(f"{base_url}{path}", context=ctx, timeout=5) as resp:
            assert resp.status == 200, f"{path} -> {resp.status}"
            return json.loads(resp.read().decode())

    health = _get("/api/health")
    diag = _get("/api/diagnostics")
    projects = _get("/api/projects")
    print("[LIVE] Health:", health)
    print("[LIVE] Diagnostics:", json.dumps(diag, indent=2))
    print(f"[LIVE] Projects count: {len(projects)}")

    ws_url = base_url.replace("https://", "wss://").replace("http://", "ws://") + "/ws/default-workspace?role=desktop"

    async def _ws_probe():
        async with websockets.connect(ws_url, ssl=ctx) as ws:
            init_msg = json.loads(await ws.recv())
            assert init_msg["type"] == "memory_updated"
            t0 = asyncio.get_event_loop().time()
            await ws.send(json.dumps({"type": "query", "text": "Reply OK in three words."}))
            chunks = []
            while True:
                m = json.loads(await ws.recv())
                if m["type"] == "reply_chunk":
                    chunks.append(m["text"])
                elif m["type"] == "reply":
                    elapsed = asyncio.get_event_loop().time() - t0
                    print(f"[LIVE] WS streaming reply in {elapsed:.2f}s (chunks={len(chunks)}): {m['text']!r}")
                elif m["type"] == "status" and m["state"] == "idle":
                    break

    asyncio.run(_ws_probe())
    print("[PASS] Live server + Gemini streaming smoke test")


def main_verify() -> None:
    try:
        if "--live" in sys.argv:
            shutil.rmtree(TEST_ROOT, ignore_errors=True)
            idx = sys.argv.index("--live")
            target = sys.argv[idx + 1] if len(sys.argv) > idx + 1 else "https://127.0.0.1:8000"
            run_live_smoke(target)
            return
        asyncio.run(test_failover_and_stale_compiler())
        print("[PASS] Failover, stale-compiler guard, smart merger, and empty-write checks")
        test_rest_and_websocket_flow()
        print("[PASS] REST API, static assets, snapshots, and multi-device WebSocket checks")
    finally:
        shutil.rmtree(TEST_ROOT, ignore_errors=True)


if __name__ == "__main__":
    main_verify()
