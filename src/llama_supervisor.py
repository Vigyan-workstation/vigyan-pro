"""Lifecycle supervisor for the embedded llama-server process.

Discovers and supervises the embedded C++ llama-server micro-daemon on private loopback.
Ensures zero orphaned processes across Windows (Job Object), Linux (PR_SET_PDEATHSIG / process group),
and macOS (SIGTERM / process group).
Deliberately has no GUI imports so it can be tested headless.
"""
from __future__ import annotations

import json
import logging
import os
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request
import platform
import socket
from collections.abc import Callable, Sequence
from typing import Optional

logger = logging.getLogger(__name__)

# Direct loopback opener to bypass any ambient HTTP_PROXY / http_proxy settings for loopback endpoints
_DIRECT_LOOPBACK_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

# Whitelist of strictly authorized production models (imported from sovereign catalog)
from model_store import ALLOWED_SOVEREIGN_MODELS

_LIBC = None
if sys.platform.startswith("linux"):
    try:
        import ctypes
        _LIBC = ctypes.CDLL("libc.so.6")
    except Exception:
        _LIBC = None


def find_available_port(start_port: int = 8086, max_attempts: int = 20) -> int:
    """Find an available TCP port on loopback starting from start_port."""
    for p in range(start_port, start_port + max_attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    return start_port


def detect_hardware_profile() -> dict:
    """Probes system memory, CPU physical cores, and GPU capabilities.
    Returns safe defaults for llama-server parameters without freezing host OS.
    """
    total_ram = 8.0
    avail_ram = 4.0
    cores = 4
    try:
        import psutil
        vm = psutil.virtual_memory()
        total_ram = round(vm.total / (1024 ** 3), 1)
        avail_ram = round(vm.available / (1024 ** 3), 1)
        cores = psutil.cpu_count(logical=False) or os.cpu_count() or 4
    except Exception:
        pass

    # Apple Silicon Metal detection
    if sys.platform == "darwin" and platform.machine() == "arm64":
        p_cores = cores
        try:
            res = subprocess.run(["sysctl", "-n", "hw.perflevel0.physicalcpu"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=1)
            if res.returncode == 0 and res.stdout.strip():
                p_cores = int(res.stdout.strip())
        except Exception:
            pass
        return {
            "tier": "apple_silicon",
            "gpu_backend": "metal",
            "device": "Apple Silicon Metal",
            "total_ram_gb": total_ram,
            "avail_ram_gb": avail_ram,
            "vram_gb": total_ram,
            "recommended_ngl": 99,
            "threads": max(1, p_cores),
            "context_size": 4096 if total_ram >= 16 else 2048,
        }

    # NVIDIA CUDA detection
    vram_gb = 0.0
    gpu_name = "CPU / Integrated Graphics"
    gpu_backend = "cpu"
    try:
        smi = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=1
        )
        if smi.returncode == 0 and smi.stdout.strip():
            first_line = smi.stdout.strip().split("\n")[0]
            if "," in first_line:
                name_part, vram_part = first_line.split(",", 1)
                gpu_name = name_part.strip()
                vram_gb = round(float(vram_part.strip()) / 1024, 1)
                gpu_backend = "cuda"
    except Exception:
        pass

    # Vulkan / DRM GPU fallback detection for AMD Radeon and Intel Arc/Iris
    if gpu_backend == "cpu" and sys.platform.startswith("linux"):
        try:
            import glob as _glob
            for card in sorted(_glob.glob("/sys/class/drm/card[0-9]/device")):
                vendor_p = os.path.join(card, "vendor")
                if not os.path.isfile(vendor_p):
                    continue
                with open(vendor_p, "r", encoding="utf-8") as vf:
                    vendor = vf.read().strip().lower()
                if vendor in ("0x1002", "0x8086"):
                    gpu_backend = "vulkan"
                    gpu_name = "AMD Radeon Vulkan" if vendor == "0x1002" else "Intel Arc/Iris Vulkan"
                    vram_p = os.path.join(card, "mem_info_vram_total")
                    if os.path.isfile(vram_p):
                        with open(vram_p, "r", encoding="utf-8") as mf:
                            vram_gb = round(int(mf.read().strip()) / (1024 ** 3), 1)
                    break
        except Exception:
            pass
    elif gpu_backend == "cpu" and sys.platform == "win32":
        try:
            cim = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=1.2
            )
            if cim.returncode == 0 and cim.stdout.strip():
                for line in cim.stdout.splitlines():
                    nm = line.strip()
                    if nm and "basic display" not in nm.lower() and "virtual" not in nm.lower():
                        gpu_name = nm
                        if any(k in nm.lower() for k in ("radeon", "amd", "intel", "arc", "iris")):
                            gpu_backend = "vulkan"
                        break
        except Exception:
            pass

    if gpu_backend == "cuda" and vram_gb >= 8.0:
        tier = "workstation_gpu"
        ngl = 99
        ctx = 4096
    elif gpu_backend == "cuda" and vram_gb >= 4.0:
        tier = "mainstream_hybrid"
        ngl = 20
        ctx = 2048
    elif gpu_backend == "vulkan" and (vram_gb >= 4.0 or total_ram >= 12.0):
        tier = "vulkan_hybrid"
        ngl = 20
        ctx = 2048
    else:
        tier = "cpu_budget"
        ngl = 0  # Force CPU AVX2 to prevent starving host memory on low-RAM iGPUs
        ctx = 2048 if avail_ram >= 2.5 else 1024

    return {
        "tier": tier,
        "gpu_backend": gpu_backend,
        "device": gpu_name,
        "total_ram_gb": total_ram,
        "avail_ram_gb": avail_ram,
        "vram_gb": vram_gb,
        "recommended_ngl": ngl,
        "threads": max(1, cores - 1),  # Leave 1 core for OS/UI responsiveness
        "context_size": ctx,
    }


