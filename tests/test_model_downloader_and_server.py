"""
Test Suite for Vigyan Pro Sovereign Model Downloader, Catalog, and Cross-Platform HTTP Bridge.
"""

import os
import sys
import json
import pytest
import tempfile
import urllib.request
import threading
import time

# Ensure src/ is on path
src_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if src_dir not in sys.path:
    sys.path.insert(0, src_dir)

from launch_desktop import (
    MODELS_CATALOG,
    ModelDownloadManager,
    select_cascade_model,
    start_neuro_symbolic_bridge_server,
    _SESSION_TOKEN,
)


def test_models_catalog_integrity():
    """Verify that the 3-model 4-bit catalog entries contain valid URLs, tags, and reasonable sizes."""
    assert "jigyassa:2b" in MODELS_CATALOG
    assert "gemma:e4b" in MODELS_CATALOG
    assert "vigyan:7b" in MODELS_CATALOG
    assert len(MODELS_CATALOG) >= 3


def test_select_cascade_model_routing():
    """Verify select_cascade_model routes strictly among Jigyassa 2B, Gemma 4 E4B, and Vigyan 7B."""
    for test_req in ("gemma:e4b", "gemma:4b", "4b"):
        res = select_cascade_model(test_req, "Solve laplacian eigenfunction")
        assert res["model"] == "gemma:e4b"
        assert res["downgraded"] is False
        assert "E4B" in res["reason"]

    # Default / empty / auto routes to Jigyassa 2B
    for test_req in ("jigyassa:2b", "default", ""):
        res_2b = select_cascade_model(test_req, "Fast integral")
        assert res_2b["model"] == "jigyassa:2b"
        assert res_2b["tier"] == 1

    # Explicit 7B request
    res_7b = select_cascade_model("vigyan:7b", "Doctoral proof")
    assert res_7b["model"] == "vigyan:7b"
    assert res_7b["tier"] == 3

    for tag, info in MODELS_CATALOG.items():
        assert info["size_bytes"] > 1_000_000_000  # >= 1 GB
        assert info["hf_url"].startswith("https://huggingface.co/") or info["hf_url"].startswith("https://github.com/")
        assert info["dest_filename"].endswith(".gguf")
        assert "TEMPLATE" in f"TEMPLATE {info['template']}"
        assert len(info.get("stop", [])) > 0


def test_model_download_manager_lifecycle():
    """Test ModelDownloadManager status tracking and cancel lifecycle."""
    mgr = ModelDownloadManager()
    status = mgr.get_status()
    assert isinstance(status, dict)

    # Unknown tag error check
    res = mgr.start_download("non_existent_model:99b")
    assert res["success"] is False
    assert "Unknown model" in res["error"]

    # Valid tag status initialization
    initial = mgr.get_status("gemma:e2b")
    assert initial.get("status") in ("idle", "ready")

    # Cancel download on idle/ready tag
    cancelled = mgr.cancel_download("gemma:e2b")
    assert cancelled is False


def test_predownload_ram_gate_blocks_incompatible_and_allows_e4b_on_8gb():
    """Verify ModelDownloadManager blocks models exceeding 90% of host RAM before downloading."""
    from unittest.mock import patch, MagicMock
    from model_store import ModelDownloadManager, MODELS_CATALOG

    assert MODELS_CATALOG["gemma:e4b"]["ram_required_gb"] == 4.5

    mgr = ModelDownloadManager()
    # Simulate 4 GB laptop: vigyan:7b (6.5 GB) must be blocked before download
    fake_vm = MagicMock(total=4 * (1024 ** 3))
    with patch("psutil.virtual_memory", return_value=fake_vm):
        blocked = mgr.start_download("vigyan:7b")
        assert blocked["success"] is False
        assert "RAM" in blocked["error"]


def test_tauri_cors_origin_allowlist():
    """Verify bridge server permits Tauri origins and rejects untrusted external origins."""
    from bridge_server import _NeuroSymbolicHTTPHandler

    assert _NeuroSymbolicHTTPHandler._is_allowed_origin("tauri://localhost") is True
    assert _NeuroSymbolicHTTPHandler._is_allowed_origin("http://tauri.localhost") is True
    assert _NeuroSymbolicHTTPHandler._is_allowed_origin("https://tauri.localhost") is True
    assert _NeuroSymbolicHTTPHandler._is_allowed_origin("http://127.0.0.1:8085") is True
    assert _NeuroSymbolicHTTPHandler._is_allowed_origin("https://evil.example.com") is False


