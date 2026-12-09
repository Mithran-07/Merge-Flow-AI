"""Local-first security boundaries, path validation, sanitization, and CSRF/session auth."""

from __future__ import annotations

import hmac
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import HTTPException, Request

FORBIDDEN_PATH_TOKENS: tuple[str, ...] = (
    ".env",
    ".git/",
    "secret",
    "credential",
    ".pem",
    ".key",
    "id_rsa",
    "protected_specs",
    "private",
)

SAFE_REPO_ALLOWED_EXTS: frozenset[str] = frozenset(
    {
        ".py",
        ".json",
        ".md",
        ".toml",
        ".txt",
        ".yaml",
        ".yml",
        ".csv",
        ".sql",
    }
)

_ABS_USER_PATH_RE = re.compile(r"/Users/[^/\s\"']+(?:/[^/\s\"']+)*")
_ABS_VAR_TEMP_RE = re.compile(r"/(?:private/)?var/folders/[^\s\"']+")
_ABS_TMP_RE = re.compile(r"/tmp/[^\s\"']+")


def sanitize_text_for_client(text: str, *, workspace_root: Path | None = None) -> str:
    """Redact personal absolute filesystem paths from client-facing strings."""
    if not text:
        return ""
    result = text
    if workspace_root is not None:
        ws_str = str(workspace_root.resolve())
        result = result.replace(ws_str + "/", "").replace(ws_str, "<workspace>")
    home_str = str(Path.home().resolve())
    if home_str and home_str != "/":
        result = result.replace(home_str, "~")
    result = _ABS_VAR_TEMP_RE.sub("<temp_dir>", result)
    result = _ABS_USER_PATH_RE.sub("<local_path>", result)
    result = _ABS_TMP_RE.sub("<tmp_path>", result)
    return result


def sanitize_payload(value: Any, *, workspace_root: Path | None = None) -> Any:
    """Recursively sanitize nested dicts/lists to prevent private path leakage."""
    if isinstance(value, str):
        return sanitize_text_for_client(value, workspace_root=workspace_root)
    if isinstance(value, list):
        return [sanitize_payload(item, workspace_root=workspace_root) for item in value]
    if isinstance(value, tuple):
        return [sanitize_payload(item, workspace_root=workspace_root) for item in value]
    if isinstance(value, dict):
        return {
            str(k): sanitize_payload(v, workspace_root=workspace_root) for k, v in value.items()
        }
    return value


def _contains_forbidden_segment(path_str: str) -> bool:
    low = path_str.replace("\\", "/").lower()
    if "\x00" in low:
        return True
    parts = [p for p in low.split("/") if p]
    if ".." in parts:
        return True
    for token in FORBIDDEN_PATH_TOKENS:
        if token.endswith("/") and f"/{token}" in f"/{low}/":
            return True
        if token in parts or (token.startswith(".") and any(p.startswith(token) for p in parts)):
            return True
        if token in {"secret", "credential", ".pem", ".key", "protected_specs"} and any(
            token in p for p in parts
        ):
            return True
    return False


def validate_safe_repo_relative_path(rel_path: str) -> str:
    """Validate that ``rel_path`` is a clean relative non-sensitive file path."""
    cleaned = rel_path.strip().replace("\\", "/")
    if not cleaned or cleaned.startswith("/") or _contains_forbidden_segment(cleaned):
        raise ValueError(f"Rejected unsafe or forbidden relative path: {rel_path!r}")
    norm = Path(cleaned).as_posix()
    if norm.startswith("../") or norm == ".." or norm.startswith("/"):
        raise ValueError(f"Rejected path traversal attempt: {rel_path!r}")
    return norm


def validate_allowed_repo_path(raw_path: str, *, allowed_roots: tuple[Path, ...]) -> Path:
    """Resolve and verify an authorized local Git repository directory under ``allowed_roots``."""
    stripped = raw_path.strip()
    if not stripped or "\x00" in stripped:
        raise ValueError("Repository path must be non-empty.")
    if ".." in Path(stripped).parts:
        raise ValueError("Path traversal segments ('..') are not allowed.")

    candidate = Path(stripped)
    if not candidate.is_absolute():
        candidate = allowed_roots[0] / candidate

    if not candidate.exists():
        raise ValueError("Repository directory does not exist.")

    # Reject symlinks anywhere along the path before final canonicalization if escaping root
    resolved = candidate.resolve(strict=True)
    if not resolved.is_dir():
        raise ValueError("Repository path is not a directory.")

    if not any(resolved.is_relative_to(root.resolve()) for root in allowed_roots):
        raise PermissionError("Repository path lies outside explicitly authorized Studio roots.")

    if not (resolved / ".git").exists():
        raise ValueError("Directory is not a Git repository (missing .git metadata).")

    return resolved


