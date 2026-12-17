"""
3-Tier Sandboxed Agent Tool Suite for Vigyan Pro Desktop.

Tier 1 (Auto-allow): fs_list, fs_read, python_compute (isolated temp dir),
                     and read-only run_cli commands.
Tier 2 (1-click UI Approval): fs_write and mutating run_cli commands via
                              ApprovalManager (threading.Event keyed by approval_id).
Tier 3 (Hard-block): secret/credential paths, privilege escalation, rm -rf /,
                     curl|sh, and workspace escapes.
"""

from __future__ import annotations

import base64
import os
import pathlib
import re
import shlex
import subprocess
import sys
import tempfile
import threading
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

_HOME = pathlib.Path.home().resolve()

_BLOCKED_EXACT_PATHS: Tuple[pathlib.Path, ...] = (
    (_HOME / ".vigyan" / "signing_key.json").resolve(),
    (_HOME / ".ssh").resolve(),
    (_HOME / ".config" / "gh").resolve(),
    (_HOME / ".cache" / "huggingface" / "token").resolve(),
    (_HOME / ".aws").resolve(),
    (_HOME / ".gnupg").resolve(),
    (_HOME / ".netrc").resolve(),
    (_HOME / ".npmrc").resolve(),
    (_HOME / ".pypirc").resolve(),
    pathlib.Path("/etc/shadow").resolve(),
    pathlib.Path("/etc/passwd").resolve(),
)

_BLOCKED_FILENAMES = frozenset({
    ".env",
    "signing_key.json",
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "secrets.json",
    "credentials.json",
})

_BLOCKED_SUFFIXES = (".pem", ".key", ".p12", ".pfx")

_DANGEROUS_CLI_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:^|\s)sudo(?:\s|$)", re.IGNORECASE),
    re.compile(r"(?:^|\s)su(?:\s|$)", re.IGNORECASE),
    re.compile(r"(?:^|\s)doas(?:\s|$)", re.IGNORECASE),
    re.compile(r"(?:^|\s)pkexec(?:\s|$)", re.IGNORECASE),
    re.compile(r"\brm\s+-[^\s]*r[^\s]*f[^\s]*\s+/(?:\*|\s|$)", re.IGNORECASE),
    re.compile(r"\brm\s+-[^\s]*f[^\s]*r[^\s]*\s+/(?:\*|\s|$)", re.IGNORECASE),
    re.compile(r"\b(?:curl|wget)\b[^|]*\|\s*(?:ba)?sh\b", re.IGNORECASE),
    re.compile(r"\bchmod\s+[u+]*s\b", re.IGNORECASE),
    re.compile(r"\bmkfs(?:\.[a-z0-9]+)?\b", re.IGNORECASE),
    re.compile(r"\bdd\s+if=", re.IGNORECASE),
    re.compile(r":\(\)\s*\{\s*:\|\:&\s*\}\s*;:"),
    re.compile(r"\b(?:shutdown|reboot|halt|poweroff)\b", re.IGNORECASE),
)

_TIER1_CLI_PREFIXES: Tuple[Tuple[str, ...], ...] = (
    ("ls",),
    ("rg",),
    ("grep",),
    ("cat",),
    ("head",),
    ("tail",),
    ("wc",),
    ("pwd",),
    ("git", "status"),
    ("git", "diff"),
    ("git", "log"),
    ("pytest",),
    ("python3", "--version"),
    ("python", "--version"),
)

_SHELL_METACHARS = re.compile(r"[;&|`$<>]")


def _resolve_workspace_root(workspace_root: Optional[str] = None) -> pathlib.Path:
    """Resolve the active workspace root directory."""
    raw = workspace_root or os.environ.get("VIGYAN_WORKSPACE_ROOT") or os.getcwd()
    return pathlib.Path(raw).expanduser().resolve()


def is_blocked_secret_path(target: str | pathlib.Path) -> bool:
    """Return True if target points to a sensitive secret or credential path."""
    raw_str = str(target).strip()
    if not raw_str:
        return False

    try:
        expanded = pathlib.Path(raw_str).expanduser()
        resolved = expanded.resolve()
    except Exception:
        return True

    name_lower = resolved.name.lower()
    if name_lower in _BLOCKED_FILENAMES or name_lower.startswith(".env."):
        return True
    if any(name_lower.endswith(sfx) for sfx in _BLOCKED_SUFFIXES):
        return True

    for blocked in _BLOCKED_EXACT_PATHS:
        if resolved == blocked or blocked in resolved.parents:
            return True

    # Also catch raw string references to known secret locations
    norm_raw = raw_str.replace("\\", "/").lower()
    for marker in (
        ".vigyan/signing_key.json",
        "/.ssh",
        "/.config/gh",
        "/.cache/huggingface/token",
        "/.aws/",
        "/.gnupg",
    ):
        if marker in norm_raw:
            return True

    return False