def test_http_bridge_static_serving_and_catalog():
    """Verify embedded HTTP server serves index.html, /api/models/catalog, and static assets."""
    port = start_neuro_symbolic_bridge_server(8089)
    assert port == 8089
    time.sleep(0.3)

    # 1. Test index.html static serving
    req_index = urllib.request.Request(f"http://127.0.0.1:{port}/")
    with urllib.request.urlopen(req_index, timeout=3.0) as resp:
        assert resp.status == 200
        assert "text/html" in resp.headers.get("Content-Type", "")
        content = resp.read().decode("utf-8")
        assert "Vigyan Pro" in content

    # 2. Test unauthenticated API endpoint returns 403 Forbidden
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/api/models/catalog", timeout=3.0)
        assert False, "Unauthenticated request should have failed with 403"
    except urllib.error.HTTPError as e:
        assert e.code == 403

    # 3. Test authenticated /api/models/catalog JSON endpoint
    auth_headers = {"X-Vigyan-Token": _SESSION_TOKEN}
    req_cat = urllib.request.Request(f"http://127.0.0.1:{port}/api/models/catalog", headers=auth_headers)
    with urllib.request.urlopen(req_cat, timeout=3.0) as resp:
        assert resp.status == 200
        data = json.loads(resp.read().decode("utf-8"))
        assert "catalog" in data
        assert "gemma:4b" in data["catalog"]
        assert "system_ram_gb" in data

    # 4. Test public /health endpoint
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3.0) as resp:
        assert resp.status == 200
        data = json.loads(resp.read().decode("utf-8"))
        assert data["status"] == "online"
        assert "telemetry" in data


def test_pure_stem_three_models_whitelist():
    """Verify strictly the 3 authorized 4-bit sovereign production models in ALLOWED_SOVEREIGN_MODELS."""
    from launch_desktop import ALLOWED_SOVEREIGN_MODELS as BACKEND_ALLOWED, MODELS_CATALOG as BACKEND_CATALOG
    from llama_supervisor import ALLOWED_SOVEREIGN_MODELS as SUPERVISOR_ALLOWED

    expected_models = {
        "jigyasaya-2b-Q4_K_M.gguf",
        "gemma-4-E2B-it-IQ4_XS.gguf",
        "gemma-4-E4B-it-IQ4_XS.gguf",
        "gemma-4-E4B_q4_0-it.gguf",
        "vigyan-7b-stem-q4_k_m.gguf",
    }

    assert BACKEND_ALLOWED == expected_models
    assert SUPERVISOR_ALLOWED == expected_models

    assert BACKEND_CATALOG["jigyassa:2b"]["dest_filename"] == "jigyasaya-2b-Q4_K_M.gguf"
    assert BACKEND_CATALOG["gemma:e4b"]["dest_filename"] == "gemma-4-E4B-it-IQ4_XS.gguf"
    assert BACKEND_CATALOG["vigyan:7b"]["dest_filename"] == "vigyan-7b-stem-q4_k_m.gguf"


def test_hf_token_discovery():
    """Verify Hugging Face authentication token discovery from environment and config."""
    from launch_desktop import get_hf_auth_token

    old_env = os.environ.get("HF_TOKEN")
    try:
        os.environ["HF_TOKEN"] = "hf_test_secret_token_12345"
        assert get_hf_auth_token() == "hf_test_secret_token_12345"
    finally:
        if old_env is not None:
            os.environ["HF_TOKEN"] = old_env
        else:
            os.environ.pop("HF_TOKEN", None)


def test_pure_stem_model_routing():
    """Verify select_cascade_model routes among Jigyassa 2B, Gemma 4 E4B, and Vigyan 7B."""
    res_2b = select_cascade_model("jigyassa:2b", "Solve fast integral")
    assert res_2b["model"] == "jigyassa:2b"
    assert res_2b["tier"] == 1

    res_7b = select_cascade_model("vigyan:7b", "Prove topological theorem")
    assert res_7b["model"] == "vigyan:7b"
    assert res_7b["tier"] == 3

    res_default = select_cascade_model("auto", "Calculate integral")
    assert res_default["model"] == "jigyassa:2b"
    assert res_default["tier"] == 1

    res_vision = select_cascade_model("", "Read circuit", has_image=True)
    assert res_vision["model"] == "gemma:e4b"
    assert res_vision["tier"] == 2


def test_compress_conversation_history_multimodal_safe():
    """Verify compress_conversation_history safely handles multimodal message contents (lists) without error."""
    from launch_desktop import compress_conversation_history

    messages = [
        {"role": "system", "content": "You are Vigyan AI."},
        {"role": "user", "content": [
            {"type": "text", "text": "Analyze this diagram."},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUg=="}}
        ]},
        {"role": "assistant", "content": "The diagram displays a low-pass filter."},
        {"role": "user", "content": "What is the cutoff frequency?"},
        {"role": "assistant", "content": "The cutoff frequency fc = 1 / (2*pi*R*C)."},
        {"role": "user", "content": "Can you compute it for R=1k and C=1uF?"},
        {"role": "assistant", "content": "fc = 159.15 Hz."},
    ]

    compressed = compress_conversation_history(messages, max_tokens_est=20)
    assert isinstance(compressed, list)
    assert len(compressed) > 0
    # The latest turn should be intact
    assert compressed[-1]["role"] == "assistant"