def validate_host_header(host_header: str, *, allow_testclient: bool = False) -> bool:
    """Ensure HTTP Host header points only to loopback (or TestClient in tests)."""
    host_only = host_header.strip().lower()
    if host_only.startswith("["):
        end_idx = host_only.find("]")
        hostname = host_only[: end_idx + 1] if end_idx != -1 else host_only
    else:
        hostname = host_only.split(":", 1)[0]
    allowed = {"127.0.0.1", "localhost", "::1", "[::1]"}
    if allow_testclient:
        allowed.add("testserver")
    return hostname in allowed


def validate_origin_header(
    origin: str | None,
    *,
    request_host: str,
    dev_mode: bool,
    allow_testclient: bool = False,
) -> bool:
    """Validate browser Origin on state-changing requests against loopback/same-origin."""
    if not origin:
        # Allow non-browser curl/httpx clients on same loopback if explicitly local & CSRF passes,
        # OR enforce strict CSRF token equality which browser cross-site forms cannot forge.
        return True
    norm = origin.strip().lower().rstrip("/")
    allowed_origins = {
        f"http://{request_host.lower()}",
        f"https://{request_host.lower()}",
        "http://127.0.0.1:8420",
        "http://localhost:8420",
    }
    if dev_mode:
        allowed_origins.update({"http://127.0.0.1:5173", "http://localhost:5173"})
    if allow_testclient:
        allowed_origins.update({"http://testserver", "https://testserver"})
    if norm in allowed_origins:
        return True
    # Also permit explicit loopback port variants pointing strictly to 127.0.0.1 or localhost
    return bool(re.fullmatch(r"https?://(?:127\.0\.0\.1|localhost|\[::1\])(?::\d{1,5})?", norm))


@dataclass
class SessionRecord:
    """In-memory loopback session metadata with bounded monotonic lifetime."""

    csrf_token: str
    created_at: float
    expires_at: float


@dataclass
class LocalSessionManager:
    """In-memory per-server loopback session & double-submit CSRF coordinator."""

    ttl_seconds: float = 28800.0
    max_sessions: int = 128
    clock: Callable[[], float] = time.monotonic
    sessions: dict[str, SessionRecord] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive.")
        if self.max_sessions < 1:
            raise ValueError("max_sessions must be at least 1.")

    def _prune_expired(self, now: float) -> int:
        expired = [sid for sid, rec in self.sessions.items() if rec.expires_at <= now]
        for sid in expired:
            del self.sessions[sid]
        return len(expired)

    def create_or_reuse_session(self, existing_sid: str | None) -> tuple[str, str]:
        now = self.clock()
        self._prune_expired(now)
        if existing_sid and existing_sid in self.sessions:
            return existing_sid, self.sessions[existing_sid].csrf_token
        sid = secrets.token_urlsafe(24)
        csrf = secrets.token_urlsafe(24)
        self.sessions[sid] = SessionRecord(
            csrf_token=csrf,
            created_at=now,
            expires_at=now + self.ttl_seconds,
        )
        # Bound session table size cleanly
        while len(self.sessions) > self.max_sessions:
            oldest = next(iter(self.sessions))
            del self.sessions[oldest]
        return sid, csrf

    def verify_mutation_request(self, request: Request) -> None:
        now = self.clock()
        self._prune_expired(now)
        sid = request.cookies.get("mf_studio_session")
        header_csrf = request.headers.get("x-mergeflow-token") or ""
        if not sid or sid not in self.sessions:
            raise HTTPException(
                status_code=403,
                detail=(
                    "Missing, invalid, or expired Studio local session. "
                    "Call GET /api/v1/session first."
                ),
            )
        expected_csrf = self.sessions[sid].csrf_token
        if not header_csrf or not hmac.compare_digest(header_csrf, expected_csrf):
            raise HTTPException(
                status_code=403,
                detail="Invalid or missing X-MergeFlow-Token CSRF header.",
            )

    def verify_stream_session(self, request: Request) -> None:
        now = self.clock()
        self._prune_expired(now)
        sid = request.cookies.get("mf_studio_session")
        if not sid or sid not in self.sessions:
            raise HTTPException(
                status_code=403,
                detail="Missing, invalid, or expired Studio session cookie for event stream.",
            )