def _probe_llama_server_binary(bin_path: str) -> bool:
    """Verify a llama-server binary launches cleanly (--version) with sibling shared libs."""
    if not bin_path or not os.path.isfile(bin_path):
        return False
    if sys.platform != "win32" and not os.access(bin_path, os.X_OK):
        return False
    env = os.environ.copy()
    bin_dir = os.path.dirname(os.path.realpath(bin_path))
    if sys.platform == "win32":
        env["PATH"] = f"{bin_dir};{env.get('PATH', '')}"
    elif sys.platform == "darwin":
        env["DYLD_LIBRARY_PATH"] = f"{bin_dir}:{env.get('DYLD_LIBRARY_PATH', '')}"
    else:
        env["LD_LIBRARY_PATH"] = f"{bin_dir}:{env.get('LD_LIBRARY_PATH', '')}"
    env["GGML_BACKEND_PATH"] = bin_dir
    kwargs: dict = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "env": env, "timeout": 3.0}
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    try:
        res = subprocess.run([bin_path, "--version"], **kwargs)
        return res.returncode == 0
    except Exception:
        return False


def _bundled_resource_roots() -> list[str]:
    """Return candidate roots for PyInstaller _MEIPASS, executable dir, and Tauri resources."""
    roots: list[str] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(os.path.abspath(meipass))
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        roots.extend([exe_dir, os.path.dirname(exe_dir)])
    base_dir = os.path.dirname(os.path.abspath(__file__))
    roots.extend([base_dir, os.path.abspath(os.path.join(base_dir, ".."))])
    return roots


def find_llama_server_binary() -> Optional[str]:
    """Discover pre-compiled llama-server (or llama-server.exe) in priority order:

    1. LLAMA_SERVER_BIN environment variable
    2. Bundled llama-backends/<backend>/ (with --version health probe + CPU fallback)
    3. bin/ (relative to script or project root)
    4. ~/.local/bin/llama-server
    5. ~/.vigyan/bin/llama-server
    6. /opt/vigyan-pro/bin/llama-server
    7. System PATH
    """
    env_override = os.environ.get("LLAMA_SERVER_BIN")
    if env_override:
        cand = os.path.expanduser(env_override)
        if os.path.isfile(cand) and (sys.platform == "win32" or os.access(cand, os.X_OK)):
            return os.path.abspath(cand)

    binary_names = ["llama-server.exe", "llama-server"] if sys.platform == "win32" else ["llama-server"]

    # Check bundled multi-backend directory first (Tauri / PyInstaller sidecar)
    hw = detect_hardware_profile()
    preferred_backend = hw.get("gpu_backend", "cpu")
    raw_order = [preferred_backend] if preferred_backend == "cpu" else [preferred_backend, "vulkan", "cpu"]
    backend_order = list(dict.fromkeys(raw_order))
    for root in _bundled_resource_roots():
        for backend in backend_order:
            for b in binary_names:
                for rel in ("llama-backends", os.path.join("resources", "llama-backends")):
                    cand = os.path.join(root, rel, backend, b)
                    if os.path.isfile(cand) and _probe_llama_server_binary(cand):
                        return os.path.abspath(cand)

    base_dir = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.abspath(os.path.join(base_dir, ".."))

    search_dirs = [
        os.path.join(project_root, "bin"),
        os.path.join(base_dir, "bin"),
        os.path.join(project_root, "dist_bin"),
        os.path.expanduser("~/.local/llama.cpp"),
        os.path.expanduser("~/.local/bin"),
        os.path.expanduser("~/.vigyan/bin"),
        "/opt/vigyan-pro/bin",
        "/usr/local/bin",
        "/usr/bin",
    ]

    for d in search_dirs:
        for b in binary_names:
            cand = os.path.join(d, b)
            if os.path.isfile(cand) and (sys.platform == "win32" or os.access(cand, os.X_OK)):
                return os.path.abspath(cand)

    for b in binary_names:
        found = shutil.which(b)
        if found:
            return os.path.abspath(found)

    # 7. Graceful auto-provisioning fallback on fresh host installations
    return auto_provision_llama_server()


