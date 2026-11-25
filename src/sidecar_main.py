#!/usr/bin/env python3
"""
Vigyan Pro Workstation — Headless Bridge Sidecar Entrypoint (v6.0.0)
Launched by the native Tauri v2 desktop host via PyInstaller (--onedir).
Serves the localhost Neuro-Symbolic HTTP/SSE Bridge and supervises llama-server.
"""

import argparse
import logging
import os
import signal
import sys
import threading
import time

# Ensure src/ modules are importable when running from source or PyInstaller _MEIPASS
_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if _BASE_DIR not in sys.path:
    sys.path.insert(0, _BASE_DIR)

import runtime  # noqa: E402
from bridge_server import start_neuro_symbolic_bridge_server  # noqa: E402
from llama_supervisor import LlamaServerSupervisor, find_available_port  # noqa: E402
from model_store import load_user_config  # noqa: E402
from vigyan_hardware import _discover_static_hardware  # noqa: E402

logger = logging.getLogger("vigyan.sidecar")


def main() -> int:
    parser = argparse.ArgumentParser(description="Vigyan Pro Sovereign Sidecar Bridge")
    parser.add_argument("--port", type=int, default=8085, help="Loopback HTTP bridge port")
    args, _ = parser.parse_known_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    _discover_static_hardware()
    cfg = load_user_config()
    supervisor = LlamaServerSupervisor(
        port=find_available_port(8086),
        threads=cfg.get("cpu_threads"),
        ctx_size=cfg.get("context_window"),
        idle_timeout_sec=float(cfg.get("idle_unload_minutes", 10)) * 60.0,
    )
    runtime.LLAMA_SUPERVISOR = supervisor

    if cfg.get("model_load_mode", "on_demand") == "on_launch" and supervisor.model_path and not supervisor.is_healthy():
        try:
            supervisor.start()
        except Exception as exc:
            logger.warning("Initial llama-server start skipped: %s", exc)

    bound_port = start_neuro_symbolic_bridge_server(args.port)
    if not bound_port:
        logger.error("Failed to bind Neuro-Symbolic bridge on loopback near port %d", args.port)
        supervisor.stop()
        return 1

    print(f"VIGYAN_BRIDGE_READY port={bound_port}", flush=True)

    stop_event = threading.Event()

    def _handle_sig(_signum, _frame):
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _handle_sig)
        except Exception:
            pass

    def _watchdog():
        while not stop_event.wait(5.0):
            try:
                supervisor.check()
                supervisor.check_idle_unload()
            except Exception:
                pass

    def _stdin_monitor():
        """Exit cleanly when parent Tauri process closes stdin pipe."""
        try:
            while not stop_event.is_set():
                chunk = sys.stdin.read(1)
                if chunk == "":
                    stop_event.set()
                    break
        except Exception:
            stop_event.set()

    threading.Thread(target=_watchdog, daemon=True).start()
    if sys.stdin and not sys.stdin.isatty():
        threading.Thread(target=_stdin_monitor, daemon=True).start()

    try:
        while not stop_event.is_set():
            time.sleep(0.5)
    finally:
        supervisor.stop()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
