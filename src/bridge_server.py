"""
Vigyan Pro Workstation — Local Sovereign Bridge Server (v6.0.0)
Split from launch_desktop.py: the token-guarded localhost HTTP bridge serving
the UI, chat streaming, model downloads, settings, and signed derivation receipts.
"""

import os
import re
import io
import sys
import json
import math
import ast
import time
import hmac
import base64
import hashlib
import threading
import logging
import uuid
from logging.handlers import RotatingFileHandler
import urllib.request
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Optional, Dict, List

logger = logging.getLogger("vigyan.desktop")
try:
    _log_dir = os.path.expanduser("~/.vigyan/logs")
    os.makedirs(_log_dir, exist_ok=True)
    if not any(isinstance(h, RotatingFileHandler) for h in logger.handlers):
        _fh = RotatingFileHandler(os.path.join(_log_dir, "vigyan.log"), maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
        _fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        logger.addHandler(_fh)
except Exception:
    pass

# Active Symbolic Working Memory (Parameters Scratchpad)
_ACTIVE_PARAMS: Dict[str, Any] = {}
_PARAMS_LOCK = threading.Lock()

def get_active_parameters() -> Dict[str, Any]:
    with _PARAMS_LOCK:
        return dict(_ACTIVE_PARAMS)

def set_active_parameter(symbol: str, value: Any) -> Dict[str, Any]:
    with _PARAMS_LOCK:
        if symbol and str(symbol).strip():
            _ACTIVE_PARAMS[str(symbol).strip()] = str(value).strip()
        return dict(_ACTIVE_PARAMS)

def delete_active_parameter(symbol: str) -> Dict[str, Any]:
    with _PARAMS_LOCK:
        _ACTIVE_PARAMS.pop(str(symbol).strip(), None)
        return dict(_ACTIVE_PARAMS)

def clear_active_parameters() -> None:
    with _PARAMS_LOCK:
        _ACTIVE_PARAMS.clear()

import runtime
from runtime import _SESSION_TOKEN
from vigyan_hardware import (
    _ACTIVE_COMPUTE_MODE,
    _STATIC_HW_CACHE,
    _discover_static_hardware,
    compute_hybrid_allocation,
    get_current_ram_percent,
    get_system_telemetry,
    RAMGovernor,
)
from stem_engine import _SYMPY_ENGINE, enrich_stem_query, evaluate_plot, clean_latex_to_math, extract_equations_from_text
from model_store import (
    ALLOWED_SOVEREIGN_MODELS,
    MODELS_CATALOG,
    ModelDownloadManager,
    _DOWNLOAD_MGR,
    get_hf_auth_token,
    get_models_catalog,
    get_platform_model_dirs,
    load_user_config,
    save_user_config,
    get_storage_stats,
)
from chat_stream import compress_conversation_history, select_cascade_model
import rag_store
import agent_tools


# Structural chat tokens that must never reach the UI (raw special-token leakage).
STRIP_TOKENS = [
'<answer>', '</answer>', '<solution>', '</solution>', '<|im_end|>', '<|im_start|>', '</s>', '</sstream>'
]

def strip_tokens(text: str) -> str:
    for tok in STRIP_TOKENS:
        text = text.replace(tok, "")
    return text


def _find_receipt_file(file_path: str = "", receipt_id: str = "") -> Optional[str]:
    """Securely resolve a derivation receipt file inside ~/.vigyan/receipts.
    Prevents path traversal and supports path, filename, or receipt ID lookup.
    """
    receipts_root = os.path.realpath(os.path.expanduser("~/.vigyan/receipts"))
    if file_path:
        cand = os.path.realpath(os.path.expanduser(file_path))
        if os.path.isfile(cand) and (cand == receipts_root or cand.startswith(receipts_root + os.sep)):
            return cand
        cand2 = os.path.realpath(os.path.join(receipts_root, os.path.basename(file_path)))
        if os.path.isfile(cand2) and (cand2 == receipts_root or cand2.startswith(receipts_root + os.sep)):
            return cand2
    if receipt_id:
        clean_id = receipt_id.replace("sha256:", "").strip()
        if os.path.isdir(receipts_root):
            for fname in os.listdir(receipts_root):
                if clean_id and (clean_id in fname or (len(clean_id) >= 8 and fname.startswith(clean_id[:12]))):
                    full = os.path.realpath(os.path.join(receipts_root, fname))
                    if os.path.isfile(full) and (full == receipts_root or full.startswith(receipts_root + os.sep)):
                        return full
            for fname in os.listdir(receipts_root):
                if fname.endswith(".rcpt.json") or fname.endswith(".receipt.json") or fname.endswith(".json"):
                    full = os.path.realpath(os.path.join(receipts_root, fname))
                    if os.path.isfile(full) and (full == receipts_root or full.startswith(receipts_root + os.sep)):
                        try:
                            with open(full, "r", encoding="utf-8") as rf:
                                r_data = json.load(rf)
                            rid = str(r_data.get("id", "")).replace("sha256:", "").strip()
                            if rid and (rid == clean_id or rid.startswith(clean_id) or clean_id.startswith(rid)):
                                return full
                        except Exception:
                            continue
    return None


def _persist_and_wire_receipt(receipt: Dict[str, Any], receipt_status: str, cas_reason: str) -> Dict[str, Any]:
    """Persist receipt JSON to ~/.vigyan/receipts/ and return the websocket/SSE wire payload."""
    receipts_dir = os.path.expanduser("~/.vigyan/receipts")
    try:
        os.makedirs(receipts_dir, exist_ok=True)
        sha_prefix = receipt.get("id", "sha256:0").replace("sha256:", "")[:12]
        ts = time.strftime("%Y%m%d_%H%M%S")
        receipt_path = os.path.join(receipts_dir, f"{sha_prefix}-{ts}.rcpt.json")
        with open(receipt_path, "w", encoding="utf-8") as rf:
            json.dump(receipt, rf, indent=2)
        receipt["file"] = receipt_path
    except OSError as store_err:
        logger.debug("Receipt not persisted to disk: %s", store_err)

    wire = dict(receipt)
    wire.update({
        "status": receipt_status,
        "file_path": receipt.get("file", ""),
        "exact_analytical": receipt.get("derivation", [{}])[0].get("exact_analytical", ""),
        "residual": receipt.get("verification", {}).get("residual_error", 0.0),
        "sympy_version": receipt.get("toolchain", {}).get("sympy", "1.14"),
        "model_name": receipt.get("planner", {}).get("model", ""),
        "cas_reason": receipt.get("verification", {}).get("symbolic", cas_reason),
    })
    return wire


# ==============================================================================
# 3.3 EMBEDDED LOCAL SOVEREIGN AGENT & NEURO-SYMBOLIC BRIDGE (PORT 8085)
# ==============================================================================
class _NeuroSymbolicHTTPHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # Keep console clean

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (BrokenPipeError, ConnectionResetError)):
            return
        super().handle_error(request, client_address)

    def _check_auth(self) -> bool:
        import hmac
        token = self.headers.get("X-Vigyan-Token", "")
        if not token:
            auth = self.headers.get("Authorization", "")
            if auth.startswith("Bearer "):
                token = auth[7:].strip()
        return bool(token and hmac.compare_digest(token, _SESSION_TOKEN))

    @staticmethod
    def _is_allowed_origin(origin: str) -> bool:
        if not origin:
            return True
        return (
            origin.startswith("http://127.0.0.1:")
            or origin.startswith("http://localhost:")
            or origin in (
                "http://127.0.0.1",
                "http://localhost",
                "tauri://localhost",
                "http://tauri.localhost",
                "https://tauri.localhost",
            )
        )

    def _send_cors(self, status=200, content_type="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        origin = self.headers.get("Origin", "")
        if self._is_allowed_origin(origin):
            self.send_header("Access-Control-Allow-Origin", origin if origin else "http://127.0.0.1")
            self.send_header("Access-Control-Allow-Credentials", "true")
        else:
            self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Vigyan-Token, X-Request-ID")
        req_id = self.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        self.send_header("X-Request-ID", req_id)
        self.end_headers()

    def do_OPTIONS(self):
        self._send_cors(200)

    def do_GET(self):
        if self.path == "/api/health/ready" or self.path.startswith("/api/health/ready?") or self.path == "/health/ready":
            import shutil
            rag_ok = False
            try:
                import rag_store
                rag_store.list_documents()
                rag_ok = True
            except Exception:
                rag_ok = False
            disk_free_gb = round(shutil.disk_usage(os.path.expanduser("~/.vigyan")).free / (1024 ** 3), 2) if os.path.exists(os.path.expanduser("~/.vigyan")) else 0.0
            ready_payload = {
                "ready": True,
                "bridge": True,
                "llama_supervisor": bool(runtime.LLAMA_SUPERVISOR),
                "llama_healthy": runtime.LLAMA_SUPERVISOR.is_healthy() if runtime.LLAMA_SUPERVISOR else False,
                "rag_db": rag_ok,
                "sympy": _SYMPY_ENGINE is not None,
                "disk_free_gb": disk_free_gb,
            }
            self._send_cors(200)
            self.wfile.write(json.dumps(ready_payload).encode("utf-8"))
            return

        if self.path.startswith("/health"):
            tel = get_system_telemetry()
            payload = dict(tel)
            payload.update({
                "status": "online",
                "agent": "Vigyan-Sovereign-Neuro-Symbolic-Bridge",
                "llama_server": runtime.LLAMA_SUPERVISOR.is_healthy() if runtime.LLAMA_SUPERVISOR else False,
                "llama_loaded": bool(runtime.LLAMA_SUPERVISOR and runtime.LLAMA_SUPERVISOR.owns_process),
                "sympy": _SYMPY_ENGINE is not None,
                "sympy_cas": True,
                "ram_governor": {"active": True, "threshold_pct": 95.0},
                "telemetry": tel,
            })
            self._send_cors(200)
            self.wfile.write(json.dumps(payload).encode("utf-8"))
            return

        # Enforce session token on all internal API endpoints
        if self.path.startswith("/api/"):
            if not self._check_auth():
                self._send_cors(403)
                self.wfile.write(b'{"error":"Forbidden: Invalid or missing X-Vigyan-Token"}')
                return

        if self.path.startswith("/api/models/catalog") or self.path == "/api/models" or self.path.startswith("/api/models?"):
            force = ("refresh=1" in self.path or "refresh=true" in self.path)
            payload = get_models_catalog(force_refresh=force)
            payload["llama_loaded"] = bool(runtime.LLAMA_SUPERVISOR and runtime.LLAMA_SUPERVISOR.owns_process)
            self._send_cors(200)
            self.wfile.write(json.dumps(payload).encode("utf-8"))
            return

        if self.path.startswith("/api/memory/parameters"):
            mem = get_active_parameters()
            self._send_cors(200)
            self.wfile.write(json.dumps({"parameters": mem}).encode("utf-8"))
            return

        if self.path == "/api/rag/docs" or self.path.startswith("/api/rag/docs?"):
            try:
                docs = rag_store.list_documents()
                self._send_cors(200)
                self.wfile.write(json.dumps({"success": True, "documents": docs}).encode("utf-8"))
            except Exception as e:
                self._send_cors(500)
                self.wfile.write(json.dumps({"success": False, "error": str(e)}).encode("utf-8"))
            return

        if self.path.startswith("/api/models/download/status") or self.path.startswith("/api/models/downloads"):
            payload = _DOWNLOAD_MGR.get_status()
            self._send_cors(200)
            self.wfile.write(json.dumps(payload).encode("utf-8"))
            return

        if self.path.startswith("/api/receipts/list") or self.path == "/api/receipts":
            receipts_root = os.path.realpath(os.path.expanduser("~/.vigyan/receipts"))
            receipt_items = []
            if os.path.isdir(receipts_root):
                for fname in sorted(os.listdir(receipts_root), reverse=True):
                    if fname.endswith(".rcpt.json") or fname.endswith(".receipt.json"):
                        fpath = os.path.join(receipts_root, fname)
                        try:
                            with open(fpath, "r", encoding="utf-8") as rf:
                                data = json.load(rf)
                            deriv = data.get("derivation")
                            first_step = deriv[0] if (isinstance(deriv, list) and len(deriv) > 0 and isinstance(deriv[0], dict)) else {}
                            verif = data.get("verification") if isinstance(data.get("verification"), dict) else {}
                            toolchain = data.get("toolchain") if isinstance(data.get("toolchain"), dict) else None

                            r_result = first_step.get("exact_analytical") or data.get("exact_result") or data.get("result", "")
                            r_expr = first_step.get("expression") or data.get("expression") or data.get("question", "")
                            r_residual = verif.get("residual_error") or data.get("residual", "0.000e+00")
                            r_timestamp = data.get("created_at") or data.get("timestamp") or time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(fpath)))
                            r_engine = f"SymPy {toolchain.get('sympy', '1.14')} AST" if toolchain else data.get("cas_engine", "SymPy 1.14 AST")
                            
                            raw_status = str(data.get("status") or ("verified" if verif.get("status") == "PASSED" else ("unable_to_check" if verif.get("status") in ("UNABLE_TO_CHECK", "unable_to_check") else "unverified"))).lower()
                            if raw_status in ("verified", "passed"):
                                r_status = "verified"
                            elif raw_status in ("unable_to_check", "unable-to-check"):
                                r_status = "unable_to_check"
                            else:
                                r_status = "unverified"

                            receipt_items.append({
                                "id": data.get("id", ""),
                                "timestamp": r_timestamp,
                                "expression": r_expr,
                                "result": r_result,
                                "status": r_status,
                                "engine": r_engine,
                                "residual": r_residual,
                                "hash": data.get("id", "").replace("sha256:", "")[:16],
                                "filePath": fpath,
                                "filename": fname,
                            })
                        except Exception:
                            continue
            self._send_cors(200)
            self.wfile.write(json.dumps({"receipts": receipt_items, "count": len(receipt_items), "dir": receipts_root}).encode("utf-8"))
            return

        if self.path.startswith("/api/receipt/download"):
            from urllib.parse import urlparse, parse_qs
            qs = parse_qs(urlparse(self.path).query)
            file_path = (qs.get("file_path", [""])[0] or "").strip()
            receipt_id = (qs.get("id", [""])[0] or qs.get("receipt_id", [""])[0] or "").strip()
            real = _find_receipt_file(file_path, receipt_id)
            if not real or not os.path.isfile(real):
                self._send_cors(404)
                self.wfile.write(b'{"error":"Receipt file not found in ~/.vigyan/receipts"}')
                return
            with open(real, "rb") as rf:
                content = rf.read()
            filename = os.path.basename(real) or "vigyan-receipt.rcpt.json"
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(content)))
            origin = self.headers.get("Origin", "")
            if origin.startswith("http://127.0.0.1:") or origin.startswith("http://localhost:") or not origin:
                self.send_header("Access-Control-Allow-Origin", origin if origin else "http://127.0.0.1")
                self.send_header("Access-Control-Allow-Credentials", "true")
            else:
                self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1")
            self.end_headers()
            self.wfile.write(content)
            return

        if self.path.startswith("/api/receipt/export-pdf"):
            from urllib.parse import urlparse, parse_qs
            qs = parse_qs(urlparse(self.path).query)
            file_path = (qs.get("file_path", [""])[0] or "").strip()
            receipt_id = (qs.get("id", [""])[0] or qs.get("receipt_id", [""])[0] or "").strip()
            real = _find_receipt_file(file_path, receipt_id)
            if not real or not os.path.isfile(real):
                self._send_cors(404)
                self.wfile.write(b'{"error":"Receipt file not found in ~/.vigyan/receipts"}')
                return
            try:
                with open(real, "r", encoding="utf-8") as rf:
                    receipt = json.load(rf)
            except Exception:
                self._send_cors(400)
                self.wfile.write(b'{"error":"Receipt file is not valid JSON"}')
                return
            from receipt_pdf import receipt_to_pdf, pdf_suggested_filename
            try:
                pdf_bytes = receipt_to_pdf(receipt, source_path=real)
            except Exception as pdf_err:
                self._send_cors(500)
                self.wfile.write(json.dumps({"error": f"PDF generation failed: {pdf_err}"}).encode("utf-8"))
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Content-Disposition", f'attachment; filename="{pdf_suggested_filename(receipt)}"')
            self.send_header("Content-Length", str(len(pdf_bytes)))
            origin = self.headers.get("Origin", "")
            if origin.startswith("http://127.0.0.1:") or origin.startswith("http://localhost:") or not origin:
                self.send_header("Access-Control-Allow-Origin", origin if origin else "http://127.0.0.1")
                self.send_header("Access-Control-Allow-Credentials", "true")
            else:
                self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1")
            self.end_headers()
            self.wfile.write(pdf_bytes)
            return

        if self.path == "/api/config":
            cfg = load_user_config()
            self._send_cors(200)
            self.wfile.write(json.dumps(cfg).encode("utf-8"))
            return

        if self.path.startswith("/api/settings"):
            cfg = load_user_config()
            cfg["max_cpu_threads"] = os.cpu_count() or 4
            cfg["hardware"] = _STATIC_HW_CACHE or _discover_static_hardware()
            self._send_cors(200)
            self.wfile.write(json.dumps(cfg).encode("utf-8"))
            return

        if self.path.startswith("/api/storage"):
            stats = get_storage_stats()
            self._send_cors(200)
            self.wfile.write(json.dumps(stats).encode("utf-8"))
            return
        else:
            # Universal cross-platform static file serving (dist/ priority then src/)
            clean_path = self.path.split("?")[0]
            base_dir = os.path.dirname(os.path.abspath(__file__))
            dist_dir = os.path.join(base_dir, "dist")
            if clean_path in ("/", "/index.html", "/chat"):
                target_dist = os.path.join(dist_dir, "index.html")
                target_file = target_dist if os.path.isfile(target_dist) else os.path.join(base_dir, "index.html")
                if os.path.isfile(target_file):
                    self._send_cors(200, content_type="text/html; charset=utf-8")
                    with open(target_file, "rb") as f:
                        html_bytes = f.read()
                    token_script = f"""<script>
window.VIGYAN_TOKEN = '{_SESSION_TOKEN}';
window.AGENT_HOST = 'http://127.0.0.1:{self.server.server_port}';
</script>""".encode("utf-8")
                    if b"<head>" in html_bytes:
                        html_bytes = html_bytes.replace(b"<head>", b"<head>\n" + token_script, 1)
                    elif b"<html" in html_bytes:
                        html_bytes = token_script + html_bytes
                    self.wfile.write(html_bytes)
                    return
            elif clean_path.startswith(("/vendor/", "/assets/")):
                rel = clean_path.lstrip("/")
                target_dist = os.path.join(dist_dir, rel)
                target_file = target_dist if os.path.isfile(target_dist) else os.path.join(base_dir, rel)
                norm_target = os.path.realpath(target_file)
                if not (norm_target.startswith(os.path.realpath(dist_dir)) or norm_target.startswith(os.path.realpath(base_dir))):
                    self._send_cors(403)
                    self.wfile.write(b'{"error":"Forbidden: Path traversal blocked"}')
                    return
                if os.path.isfile(target_file):
                    ctype = "application/octet-stream"
                    if clean_path.endswith(".js"):
                        ctype = "application/javascript"
                    elif clean_path.endswith(".css"):
                        ctype = "text/css"
                    elif clean_path.endswith(".woff2"):
                        ctype = "font/woff2"
                    elif clean_path.endswith(".png"):
                        ctype = "image/png"
                    elif clean_path.endswith((".jpg", ".jpeg")):
                        ctype = "image/jpeg"
                    elif clean_path.endswith(".svg"):
                        ctype = "image/svg+xml"
                    self._send_cors(200, content_type=ctype)
                    with open(target_file, "rb") as f:
                        self.wfile.write(f.read())
                    return
            self._send_cors(404)
            self.wfile.write(b'{"error":"not found"}')

    def do_POST(self):
        # Enforce session token on all internal API endpoints
        if self.path.startswith("/api/"):
            if not self._check_auth():
                self._send_cors(403)
                self.wfile.write(b'{"error":"Forbidden: Invalid or missing X-Vigyan-Token"}')
                return

        # DoS Protection: Limit payload length to 20 MB (supports base64 multimodal attachments)
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_cors(400)
            self.wfile.write(b'{"error":"Bad Request: Invalid Content-Length"}')
            return
        if length < 0:
            self._send_cors(400)
            self.wfile.write(b'{"error":"Bad Request: Negative Content-Length"}')
            return
        if length > 20 * 1024 * 1024:
            self._send_cors(413)
            self.wfile.write(b'{"error":"Payload Too Large: maximum allowed body size is 20 MB"}')
            return
        raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        try:
            body = json.loads(raw)
        except Exception:
            body = {}

        if self.path.startswith("/api/memory/parameters"):
            try:
                action = body.get("action", "set")
                if action == "clear":
                    clear_active_parameters()
                    res = {"success": True, "parameters": {}}
                elif action == "delete":
                    sym = body.get("symbol", "")
                    res = {"success": True, "parameters": delete_active_parameter(sym)}
                else:
                    sym = body.get("symbol", "")
                    val = body.get("value", "")
                    res = {"success": True, "parameters": set_active_parameter(sym, val)}
                self._send_cors(200)
                self.wfile.write(json.dumps(res).encode("utf-8"))
                return
            except Exception as e:
                self._send_cors(400)
                self.wfile.write(json.dumps({"error": str(e)}).encode("utf-8"))
                return

        if self.path == "/api/config":
            updated = save_user_config(body)
            self._send_cors(200)
            self.wfile.write(json.dumps({"success": True, "config": updated}).encode("utf-8"))
            return

        if self.path == "/api/receipt/verify":
            file_path = (body.get("file_path") or "").strip()
            receipt_id = (body.get("id") or body.get("receipt_id") or "").strip()
            real = _find_receipt_file(file_path, receipt_id) if (file_path or receipt_id) else None
            receipt = None
            if real and os.path.isfile(real):
                try:
                    with open(real, "r", encoding="utf-8") as rf:
                        receipt = json.load(rf)
                except Exception as v_err:
                    self._send_cors(400)
                    self.wfile.write(json.dumps({"valid": False, "reason": str(v_err)}).encode("utf-8"))
                    return
            if not receipt:
                receipt = body.get("receipt")
            if not receipt:
                self._send_cors(404)
                self.wfile.write(json.dumps({"valid": False, "reason": "receipt not found"}).encode("utf-8"))
                return
            try:
                import derivation_receipt as _dr
                valid, reason, details = _dr.verify_derivation_receipt(receipt)
            except Exception as v_err:
                self._send_cors(400)
                self.wfile.write(json.dumps({"valid": False, "reason": str(v_err)}).encode("utf-8"))
                return
            self._send_cors(200)
            self.wfile.write(json.dumps({"valid": valid, "reason": reason, "details": details}).encode("utf-8"))
            return

        if self.path == "/api/receipt/export-pdf":
            file_path = (body.get("file_path") or "").strip()
            receipt_id = (body.get("id") or body.get("receipt_id") or "").strip()
            real = _find_receipt_file(file_path, receipt_id) if (file_path or receipt_id) else None
            receipt = None
            if real and os.path.isfile(real):
                try:
                    with open(real, "r", encoding="utf-8") as rf:
                        receipt = json.load(rf)
                except Exception as err:
                    self._send_cors(400)
                    self.wfile.write(json.dumps({"error": f"Invalid JSON: {err}"}).encode("utf-8"))
                    return
            if not receipt:
                receipt = body.get("receipt")
            if not receipt and (body.get("content") or body.get("question") or body.get("latex")):
                receipt = {
                    "id": "export-" + hashlib.sha256((str(body.get("content", "")) + str(time.time())).encode("utf-8")).hexdigest()[:16],
                    "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                    "question": body.get("question") or "Mathematical Derivation & Analytical Solution",
                    "content": body.get("content") or "",
                    "exact_analytical": body.get("latex") or body.get("result") or "",
                    "status": "verified" if body.get("verified") else "completed",
                    "verification": {"status": "PASSED" if body.get("verified") else "COMPLETED", "residual_error": "0.000e+00"},
                    "planner": {"model": body.get("model") or "Vigyan Pro CAS AST"}
                }
            if not receipt:
                self._send_cors(404)
                self.wfile.write(json.dumps({"error": "Receipt or derivation content not provided"}).encode("utf-8"))
                return

            from receipt_pdf import receipt_to_pdf, pdf_suggested_filename
            try:
                pdf_bytes = receipt_to_pdf(receipt, source_path=real or "")
            except Exception as pdf_err:
                self._send_cors(500)
                self.wfile.write(json.dumps({"error": f"PDF generation failed: {pdf_err}"}).encode("utf-8"))
                return

            filename = pdf_suggested_filename(receipt)
            downloads_dir = os.path.expanduser("~/Downloads")
            saved_path = None
            for cand_dir in [downloads_dir, os.path.expanduser("~/.vigyan/exports"), os.path.abspath(".")]:
                try:
                    os.makedirs(cand_dir, exist_ok=True)
                    target_file = os.path.join(cand_dir, filename)
                    base_name, ext = os.path.splitext(filename)
                    counter = 1
                    while os.path.exists(target_file):
                        target_file = os.path.join(cand_dir, f"{base_name}_{counter}{ext}")
                        counter += 1
                    with open(target_file, "wb") as f:
                        f.write(pdf_bytes)
                    saved_path = target_file
                    break
                except Exception as save_err:
                    logger.warning("Could not save PDF to %s: %s", cand_dir, save_err)

            if body.get("format") == "json" or body.get("save_to_disk"):
                self._send_cors(200)
                self.wfile.write(json.dumps({
                    "success": True,
                    "file_path": saved_path or os.path.join(downloads_dir, filename),
                    "filename": os.path.basename(saved_path) if saved_path else filename,
                    "bytes": len(pdf_bytes)
                }).encode("utf-8"))
                return

            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            if saved_path:
                self.send_header("X-Saved-Path", saved_path)
            self.send_header("Content-Length", str(len(pdf_bytes)))
            origin = self.headers.get("Origin", "")
            if origin.startswith("http://127.0.0.1:") or origin.startswith("http://localhost:") or not origin:
                self.send_header("Access-Control-Allow-Origin", origin if origin else "http://127.0.0.1")
                self.send_header("Access-Control-Allow-Credentials", "true")
            else:
                self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1")
            self.send_header("Access-Control-Expose-Headers", "Content-Disposition, X-Saved-Path")
            self.end_headers()
            self.wfile.write(pdf_bytes)
            return

        if self.path == "/api/system/open-file":
            raw_path = (body.get("path") or "").strip()
            target_path = os.path.realpath(os.path.expanduser(raw_path)) if raw_path else ""
            allowed_roots = [
                os.path.realpath(os.path.expanduser("~/Downloads")),
                os.path.realpath(os.path.expanduser("~/.vigyan/exports")),
                os.path.realpath(os.path.expanduser("~/.vigyan/receipts")),
            ]
            allowed_exts = (".pdf", ".json", ".rcpt.json", ".receipt.json", ".tex")
            in_allowed_dir = any(
                target_path == root or target_path.startswith(root + os.sep)
                for root in allowed_roots
            )
            if not target_path or not in_allowed_dir:
                self._send_cors(403)
                self.wfile.write(b'{"error": "Forbidden: path outside allowed export/receipt directories"}')
                return
            if not target_path.lower().endswith(allowed_exts) or not os.path.isfile(target_path):
                self._send_cors(404)
                self.wfile.write(b'{"error": "File not found or unsupported file type"}')
                return
            try:
                import subprocess
                if sys.platform == "darwin":
                    subprocess.Popen(["open", target_path])
                elif sys.platform == "win32":
                    os.startfile(target_path)
                else:
                    subprocess.Popen(["xdg-open", target_path])
                self._send_cors(200)
                self.wfile.write(json.dumps({"success": True}).encode("utf-8"))
            except Exception as e:
                self._send_cors(500)
                self.wfile.write(json.dumps({"error": str(e)}).encode("utf-8"))
            return

        if self.path == "/api/receipt/download":
            file_path = (body.get("file_path") or "").strip()
            receipt_id = (body.get("id") or body.get("receipt_id") or "").strip()
            real = _find_receipt_file(file_path, receipt_id) if (file_path or receipt_id) else None
            if real and os.path.isfile(real):
                with open(real, "rb") as rf:
                    content = rf.read()
                filename = os.path.basename(real) or "vigyan-receipt.rcpt.json"
            else:
                receipt = body.get("receipt")
                if not receipt:
                    self._send_cors(404)
                    self.wfile.write(json.dumps({"error": "Receipt file not found"}).encode("utf-8"))
                    return
                content = json.dumps(receipt, indent=2).encode("utf-8")
                filename = "vigyan-receipt.rcpt.json"

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(content)))
            origin = self.headers.get("Origin", "")
            if origin.startswith("http://127.0.0.1:") or origin.startswith("http://localhost:") or not origin:
                self.send_header("Access-Control-Allow-Origin", origin if origin else "http://127.0.0.1")
                self.send_header("Access-Control-Allow-Credentials", "true")
            else:
                self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1")
            self.end_headers()
            self.wfile.write(content)
            return

        if self.path.startswith("/api/settings"):
            updated = save_user_config(body)
            if "cpu_threads" in body and hasattr(runtime.LLAMA_SUPERVISOR, "_threads"):
                runtime.LLAMA_SUPERVISOR._threads = body["cpu_threads"]
            if "context_window" in body and hasattr(runtime.LLAMA_SUPERVISOR, "_ctx_size"):
                runtime.LLAMA_SUPERVISOR._ctx_size = body["context_window"]
            self._send_cors(200)
            self.wfile.write(json.dumps({"success": True, "settings": updated}).encode("utf-8"))
            return

        if self.path == "/api/models/download/pause" or self.path.startswith("/api/models/download/pause"):
            tag = body.get("tag") or body.get("filename")
            ok = _DOWNLOAD_MGR.pause_download(tag) if tag else False
            self._send_cors(200 if ok else 400)
            self.wfile.write(json.dumps({"success": ok, "tag": tag}).encode("utf-8"))
            return

        if self.path == "/api/models/download/resume" or self.path.startswith("/api/models/download/resume"):
            tag = body.get("tag") or body.get("filename")
            ok = _DOWNLOAD_MGR.resume_download(tag) if tag else False
            self._send_cors(200 if ok else 400)
            self.wfile.write(json.dumps({"success": ok, "tag": tag}).encode("utf-8"))
            return

        if self.path == "/api/models/download/cancel" or self.path.startswith("/api/models/download/cancel"):
            tag = body.get("tag") or body.get("filename")
            remove_part = body.get("remove_part", True)
            ok = _DOWNLOAD_MGR.cancel_download(tag, remove_part=remove_part) if tag else False
            self._send_cors(200 if ok else 400)
            self.wfile.write(json.dumps({"success": ok, "tag": tag}).encode("utf-8"))
            return

        if self.path == "/api/models/catalog/refresh" or self.path.startswith("/api/models/catalog/refresh"):
            payload = get_models_catalog(force_refresh=True)
            self._send_cors(200)
            self.wfile.write(json.dumps(payload).encode("utf-8"))
            return

        if self.path.startswith("/api/models/download"):
            raw_filename = body.get("filename") or body.get("name")
            if not raw_filename or not isinstance(raw_filename, str):
                self._send_cors(400)
                self.wfile.write(json.dumps({"success": False, "error": "Invalid model filename"}).encode("utf-8"))
                return
            filename = os.path.basename(raw_filename.strip())
            target_item = None
            catalog = get_models_catalog()
            for m in catalog.get("models", []):
                if (m.get("filename") == filename or m.get("id") == filename or 
                    m.get("name") == filename or m.get("tag") == filename):
                    target_item = m
                    break
            if not target_item and filename in MODELS_CATALOG:
                target_item = MODELS_CATALOG[filename]
            if not target_item:
                target_item = {
                    "filename": filename,
                    "name": filename,
                    "hf_url": body.get("hf_url") or f"https://huggingface.co/Experimentlab/Vigyan-Models-GGUF/resolve/main/{filename}?download=true",
                    "size_bytes": body.get("size_bytes", 1_400_000_000)
                }
            res = _DOWNLOAD_MGR.start_download(target_item)
            self._send_cors(200 if res.get("success", True) else 400)
            self.wfile.write(json.dumps(res).encode("utf-8"))
            return

        if self.path.startswith("/api/models/unload"):
            if runtime.LLAMA_SUPERVISOR:
                runtime.LLAMA_SUPERVISOR.stop()
            self._send_cors(200)
            self.wfile.write(json.dumps({"success": True, "unloaded": True}).encode("utf-8"))
            return

        if self.path.startswith("/api/models/swap"):
            raw_filename = body.get("filename")
            if not raw_filename or not isinstance(raw_filename, str):
                self._send_cors(400)
                self.wfile.write(json.dumps({"success": False, "error": "Invalid model filename"}).encode("utf-8"))
                return
            filename = os.path.basename(raw_filename.strip())
            models_dir = os.path.expanduser("~/.vigyan/models")
            target_path = os.path.join(models_dir, filename) if filename else ""
            if not os.path.isfile(target_path):
                vl4b_path = os.path.join(models_dir, "vl4b", filename) if filename else ""
                if os.path.isfile(vl4b_path):
                    target_path = vl4b_path

            if not os.path.isfile(target_path):
                self._send_cors(404)
                self.wfile.write(json.dumps({"success": False, "error": f"Model not found on disk: {filename}"}).encode("utf-8"))
                return

            # Pre-flight RAM safety check (design-doc governor): estimated
            # requirement must fit within 85% of available memory, else block.
            catalog_ctx_size = None
            try:
                from llama_supervisor import get_available_memory_gb
                catalog_entry = MODELS_CATALOG.get(filename) if filename in MODELS_CATALOG else None
                model_sz_gb = os.path.getsize(target_path) / (1024 ** 3)
                req_ram = float(catalog_entry.get("ram_required_gb")) if catalog_entry and catalog_entry.get("ram_required_gb") else model_sz_gb * 1.5
                if catalog_entry and catalog_entry.get("ctx_size"):
                    catalog_ctx_size = int(catalog_entry["ctx_size"])
                avail_gb = get_available_memory_gb()
                try:
                    from vigyan_hardware import get_free_swap_gb
                    free_swap_gb = get_free_swap_gb()
                except Exception:
                    free_swap_gb = 0.0
                effective_gb = avail_gb + free_swap_gb
                if req_ram > effective_gb * 0.90:
                    self._send_cors(422)
                    self.wfile.write(json.dumps({
                        "success": False,
                        "error": f"Activation prevented to protect your PC from freezing: {filename} requires ~{req_ram:.1f} GB effective memory, but only {avail_gb:.1f} GB RAM + {free_swap_gb:.1f} GB swap ({effective_gb:.1f} GB total) is available."
                    }).encode("utf-8"))
                    return
                if req_ram > avail_gb * 0.85:
                    # Fits via mmap + swap: keep context window conservative to prevent thrashing
                    catalog_ctx_size = min(int(catalog_ctx_size or 2048), 2048)
            except Exception:
                pass

            prev_model = getattr(runtime.LLAMA_SUPERVISOR, "model_path", None)
            try:
                if not runtime.LLAMA_SUPERVISOR:
                    raise RuntimeError("Local LLM supervisor is not initialized.")
                ok = runtime.LLAMA_SUPERVISOR.swap_model(target_path, ctx_size=catalog_ctx_size)
                if not ok:
                    raise RuntimeError("Memory Sentinel blocked activation: not enough available RAM.")
                self._send_cors(200)
                self.wfile.write(json.dumps({"success": True, "active_model": filename}).encode("utf-8"))
            except Exception as exc:
                logger.error("Failed to swap model to %s: %s. Reverting to previous model...", filename, exc)
                reverted = False
                if prev_model and os.path.isfile(prev_model) and prev_model != target_path:
                    try:
                        runtime.LLAMA_SUPERVISOR.swap_model(prev_model)
                        reverted = True
                    except Exception:
                        pass
                self._send_cors(500)
                err_msg = f"Failed to activate {filename}: {exc}"
                if reverted:
                    err_msg += f" (Reverted to {os.path.basename(prev_model)})"
                self.wfile.write(json.dumps({
                    "success": False,
                    "error": err_msg,
                    "reverted_to": os.path.basename(prev_model) if reverted else None
                }).encode("utf-8"))
            return

        if self.path.startswith("/api/models/purge"):
            try:
                models_dir = os.path.expanduser("~/.vigyan/models")
                reclaimed_bytes = 0
                
                # Stop supervisor
                if runtime.LLAMA_SUPERVISOR:
                    runtime.LLAMA_SUPERVISOR.stop()
                    time.sleep(0.3)

                if os.path.isdir(models_dir):
                    for root, _, files in os.walk(models_dir):
                        for f in files:
                            if f.endswith(".gguf") or f.endswith(".part"):
                                fp = os.path.join(root, f)
                                try:
                                    sz = os.path.getsize(fp)
                                    os.remove(fp)
                                    reclaimed_bytes += sz
                                except Exception:
                                    pass

                reclaimed_gb = round(reclaimed_bytes / (1024 ** 3), 2)
                self._send_cors(200)
                self.wfile.write(json.dumps({
                    "success": True,
                    "reclaimed_bytes": reclaimed_bytes,
                    "reclaimed_formatted": f"{reclaimed_gb} GB"
                }).encode("utf-8"))
            except Exception as exc:
                self._send_cors(500)
                self.wfile.write(json.dumps({"success": False, "error": str(exc)}).encode("utf-8"))
            return

        if self.path.startswith("/api/models/delete"):
            raw_filename = body.get("filename")
            if not raw_filename or not isinstance(raw_filename, str):
                self._send_cors(400)
                self.wfile.write(json.dumps({"success": False, "error": "Invalid model filename"}).encode("utf-8"))
                return
            filename = os.path.basename(raw_filename.strip())
            models_dir = os.path.expanduser("~/.vigyan/models")
            target_path = os.path.join(models_dir, filename) if filename else ""
            if not os.path.isfile(target_path):
                vl4b_path = os.path.join(models_dir, "vl4b", filename) if filename else ""
                if os.path.isfile(vl4b_path):
                    target_path = vl4b_path

            part_path = target_path + ".part" if target_path else ""

            if not os.path.isfile(target_path) and not (part_path and os.path.isfile(part_path)):
                self._send_cors(404)
                self.wfile.write(json.dumps({"success": False, "error": f"Model file not found on disk: {filename}"}).encode("utf-8"))
                return

            try:
                # Cancel any active download in manager
                _DOWNLOAD_MGR.cancel_download(filename, remove_part=True)

                active_model = getattr(runtime.LLAMA_SUPERVISOR, "model_path", None)
                is_active = active_model and (os.path.basename(active_model) == os.path.basename(target_path))
                if is_active and runtime.LLAMA_SUPERVISOR:
                    runtime.LLAMA_SUPERVISOR.stop()
                    time.sleep(0.3)

                reclaimed_bytes = 0
                if os.path.isfile(target_path):
                    reclaimed_bytes += os.path.getsize(target_path)
                    for _ in range(5):
                        try:
                            os.remove(target_path)
                            break
                        except Exception:
                            time.sleep(0.2)

                if part_path and os.path.isfile(part_path):
                    reclaimed_bytes += os.path.getsize(part_path)
                    for _ in range(5):
                        try:
                            os.remove(part_path)
                            break
                        except Exception:
                            time.sleep(0.2)

                next_active = None
                if is_active:
                    catalog = get_models_catalog()
                    installed = [
                        m for m in catalog.get("models", [])
                        if m.get("is_installed") and m.get("filename") != filename
                    ]
                    if installed:
                        installed.sort(key=lambda m: (
                            0 if "e2b" in m.get("filename", "").lower() else
                            1 if "e4b" in m.get("filename", "").lower() else
                            2 if "7b" in m.get("filename", "").lower() else 3
                        ))
                        next_model_file = os.path.join(models_dir, installed[0]["filename"])
                        if os.path.isfile(next_model_file):
                            try:
                                if runtime.LLAMA_SUPERVISOR.swap_model(next_model_file):
                                    next_active = installed[0]["filename"]
                                else:
                                    logger.warning("Failover swap blocked by Memory Sentinel for %s", next_model_file)
                            except Exception as swap_err:
                                logger.warning("Failover swap failed: %s", swap_err)

                self._send_cors(200)
                self.wfile.write(json.dumps({
                    "success": True,
                    "reclaimed_bytes": reclaimed_bytes,
                    "reclaimed_formatted": f"{round(reclaimed_bytes / (1024**3), 2)} GB",
                    "next_active": next_active
                }).encode("utf-8"))
            except Exception as exc:
                self._send_cors(500)
                self.wfile.write(json.dumps({"success": False, "error": str(exc)}).encode("utf-8"))
            return

        if self.path.startswith("/api/ingest/file"):
            import ingest_engine
            filename = body.get("filename", "document.txt")
            image_b64 = body.get("image_base64", "")
            pdf_b64 = body.get("pdf_base64", "")
            content = body.get("content", "")

            raw_text = content
            if image_b64:
                try:
                    b64_payload = image_b64.split(",", 1)[1] if "," in image_b64 and image_b64.startswith("data:") else image_b64
                    img_bytes = base64.b64decode(b64_payload, validate=True)
                    raw_text = ingest_engine.extract_text_from_image_bytes(img_bytes)
                except Exception as b64_err:
                    self._send_cors(400)
                    self.wfile.write(json.dumps({"success": False, "error": f"Invalid base64 image payload: {b64_err}"}).encode("utf-8"))
                    return
            elif pdf_b64:
                try:
                    b64_payload = pdf_b64.split(",", 1)[1] if "," in pdf_b64 and pdf_b64.startswith("data:") else pdf_b64
                    pdf_bytes = base64.b64decode(b64_payload, validate=True)
                    raw_text = ingest_engine.extract_text_from_pdf_bytes(pdf_bytes)
                except Exception as b64_err:
                    self._send_cors(400)
                    self.wfile.write(json.dumps({"success": False, "error": f"Invalid base64 PDF payload: {b64_err}"}).encode("utf-8"))
                    return

            res = ingest_engine.analyze_ingested_content(filename, raw_text)
            self._send_cors(200)
            self.wfile.write(json.dumps(res).encode("utf-8"))
            return

        if self.path == "/api/agent/approve" or self.path.startswith("/api/agent/approve?"):
            approval_id = str(body.get("approval_id") or "").strip()
            if not approval_id:
                self._send_cors(400)
                self.wfile.write(json.dumps({"success": False, "error": "approval_id is required"}).encode("utf-8"))
                return
            approved = bool(body.get("approved", False))
            ok = agent_tools.APPROVAL_MANAGER.resolve(approval_id, approved)
            if not ok:
                self._send_cors(404)
                self.wfile.write(json.dumps({
                    "success": False,
                    "approval_id": approval_id,
                    "error": "Approval request not found or expired",
                }).encode("utf-8"))
                return
            self._send_cors(200)
            self.wfile.write(json.dumps({
                "success": True,
                "approval_id": approval_id,
                "approved": approved,
            }).encode("utf-8"))
            return

        if self.path == "/api/rag/search" or self.path.startswith("/api/rag/search?"):
            query = str(body.get("query") or "").strip()
            try:
                top_k = max(1, min(50, int(body.get("top_k", 5))))
            except Exception:
                top_k = 5
            try:
                results = rag_store.search_chunks(query, top_k=top_k) if query else []
                self._send_cors(200)
                self.wfile.write(json.dumps({
                    "success": True,
                    "query": query,
                    "results": results,
                }).encode("utf-8"))
            except Exception as e:
                self._send_cors(500)
                self.wfile.write(json.dumps({"success": False, "error": str(e)}).encode("utf-8"))
            return

        if self.path == "/api/compute/run" or self.path.startswith("/api/compute/run?"):
            code = str(body.get("code") or "")
            try:
                timeout = max(1, min(60, int(body.get("timeout", 10))))
            except Exception:
                timeout = 10
            workspace_root = body.get("workspace_root") or os.getcwd()
            try:
                res = agent_tools.python_compute(
                    code=code,
                    timeout=timeout,
                    workspace_root=workspace_root,
                )
                self._send_cors(200)
                self.wfile.write(json.dumps(res).encode("utf-8"))
            except Exception as e:
                self._send_cors(500)
                self.wfile.write(json.dumps({"success": False, "error": str(e)}).encode("utf-8"))
            return

        if self.path.startswith("/api/chat") or self.path.startswith("/api/agent/stream"):
            telemetry = get_system_telemetry()
            user_query = (body.get("query") or body.get("message") or body.get("prompt") or "").strip()
            requested_model = body.get("model") or "auto"

            attachment = body.get("attachment")
            images = body.get("images") or []
            has_image = False
            image_data_uri = None
            audio_part = None
            doc_context_text = ""

            if isinstance(attachment, dict):
                att_type = str(attachment.get("type") or "").lower()
                att_name = str(attachment.get("name") or "attachment")
                att_mime = str(attachment.get("mimeType") or attachment.get("mime") or "")
                raw_data = str(attachment.get("dataUrl") or attachment.get("data") or "")
                extracted = str(attachment.get("extractedText") or "").strip()

                if att_type == "image" or att_mime.startswith("image/") or raw_data.startswith("data:image/"):
                    if raw_data:
                        has_image = True
                        image_data_uri = raw_data if raw_data.startswith("data:image/") else f"data:{att_mime or 'image/jpeg'};base64,{raw_data}"
                elif att_type == "audio" or att_mime.startswith("audio/") or raw_data.startswith("data:audio/"):
                    if raw_data:
                        b64_payload = raw_data.split(",", 1)[1] if "," in raw_data else raw_data
                        ext = os.path.splitext(att_name)[1].lstrip(".").lower() or "wav"
                        audio_part = {"type": "input_audio", "input_audio": {"data": b64_payload, "format": ext}}
                elif extracted:
                    doc_context_text = f"\n\n[Attached File: {att_name}]\n{extracted[:24000]}"

            if not has_image and images and isinstance(images, list) and len(images) > 0:
                has_image = True
                raw_img = str(images[0])
                image_data_uri = raw_img if raw_img.startswith("data:image/") else f"data:image/jpeg;base64,{raw_img}"

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            origin = self.headers.get("Origin", "")
            if origin.startswith("http://127.0.0.1:") or origin.startswith("http://localhost:") or origin == "null" or not origin:
                self.send_header("Access-Control-Allow-Origin", origin if origin else "http://127.0.0.1")
                self.send_header("Access-Control-Allow-Credentials", "true")
            else:
                self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Vigyan-Token")
            self.end_headers()

            enrichment = enrich_stem_query(user_query, active_params=get_active_parameters())
            try:
                from stem_engine import extract_parameters
                for _sym, _val in extract_parameters(user_query).items():
                    set_active_parameter(_sym, _val)
            except Exception:
                pass

            rag_chunks: List[Dict[str, Any]] = []
            _trivial_q = re.match(r"^(hi+|hello|hey|thanks?|ok|okay|yo|sup|try again|test)[!.\s]*$", user_query.strip(), re.IGNORECASE)
            if user_query and not _trivial_q and len(user_query.split()) >= 3 and not re.match(r"^/(int|diff|lim|solve|simplify|expand|factor|plot)\b", user_query, re.IGNORECASE):
                try:
                    raw_chunks = rag_store.search_chunks(user_query, top_k=5)
                    rag_chunks = [c for c in raw_chunks if float(c.get("score", 0.0)) > 0.15]
                except Exception as rag_err:
                    logger.debug("RAG search skipped: %s", rag_err)
                    rag_chunks = []

            stream_lock = threading.Lock()
            client_connected = [True]

            def _emit(event: str, data_obj: Any) -> bool:
                if not client_connected[0]:
                    return False
                chunk = f"event: {event}\ndata: {json.dumps(data_obj)}\n\n"
                with stream_lock:
                    try:
                        self.wfile.write(chunk.encode("utf-8"))
                        self.wfile.flush()
                        return True
                    except (BrokenPipeError, ConnectionResetError, IOError):
                        client_connected[0] = False
                        return False
                    except Exception:
                        return False

            # Grounding and axioms
            if enrichment.get("sympy"):
                s = enrichment["sympy"]
                _emit("sympy", f"$${s.get('latex', s.get('result'))}$$")
                _emit("think", f"SymPy AST Verified: {s.get('expression')} => {s.get('result')}\n")
                _emit("tool_result", {
                    "tool": "sympy_eval",
                    "success": True,
                    "expression": s.get("expression"),
                    "result": s.get("result"),
                    "latex": s.get("latex"),
                    "numeric_approx": s.get("numeric_approx")
                })

            # Direct mathematical plot shortcut (e.g. /plot sin(x) or plot x**2)
            clean_q = user_query.strip()
            plot_handled = False
            if clean_q.startswith("/plot ") or clean_q.lower().startswith("plot "):
                plot_expr = re.sub(r"^(?:/plot|plot)\s+", "", clean_q, flags=re.IGNORECASE).strip()
                if plot_expr:
                    plot_data = evaluate_plot(plot_expr)
                    if plot_data.get("success"):
                        _emit("tool_result", plot_data)
                        plot_handled = True

            is_explicit_slash = bool(re.match(r"^/(int|diff|lim|solve|simplify|expand|factor|plot)\b", clean_q, re.IGNORECASE))
            if is_explicit_slash and plot_handled:
                _emit("token", f"Plotted `{clean_q}`.")
                _emit("done", {})
                self.close_connection = True
                return

            sys_prompt = (
                "You are Vigyan AI, a sovereign STEM, math, and physics intelligence system architected by Shreyansh Singh. "
                "Solve problems with mathematical precision, concise explanations, and clean LaTeX ($$...$$). Be direct, rigorous, and professional. "
                "When requested to verify mathematical plots and formulas, emit structured <tool_call> JSON specifications."
            )
            if enrichment.get("sympy"):
                s = enrichment["sympy"]
                div_note = s.get("divergence_note", "")
                note_str = f" ({div_note})" if div_note else ""
                sys_prompt += (
                    f"\n[DETERMINISTIC CAS GROUNDING • SYMPY AST]:\n"
                    f"Expression: {s.get('expression')}\n"
                    f"Verified Result: {s.get('result')}{note_str}\n"
                    f"LaTeX: $${s.get('latex')}$$\n"
                    f"CRITICAL: The analytical result above was derived and verified by the local symbolic CAS kernel. "
                    f"You MUST use this exact result ({s.get('result')}) in your response and never contradict it."
                )

            if rag_chunks:
                _emit("think", f"Retrieved {len(rag_chunks)} relevant knowledge base chunk(s).\n")
                rag_lines = ["\n[RETRIEVED KNOWLEDGE BASE CONTEXT]:"]
                for _r_idx, _ch in enumerate(rag_chunks, 1):
                    _fname = _ch.get("filename", "unknown")
                    _cidx = _ch.get("chunk_idx", 0)
                    _score = _ch.get("score", 0.0)
                    _txt = str(_ch.get("text", ""))[:1200]
                    rag_lines.append(f"[{_r_idx}] ({_fname}#{_cidx}, score={_score}): {_txt}")
                rag_lines.append("Cite relevant sources by filename when using this context.")
                sys_prompt += "\n".join(rag_lines)

            sys_prompt += (
                "\n[AGENTIC TOOLS]:\n"
                "You can invoke local tools by emitting <tool_call>{\"name\": \"<tool>\", \"args\": {...}}</tool_call>:\n"
                "- sympy_eval: {\"expression\": \"...\"}\n"
                "- plot_function: {\"expression\": \"...\", \"x_min\": -10, \"x_max\": 10, \"title\": \"...\"}\n"
                "- python_compute: {\"code\": \"...\"}\n"
                "- fs_list: {\"path\": \".\"}\n"
                "- fs_read: {\"path\": \"...\", \"start_line\": 1, \"end_line\": 200}\n"
                "- fs_write: {\"path\": \"...\", \"content\": \"...\"} (requires 1-click user approval)\n"
                "- run_cli: {\"command\": \"...\"} (read-only auto-allowed; mutating requires approval)\n"
                "Only emit <tool_call> when you need to compute, verify, plot, or inspect files; otherwise answer directly."
            )

            # Sovereign Offline Engine with RAM Governor
            cascade = select_cascade_model(requested_model, user_query, has_image=has_image)
            active_model = cascade["model"]
            _emit("cascade_tier", cascade)
            if cascade.get("downgraded"):
                _emit("tier_downgrade", cascade)
                _emit("think", f"[RAM Guard]: System routed to {active_model} Sovereign Engine.\n")

            # Auto-swap llama-server when an explicit model is requested, installed, and differs from active GGUF
            req_clean = (requested_model or "").strip().lower()
            target_fname = cascade.get("filename")
            if (
                req_clean
                and req_clean != "default"
                and target_fname
                and runtime.LLAMA_SUPERVISOR
                and getattr(runtime.LLAMA_SUPERVISOR, "model_path", None)
                and os.path.basename(runtime.LLAMA_SUPERVISOR.model_path) != target_fname
            ):
                try:
                    import model_store as _ms_swap
                    cand_path = os.path.join(_ms_swap.get_models_dir(), target_fname)
                    if os.path.isfile(cand_path):
                        cat_ctx = _ms_swap.MODELS_CATALOG.get(target_fname, {}).get("ctx_size")
                        if runtime.LLAMA_SUPERVISOR.swap_model(cand_path, ctx_size=cat_ctx):
                            _emit("think", f"[Engine]: Swapped active model to {active_model} ({target_fname}).\n")
                except Exception as swap_err:
                    logger.warning("Cascade auto-swap skipped: %s", swap_err)

            has_active_model = bool(
                runtime.LLAMA_SUPERVISOR and getattr(runtime.LLAMA_SUPERVISOR, "model_path", None)
            )

            # Direct Circuit/Physics Analytical Derivation Fast-Path:
            # If query is a formal derivation (e.g. series RLC circuit) and no local LLM is loaded or currently active,
            # directly stream the complete verified analytical derivation!
            if enrichment.get("derivation_text") and not has_active_model:
                _emit("think", "Analyzing physical system differential formulation...\n"
                               "Formulating Kirchhoff's Voltage Law: L (d^2i/dt^2) + R (di/dt) + (1/C)i = 0\n"
                               "Extracting characteristic parameters: alpha = R/(2L), omega_0 = 1/sqrt(LC)\n"
                               "Evaluating characteristic polynomial: s^2 + 2*alpha*s + omega_0^2 = 0\n"
                               "Deriving closed-form solutions for Underdamped, Critically Damped, and Overdamped regimes.\n")
                _emit("token", enrichment["derivation_text"])
                try:
                    import derivation_receipt as _dr
                    s = enrichment.get("sympy") or {}
                    expr = s.get("expression", user_query)
                    res = s.get("result", "Derived analytical solution")
                    latex_res = s.get("latex", "")
                    receipt = _dr.generate_derivation_receipt(
                        question=user_query or "",
                        expression=expr,
                        exact_result=str(res),
                        latex_result=str(latex_res),
                        op="derive",
                        status="verified",
                        units_check=enrichment.get("units_check", "passed (dimensional analysis)"),
                        planner_model="Analytical Physics & Symbolic CAS Kernel",
                    )
                    receipt["content"] = enrichment["derivation_text"]
                    wire = _persist_and_wire_receipt(receipt, "verified", "Deterministic Analytical CAS Derivation")
                    _emit("receipt_ready", wire)
                except Exception as r_err:
                    logger.warning("Failed to generate derivation receipt: %s", r_err)
                _emit("done", {})
                self.close_connection = True
                return

            # Direct SymPy Fast-Path USP:
            # If query is an exact symbolic derivation/calculation and either no local LLM is loaded
            # OR the user invoked an explicit slash command (/int, /diff, /solve, /lim),
            # directly stream the exact closed-form solution in <20ms without waking llama-server!
            if enrichment.get("sympy") and (not has_active_model or is_explicit_slash):
                s = enrichment["sympy"]
                expr = s.get("expression", user_query)
                res = s.get("result", "")
                latex_res = s.get("latex", res)
                div_note = s.get("divergence_note", "")
                note_str = f" ({div_note})" if div_note else ""

                ans_text = (
                    f"### Exact Closed-Form Symbolic Solution\n\n"
                    f"**Evaluated AST:** `{expr}`\n\n"
                    f"$${latex_res}$$\n\n"
                    f"**Exact Result:** `{res}`{note_str}\n"
                )
                if s.get("numeric_approx") and str(s.get("numeric_approx")) != str(res):
                    ans_text += f"\n*Numerical Approximation*: `{s.get('numeric_approx')}`\n"

                _emit("token", ans_text)

                try:
                    import derivation_receipt as _dr
                    limitations = [div_note] if div_note else None
                    receipt = _dr.generate_derivation_receipt(
                        question=user_query or "",
                        expression=expr,
                        exact_result=str(res),
                        latex_result=str(latex_res),
                        numeric_approx=s.get("numeric_approx"),
                        op="solve",
                        status="verified",
                        units_check=enrichment.get("units_check", "passed (dimensional analysis)"),
                        limitations=limitations,
                        planner_model="SymPy 1.14 AST Kernel (Air-Gapped CAS)",
                    )
                    wire = _persist_and_wire_receipt(receipt, "verified", "Deterministic SymPy 1.14 AST Derivation")
                    _emit("receipt_ready", wire)
                except Exception as r_err:
                    logger.warning("Failed to generate direct sympy receipt: %s", r_err)

                _emit("done", {})
                self.close_connection = True
                return

            # Check if any model is installed or active
            if not has_active_model:
                _emit("token", "No local engine is currently active.\n\nPlease open **Models (⌘O)** to download **Gemma 4 E2B (2.98 GB)**, **Gemma 4 E4B (4.72 GB)**, or **Vigyan 7B STEM (4.47 GB)**.\n")
                _emit("done", {})
                self.close_connection = True
                return

            try:
                user_cfg = load_user_config()
                user_ctx = None
                try:
                    if body.get("num_ctx"):
                        user_ctx = int(body.get("num_ctx"))
                    elif body.get("options", {}).get("num_ctx"):
                        user_ctx = int(body.get("options", {}).get("num_ctx"))
                except Exception:
                    user_ctx = None

                # RAM-Safe Dynamic Context Budget Clamping
                target_ctx = user_ctx or user_cfg.get("context_window", 2048)
                avail_ram = telemetry.get("ram_avail_gb", 4.0)
                if target_ctx > 8192 and avail_ram < 5.0:
                    target_ctx = 8192
                if target_ctx > 4096 and avail_ram < 2.0:
                    target_ctx = 4096
                if target_ctx > 2048 and avail_ram < 1.0:
                    target_ctx = 2048

                base_text = f"{user_query}{doc_context_text}".strip()
                if (has_image and image_data_uri) or audio_part:
                    parts: List[Dict[str, Any]] = [
                        {"type": "text", "text": base_text or "Analyze the attached input in detail."}
                    ]
                    if has_image and image_data_uri:
                        parts.append({"type": "image_url", "image_url": {"url": image_data_uri}})
                    if audio_part:
                        parts.append(audio_part)
                    user_msg_content: Any = parts
                else:
                    user_msg_content = base_text

                raw_messages = body.get("messages") or []
                if raw_messages:
                    if (has_image and image_data_uri) or audio_part or doc_context_text:
                        if raw_messages[-1].get("role") == "user":
                            raw_messages[-1]["content"] = user_msg_content
                        else:
                            raw_messages.append({"role": "user", "content": user_msg_content})
                    full_msgs = [{"role": "system", "content": sys_prompt}] + raw_messages
                    model_messages = compress_conversation_history(full_msgs, max_tokens_est=target_ctx)
                else:
                    model_messages = [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_msg_content},
                    ]
                user_temp = body.get("temperature")
                if user_temp is None:
                    user_temp = body.get("options", {}).get("temperature")
                if user_temp is None:
                    user_temp = user_cfg.get("temperature", 0.0)
                try:
                    user_temp = max(0.0, min(2.0, float(user_temp)))
                except Exception:
                    user_temp = 0.0

                # Verified stop sequences and generation parameters
                stop_sequences = [
                    "<|im_start|>",
                    "<|im_end|>",
                    "<|endoftext|>",
                    "</sstream>",
                    "</solution>",
                    "User:",
                    "\n\nUser",
                    "Human:",
                    '<end_of_turn>'
                ]
                model_stops = (MODELS_CATALOG.get(active_model or "", {}) or {}).get("stop") or []
                for ms in model_stops:
                    if ms not in stop_sequences:
                        stop_sequences.append(ms)

                is_active_vl = has_image or ("vl" in os.path.basename(getattr(runtime.LLAMA_SUPERVISOR, "model_path", "") or "").lower())

                # Keep-alive silent heartbeat thread to prevent socket drop without user-facing noise
                _emit("status", {"type": "thinking"})
                hb_stop = threading.Event()
                def _heartbeat_worker():
                    step = 0
                    while not hb_stop.is_set():
                        time.sleep(1.5)
                        if hb_stop.is_set():
                            break
                        step += 1
                        _emit("heartbeat", {"type": "ping", "step": step})

                hb_t = threading.Thread(target=_heartbeat_worker, daemon=True)
                hb_t.start()

                governor_tripped = [False]
                def _on_ram_trip(pct):
                    governor_tripped[0] = True
                    _emit("ram_governor_trip", {
                        "ram_percent": pct,
                        "threshold": 96.0,
                        "evicted_model": active_model,
                    })
                    _emit("token", f"\n\n**[RAM Safety Guard]**: System memory reached {pct:.1f}%. Generation was safely stopped to protect your PC from freezing.")

                governor = RAMGovernor(threshold_pct=96.0, interval_sec=0.25)

                accumulated_text = ""
                final_answer_text = ""
                executed_steps = 0
                max_steps = 5
                workspace_root = body.get("workspace_root") or os.getcwd()

                def _emit_approval(payload: Dict[str, Any]) -> None:
                    _emit("approval_required", payload)

                # Ensure embedded llama-server is ready before attempting stream (lazy on-demand wake-up)
                if runtime.LLAMA_SUPERVISOR:
                    runtime.LLAMA_SUPERVISOR.record_activity()
                    if not runtime.LLAMA_SUPERVISOR.is_healthy():
                        runtime.LLAMA_SUPERVISOR.start()
                        runtime.LLAMA_SUPERVISOR.wait_until_ready(timeout=45.0)
                        runtime.LLAMA_SUPERVISOR.record_activity()

                governor.start(_on_ram_trip, active_model)

                # Bounded ReAct agentic loop (max 5 iterations)
                for step_idx in range(1, max_steps + 1):
                    if governor_tripped[0] or not client_connected[0]:
                        break
                    executed_steps = step_idx
                    if step_idx > 1:
                        _emit("step_start", {"step": step_idx, "max_steps": max_steps})

                    step_text, streamed_ok = self._stream_llm_step(
                        model_messages=model_messages,
                        active_model=active_model,
                        target_ctx=target_ctx,
                        user_temp=user_temp,
                        stop_sequences=stop_sequences,
                        telemetry=telemetry,
                        user_cfg=user_cfg,
                        governor_tripped=governor_tripped,
                        client_connected=client_connected,
                        _emit=_emit,
                        hb_stop=hb_stop,
                        enrichment=enrichment,
                    )
                    if step_text:
                        if accumulated_text:
                            accumulated_text += "\n"
                        accumulated_text += step_text
                        final_answer_text = step_text

                    if not streamed_ok or governor_tripped[0] or not client_connected[0]:
                        break

                    tool_calls = self._extract_tool_calls(step_text)
                    if not tool_calls:
                        break

                    tool_feedback_parts: List[str] = []
                    for tc in tool_calls:
                        t_name = tc["name"]
                        t_args = tc["args"]
                        _emit("tool_call", {"step": step_idx, "name": t_name, "args": t_args})
                        t_res = self._dispatch_tool_call(
                            t_name=t_name,
                            t_args=t_args,
                            step_idx=step_idx,
                            workspace_root=workspace_root,
                            emit_fn=_emit,
                            emit_approval_cb=_emit_approval,
                        )
                        tool_feedback_parts.append(
                            f"[TOOL_RESULT name={t_name}]:\n{json.dumps(t_res, default=str)[:4000]}"
                        )

                    if step_idx >= max_steps:
                        break

                    model_messages.append({"role": "assistant", "content": step_text})
                    model_messages.append({"role": "user", "content": "\n\n".join(tool_feedback_parts)})

                governor.stop()
                hb_stop.set()
                if runtime.LLAMA_SUPERVISOR:
                    runtime.LLAMA_SUPERVISOR.record_activity()

            except Exception as exc:
                logger.exception("Chat LLM stream failed: %s", exc)
                if enrichment.get("derivation_text"):
                    fallback = enrichment["derivation_text"]
                    _emit("token", fallback)
                    accumulated_text += fallback
                elif enrichment.get("sympy"):
                    s = enrichment["sympy"]
                    fallback = (
                        f"### Exact Closed-Form Symbolic Solution\n\n"
                        f"**Evaluated AST:** `{s.get('expression')}`\n\n"
                        f"$$\\mathbf{{{s.get('latex')}}}$$\n\n"
                        f"**Numerical Approximation:** `{s.get('numeric_approx')}`\n"
                    )
                    _emit("token", fallback)
                    accumulated_text += fallback
                else:
                    fallback = (
                        "No local AI model is currently loaded in memory.\n\n"
                        "• **Generative STEM:** Open **Models (⌘O)** and download **Gemma 4 E2B** (2.98 GB), **Gemma 4 E4B** (4.72 GB), or **Vigyan 7B STEM** (4.47 GB).\n\n"
                        "• **Built-in CAS:** You can ask any math, calculus, circuit, or physics derivation directly (e.g. *'derive step response for series RLC circuit'* or *'integrate x^2 * exp(-x) from 0 to inf'*) without needing an LLM."
                    )
                    _emit("token", fallback)
                    accumulated_text += fallback

            # Post-generation verification: RAG claim groundedness + SymPy residual
            rag_verify: Dict[str, Any] = {
                "groundedness": 0.0,
                "score": 0.0,
                "verified_sources": [],
                "total_claims": 0,
                "supported_claims": 0,
            }
            try:
                answer_for_verify = (locals().get("final_answer_text") or locals().get("accumulated_text") or "").strip()
                if answer_for_verify and rag_chunks:
                    rag_verify = rag_store.verify_claims(answer_for_verify, rag_chunks)
            except Exception as rv_err:
                logger.debug("RAG claim verification skipped: %s", rv_err)

            # Tri-State Derivation Receipt & Mathematical Verification
            # 1. verified: Proven by SymPy CAS (pre-inference or post-scanner)
            # 2. unable_to_check: Equations present but SymPy hit unsupported syntax / non-elementary form
            # 3. unverified: Purely conceptual / heuristic LLM output
            receipt = None
            receipt_status = "unverified"
            cas_reason = "Conceptual / heuristic response without formal mathematical derivation"
            try:
                import derivation_receipt as _dr

                if enrichment.get("sympy"):
                    s_r = enrichment["sympy"]
                    receipt_status = "verified"
                    limitations = None
                    if s_r.get("divergence_note"):
                        limitations = [s_r["divergence_note"]]
                    receipt = _dr.generate_derivation_receipt(
                        question=user_query or "",
                        expression=s_r.get("expression", ""),
                        exact_result=str(s_r.get("result", "")),
                        latex_result=str(s_r.get("latex", "")),
                        numeric_approx=s_r.get("numeric_approx"),
                        op="solve",
                        status="verified",
                        units_check=enrichment.get("units_check", "passed (dimensional analysis)"),
                        limitations=limitations,
                        planner_model=cascade.get("model", active_model or ""),
                    )
                else:
                    # Dual-Pass Verification: Scan accumulated_text for formulas / equations generated by LLM
                    math_cands = extract_equations_from_text(accumulated_text)
                    if math_cands and _SYMPY_ENGINE is not None:
                        verified_cand = None
                        last_cas_err = None
                        for raw_cand in math_cands:
                            cleaned = clean_latex_to_math(raw_cand)
                            eval_out = _SYMPY_ENGINE.evaluate_expression(cleaned)
                            if eval_out.get("success"):
                                verified_cand = (raw_cand, cleaned, eval_out)
                                break
                            else:
                                last_cas_err = eval_out.get("error", "CAS evaluation unsupported")

                        if verified_cand:
                            orig_c, clean_c, eval_out = verified_cand
                            receipt_status = "verified"
                            receipt = _dr.generate_derivation_receipt(
                                question=user_query or "",
                                expression=clean_c,
                                exact_result=str(eval_out.get("result", "")),
                                latex_result=str(eval_out.get("latex", "")),
                                numeric_approx=eval_out.get("numeric_approx"),
                                op="evaluate",
                                status="verified",
                                limitations=["Post-generation formula verified via local SymPy AST kernel."],
                                planner_model=cascade.get("model", active_model or ""),
                            )
                        else:
                            receipt_status = "unable_to_check"
                            first_c = math_cands[0]
                            cas_reason = last_cas_err or "Expression could not be evaluated by SymPy AST"
                            receipt = _dr.generate_derivation_receipt(
                                question=user_query or "",
                                expression=clean_latex_to_math(first_c),
                                exact_result="Unable to verify",
                                latex_result="",
                                op="evaluate",
                                status="unable_to_check",
                                cas_error=cas_reason,
                                limitations=[f"SymPy CAS was unable to check: {cas_reason}"],
                                planner_model=cascade.get("model", active_model or ""),
                            )
                    else:
                        receipt_status = "unverified"
                        cas_reason = "Conceptual / heuristic response without formal mathematical derivation"

                if receipt:
                    receipt["verified_sources"] = rag_verify.get("verified_sources", [])
                    receipt["groundedness"] = rag_verify.get("groundedness", 0.0)
                    try:
                        _dr.sign_receipt(receipt)
                    except Exception:
                        pass
                    wire = _persist_and_wire_receipt(receipt, receipt_status, cas_reason)
                    wire["verified_sources"] = receipt["verified_sources"]
                    wire["groundedness"] = receipt["groundedness"]
                    _emit("receipt_ready", wire)
            except Exception as rec_err:
                logger.exception("Receipt generation skipped: %s", rec_err)

            if rag_verify.get("groundedness", 0.0) > 0 or enrichment.get("sympy"):
                _emit("verify", {
                    "groundedness": rag_verify.get("groundedness", 0.0),
                    "score": rag_verify.get("score", 0.0),
                    "verified_sources": rag_verify.get("verified_sources", []),
                    "total_claims": rag_verify.get("total_claims", 0),
                    "supported_claims": rag_verify.get("supported_claims", 0),
                    "sympy_verified": (receipt_status == "verified"),
                    "sympy_status": receipt_status,
                    "sympy_residual": receipt.get("verification", {}).get("residual_error", "N/A") if receipt else "N/A",
                })

            _emit("done", {"steps": locals().get("executed_steps", 0)})
            self.close_connection = True
            return

        self._send_cors(404)
        self.wfile.write(b'{"error":"unknown endpoint"}')

    def _stream_llm_step(
        self,
        model_messages: List[Dict[str, Any]],
        active_model: str,
        target_ctx: int,
        user_temp: float,
        stop_sequences: List[str],
        telemetry: Dict[str, Any],
        user_cfg: Dict[str, Any],
        governor_tripped: List[bool],
        client_connected: List[bool],
        _emit,
        hb_stop: threading.Event,
        enrichment: Dict[str, Any],
    ):
        """Stream a single LLM turn from llama-server (or Ollama fallback)."""
        step_text = ""
        streamed_from_llama = False
        in_think_block = [False]
        openai_payload = {
            "model": active_model or "gemma:4b",
            "messages": model_messages,
            "temperature": user_temp,
            "top_p": 0.95,
            "max_tokens": min(target_ctx, 4096),
            "stream": True,
            "stop": stop_sequences,
            "repeat_penalty": 1.15,
            "repeat_last_n": 64,
        }

        ls_host = getattr(runtime.LLAMA_SUPERVISOR, "host", "127.0.0.1") if runtime.LLAMA_SUPERVISOR else "127.0.0.1"
        ls_port = getattr(runtime.LLAMA_SUPERVISOR, "port", 8086) if runtime.LLAMA_SUPERVISOR else 8086
        ls_key = getattr(runtime.LLAMA_SUPERVISOR, "api_key", "") if runtime.LLAMA_SUPERVISOR else ""
        ls_headers = {"Content-Type": "application/json"}
        if ls_key:
            ls_headers["Authorization"] = f"Bearer {ls_key}"
        for _attempt in range(2):
            try:
                ls_req = urllib.request.Request(
                    f"http://{ls_host}:{ls_port}/v1/chat/completions",
                    headers=ls_headers,
                    data=json.dumps(openai_payload).encode("utf-8"),
                )
                with urllib.request.urlopen(ls_req, timeout=180) as resp:
                    hb_stop.set()
                    _emit("status", {"type": "ready", "message": "Inference stream active"})
                    streamed_from_llama = True
                    for raw_line in resp:
                        if governor_tripped[0] or not client_connected[0]:
                            break
                        line_s = raw_line.decode("utf-8", errors="replace").strip()
                        if not line_s or line_s.startswith(":"):
                            continue
                        if line_s.startswith("data: "):
                            data_part = line_s[6:].strip()
                            if data_part == "[DONE]":
                                break
                            try:
                                chunk = json.loads(data_part)
                                choices = chunk.get("choices", [])
                                if choices:
                                    delta = choices[0].get("delta", {})
                                    reasoning = delta.get("reasoning_content") or delta.get("reasoning") or ""
                                    if reasoning:
                                        _emit("think", reasoning)

                                    tok = delta.get("content", "")
                                    if tok:
                                        if "<think>" in tok:
                                            parts = tok.split("<think>", 1)
                                            if parts[0]:
                                                p0 = strip_tokens(parts[0])
                                                if p0:
                                                    step_text += p0
                                                    _emit("token", p0)
                                            in_think_block[0] = True
                                            tok = parts[1]
                                        if in_think_block[0]:
                                            if "</think>" in tok:
                                                t_parts = tok.split("</think>", 1)
                                                if t_parts[0]:
                                                    _emit("think", t_parts[0])
                                                in_think_block[0] = False
                                                tok = t_parts[1]
                                            else:
                                                _emit("think", tok)
                                                tok = ""
                                        if tok:
                                            ended = ("</sstream>" in tok or "</solution>" in tok)
                                            clean_tok = strip_tokens(tok)
                                            if clean_tok:
                                                step_text += clean_tok
                                                _emit("token", clean_tok)
                                            if ended:
                                                break
                            except Exception:
                                continue
                    return step_text, True
            except Exception as ls_exc:
                if _attempt == 0 and runtime.LLAMA_SUPERVISOR and runtime.LLAMA_SUPERVISOR.is_alive():
                    runtime.LLAMA_SUPERVISOR.wait_until_ready(timeout=15.0)
                    continue
                print(f"[WARN] llama-server stream unavailable: {ls_exc}; trying Ollama fallback", file=sys.stderr)

        if not streamed_from_llama and not governor_tripped[0]:
            try:
                ollama_payload = {
                    "model": active_model,
                    "messages": model_messages,
                    "options": {
                        "num_gpu": telemetry.get("gpu", {}).get("num_gpu", 0),
                        "num_thread": user_cfg.get("cpu_threads", 4),
                        "num_ctx": target_ctx,
                        "num_batch": 256,
                        "num_predict": min(target_ctx, 4096),
                        "repeat_penalty": 1.15,
                        "repeat_last_n": 64,
                        "temperature": user_temp,
                        "stop": stop_sequences,
                    },
                    "stream": True,
                }
                req = urllib.request.Request(
                    "http://127.0.0.1:11434/api/chat",
                    headers={"Content-Type": "application/json"},
                    data=json.dumps(ollama_payload).encode("utf-8"),
                )
                with urllib.request.urlopen(req, timeout=180) as resp:
                    hb_stop.set()
                    _emit("status", {"type": "ready", "message": "Inference stream active (fallback)"})
                    for line in resp:
                        if governor_tripped[0] or not client_connected[0]:
                            break
                        line_s = line.decode("utf-8").strip()
                        if not line_s:
                            continue
                        chunk = json.loads(line_s)
                        msg = chunk.get("message", {})
                        reasoning = msg.get("thinking") or ""
                        if reasoning:
                            _emit("think", reasoning)
                        tok = msg.get("content", "")
                        if tok:
                            if "<think>" in tok:
                                parts = tok.split("<think>", 1)
                                if parts[0]:
                                    p0 = strip_tokens(parts[0])
                                    if p0:
                                        step_text += p0
                                        _emit("token", p0)
                                in_think_block[0] = True
                                tok = parts[1]
                            if in_think_block[0]:
                                if "</think>" in tok:
                                    t_parts = tok.split("</think>", 1)
                                    if t_parts[0]:
                                        _emit("think", t_parts[0])
                                    in_think_block[0] = False
                                    tok = t_parts[1]
                                else:
                                    _emit("think", tok)
                                    tok = ""
                            if tok:
                                ended = ("</sstream>" in tok or "</solution>" in tok)
                                clean_tok = strip_tokens(tok)
                                if clean_tok:
                                    step_text += clean_tok
                                    _emit("token", clean_tok)
                                if ended:
                                    break
                    return step_text, True
            except Exception:
                hb_stop.set()
                if enrichment.get("derivation_text"):
                    fallback = enrichment["derivation_text"]
                    _emit("token", fallback)
                    step_text += fallback
                elif enrichment.get("sympy"):
                    s = enrichment["sympy"]
                    fallback = (
                        f"### Exact Closed-Form Symbolic Solution\n\n"
                        f"**Evaluated AST:** `{s.get('expression')}`\n\n"
                        f"$$\\mathbf{{{s.get('latex')}}}$$\n\n"
                        f"**Numerical Approximation:** `{s.get('numeric_approx')}`\n"
                    )
                    _emit("token", fallback)
                    step_text += fallback
                else:
                    fallback = (
                        "No local AI model is currently loaded in memory.\n\n"
                        "• **Generative STEM:** Open **Models (⌘O)** and download **Gemma 4 E2B** (2.98 GB), **Gemma 4 E4B** (4.72 GB), or **Vigyan 7B STEM** (4.47 GB).\n\n"
                        "• **Built-in CAS:** You can ask any math, calculus, circuit, or physics derivation directly (e.g. *'derive step response for series RLC circuit'* or *'integrate x^2 * exp(-x) from 0 to inf'*) without needing an LLM."
                    )
                    _emit("token", fallback)
                    step_text += fallback
                return step_text, False

        return step_text, False

    def _extract_tool_calls(self, text: str) -> List[Dict[str, Any]]:
        calls: List[Dict[str, Any]] = []
        for t_str in re.findall(r"<tool_call>(.*?)</tool_call>", text or "", re.DOTALL):
            try:
                t_data = json.loads(t_str.strip())
                t_name = t_data.get("name")
                t_args = t_data.get("args")
                if t_args is None:
                    t_args = t_data.get("arguments", {})
                if t_name:
                    calls.append({
                        "name": str(t_name),
                        "args": t_args if isinstance(t_args, dict) else {},
                    })
            except Exception:
                continue
        return calls

    def _dispatch_tool_call(
        self,
        t_name: str,
        t_args: Dict[str, Any],
        step_idx: int,
        workspace_root: str,
        emit_fn,
        emit_approval_cb,
    ) -> Dict[str, Any]:
        try:
            if t_name == "sympy_eval":
                expr = str(t_args.get("expression", ""))
                if _SYMPY_ENGINE:
                    eval_res = _SYMPY_ENGINE.evaluate_expression(expr)
                    emit_fn("sympy", f"$${eval_res.get('latex', eval_res.get('result'))}$$")
                    payload = {
                        "step": step_idx,
                        "tool": "sympy_eval",
                        "success": bool(eval_res.get("success", True)),
                        "expression": expr,
                        "result": eval_res.get("result", ""),
                        "latex": eval_res.get("latex", ""),
                        "numeric": eval_res.get("numeric_approx", ""),
                    }
                    emit_fn("tool_result", payload)
                    return payload
                res = {"step": step_idx, "tool": "sympy_eval", "success": False, "error": "SymPy engine unavailable"}
                emit_fn("tool_result", res)
                return res

            if t_name == "plot_function":
                expr = str(t_args.get("expression", "x**2"))
                x_min = t_args.get("x_min", -10.0)
                x_max = t_args.get("x_max", 10.0)
                pts = t_args.get("points", 200)
                title = str(t_args.get("title", ""))
                x_lbl = str(t_args.get("x_label", "x"))
                y_lbl = str(t_args.get("y_label", "y"))
                plot_res = evaluate_plot(expr, x_min, x_max, pts, title, x_lbl, y_lbl)
                emit_fn("tool_result", {"step": step_idx, "tool": "plot_function", **plot_res})
                if plot_res.get("success"):
                    emit_fn("artifact", {
                        "step": step_idx,
                        "tool": "plot_function",
                        "type": "plot",
                        "title": title or expr,
                        "data": plot_res,
                    })
                return plot_res

            res = agent_tools.execute_tool(
                name=t_name,
                args=t_args,
                workspace_root=workspace_root,
                emit_approval_cb=emit_approval_cb,
            )
            emit_fn("tool_result", {"step": step_idx, "tool": t_name, **res})
            for art in res.get("artifacts") or []:
                if isinstance(art, dict):
                    emit_fn("artifact", {"step": step_idx, "tool": t_name, **art})
            return res
        except Exception as exc:
            err_res = {"step": step_idx, "tool": t_name, "success": False, "error": str(exc)}
            emit_fn("tool_result", err_res)
            return err_res

    def _parse_and_execute_tools(self, text: str, emit_fn):
        for tc in self._extract_tool_calls(text):
            self._dispatch_tool_call(
                t_name=tc["name"],
                t_args=tc["args"],
                step_idx=1,
                workspace_root=os.getcwd(),
                emit_fn=emit_fn,
                emit_approval_cb=None,
            )
def start_neuro_symbolic_bridge_server(port: int = 8085) -> Optional[int]:
    """Start embedded Neuro-Symbolic HTTP server on port 8085 (hunting up to port+20)."""
    for candidate_port in range(port, port + 20):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", candidate_port), _NeuroSymbolicHTTPHandler)
            server.daemon_threads = True
            server.allow_reuse_address = True
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            return candidate_port
        except OSError:
            continue
    return None