def auto_provision_llama_server() -> Optional[str]:
    """If llama-server binary is missing on host, automatically download and extract
    the hardware-matched llama-server engine for the host OS/GPU to ~/.vigyan/bin/."""
    target_dir = os.path.expanduser("~/.vigyan/bin")
    os.makedirs(target_dir, exist_ok=True)
    is_win = sys.platform == "win32"
    is_mac = sys.platform == "darwin"
    is_linux = sys.platform.startswith("linux")

    bin_name = "llama-server.exe" if is_win else "llama-server"
    target_bin = os.path.join(target_dir, bin_name)
    if os.path.isfile(target_bin) and (is_win or os.access(target_bin, os.X_OK)):
        return target_bin

    hw = detect_hardware_profile()
    backend = hw.get("gpu_backend", "cpu")
    tag = "b12721"
    base = f"https://github.com/ggml-org/llama.cpp/releases/download/{tag}"

    candidate_urls: list[tuple[str, bool]] = []
    if is_win:
        if backend == "cuda":
            candidate_urls.append((f"{base}/llama-{tag}-bin-win-cuda-12.8-x64.zip", True))
        elif backend == "vulkan":
            candidate_urls.append((f"{base}/llama-{tag}-bin-win-vulkan-x64.zip", True))
        candidate_urls.append((f"{base}/llama-{tag}-bin-win-cpu-x64.zip", True))
    elif is_mac:
        arch = "arm64" if platform.machine() in ("arm64", "aarch64") else "x64"
        candidate_urls.append((f"{base}/llama-{tag}-bin-macos-{arch}.tar.gz", False))
    elif is_linux:
        if backend == "vulkan":
            candidate_urls.append((f"{base}/llama-{tag}-bin-ubuntu-vulkan-x64.tar.gz", False))
        candidate_urls.append((f"{base}/llama-{tag}-bin-ubuntu-x64.tar.gz", False))
    else:
        return None

    for url, is_zip in candidate_urls:
        tmp_archive = os.path.join(target_dir, "engine_download.tmp")
        try:
            print(f"[Vigyan Pro] Provisioning native engine ({backend}) from {url}...")
            if urllib.parse.urlparse(url).scheme != "https":
                raise ValueError(f"Refusing non-HTTPS bootstrap URL: {url}")
            req = urllib.request.Request(url, headers={"User-Agent": "Vigyan-Pro-Bootstrap/6.0"})
            with urllib.request.urlopen(req, timeout=45) as resp, open(tmp_archive, "wb") as f:
                shutil.copyfileobj(resp, f)

            extract_tmp = os.path.join(target_dir, "_extract_tmp")
            os.makedirs(extract_tmp, exist_ok=True)
            try:
                if is_zip:
                    import zipfile
                    with zipfile.ZipFile(tmp_archive, "r") as z:
                        z.extractall(extract_tmp)
                else:
                    import tarfile
                    with tarfile.open(tmp_archive, "r:gz") as tar:
                        if hasattr(tarfile, "data_filter"):
                            tar.extractall(extract_tmp, filter="data")
                        else:
                            root_abs = os.path.abspath(extract_tmp)
                            safe_members = []
                            for m in tar.getmembers():
                                if os.path.isabs(m.name) or ".." in m.name.split("/") or m.issym() or m.islnk():
                                    raise ValueError(f"Unsafe tar member blocked: {m.name}")
                                dest = os.path.abspath(os.path.join(root_abs, m.name))
                                if not (dest == root_abs or dest.startswith(root_abs + os.sep)):
                                    raise ValueError(f"Unsafe tar path traversal blocked: {m.name}")
                                safe_members.append(m)
                            tar.extractall(extract_tmp, members=safe_members)  # nosec B202 - path-validated members

                for root, _, files in os.walk(extract_tmp):
                    for f_name in files:
                        src_f = os.path.join(root, f_name)
                        dst_f = os.path.join(target_dir, f_name)
                        shutil.move(src_f, dst_f)
            finally:
                shutil.rmtree(extract_tmp, ignore_errors=True)

            if os.path.isfile(target_bin):
                if not is_win:
                    os.chmod(target_bin, 0o700)
                print(f"[Vigyan Pro] Successfully provisioned native engine: {target_bin}")
                return target_bin
        except Exception as exc:
            print(f"[Vigyan Pro] Auto-provision notice ({url}): {exc}")
        finally:
            if os.path.isfile(tmp_archive):
                try:
                    os.remove(tmp_archive)
                except Exception:
                    pass
    return None


