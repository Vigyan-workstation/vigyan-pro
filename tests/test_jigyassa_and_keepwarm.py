"""
Tests for Jigyassa 2B catalog/routing, gemma4 template in llama_supervisor,
and keep-warm / idle-unload lifecycle configuration.
"""

import os
import sys
from pathlib import Path

SRC_DIR = str(Path(__file__).resolve().parent.parent / "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)


def test_jigyassa_2b_in_models_catalog():
    """Verify Gemma 4 E2B (IQ4_XS) is registered in MODELS_CATALOG and ALLOWED_SOVEREIGN_MODELS."""
    from model_store import ALLOWED_SOVEREIGN_MODELS, MODELS_CATALOG

    assert "gemma:e2b" in MODELS_CATALOG
    entry = MODELS_CATALOG["gemma:e2b"]
    assert entry["id"] == "gemma-4-e2b"
    assert entry["tag"] == "gemma:e2b"
    assert entry["dest_filename"] == "gemma-4-E2B-it-IQ4_XS.gguf"
    assert entry["template"] == "gemma4"
    assert entry["stop"] == ["<end_of_turn>"]
    assert "gemma-4-E2B-it-IQ4_XS.gguf" in ALLOWED_SOVEREIGN_MODELS


def test_select_cascade_model_default_and_multimodal():
    """Default text/STEM routes to gemma:e2b; multimodal routes to gemma:e4b."""
    from chat_stream import select_cascade_model

    for req in ("", "auto", "default", "gemma:e2b"):
        res = select_cascade_model(req, "Compute derivative of sin(x^2)")
        assert res["model"] == "gemma:e2b"
        assert res["filename"] == "gemma-4-E2B-it-IQ4_XS.gguf"
        assert res["tier"] == 1

    res_mm = select_cascade_model("", "Explain this circuit diagram", has_image=True)
    assert res_mm["model"] == "gemma:e4b"
    assert res_mm["filename"] == "gemma-4-E4B-it-IQ4_XS.gguf"
    assert res_mm["tier"] == 2

    res_mm_override = select_cascade_model("gemma:e2b", "Read plot", has_image=True)
    assert res_mm_override["model"] == "gemma:e4b"
    assert res_mm_override["tier"] == 2

    res_7b = select_cascade_model("vigyan:7b", "Prove Noether theorem")
    assert res_7b["model"] == "vigyan:7b"
    assert res_7b["tier"] == 3


def test_default_config_and_idle_timeout_disable():
    """Default config is on_demand + 5 min; idle_timeout_sec <= 0 disables unload."""
    from llama_supervisor import LlamaServerSupervisor, find_available_port
    from model_store import DEFAULT_CONFIG

    assert DEFAULT_CONFIG["model_load_mode"] == "on_demand"
    assert DEFAULT_CONFIG["idle_unload_minutes"] == 5

    sup = LlamaServerSupervisor(
        command=[sys.executable, "-c", "import time; time.sleep(30)"],
        port=find_available_port(19200),
        is_healthy=lambda: False,
        idle_timeout_sec=0.0,
    )
    assert sup._idle_timeout_sec == 0.0

    sup_neg = LlamaServerSupervisor(
        command=[sys.executable, "-c", "import time; time.sleep(30)"],
        port=find_available_port(19220),
        is_healthy=lambda: False,
        idle_timeout_sec=-5.0,
    )
    assert sup_neg._idle_timeout_sec == 0.0

    try:
        assert sup.start() is True
        sup._last_activity -= 9999.0
        # idle_timeout_sec <= 0 must never trigger idle unload
        assert sup.check_idle_unload() is False
        assert sup.check_idle_unload(idle_timeout_sec=0.0) is False
        assert sup.check_idle_unload(idle_timeout_sec=-10.0) is False
        assert sup.owns_process is True
    finally:
        sup.stop()


def test_jigyassa_uses_gemma4_template_in_build_command(tmp_path):
    """jigyasaya-2b-Q4_K_M.gguf must use gemma4 template (no --chat-template chatml)."""
    from llama_supervisor import LlamaServerSupervisor

    fake_bin = tmp_path / "llama-server"
    fake_bin.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    os.chmod(fake_bin, 0o755)

    jigyassa_gguf = tmp_path / "jigyasaya-2b-Q4_K_M.gguf"
    jigyassa_gguf.write_bytes(b"GGUF\x03\x00\x00\x00")

    sup = LlamaServerSupervisor(
        server_bin=str(fake_bin),
        model_path=str(jigyassa_gguf),
        port=19240,
    )
    cmd = sup.build_command()
    assert "--flash-attn" in cmd
    assert "--chat-template" not in cmd
    assert "chatml" not in cmd
    assert "--no-jinja" not in cmd

    # Verify a non-gemma4 model like vigyan-7b-stem-q4_k_m.gguf still gets chatml
    vigyan_gguf = tmp_path / "vigyan-7b-stem-q4_k_m.gguf"
    vigyan_gguf.write_bytes(b"GGUF\x03\x00\x00\x00")
    sup_vigyan = LlamaServerSupervisor(
        server_bin=str(fake_bin),
        model_path=str(vigyan_gguf),
        port=19241,
    )
    cmd_vigyan = sup_vigyan.build_command()
    assert "--chat-template" in cmd_vigyan
    assert "chatml" in cmd_vigyan