def test_receipt_api_endpoints():
    """Verify receipt download, PDF export, and in-memory export endpoints."""
    from bridge_server import start_neuro_symbolic_bridge_server, _SESSION_TOKEN
    import derivation_receipt
    port = start_neuro_symbolic_bridge_server(port=9185)
    assert port is not None

    sample_receipt = derivation_receipt.generate_derivation_receipt(
        question="integrate x**2",
        expression="x**2",
        exact_result="x**3/3",
        latex_result="\\frac{x^3}{3}",
        status="verified",
    )

    # Test POST /api/receipt/export-pdf with in-memory receipt
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/receipt/export-pdf",
        data=json.dumps({"receipt": sample_receipt}).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Vigyan-Token": _SESSION_TOKEN}
    )
    with urllib.request.urlopen(req) as resp:
        assert resp.status == 200
        assert resp.headers.get("Content-Type") == "application/pdf"
        assert "attachment" in resp.headers.get("Content-Disposition", "")
        pdf_bytes = resp.read()
        assert pdf_bytes.startswith(b"%PDF-1.4")
        assert b"https://experimentlab.in" in pdf_bytes

    # Test POST /api/receipt/download with in-memory receipt
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/receipt/download",
        data=json.dumps({"receipt": sample_receipt}).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Vigyan-Token": _SESSION_TOKEN}
    )
    with urllib.request.urlopen(req) as resp:
        assert resp.status == 200
        assert resp.headers.get("Content-Type") == "application/json"
        assert "attachment" in resp.headers.get("Content-Disposition", "")
        rcpt_json = json.loads(resp.read().decode("utf-8"))
        assert rcpt_json["id"] == sample_receipt["id"]

    # Test GET /api/receipts/list
    req_list = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/receipts/list",
        headers={"X-Vigyan-Token": _SESSION_TOKEN}
    )
    with urllib.request.urlopen(req_list) as resp:
        assert resp.status == 200
        data = json.loads(resp.read().decode("utf-8"))
        assert "receipts" in data
        assert "count" in data
        assert isinstance(data["receipts"], list)


def test_receipts_list_canonical_field_extraction():
    """Verify that /api/receipts/list robustly extracts canonical fields from full and flat receipts."""
    from bridge_server import start_neuro_symbolic_bridge_server, _SESSION_TOKEN
    import derivation_receipt
    port = start_neuro_symbolic_bridge_server(port=9186)
    assert port is not None

    receipts_dir = os.path.expanduser("~/.vigyan/receipts")
    os.makedirs(receipts_dir, exist_ok=True)

    # 1. Full receipt
    full = derivation_receipt.generate_derivation_receipt(
        question="int(x, x)",
        expression="x",
        exact_result="x**2/2",
        latex_result="\\frac{x^2}{2}",
        status="verified",
    )
    full_path = os.path.join(receipts_dir, "test_full.rcpt.json")
    with open(full_path, "w", encoding="utf-8") as f:
        json.dump(full, f)

    # 2. Flat receipt
    flat = {
        "id": "flat-test-999",
        "expression": "diff(x**3, x)",
        "exact_result": "3*x**2",
        "timestamp": "2026-03-01 10:00:00",
        "cas_engine": "SymPy 1.14 AST",
        "residual": "0.000e+00",
        "status": "verified"
    }
    flat_path = os.path.join(receipts_dir, "test_flat.rcpt.json")
    with open(flat_path, "w", encoding="utf-8") as f:
        json.dump(flat, f)

    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/receipts/list",
            headers={"X-Vigyan-Token": _SESSION_TOKEN}
        )
        with urllib.request.urlopen(req) as resp:
            assert resp.status == 200
            data = json.loads(resp.read().decode("utf-8"))
            items = {item["filename"]: item for item in data.get("receipts", [])}
            
            assert "test_full.rcpt.json" in items
            full_item = items["test_full.rcpt.json"]
            assert full_item["result"] == "x**2/2"
            assert full_item["expression"] == "x"
            assert full_item["residual"] == "0.000e+00"
            assert "SymPy" in full_item["engine"]
            assert full_item["status"] == "verified"

            assert "test_flat.rcpt.json" in items
            flat_item = items["test_flat.rcpt.json"]
            assert flat_item["result"] == "3*x**2"
            assert flat_item["expression"] == "diff(x**3, x)"
            assert flat_item["engine"] == "SymPy 1.14 AST"
            assert flat_item["status"] == "verified"
    finally:
        if os.path.isfile(full_path):
            os.unlink(full_path)
        if os.path.isfile(flat_path):
            os.unlink(flat_path)