def find_model_path(preferred_path: Optional[str] = None) -> Optional[str]:
    """Discover bundled or local sovereign model weights:

    1. preferred_path argument (explicit caller request)
    2. VIGYAN_MODEL_PATH env
    3. Any of the authorized sovereign fleet GGUFs in models/ or ~/.vigyan/models/
    """
    if preferred_path and os.path.isfile(os.path.expanduser(preferred_path)):
        return os.path.abspath(os.path.expanduser(preferred_path))

    env_override = os.environ.get("VIGYAN_MODEL_PATH")
    if env_override and os.path.isfile(os.path.expanduser(env_override)):
        return os.path.abspath(os.path.expanduser(env_override))

    base_dir = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.abspath(os.path.join(base_dir, ".."))

    candidates = []
    for name in sorted(ALLOWED_SOVEREIGN_MODELS):
        candidates.append(os.path.join(project_root, "models", name))
        candidates.append(os.path.join(base_dir, "models", name))
        candidates.append(os.path.expanduser(os.path.join("~/.vigyan/models", name)))

    for cand in candidates:
        if os.path.isfile(cand):
            return os.path.abspath(cand)

    return None


def find_mmproj_path(model_path: Optional[str] = None, preferred_path: Optional[str] = None) -> Optional[str]:
    """Discover multimodal projector GGUF weights for vision-language models only:

    1. preferred_path argument (explicit caller request)
    2. VIGYAN_MMPROJ_PATH env
    3. Alongside model_path: mmproj-vigyan-vl-4b-f16.gguf or mmproj-*.gguf (only if model is VL)
    """
    if preferred_path and os.path.isfile(os.path.expanduser(preferred_path)):
        return os.path.abspath(os.path.expanduser(preferred_path))

    env_override = os.environ.get("VIGYAN_MMPROJ_PATH")
    if env_override and os.path.isfile(os.path.expanduser(env_override)):
        return os.path.abspath(os.path.expanduser(env_override))

    # A multimodal projector is strictly for vision-language models
    if not model_path:
        return None

    model_base = os.path.basename(model_path).lower()
    is_vl = any(k in model_base for k in ("vl", "vision", "multimodal", "minicpm", "gemma-3-4b"))
    if not is_vl and "vl4b" not in model_path.lower():
        return None

    model_dir = os.path.dirname(os.path.abspath(model_path))
    candidates = [
        os.path.join(model_dir, "mmproj-vigyan-vl-4b-f16.gguf"),
        os.path.join(model_dir, "mmproj-model-f16.gguf"),
        os.path.expanduser("~/.vigyan/models/vl4b/mmproj-vigyan-vl-4b-f16.gguf"),
        os.path.expanduser("~/.vigyan/models/mmproj-vigyan-vl-4b-f16.gguf"),
    ]

    for cand in candidates:
        if os.path.isfile(cand):
            return os.path.abspath(cand)

    return None


def get_available_memory_gb() -> float:
    """Returns available RAM in gigabytes using psutil or /proc/meminfo fallback."""
    try:
        import psutil
        return psutil.virtual_memory().available / (1024 ** 3)
    except Exception:
        pass
    try:
        meminfo = {}
        with open("/proc/meminfo", "r") as f:
            for line in f:
                parts = line.split(":")
                if len(parts) == 2:
                    meminfo[parts[0].strip()] = int(parts[1].split()[0])
        avail_kb = meminfo.get("MemAvailable", meminfo.get("MemFree", 0))
        if avail_kb > 0:
            return avail_kb / (1024 ** 2)
    except Exception:
        pass
    return 8.0  # Safe default if undetectable


def _with_parent_death_signal(command: list[str]) -> list[str]:
    """Ask Linux kernel to SIGTERM the child if parent process dies (e.g. setpriv wrapper)."""
    if not sys.platform.startswith("linux"):
        return command
    if shutil.which("setpriv") is None:
        return command
    return ["setpriv", "--pdeathsig", "SIGTERM", *command]


