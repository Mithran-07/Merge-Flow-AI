"""Local Ollama inference provider and read-only capability detection."""

from __future__ import annotations

import json
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from mergeflow.agents.models import (
    ModelRequest,
    ModelResponse,
    ModelUsage,
)
from mergeflow.agents.providers.base import (
    ModelProvider,
    ProviderCapabilities,
    parse_and_validate_response,
)
from mergeflow.errors import ProviderError, ProviderTimeoutError

DEFAULT_OLLAMA_ENDPOINT = "http://127.0.0.1:11434"
_MAC_APP_OLLAMA_BIN = Path("/Applications/Ollama.app/Contents/Resources/ollama")


def _find_ollama_executable() -> str | None:
    on_path = shutil.which("ollama")
    if on_path:
        return on_path
    if _MAC_APP_OLLAMA_BIN.is_file():
        return str(_MAC_APP_OLLAMA_BIN)
    return None


def _scan_local_ollama_manifests() -> tuple[str, ...]:
    """Inspect local model manifests read-only without recording personal home paths."""
    base = Path.home() / ".ollama" / "models" / "manifests" / "registry.ollama.ai"
    if not base.is_dir():
        return ()
    discovered: list[str] = []
    for path in sorted(base.rglob("*")):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(base).parts
        if len(rel_parts) >= 3 and rel_parts[0] == "library":
            discovered.append(f"{rel_parts[1]}:{rel_parts[2]}")
        elif len(rel_parts) >= 2:
            discovered.append(f"{'/'.join(rel_parts[:-1])}:{rel_parts[-1]}")
    return tuple(dict.fromkeys(discovered))


def _pick_preferred_model(models: tuple[str, ...]) -> str | None:
    if not models:
        return None
    for m in models:
        low = m.lower()
        if "coder" in low or "code" in low:
            return m
    for m in models:
        if any(tag in m.lower() for tag in ("7b", "3b", "8b")):
            return m
    return models[0]


