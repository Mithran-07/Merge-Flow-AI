"""Configuration settings and loopback defaults for MergeFlow Studio."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

STUDIO_API_VERSION = "1.0.0"
STUDIO_API_PREFIX = "/api/v1"
DEFAULT_STUDIO_HOST = "127.0.0.1"
DEFAULT_STUDIO_PORT = 8420
DEFAULT_STUDIO_SESSION_TTL_SECONDS = 28800.0
LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})


def is_loopback_host(host: str) -> bool:
    """Return True when ``host`` refers strictly to a loopback interface."""
    normalized = host.strip().lower()
    if normalized in LOOPBACK_HOSTS:
        return True
    return normalized.startswith("127.")


@dataclass(frozen=True)
class StudioConfig:
    """Validated runtime configuration for a local MergeFlow Studio server."""

    workspace_root: Path = field(default_factory=lambda: Path(".").resolve())
    data_dir: Path | None = None
    db_path: Path | None = None
    frontend_dist_dir: Path | None = None
    host: str = DEFAULT_STUDIO_HOST
    port: int = DEFAULT_STUDIO_PORT
    allow_non_loopback: bool = False
    dev_mode: bool = False
    allowed_repository_roots: tuple[Path, ...] = ()
    max_concurrent_heavy_jobs: int = 1
    default_job_timeout_seconds: float = 450.0
    enable_startup_ingestion: bool = True
    simulate_unavailable_runtime: bool = False
    allow_test_client_host: bool = False
    sse_heartbeat_seconds: float = 15.0
    session_ttl_seconds: float = DEFAULT_STUDIO_SESSION_TTL_SECONDS

    def resolved_workspace_root(self) -> Path:
        return self.workspace_root.resolve()

    def resolved_data_dir(self) -> Path:
        if self.data_dir is not None:
            return self.data_dir.resolve()
        return (self.resolved_workspace_root() / ".mergeflow_studio").resolve()

    def resolved_db_path(self) -> Path:
        if self.db_path is not None:
            return self.db_path.resolve()
        return (self.resolved_data_dir() / "studio.db").resolve()

    def resolved_frontend_dist_dir(self) -> Path:
        if self.frontend_dist_dir is not None:
            return self.frontend_dist_dir.resolve()
        return (self.resolved_workspace_root() / "apps" / "studio-web" / "dist").resolve()

    def resolved_allowed_roots(self) -> tuple[Path, ...]:
        roots: list[Path] = [self.resolved_workspace_root()]
        for item in self.allowed_repository_roots:
            resolved = item.resolve()
            if resolved not in roots:
                roots.append(resolved)
        env_roots = os.environ.get("MERGEFLOW_STUDIO_ALLOWED_ROOTS", "").strip()
        if env_roots:
            for raw in env_roots.split(os.pathsep):
                raw_clean = raw.strip()
                if raw_clean:
                    cand = Path(raw_clean).resolve()
                    if cand not in roots:
                        roots.append(cand)
        return tuple(roots)

    def validate(self) -> None:
        if not self.allow_non_loopback and not is_loopback_host(self.host):
            raise ValueError(
                f"MergeFlow Studio refuses non-loopback bind host {self.host!r} by default. "
                "Use 127.0.0.1 or localhost."
            )
        if self.port < 0 or self.port > 65535:
            raise ValueError(f"Invalid port: {self.port}")
        if self.max_concurrent_heavy_jobs < 1 or self.max_concurrent_heavy_jobs > 2:
            raise ValueError("max_concurrent_heavy_jobs must be 1 or 2 for local host safety.")
        if self.default_job_timeout_seconds <= 0:
            raise ValueError("default_job_timeout_seconds must be positive.")
        if self.session_ttl_seconds <= 0:
            raise ValueError("session_ttl_seconds must be positive.")

    @classmethod
    def from_env(
        cls,
        *,
        workspace_root: Path | None = None,
        host: str | None = None,
        port: int | None = None,
        dev_mode: bool | None = None,
        simulate_unavailable_runtime: bool | None = None,
        enable_startup_ingestion: bool = True,
    ) -> StudioConfig:
        root = (workspace_root or Path(".")).resolve()
        eff_host = host or os.environ.get("MERGEFLOW_STUDIO_HOST", DEFAULT_STUDIO_HOST)
        eff_port = (
            port if port is not None else int(os.environ.get("MERGEFLOW_STUDIO_PORT", "8420"))
        )
        eff_dev = (
            dev_mode
            if dev_mode is not None
            else os.environ.get("MERGEFLOW_STUDIO_DEV", "").strip().lower() in {"1", "true", "yes"}
        )
        sim_unavail = (
            simulate_unavailable_runtime
            if simulate_unavailable_runtime is not None
            else os.environ.get("MERGEFLOW_STUDIO_SIMULATE_UNAVAILABLE", "").strip().lower()
            in {"1", "true", "yes"}
        )
        data_env = os.environ.get("MERGEFLOW_STUDIO_DATA_DIR", "").strip()
        ttl_env = os.environ.get("MERGEFLOW_STUDIO_SESSION_TTL_SECONDS", "").strip()
        eff_ttl = float(ttl_env) if ttl_env else DEFAULT_STUDIO_SESSION_TTL_SECONDS
        cfg = cls(
            workspace_root=root,
            data_dir=Path(data_env).resolve() if data_env else None,
            host=eff_host,
            port=eff_port,
            dev_mode=eff_dev,
            enable_startup_ingestion=enable_startup_ingestion,
            simulate_unavailable_runtime=sim_unavail,
            session_ttl_seconds=eff_ttl,
        )
        cfg.validate()
        return cfg