def _linux_preexec() -> None:
    """Preexec hook for Linux subprocesses: creates a new process group, sets background niceness, and registers PR_SET_PDEATHSIG."""
    if sys.platform.startswith("linux"):
        try:
            os.setpgrp()
        except Exception:
            pass
        try:
            # Deprioritize CPU compute relative to desktop GUI / window compositor (prevents UI freeze/stutter)
            os.nice(10)
        except Exception:
            pass
        if _LIBC is not None:
            try:
                PR_SET_PDEATHSIG = 1
                _LIBC.prctl(PR_SET_PDEATHSIG, signal.SIGTERM)
            except Exception:
                pass


class LlamaServerSupervisor:
    """Manages the lifecycle of an embedded llama-server micro-daemon."""

    def __init__(
        self,
        model_path: Optional[str] = None,
        mmproj_path: Optional[str] = None,
        server_bin: Optional[str] = None,
        host: str = "127.0.0.1",
        port: int = 8086,
        ctx_size: Optional[int] = None,
        batch_size: int = 256,
        threads: Optional[int] = None,
        ngl: Optional[int] = None,
        command: Optional[Sequence[str]] = None,
        is_healthy: Optional[Callable[[], bool]] = None,
        stop_timeout: float = 5.0,
        die_with_parent: bool = True,
        max_restarts: int = 3,
        idle_timeout_sec: float = 300.0,
        extra_env: Optional[dict[str, str]] = None,
        extra_args: Optional[Sequence[str]] = None,
    ) -> None:
        # Hardware auto-profiling & defensive memory guard
        hw = detect_hardware_profile()
        if ctx_size is None:
            ctx_size = hw["context_size"]
        elif ctx_size > 2048:
            avail_gb = get_available_memory_gb()
            if avail_gb < 2.5:
                ctx_size = 2048
                logger.info("Host available RAM is low (%.2f GB < 2.5 GB). Clamped ctx_size to 2048.", avail_gb)

        if threads is None:
            threads = hw["threads"]
        self._api_key = secrets.token_urlsafe(32)

        self._ngl = ngl if ngl is not None else hw["recommended_ngl"]
        self._model_path = model_path
        self._mmproj_path = mmproj_path
        self._server_bin = server_bin
        self._host = host
        self._port = port
        self._ctx_size = ctx_size
        self._batch_size = batch_size
        self._threads = threads
        self._explicit_command = list(command) if command is not None else None
        self._custom_is_healthy = is_healthy
        self._stop_timeout = stop_timeout
        self._die_with_parent = die_with_parent
        self._max_restarts = max_restarts
        self._extra_env = dict(extra_env) if extra_env else {}
        self._extra_args = list(extra_args) if extra_args else []

        self._restarts = 0
        raw_idle = float(idle_timeout_sec)
        self._idle_timeout_sec = 0.0 if raw_idle <= 0 else raw_idle
        self._last_activity = time.monotonic()
        self._job: Optional[int] = None  # Windows Job Object handle
        self._process: Optional[subprocess.Popen[bytes]] = None
        self._swap_lock = threading.RLock()

    @property
    def host(self) -> str:
        return self._host

    @property
    def port(self) -> int:
        return self._port

    @property
    def ctx_size(self) -> int:
        return self._ctx_size

    @property
    def threads(self) -> int:
        return self._threads

    @property
    def pid(self) -> Optional[int]:
        """PID of the supervised child process, or None."""
        return self._process.pid if self._process is not None else None

    @property
    def owns_process(self) -> bool:
        """True while a child process we started is running."""
        return self._process is not None and self._process.poll() is None

    @property
    def model_path(self) -> Optional[str]:
        return self._model_path or find_model_path()

    @property
    def mmproj_path(self) -> Optional[str]:
        return self._mmproj_path or find_mmproj_path(self.model_path)

    @property
    def server_bin(self) -> Optional[str]:
        return self._server_bin or find_llama_server_binary()

    def build_command(self) -> list[str]:
        """Construct the launch argument sequence for llama-server."""
        if self._explicit_command is not None:
            return list(self._explicit_command)

        bin_path = self.server_bin
        if not bin_path:
            raise FileNotFoundError(
                "llama-server binary could not be found in bin/, ~/.local/bin, or PATH."
            )

        model = self.model_path
        if not model:
            raise FileNotFoundError(
                "Sovereign GGUF model weights not found in models/ or ~/.vigyan/models/."
            )

        cmd = [
            bin_path,
            "--model", str(model),
            "--ctx-size", str(self._ctx_size),
            "--batch-size", str(self._batch_size),
            "--threads", str(self._threads),
            "--parallel", "1",
            "--cache-type-k", "q8_0",
            "--cache-type-v", "q8_0",
            "--flash-attn", "auto",
            "--host", str(self._host),
            "--port", str(self._port),
            "--api-key", self._api_key,
        ]
        model_filename = os.path.basename(str(model))
        model_base = model_filename.lower()
        catalog_entry = None
        template_name = None
        try:
            from model_store import MODELS_CATALOG
            catalog_entry = MODELS_CATALOG.get(model_filename) or MODELS_CATALOG.get(model_base)
            if not catalog_entry:
                for k, v in MODELS_CATALOG.items():
                    if k.lower() == model_base:
                        catalog_entry = v
                        break
            if catalog_entry:
                template_name = catalog_entry.get("template")
        except Exception:
            pass

        if template_name is not None:
            is_gemma4 = (template_name == "gemma4")
        else:
            is_gemma4 = "gemma-4" in model_base or "gemma4" in model_base or "jigyasaya" in model_base or "jigyassa" in model_base

        if not is_gemma4:
            # Non-Gemma4 legacy/custom models use explicit ChatML fallback unless Jinja is desired
            cmd.extend(["--no-jinja", "--chat-template", "chatml"])

        # Conditional --mlock for fast prompt loading when host has >= 4 GB headroom above model RAM
        try:
            if catalog_entry and catalog_entry.get("ram_required_gb"):
                ram_req = float(catalog_entry["ram_required_gb"])
            elif os.path.isfile(str(model)):
                ram_req = self._catalog_ram_required(str(model), os.path.getsize(str(model)) / (1024 ** 3))
            else:
                ram_req = 4.0
            if get_available_memory_gb() >= ram_req + 4.0:
                cmd.append("--mlock")
        except Exception:
            pass
        if self._ngl > 0:
            cmd.extend(["--n-gpu-layers", str(self._ngl)])

        mmproj = self.mmproj_path
        if mmproj and os.path.isfile(mmproj):
            cmd.extend([
                "--mmproj", str(mmproj),
                "--image-max-tokens", "512",
                "--image-min-tokens", "256",
            ])

        if self._extra_args:
            cmd.extend(self._extra_args)
        return cmd

    def is_healthy(self) -> bool:
        """Probe the server /health endpoint or evaluate custom health check."""
        if self._custom_is_healthy is not None:
            try:
                return bool(self._custom_is_healthy())
            except Exception:
                return False

        url = f"http://{self._host}:{self._port}/health"
        try:
            req = urllib.request.Request(
                url,
                headers={"Authorization": f"Bearer {self._api_key}"},
                method="GET",
            )
            with _DIRECT_LOOPBACK_OPENER.open(req, timeout=1.0) as resp:
                if resp.status == 200:
                    try:
                        data = json.loads(resp.read().decode("utf-8"))
                        if isinstance(data, dict):
                            status = data.get("status")
                            if status is not None:
                                return status == "ok"
                        return True
                    except Exception:
                        return True
                return False
        except Exception:
            return False

    @property
    def api_key(self) -> str:
        return self._api_key

    def release_slot(self, slot_id: int = 0) -> bool:
        """Tell llama-server to flush and release the KV cache for a given slot."""
        url = f"http://{self._host}:{self._port}/slots/{slot_id}?action=release"
        try:
            req = urllib.request.Request(
                url,
                data=b"{}",
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self._api_key}",
                },
                method="POST",
            )
            with _DIRECT_LOOPBACK_OPENER.open(req, timeout=1.5) as resp:
                return resp.status in (200, 204)
        except Exception as exc:
            logger.debug("Failed to release slot %d: %s", slot_id, exc)
            return False

    def wait_until_ready(self, timeout: float = 15.0) -> bool:
        """Poll the /health endpoint until status is ok or timeout expires."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._process is not None and self._process.poll() is not None:
                logger.error(
                    "llama-server process exited prematurely with code %s",
                    self._process.returncode,
                )
                return False
            if self.is_healthy():
                return True
            time.sleep(0.1)
        return False

    def start(self) -> bool:
        """Spawn the llama-server micro-daemon if not already running or healthy.

        Returns True if a new process was spawned, False otherwise.
        """
        with self._swap_lock:
            if self.owns_process:
                return False
            if self.is_healthy():
                logger.info("llama-server is already healthy on %s:%s", self._host, self._port)
                return False

            # Ensure target port is released before spawning to avoid EADDRINUSE collisions
            deadline = time.monotonic() + 1.5
            while time.monotonic() < deadline:
                try:
                    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                        s.bind((self._host, self._port))
                        break
                except OSError:
                    time.sleep(0.05)

            command = self.build_command()
            if self._die_with_parent:
                command = _with_parent_death_signal(command)
            if sys.platform.startswith("linux") and self._explicit_command is None:
                ionice_bin = shutil.which("ionice")
                if ionice_bin:
                    command = [ionice_bin, "-c", "2", "-n", "7", *command]

            child_env = os.environ.copy()
            if self._extra_env:
                child_env.update(self._extra_env)

            # Ensure companion shared libraries and DLLs are discoverable
            real_bin = self.server_bin
            if real_bin:
                bin_dir = os.path.dirname(os.path.realpath(real_bin))
                if sys.platform == "win32":
                    cur_p = child_env.get("PATH", "")
                    child_env["PATH"] = f"{bin_dir};{cur_p}" if cur_p else bin_dir
                elif sys.platform == "darwin":
                    cur_dy = child_env.get("DYLD_LIBRARY_PATH", "")
                    child_env["DYLD_LIBRARY_PATH"] = f"{bin_dir}:{cur_dy}" if cur_dy else bin_dir
                else:
                    cur_ld = child_env.get("LD_LIBRARY_PATH", "")
                    child_env["LD_LIBRARY_PATH"] = f"{bin_dir}:{cur_ld}" if cur_ld else bin_dir
                child_env["GGML_BACKEND_PATH"] = bin_dir

            preexec = _linux_preexec if (self._die_with_parent and sys.platform.startswith("linux")) else None
            creationflags = 0
            if sys.platform == "win32":
                CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
                BELOW_NORMAL_PRIORITY_CLASS = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000)
                creationflags = CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS

            self._process = subprocess.Popen(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=child_env,
                preexec_fn=preexec,
                creationflags=creationflags,
            )

            if self._die_with_parent and sys.platform == "win32":
                self._attach_to_job(self._process)

            self._last_activity = time.monotonic()
            return True

    def _attach_to_job(self, process: subprocess.Popen[bytes]) -> None:
        """Windows Job Object integration to prevent orphaned processes."""
        try:
            import win_job

            if self._job is None:
                self._job = win_job.create_kill_on_close_job()
            win_job.assign_pid(self._job, process.pid)
        except Exception as exc:
            logger.warning("could not attach child to Windows Job Object: %s", exc)

    def _close_job(self) -> None:
        if self._job is None:
            return
        job, self._job = self._job, None
        try:
            import win_job

            win_job.close_job(job)
        except OSError as exc:
            logger.warning("could not close Windows Job Object: %s", exc)

    def check(self) -> bool:
        """Check process status; if dead unexpectedly, restart up to max_restarts."""
        with self._swap_lock:
            process = self._process
            if process is None or process.poll() is None:
                return False

            return_code = process.returncode
            self._process = None  # poll() reaped the dead process

            if return_code in (-9, 137):
                logger.warning("llama-server exited with signal %s (SIGKILL / OOM).", return_code)

            if self._restarts >= self._max_restarts:
                logger.error("llama-server exited again; giving up after %d restarts", self._restarts)
                return False

            if self.start():
                self._restarts += 1
                logger.warning("llama-server exited unexpectedly; restarted (%d)", self._restarts)
                return True
            return False

    def stop(self) -> None:
        """Terminate the supervised process and cleanly reap it."""
        with self._swap_lock:
            process = self._process
            if process is None:
                self._close_job()
                return

            if process.poll() is None:
                if sys.platform != "win32":
                    try:
                        pgid = os.getpgid(process.pid)
                        if pgid == process.pid and pgid != os.getpgrp():
                            os.killpg(pgid, signal.SIGTERM)
                        else:
                            process.terminate()
                    except Exception:
                        process.terminate()
                else:
                    process.terminate()

                try:
                    process.wait(timeout=self._stop_timeout)
                except subprocess.TimeoutExpired:
                    if sys.platform != "win32":
                        try:
                            pgid = os.getpgid(process.pid)
                            if pgid == process.pid and pgid != os.getpgrp():
                                os.killpg(pgid, signal.SIGKILL)
                            else:
                                process.kill()
                        except Exception:
                            process.kill()
                    else:
                        process.kill()
                    process.wait()

            self._process = None
            self._close_job()

    def is_alive(self) -> bool:
        """True while child process is alive and active."""
        return self._process is not None and self._process.poll() is None

    def record_activity(self) -> None:
        """Refresh the idle timer whenever an LLM request is active."""
        self._last_activity = time.monotonic()

    def check_idle_unload(self, idle_timeout_sec: Optional[float] = None) -> bool:
        """Stop llama-server if it has been idle longer than idle_timeout_sec."""
        timeout = self._idle_timeout_sec if idle_timeout_sec is None else float(idle_timeout_sec)
        if timeout <= 0 or not self.owns_process:
            return False
        if (time.monotonic() - self._last_activity) >= timeout:
            logger.info("llama-server idle for %.0fs; unloading from RAM.", time.monotonic() - self._last_activity)
            self.stop()
            return True
        return False

    # Context ceilings: the model catalog declares ideal context windows (up to
    # 262k for the 12B tier), but KV-cache allocation scales with context, so a
    # low-RAM host gets a safe ceiling instead. Verified: llama.cpp parsers
    # accept --ctx-size 262144; its fit-params stage reduces context if the
    # backend reports insufficient free memory, but we do not rely on that.
    _CTX_CEILINGS = (
        # (min available RAM GB, ceiling tokens)
        (24.0, 262144),
        (16.0, 131072),
        (6.0, 32768),
        (3.0, 16384),
        (0.0, 8192),
    )

    @classmethod
    def _host_ctx_ceiling(cls, hw: dict) -> int:
        avail = float(hw.get("avail_ram_gb", 4.0))
        for min_ram, cap in cls._CTX_CEILINGS:
            if avail >= min_ram:
                return cap
        return 8192

    @staticmethod
    def _catalog_ram_required(target_path: str, size_gb: float) -> float:
        """Estimated RAM need: catalog value for known models, else size*1.5 heuristic."""
        try:
            from model_store import MODELS_CATALOG
            entry = MODELS_CATALOG.get(os.path.basename(target_path))
            if entry and entry.get("ram_required_gb"):
                return float(entry["ram_required_gb"])
        except Exception:
            pass
        return size_gb * 1.5

    def swap_model(self, new_model_path: str, ctx_size: Optional[int] = None) -> bool:
        """Hot-swap the active model by stopping the old llama-server first (1 model at a time).

        Re-tunes thread count, context size, and GPU layer offload for the target model.
        Includes Memory Sentinel safety check to prevent host OOM lockups.
        Returns False when the Sentinel blocked the swap (no restart performed).
        """
        with self._swap_lock:
            target = os.path.abspath(os.path.expanduser(new_model_path))
            if not os.path.isfile(target):
                raise FileNotFoundError(f"GGUF model weights not found at: {target}")

            # Always unload any running model first so two models never coexist in RAM
            old_reclaimable = 0.0
            if self._process is not None and self._process.poll() is None:
                try:
                    import psutil
                    old_reclaimable = psutil.Process(self._process.pid).memory_info().rss / (1024 ** 3)
                except Exception:
                    old_reclaimable = 0.0
                self.stop()

            # Memory Sentinel Check: allow mmap+swap headroom so 7-8 GB laptops can run 2B/4B cleanly.
            try:
                size_gb = os.path.getsize(target) / (1024 ** 3)
                avail_ram = get_available_memory_gb()
                try:
                    from vigyan_hardware import get_free_swap_gb
                    free_swap = get_free_swap_gb()
                except Exception:
                    free_swap = 0.0
                req_ram = self._catalog_ram_required(target, size_gb)
                projected_avail = avail_ram + old_reclaimable
                projected_effective = projected_avail + free_swap
                if req_ram > projected_effective * 0.90:
                    logger.warning(
                        "Memory Sentinel blocked swap: %s needs ~%.2f GB, effective available (RAM+swap) is %.2f GB.",
                        os.path.basename(target), req_ram, projected_effective
                    )
                    return False
                if req_ram > projected_avail * 0.90:
                    ctx_size = min(int(ctx_size or 2048), 2048)
            except Exception:
                pass

            logger.info("Hot-swapping llama-server to new model weights: %s", target)
            self._model_path = target
            self._restarts = 0
            self._mmproj_path = find_mmproj_path(target)

            # Apply hardware governor auto-tuning for new model
            hw = detect_hardware_profile()
            self._threads = hw["threads"]
            if ctx_size and int(ctx_size) > 0:
                self._ctx_size = min(int(ctx_size), self._host_ctx_ceiling(hw))
            else:
                self._ctx_size = hw["context_size"]
            self._ngl = hw["recommended_ngl"]

            started = self.start()
            if started:
                self.wait_until_ready(timeout=10.0)
            return self.is_healthy() or started