def _resolve_scoped_path(
    rel_or_abs_path: str,
    workspace_root: Optional[str] = None,
) -> Tuple[Optional[pathlib.Path], Optional[Dict[str, Any]]]:
    """Resolve a path inside workspace_root and enforce Tier-3 secret/escape blocks."""
    ws_root = _resolve_workspace_root(workspace_root)
    raw = (rel_or_abs_path or ".").strip()

    if is_blocked_secret_path(raw):
        return None, {
            "success": False,
            "blocked": True,
            "tier": 3,
            "error": f"Access denied: '{rel_or_abs_path}' is a protected secret/credential path.",
        }

    candidate = pathlib.Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = ws_root / candidate

    try:
        resolved = candidate.resolve()
    except Exception as exc:
        return None, {
            "success": False,
            "blocked": True,
            "tier": 3,
            "error": f"Invalid path '{rel_or_abs_path}': {exc}",
        }

    if is_blocked_secret_path(resolved):
        return None, {
            "success": False,
            "blocked": True,
            "tier": 3,
            "error": f"Access denied: '{rel_or_abs_path}' resolves to a protected secret path.",
        }

    if resolved != ws_root and ws_root not in resolved.parents:
        return None, {
            "success": False,
            "blocked": True,
            "tier": 3,
            "error": f"Access denied: '{rel_or_abs_path}' escapes workspace_root ({ws_root}).",
        }

    return resolved, None


class ApprovalManager:
    """Thread-safe 1-click UI approval coordinator using threading.Event."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending: Dict[str, Dict[str, Any]] = {}

    def request_approval(
        self,
        tool: str,
        args: Dict[str, Any],
        summary: str,
        timeout: float = 120,
        emit_approval_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> bool:
        """Create a pending approval event, emit UI notification, and wait for resolve()."""
        approval_id = str(uuid.uuid4())
        event = threading.Event()
        record = {
            "approval_id": approval_id,
            "tool": tool,
            "args": args,
            "summary": summary,
            "event": event,
            "approved": False,
        }
        with self._lock:
            self._pending[approval_id] = record

        if emit_approval_cb is not None:
            try:
                emit_approval_cb(
                    {
                        "approval_id": approval_id,
                        "tool": tool,
                        "args": args,
                        "summary": summary,
                    }
                )
            except Exception:
                pass

        signaled = event.wait(timeout=timeout)
        with self._lock:
            entry = self._pending.pop(approval_id, None)
        if not signaled or entry is None:
            return False
        return bool(entry.get("approved", False))

    def resolve(self, approval_id: str, approved: bool) -> bool:
        """Resolve a pending approval request and wake the waiting tool thread."""
        with self._lock:
            entry = self._pending.get(approval_id)
            if entry is None:
                return False
            entry["approved"] = bool(approved)
            entry["event"].set()
            return True

    def list_pending(self) -> List[Dict[str, Any]]:
        """Return currently pending approval requests without internal event objects."""
        with self._lock:
            return [
                {
                    "approval_id": k,
                    "tool": v["tool"],
                    "args": v["args"],
                    "summary": v["summary"],
                }
                for k, v in self._pending.items()
            ]


APPROVAL_MANAGER = ApprovalManager()


def fs_list(
    path: str = ".",
    workspace_root: Optional[str] = None,
) -> Dict[str, Any]:
    """Tier 1: List directory entries within workspace_root."""
    resolved, err = _resolve_scoped_path(path, workspace_root)
    if err is not None or resolved is None:
        return err or {"success": False, "error": "Invalid path"}

    if not resolved.exists():
        return {"success": False, "tier": 1, "error": f"Path not found: {path}"}
    if not resolved.is_dir():
        return {"success": False, "tier": 1, "error": f"Not a directory: {path}"}

    entries: List[Dict[str, Any]] = []
    for item in sorted(resolved.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if is_blocked_secret_path(item):
            continue
        entries.append(
            {
                "name": item.name,
                "type": "dir" if item.is_dir() else "file",
                "size": item.stat().st_size if item.is_file() else 0,
            }
        )

    return {
        "success": True,
        "tier": 1,
        "path": str(resolved),
        "entries": entries,
    }


def fs_read(
    path: str,
    start_line: int = 1,
    end_line: int = 200,
    workspace_root: Optional[str] = None,
) -> Dict[str, Any]:
    """Tier 1: Read line-ranged file contents within workspace_root."""
    resolved, err = _resolve_scoped_path(path, workspace_root)
    if err is not None or resolved is None:
        return err or {"success": False, "error": "Invalid path"}

    if not resolved.exists() or not resolved.is_file():
        return {"success": False, "tier": 1, "error": f"File not found: {path}"}

    start = max(1, int(start_line))
    end = max(start, int(end_line))

    try:
        text = resolved.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        return {"success": False, "tier": 1, "error": f"Failed to read file: {exc}"}

    lines = text.splitlines()
    total_lines = len(lines)
    slice_lines = lines[start - 1 : end]

    return {
        "success": True,
        "tier": 1,
        "path": str(resolved),
        "start_line": start,
        "end_line": min(end, total_lines),
        "total_lines": total_lines,
        "content": "\n".join(slice_lines),
    }


def fs_write(
    path: str,
    content: str,
    workspace_root: Optional[str] = None,
    emit_approval_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Tier 2: Write file within workspace_root after 1-click UI approval."""
    resolved, err = _resolve_scoped_path(path, workspace_root)
    if err is not None or resolved is None:
        return err or {"success": False, "error": "Invalid path"}

    if emit_approval_cb is None:
        return {
            "success": False,
            "blocked": False,
            "tier": 2,
            "approval_required": True,
            "error": "Approval required for fs_write, but no approval callback is configured.",
        }

    summary = f"Write {len(content)} chars to {resolved.name}"
    approved = APPROVAL_MANAGER.request_approval(
        tool="fs_write",
        args={"path": str(resolved), "bytes": len(content.encode("utf-8"))},
        summary=summary,
        timeout=120,
        emit_approval_cb=emit_approval_cb,
    )
    if not approved:
        return {
            "success": False,
            "blocked": False,
            "tier": 2,
            "approved": False,
            "error": "Write operation denied or timed out waiting for approval.",
        }

    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(content, encoding="utf-8")
    return {
        "success": True,
        "tier": 2,
        "approved": True,
        "path": str(resolved),
        "bytes_written": len(content.encode("utf-8")),
    }