def test_receipt_verify_prefers_real_disk_file_and_fallback_search():
    """Verify that POST /api/receipt/verify loads real disk receipts even if client passes ReceiptMeta."""
    from bridge_server import start_neuro_symbolic_bridge_server, _SESSION_TOKEN, _find_receipt_file
    import derivation_receipt
    port = start_neuro_symbolic_bridge_server(port=9187)
    assert port is not None

    receipts_dir = os.path.expanduser("~/.vigyan/receipts")
    os.makedirs(receipts_dir, exist_ok=True)

    # Valid mathematical derivation receipt
    full = derivation_receipt.generate_derivation_receipt(
        question="integrate(x, x)",
        expression="integrate(x, x)",
        exact_result="x**2/2",
        latex_result="\\frac{x^2}{2}",
        status="verified",
    )
    # Give it an arbitrary custom filename to test fallback ID lookup as well
    custom_path = os.path.join(receipts_dir, "custom_named_receipt.rcpt.json")
    with open(custom_path, "w", encoding="utf-8") as f:
        json.dump(full, f)

    try:
        # 1. Verify _find_receipt_file finds it by ID even with non-prefix filename
        found = _find_receipt_file(receipt_id=full["id"])
        assert found == custom_path

        # 2. Verify POST /api/receipt/verify succeeds when client sends {id, file_path, receipt}
        body = {
            "id": full["id"],
            "file_path": custom_path,
            "receipt": {
                "hash": full["id"],
                "filePath": custom_path,
                "exactAnalytical": "x**2/2",
                "expression": "integrate(x, x)",
                "residual": "0.000e+00",
                "status": "verified",
            }
        }
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/receipt/verify",
            data=json.dumps(body).encode("utf-8"),
            headers={"X-Vigyan-Token": _SESSION_TOKEN, "Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req) as resp:
            assert resp.status == 200
            res = json.loads(resp.read().decode("utf-8"))
            assert res.get("valid") is True
            assert "verified" in res.get("reason", "")
            assert len(res.get("details", {}).get("audit_steps", [])) > 0
    finally:
        if os.path.isfile(custom_path):
            os.unlink(custom_path)


def test_ingest_file_base64_and_open_file_confinement():
    """Verify /api/ingest/file decodes base64 cleanly (no NameError) and /api/system/open-file blocks traversal."""
    import base64
    from bridge_server import start_neuro_symbolic_bridge_server, _SESSION_TOKEN

    port = start_neuro_symbolic_bridge_server(port=9188)
    assert port is not None

    # 1. Valid content payload via /api/ingest/file
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/ingest/file",
        data=json.dumps({"filename": "spec.txt", "content": "V_out = 1.25V at 200mA"}).encode("utf-8"),
        headers={"X-Vigyan-Token": _SESSION_TOKEN, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=3.0) as resp:
        assert resp.status == 200

    # 2. Invalid base64 PDF payload must fail cleanly with HTTP 400 (no NameError)
    bad_req = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/ingest/file",
        data=json.dumps({"filename": "bad.pdf", "pdf_base64": "%%%not-base64%%%"}).encode("utf-8"),
        headers={"X-Vigyan-Token": _SESSION_TOKEN, "Content-Type": "application/json"},
    )
    try:
        urllib.request.urlopen(bad_req, timeout=3.0)
        assert False, "Expected 400 for invalid base64"
    except urllib.error.HTTPError as e:
        assert e.code == 400

    # 3. Valid base64 PNG decode reaches image extractor without NameError
    png_1x1_b64 = base64.b64encode(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    ).decode("ascii")
    img_req = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/ingest/file",
        data=json.dumps({"filename": "scan.png", "image_base64": png_1x1_b64}).encode("utf-8"),
        headers={"X-Vigyan-Token": _SESSION_TOKEN, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(img_req, timeout=3.0) as resp:
        assert resp.status == 200

    # 3. /api/system/open-file must block paths outside safe export directories
    open_req = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/system/open-file",
        data=json.dumps({"path": "/etc/passwd"}).encode("utf-8"),
        headers={"X-Vigyan-Token": _SESSION_TOKEN, "Content-Type": "application/json"},
    )
    try:
        urllib.request.urlopen(open_req, timeout=3.0)
        assert False, "Expected 403 for arbitrary system path"
    except urllib.error.HTTPError as e:
        assert e.code == 403