def inspect_ollama_capabilities(
    endpoint: str = DEFAULT_OLLAMA_ENDPOINT,
    timeout: float = 2.0,
) -> ProviderCapabilities:
    """Safely check local Ollama binary, HTTP daemon, and models without starting services."""
    exe = _find_ollama_executable()
    version: str | None = None
    if exe:
        try:
            vp = subprocess.run(
                [exe, "--version"],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
            if vp.returncode == 0:
                version = (vp.stdout or vp.stderr).strip() or None
        except (OSError, subprocess.SubprocessError):
            version = None

    disk_models = _scan_local_ollama_manifests()
    api_version: str | None = None
    live_models: list[str] = []
    blocker: str | None = None
    manual_cmds: list[str] = []

    norm_ep = endpoint.rstrip("/")
    try:
        with urllib.request.urlopen(f"{norm_ep}/api/version", timeout=timeout) as resp:
            v_data = json.loads(resp.read().decode("utf-8", errors="replace"))
            if isinstance(v_data, dict) and v_data.get("version"):
                api_version = str(v_data["version"])
        with urllib.request.urlopen(f"{norm_ep}/api/tags", timeout=timeout) as resp:
            tags_data = json.loads(resp.read().decode("utf-8", errors="replace"))
            if isinstance(tags_data, dict):
                for entry in tags_data.get("models", []):
                    if isinstance(entry, dict) and entry.get("name"):
                        live_models.append(str(entry["name"]))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        blocker = f"Local Ollama API endpoint {norm_ep} is not running or unreachable ({exc})."
        if exe:
            manual_cmds.append("ollama serve  # or open -a Ollama")
        else:
            manual_cmds.append("Install Ollama manually, start server, and pull a local model.")
        if not disk_models:
            manual_cmds.append("ollama pull qwen2.5-coder:7b  # or small 3B-7B coding model")

    installed = tuple(live_models)
    available = blocker is None and len(installed) > 0
    if blocker is None and not installed:
        blocker = "Ollama endpoint reachable, but zero models are currently installed."
        manual_cmds.append("ollama pull qwen2.5-coder:7b")

    recommended = _pick_preferred_model(installed or disk_models)
    meta = [
        ("manifest_dir_scanned", "~/.ollama/models/manifests"),
        ("executable_detected", "yes" if exe else "no"),
    ]
    if api_version:
        meta.append(("api_version", api_version))

    return ProviderCapabilities(
        provider_name="ollama",
        is_mock=False,
        available=available,
        endpoint=norm_ep,
        executable_found=exe is not None,
        version=api_version or version,
        installed_models=installed,
        disk_manifest_models=disk_models,
        recommended_model=recommended,
        blocker_reason=blocker,
        manual_setup_commands=tuple(manual_cmds),
        metadata=tuple(meta),
    )


class OllamaProvider(ModelProvider):
    """Local Ollama REST API provider (``POST /api/chat`` with JSON format)."""

    def __init__(
        self,
        *,
        endpoint: str = DEFAULT_OLLAMA_ENDPOINT,
        default_timeout: float = 45.0,
    ) -> None:
        self._endpoint = endpoint.rstrip("/")
        self._default_timeout = default_timeout

    @property
    def provider_name(self) -> str:
        return "ollama"

    @property
    def is_mock(self) -> bool:
        return False

    def inspect_capabilities(self) -> ProviderCapabilities:
        return inspect_ollama_capabilities(endpoint=self._endpoint, timeout=2.0)

    def generate(self, request: ModelRequest) -> ModelResponse:
        t0 = time.perf_counter()
        timeout = request.timeout_seconds or self._default_timeout
        payload_obj: dict[str, Any] = {
            "role": request.role.value,
            "schema_name": request.response_schema_name,
            "task_context": request.task_context,
            "available_tools": list(request.available_tools),
            "experiment_history": list(request.experiment_history),
        }
        if not request.response_schema:
            payload_obj["expected_schema"] = request.response_schema
        else:
            payload_obj["schema_enforced_by_format"] = True
        user_payload = json.dumps(payload_obj, ensure_ascii=True)
        body: dict[str, Any] = {
            "model": request.model_id,
            "messages": [
                {"role": "system", "content": request.system_instructions},
                {"role": "user", "content": user_payload},
            ],
            "stream": False,
            "format": request.response_schema if request.response_schema else "json",
            "options": {
                "temperature": float(request.generation_params.get("temperature", 0.0)),
                "num_predict": int(request.max_output_tokens),
                "num_ctx": int(request.generation_params.get("num_ctx", 12288)),
            },
        }
        if request.generation_params.get("seed") is not None:
            body["options"]["seed"] = int(request.generation_params["seed"])
        if request.generation_params.get("keep_alive") is not None:
            body["keep_alive"] = request.generation_params["keep_alive"]

        req = urllib.request.Request(
            url=f"{self._endpoint}/api/chat",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw_http = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            if exc.code == 404:
                raise ProviderError(
                    f"Ollama model {request.model_id!r} unavailable (HTTP 404): {err_body}"
                ) from exc
            raise ProviderError(f"Ollama HTTP {exc.code}: {err_body}") from exc
        except (TimeoutError, urllib.error.URLError, OSError) as exc:
            if isinstance(exc, TimeoutError) or "timed out" in str(exc).lower():
                raise ProviderTimeoutError(f"Ollama request timed out after {timeout}s") from exc
            raise ProviderError(f"Ollama connection failure ({self._endpoint}): {exc}") from exc

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        try:
            resp_obj = json.loads(raw_http)
        except json.JSONDecodeError as exc:
            raise ProviderError(f"Ollama returned non-JSON HTTP envelope: {exc}") from exc

        msg = resp_obj.get("message") if isinstance(resp_obj, dict) else None
        raw_content = str(msg.get("content", "")) if isinstance(msg, dict) else ""
        if not raw_content and isinstance(resp_obj, dict) and "response" in resp_obj:
            raw_content = str(resp_obj.get("response", ""))

        parsed, status, err_msg = parse_and_validate_response(
            raw_content,
            request.response_schema_name,
        )

        in_tok = resp_obj.get("prompt_eval_count") if isinstance(resp_obj, dict) else None
        out_tok = resp_obj.get("eval_count") if isinstance(resp_obj, dict) else None
        if isinstance(in_tok, int) and isinstance(out_tok, int):
            usage = ModelUsage(
                input_tokens=in_tok,
                output_tokens=out_tok,
                total_tokens=in_tok + out_tok,
                usage_source="provider_reported",
            )
        else:
            usage = ModelUsage(
                input_tokens=None,
                output_tokens=None,
                total_tokens=None,
                usage_source="unknown",
            )

        observed_model = (
            str(resp_obj.get("model"))
            if isinstance(resp_obj, dict) and resp_obj.get("model")
            else None
        )
        finish_reason = (
            str(resp_obj.get("done_reason") or ("stop" if resp_obj.get("done") else "unknown"))
            if isinstance(resp_obj, dict)
            else "unknown"
        )
        return ModelResponse(
            request_id=request.request_id,
            provider_name=self.provider_name,
            is_mock=False,
            requested_model_id=request.model_id,
            observed_model_id=observed_model,
            structured_output=parsed,
            raw_output=raw_content,
            finish_reason=finish_reason,
            latency_ms=latency_ms,
            usage=usage,
            validation_status=status,
            error_message=err_msg,
        )


def inspect_ollama_model_details(
    model_id: str,
    *,
    endpoint: str = DEFAULT_OLLAMA_ENDPOINT,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Read-only inspection of one Ollama model's ``/api/show`` metadata."""
    req = urllib.request.Request(
        url=f"{endpoint.rstrip('/')}/api/show",
        data=json.dumps({"model": model_id}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
    except (OSError, urllib.error.URLError, json.JSONDecodeError) as exc:
        return {
            "model_id": model_id,
            "endpoint": endpoint,
            "available": False,
            "error": str(exc),
        }
    if not isinstance(payload, dict):
        return {
            "model_id": model_id,
            "endpoint": endpoint,
            "available": False,
            "error": "Unexpected non-object payload from /api/show",
        }
    details = payload.get("details") if isinstance(payload.get("details"), dict) else {}
    model_info = payload.get("model_info") if isinstance(payload.get("model_info"), dict) else {}
    # Keep only concise architectural / quantization metadata rather than large templates
    tokens = ("architecture", "context_length", "parameter_count", "quantization")
    summary_info = {k: v for k, v in model_info.items() if any(tok in k for tok in tokens)}
    return {
        "model_id": model_id,
        "endpoint": endpoint,
        "available": True,
        "details": details,
        "parameters": payload.get("parameters"),
        "capabilities": payload.get("capabilities"),
        "model_info_summary": summary_info,
        "error": None,
    }