def python_compute(
    code: str,
    timeout: int = 10,
    workspace_root: Optional[str] = None,
) -> Dict[str, Any]:
    """Tier 1: Execute Python code in an isolated temp directory and capture artifacts."""
    if not (code or "").strip():
        return {"success": False, "tier": 1, "error": "Empty Python code"}

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "MPLBACKEND": "Agg",
    }

    with tempfile.TemporaryDirectory(prefix="vigyan_compute_") as tmpdir:
        script_path = pathlib.Path(tmpdir) / "compute.py"
        script_path.write_text(code, encoding="utf-8")

        try:
            proc = subprocess.run(
                [sys.executable, str(script_path)],
                cwd=tmpdir,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=max(1, int(timeout)),
            )
            stdout = proc.stdout.decode("utf-8", errors="replace")
            stderr = proc.stderr.decode("utf-8", errors="replace")
            returncode = proc.returncode
        except subprocess.TimeoutExpired:
            return {
                "success": False,
                "tier": 1,
                "error": f"python_compute timed out after {timeout}s",
                "stdout": "",
                "stderr": "",
                "artifacts": [],
            }
        except Exception as exc:
            return {
                "success": False,
                "tier": 1,
                "error": str(exc),
                "stdout": "",
                "stderr": "",
                "artifacts": [],
            }

        artifacts: List[Dict[str, Any]] = []
        for item in sorted(pathlib.Path(tmpdir).iterdir()):
            if item.name == "compute.py" or not item.is_file():
                continue
            ext = item.suffix.lower()
            if ext == ".svg":
                artifacts.append(
                    {
                        "filename": item.name,
                        "mime_type": "image/svg+xml",
                        "content": item.read_text(encoding="utf-8", errors="replace"),
                    }
                )
            elif ext == ".html":
                artifacts.append(
                    {
                        "filename": item.name,
                        "mime_type": "text/html",
                        "content": item.read_text(encoding="utf-8", errors="replace"),
                    }
                )
            elif ext == ".png":
                b64 = base64.b64encode(item.read_bytes()).decode("ascii")
                artifacts.append(
                    {
                        "filename": item.name,
                        "mime_type": "image/png",
                        "content": f"data:image/png;base64,{b64}",
                    }
                )

    return {
        "success": returncode == 0,
        "tier": 1,
        "returncode": returncode,
        "stdout": stdout,
        "stderr": stderr,
        "artifacts": artifacts,
    }


