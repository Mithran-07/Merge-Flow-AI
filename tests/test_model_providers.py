"""Tests for model providers (MockModelProvider, OllamaProvider, schema validation)."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from mergeflow.agents.models import AgentRole, ModelRequest, ValidationStatus
from mergeflow.agents.prompts import CONTROLLER_ACTION_SCHEMA, INVESTIGATION_RESPONSE_SCHEMA
from mergeflow.agents.providers import (
    MockModelProvider,
    OllamaProvider,
    inspect_ollama_capabilities,
    parse_and_validate_response,
)
from mergeflow.errors import ProviderError, ProviderTimeoutError


def _sample_request(schema_name: str = "investigation_response") -> ModelRequest:
    return ModelRequest(
        request_id="req-001",
        role=AgentRole.INVESTIGATOR,
        model_id="mock-v1",
        system_instructions="Investigate safely.",
        task_context={
            "scenario_id": "MF-001",
            "authorized_sources": {"app/store.py": "def f():\n    return 1\n"},
            "available_diagnostic_ids": ["probe_cache_read_update_read"],
        },
        response_schema_name=schema_name,
        response_schema=(
            INVESTIGATION_RESPONSE_SCHEMA
            if schema_name == "investigation_response"
            else CONTROLLER_ACTION_SCHEMA
        ),
        available_tools=("read_source",),
        experiment_history=(),
        generation_params={"temperature": 0.0},
        timeout_seconds=5.0,
        max_output_tokens=500,
    )


def test_schema_validation_rejects_malformed_missing_and_forbidden_keys() -> None:
    """Validate structured JSON parser against malformed JSON, missing fields, and extras."""
    parsed, st, _ = parse_and_validate_response("{broken", "investigation_response")
    assert parsed is None and st == ValidationStatus.MALFORMED_JSON

    parsed, st, _ = parse_and_validate_response('{"hypothesis_id": "H1"}', "investigation_response")
    assert parsed is None and st == ValidationStatus.SCHEMA_ERROR

    payload_forbidden = json.dumps(
        {
            "action": "inspect_source",
            "rationale": "read",
            "arguments": {},
            "shell": "rm -rf /",
        }
    )
    parsed, st, err = parse_and_validate_response(payload_forbidden, "controller_action")
    assert parsed is None and st == ValidationStatus.SCHEMA_ERROR
    assert "forbidden_control_keys_present" in err


def test_mock_provider_modes_and_distinction_from_live() -> None:
    """Test MockModelProvider scripted outputs, errors, timeouts, and mock identity."""
    normal = MockModelProvider()
    assert normal.is_mock is True
    assert normal.inspect_capabilities().is_mock is True
    resp = normal.generate(_sample_request())
    assert resp.is_mock is True
    assert resp.validation_status == ValidationStatus.VALID
    assert resp.usage.usage_source == "estimated"

    inv = MockModelProvider(mode="invalid_json").generate(_sample_request())
    assert inv.validation_status == ValidationStatus.MALFORMED_JSON

    miss = MockModelProvider(mode="missing_fields").generate(_sample_request())
    assert miss.validation_status == ValidationStatus.SCHEMA_ERROR

    with pytest.raises(ProviderTimeoutError):
        MockModelProvider(mode="timeout").generate(_sample_request())

    with pytest.raises(ProviderError):
        MockModelProvider(mode="connection_failure").generate(_sample_request())


def test_ollama_provider_with_local_test_http_server() -> None:
    """Exercise OllamaProvider HTTP API, usage counts, 404 model error, and capability check."""
    valid_content = json.dumps(
        {
            "hypothesis_id": "HYP-LIVE-1",
            "affected_symbols": ["ProductStore.get_price"],
            "suspected_resources": ["sql_table:products"],
            "evidence_references": ["app/store.py"],
            "expected_failure_mechanism": "Stale cache",
            "requested_diagnostic_probe": None,
            "uncertainty_statement": "Needs probe.",
        }
    )
    state: dict[str, Any] = {"mode": "ok"}

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/api/version":
                body = json.dumps({"version": "0.9.9-test"}).encode()
            elif self.path == "/api/tags":
                body = json.dumps({"models": [{"name": "qwen2.5-coder:7b"}]}).encode()
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            raw_req = self.rfile.read(length)
            state["last_post_body"] = json.loads(raw_req.decode("utf-8"))
            if state["mode"] == "not_found":
                msg = b'{"error": "model not found"}'
                self.send_response(404)
                self.send_header("Content-Length", str(len(msg)))
                self.end_headers()
                self.wfile.write(msg)
                return
            envelope = {
                "model": "qwen2.5-coder:7b",
                "done": True,
                "done_reason": "stop",
                "prompt_eval_count": 120,
                "eval_count": 45,
                "message": {"role": "assistant", "content": valid_content},
            }
            if state["mode"] == "no_usage":
                envelope.pop("prompt_eval_count")
                envelope.pop("eval_count")
            body = json.dumps(envelope).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        endpoint = f"http://127.0.0.1:{port}"
        caps = inspect_ollama_capabilities(endpoint=endpoint, timeout=2.0)
        assert caps.available is True
        assert caps.is_mock is False
        assert "qwen2.5-coder:7b" in caps.installed_models

        provider = OllamaProvider(endpoint=endpoint, default_timeout=5.0)
        assert provider.is_mock is False
        req = ModelRequest(
            request_id="req-ol-1",
            role=AgentRole.INVESTIGATOR,
            model_id="qwen2.5-coder:7b",
            system_instructions="Investigate",
            task_context={},
            response_schema_name="investigation_response",
            response_schema=INVESTIGATION_RESPONSE_SCHEMA,
            available_tools=(),
            experiment_history=(),
            generation_params={"temperature": 0.0},
            timeout_seconds=5.0,
            max_output_tokens=200,
        )
        res = provider.generate(req)
        assert res.is_mock is False
        assert res.validation_status == ValidationStatus.VALID
        assert res.observed_model_id == "qwen2.5-coder:7b"
        assert res.usage.usage_source == "provider_reported"
        assert res.usage.input_tokens == 120 and res.usage.output_tokens == 45
        assert state["last_post_body"]["format"] == INVESTIGATION_RESPONSE_SCHEMA
        assert state["last_post_body"]["options"]["num_ctx"] == 12288

        state["mode"] = "no_usage"
        res_unknown = provider.generate(req)
        assert res_unknown.usage.usage_source == "unknown"
        assert res_unknown.usage.input_tokens is None

        state["mode"] = "not_found"
        with pytest.raises(ProviderError, match="404"):
            provider.generate(req)
    finally:
        server.shutdown()
        server.server_close()

    # Closed port yields ProviderError
    dead_provider = OllamaProvider(endpoint="http://127.0.0.1:9", default_timeout=0.5)
    with pytest.raises(ProviderError):
        dead_provider.generate(_sample_request())
