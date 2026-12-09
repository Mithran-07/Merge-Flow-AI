"""End-to-end CP4 CLI, hardened agent refusal, Ollama options, and baseline checks."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

from mergeflow.agents.models import AgentRole, ModelRequest
from mergeflow.agents.providers.ollama import (
    OllamaProvider,
    inspect_ollama_model_details,
)
from mergeflow.agents.reporting import load_run_report, write_run_artifacts
from mergeflow.agents.strategies import run_agent_scenario
from mergeflow.execution.models import ExecutionBackendKind


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "mergeflow", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_cp4_cli_subcommands_doctor_receipt_verify_and_hardened_refusal(tmp_path: Path) -> None:
    """Exercise CP4 CLI execution doctor, agent doctor 11 checks, receipt verify, and refusal."""
    cp0_before = hashlib.sha256(Path("checkpoints/CP0/verification.json").read_bytes()).hexdigest()
    cp3_before = hashlib.sha256(Path("checkpoints/CP3/verification.json").read_bytes()).hexdigest()

    ag_doc = _run_cli("agent", "doctor", "--json")
    assert ag_doc.returncode == 0
    ag_pay = json.loads(ag_doc.stdout)
    assert ag_pay["current_checkpoint"] == "FINAL-CORRECTIONS"
    assert len(ag_pay["cp4_checks"]) == 11
    assert ag_pay["evaluators"]["receipt_verifier_ready"] is True

    ex_doc = _run_cli(
        "execution", "doctor", "--container-image", "python:missing-cp4-img", "--json"
    )
    assert ex_doc.returncode == 4
    ex_pay = json.loads(ex_doc.stdout)
    assert ex_pay["ready_for_live_execution"] is False
    assert ex_pay["worker_script_present"] is True

    # Help checks for new CP4 subcommands
    for cmd in (
        ("execution", "--help"),
        ("verification", "--help"),
        ("benchmark", "--help"),
        ("receipt", "--help"),
    ):
        hp = _run_cli(*cmd)
        assert hp.returncode == 0

    # Live hardened agent run refuses missing container image with exit 4 (no host fallback)
    ref = _run_cli(
        "agent",
        "run",
        "--scenario",
        "MF-001",
        "--provider",
        "ollama",
        "--execution-backend",
        "hardened",
        "--container-image",
        "python:3.11-nonexistent-cp4-refusal",
        "--json",
    )
    assert ref.returncode == 4
    rpay = json.loads(ref.stdout)
    assert rpay["execution_backend"] == ExecutionBackendKind.HARDENED_TRUSTED_EVALUATOR.value
    assert rpay["final_state"] in {"EXECUTION_UNAVAILABLE", "PROVIDER_FAILURE"}

    # Missing receipt verify exits 3
    mv = _run_cli("receipt", "verify", "--receipt", str(tmp_path / "missing.json"), "--json")
    assert mv.returncode == 3
    assert json.loads(mv.stdout)["status"] == "ARTIFACT_MISSING"

    # Historical evidence untouched
    assert (
        hashlib.sha256(Path("checkpoints/CP0/verification.json").read_bytes()).hexdigest()
        == cp0_before
    )
    assert (
        hashlib.sha256(Path("checkpoints/CP3/verification.json").read_bytes()).hexdigest()
        == cp3_before
    )


def test_write_run_artifacts_and_ollama_show_keep_alive(tmp_path: Path) -> None:
    """Verify Ollama /api/show + keep_alive forwarding and run artifact bundling."""
    seen: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8")
            seen.append({"path": self.path, "body": json.loads(raw)})
            if self.path == "/api/show":
                resp = {
                    "details": {"family": "qwen2", "parameter_size": "7B"},
                    "parameters": "temperature 0",
                    "capabilities": ["completion"],
                    "model_info": {"qwen2.context_length": 32768},
                }
            else:
                resp = {
                    "model": "qwen2.5-coder:7b",
                    "done": True,
                    "done_reason": "stop",
                    "prompt_eval_count": 12,
                    "eval_count": 8,
                    "message": {
                        "content": json.dumps({"action_type": "INVESTIGATE", "rationale": "check"})
                    },
                }
            blob = json.dumps(resp).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(blob)))
            self.end_headers()
            self.wfile.write(blob)

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        ep = f"http://127.0.0.1:{srv.server_port}"
        show = inspect_ollama_model_details("qwen2.5-coder:7b", endpoint=ep)
        assert show["available"] is True
        assert show["details"]["parameter_size"] == "7B"
        assert show["model_info_summary"]["qwen2.context_length"] == 32768

        prov = OllamaProvider(endpoint=ep)
        resp = prov.generate(
            ModelRequest(
                request_id="req-ka",
                role=AgentRole.CONTROLLER,
                model_id="qwen2.5-coder:7b",
                system_instructions="sys",
                task_context={},
                response_schema_name="controller_action",
                response_schema={"type": "object"},
                available_tools=(),
                experiment_history=(),
                generation_params={"temperature": 0.0, "num_ctx": 16384, "keep_alive": "10m"},
                timeout_seconds=5.0,
                max_output_tokens=200,
            )
        )
        assert resp.observed_model_id == "qwen2.5-coder:7b"
        chat_reqs = [item["body"] for item in seen if item["path"] == "/api/chat"]
        assert chat_reqs and chat_reqs[0]["keep_alive"] == "10m"
        assert chat_reqs[0]["options"]["num_ctx"] == 16384
    finally:
        srv.shutdown()
        srv.server_close()

    run = run_agent_scenario(
        scenario_id="MF-001", provider_name="mock", num_ctx=16384, keep_alive="5m"
    )
    written = write_run_artifacts(run, tmp_path / run.run_id)
    assert "final_evaluation" in written
    loaded = load_run_report(run.run_id, tmp_path)
    assert loaded["manifest"]["config"]["num_ctx"] == 16384
    assert loaded["manifest"]["config"]["keep_alive"] == "5m"