def _classify_cli_command(command: str) -> Tuple[int, Optional[str]]:
    """Classify a CLI command into Tier 1 (safe), Tier 2 (mutating), or Tier 3 (blocked)."""
    clean = (command or "").strip()
    if not clean:
        return 3, "Empty command"

    for pat in _DANGEROUS_CLI_PATTERNS:
        if pat.search(clean):
            return 3, f"Dangerous command blocked by Tier-3 policy: {clean}"

    try:
        tokens = shlex.split(clean)
    except ValueError as exc:
        return 3, f"Malformed command syntax: {exc}"

    if not tokens:
        return 3, "Empty command"

    for tok in tokens:
        if is_blocked_secret_path(tok):
            return 3, f"Access to protected secret path blocked: {tok}"

    # Tier 1 requires no shell metacharacters and a whitelisted read-only prefix
    if not _SHELL_METACHARS.search(clean):
        for prefix in _TIER1_CLI_PREFIXES:
            if tuple(tokens[: len(prefix)]) == prefix:
                if prefix == ("find",) and any(t in ("-exec", "-delete") for t in tokens):
                    return 2, None
                return 1, None

    return 2, None


def run_cli(
    command: str,
    workspace_root: Optional[str] = None,
    timeout: int = 15,
    emit_approval_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Run a CLI command inside workspace_root according to Tier 1/2/3 rules."""
    tier, block_reason = _classify_cli_command(command)
    if tier == 3:
        return {
            "success": False,
            "blocked": True,
            "tier": 3,
            "error": block_reason or "Command blocked by Tier-3 security policy.",
        }

    ws_root = _resolve_workspace_root(workspace_root)

    if tier == 2:
        if emit_approval_cb is None:
            return {
                "success": False,
                "blocked": False,
                "tier": 2,
                "approval_required": True,
                "error": "Approval required for mutating CLI command, but no approval callback is configured.",
            }
        approved = APPROVAL_MANAGER.request_approval(
            tool="run_cli",
            args={"command": command, "cwd": str(ws_root)},
            summary=f"Run command: {command}",
            timeout=120,
            emit_approval_cb=emit_approval_cb,
        )
        if not approved:
            return {
                "success": False,
                "blocked": False,
                "tier": 2,
                "approved": False,
                "error": "CLI command denied or timed out waiting for approval.",
            }

    try:
        if tier == 1:
            argv = shlex.split(command)
            proc = subprocess.run(
                argv,
                cwd=str(ws_root),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=max(1, int(timeout)),
            )
        else:
            proc = subprocess.run(
                command,
                shell=True,
                cwd=str(ws_root),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=max(1, int(timeout)),
            )
        return {
            "success": proc.returncode == 0,
            "tier": tier,
            "returncode": proc.returncode,
            "stdout": proc.stdout.decode("utf-8", errors="replace"),
            "stderr": proc.stderr.decode("utf-8", errors="replace"),
        }
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "tier": tier,
            "error": f"Command timed out after {timeout}s",
        }
    except Exception as exc:
        return {
            "success": False,
            "tier": tier,
            "error": str(exc),
        }


def execute_tool(
    name: str,
    args: Optional[Dict[str, Any]] = None,
    workspace_root: Optional[str] = None,
    emit_approval_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Dispatch a sandboxed tool call by name."""
    tool_args = args if isinstance(args, dict) else {}

    if name == "fs_list":
        return fs_list(
            path=str(tool_args.get("path", ".")),
            workspace_root=workspace_root,
        )
    if name == "fs_read":
        return fs_read(
            path=str(tool_args.get("path", "")),
            start_line=int(tool_args.get("start_line", 1)),
            end_line=int(tool_args.get("end_line", 200)),
            workspace_root=workspace_root,
        )
    if name == "fs_write":
        return fs_write(
            path=str(tool_args.get("path", "")),
            content=str(tool_args.get("content", "")),
            workspace_root=workspace_root,
            emit_approval_cb=emit_approval_cb,
        )
    if name == "python_compute":
        return python_compute(
            code=str(tool_args.get("code", "")),
            timeout=int(tool_args.get("timeout", 10)),
            workspace_root=workspace_root,
        )
    if name == "run_cli":
        return run_cli(
            command=str(tool_args.get("command", "")),
            workspace_root=workspace_root,
            timeout=int(tool_args.get("timeout", 15)),
            emit_approval_cb=emit_approval_cb,
        )

    return {
        "success": False,
        "error": f"Unknown tool: {name}",
    }
