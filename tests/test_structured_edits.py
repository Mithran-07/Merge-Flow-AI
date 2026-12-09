"""Tests for CP3 deterministic structured source edits and Reconciler integration."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from mergeflow.agents.controller import BoundedAgentController
from mergeflow.agents.models import AgentBudget, AgentConfiguration, AgentState, StrategyName
from mergeflow.agents.providers import MockModelProvider, parse_and_validate_response
from mergeflow.agents.strategies import run_agent_scenario
from mergeflow.execution.models import (
    ExecutionBackendKind,
    ExecutionPolicy,
    RepairRepresentation,
    StructuredFileEdit,
)
from mergeflow.execution.phase_specs import render_phase_spec_source
from mergeflow.execution.policy import build_sanitized_task_export
from mergeflow.execution.runner import MockCandidateExecutionRunner
from mergeflow.execution.structured_edits import apply_structured_edits_to_diff
from mergeflow.execution.workspace import prepare_candidate_workspace

_SAMPLE_SRC = (
    '"""Sample module."""\n\n'
    "def compute_a(x: int) -> int:\n"
    "    value = x + 1\n"
    "    return value\n\n"
    "def helper() -> int:\n"
    "    return 1\n\n"
    "def compute_b(y: int) -> int:\n"
    "    result = y * 2\n"
    "    return result\n"
)


def test_structured_edit_valid_multiple_deterministic_and_patch_validation() -> None:
    """Valid single and multi-edit transformations yield deterministic verified Git diffs."""
    policy = ExecutionPolicy(max_changed_lines=20)
    parents = {"app/store.py": _SAMPLE_SRC}

    e1 = StructuredFileEdit(
        path="app/store.py",
        old_text="def compute_a(x: int) -> int:\n    value = x + 1\n    return value",
        new_text="def compute_a(x: int) -> int:\n    value = x + 10\n    return value",
    )
    e2 = StructuredFileEdit(
        path="app/store.py",
        old_text="def compute_b(y: int) -> int:\n    result = y * 2\n    return result",
        new_text="def compute_b(y: int) -> int:\n    result = y * 3\n    return result",
    )

    res_single = apply_structured_edits_to_diff(
        edits=[e1],
        parent_files=parents,
        allowed_paths=("app/store.py",),
        policy=policy,
        parent_ref="sha-xy",
        expected_parent_ref="sha-xy",
    )
    assert res_single.valid is True
    assert res_single.edits_applied_count == 1
    assert res_single.modified_paths == ("app/store.py",)
    assert "--- a/app/store.py" in res_single.unified_diff
    assert "+++ b/app/store.py" in res_single.unified_diff
    assert res_single.patch_validation is not None and res_single.patch_validation.valid is True

    # Verify prepared workspace applies cleanly
    with prepare_candidate_workspace(
        candidate_id="c_single",
        parent_ref="sha-xy",
        parent_files=parents,
        patch_diff=res_single.unified_diff,
        patch_hash=res_single.patch_hash,
        allowed_paths=("app/store.py",),
    ) as (ws_dir, spec):
        assert "x + 10" in (ws_dir / "app" / "store.py").read_text(encoding="utf-8")
        assert spec.content_hash == res_single.content_hash

    # Multiple edits produce identical deterministic output regardless of input ordering
    res_multi_a = apply_structured_edits_to_diff(
        edits=[e1, e2],
        parent_files=parents,
        allowed_paths=("app/store.py",),
        policy=policy,
        parent_ref="sha-xy",
        expected_parent_ref="sha-xy",
    )
    res_multi_b = apply_structured_edits_to_diff(
        edits=[e2, e1],
        parent_files=parents,
        allowed_paths=("app/store.py",),
        policy=policy,
        parent_ref="sha-xy",
        expected_parent_ref="sha-xy",
    )
    assert res_multi_a.valid is True
    assert res_multi_a.edits_applied_count == 2
    assert res_multi_a.unified_diff == res_multi_b.unified_diff
    assert res_multi_a.patch_hash == res_multi_b.patch_hash
    assert res_multi_a.content_hash == res_multi_b.content_hash

    # Existing patch_validator size limit enforced over generated diff
    tight = ExecutionPolicy(max_changed_lines=1)
    res_too_big = apply_structured_edits_to_diff(
        edits=[e1],
        parent_files=parents,
        allowed_paths=("app/store.py",),
        policy=tight,
        parent_ref="sha-xy",
        expected_parent_ref="sha-xy",
    )
    assert res_too_big.valid is False
    assert any("exceeds_max_changed_lines" in r for r in res_too_big.rejection_reasons)


def test_structured_edit_rejections_no_fuzzy_ambiguity_overlap_paths_syntax() -> None:
    """Reject missing/ambiguous matches, bad parent, overlaps, unsafe paths, and syntax errors."""
    policy = ExecutionPolicy()
    parents = {"app/store.py": _SAMPLE_SRC}

    # Missing match (exactness required; extra space mismatch NOT fuzzy-matched)
    res_miss = apply_structured_edits_to_diff(
        edits=[
            StructuredFileEdit(
                path="app/store.py",
                old_text="value =  x + 1",
                new_text="value = x + 9",
            )
        ],
        parent_files=parents,
        allowed_paths=("app/store.py",),
        policy=policy,
        parent_ref="sha-xy",
    )
    assert res_miss.valid is False
    assert any("missing_source_match" in r for r in res_miss.rejection_reasons)

    # Ambiguous match (appears twice across compute_a and helper)
    dup_src = _SAMPLE_SRC.replace("return value", "return 1")
    res_amb = apply_structured_edits_to_diff(
        edits=[StructuredFileEdit(path="app/store.py", old_text="return 1", new_text="return 2")],
        parent_files={"app/store.py": dup_src},
        allowed_paths=("app/store.py",),
        policy=policy,
        parent_ref="sha-xy",
    )
    assert res_amb.valid is False
    assert any("ambiguous_source_match" in r for r in res_amb.rejection_reasons)

    # Incorrect parent identity
    res_parent = apply_structured_edits_to_diff(
        edits=[StructuredFileEdit(path="app/store.py", old_text="x + 1", new_text="x + 2")],
        parent_files=parents,
        allowed_paths=("app/store.py",),
        policy=policy,
        parent_ref="wrong-sha",
        expected_parent_ref="expected-sha",
    )
    assert res_parent.valid is False
    assert any("parent_ref_mismatch" in r for r in res_parent.rejection_reasons)

    # Overlapping edits rejected
    res_overlap = apply_structured_edits_to_diff(
        edits=[
            StructuredFileEdit(
                path="app/store.py",
                old_text="value = x + 1\n    return value",
                new_text="value = x + 2\n    return value",
            ),
            StructuredFileEdit(
                path="app/store.py",
                old_text="    value = x + 1",
                new_text="    value = x + 3",
            ),
        ],
        parent_files=parents,
        allowed_paths=("app/store.py",),
        policy=policy,
        parent_ref="sha-xy",
    )
    assert res_overlap.valid is False
    assert any("overlapping_or_conflicting_edits" in r for r in res_overlap.rejection_reasons)

    # Unauthorized & forbidden paths rejected
    for bad_path in (".env", "src/mergeflow/pilot/scenarios.py", "../escape.py", "app/other.py"):
        res_path = apply_structured_edits_to_diff(
            edits=[StructuredFileEdit(path=bad_path, old_text="a", new_text="b")],
            parent_files={**parents, "app/other.py": "a = 1\n"},
            allowed_paths=("app/store.py",),
            policy=policy,
            parent_ref="sha-xy",
        )
        assert res_path.valid is False
        assert any(
            "forbidden_target_path" in r or "disallowed_target_path" in r
            for r in res_path.rejection_reasons
        )

    # Invalid Python syntax rejected
    res_syn = apply_structured_edits_to_diff(
        edits=[
            StructuredFileEdit(
                path="app/store.py",
                old_text="def compute_a(x: int) -> int:",
                new_text="def compute_a(x: int -> int:",
            )
        ],
        parent_files=parents,
        allowed_paths=("app/store.py",),
        policy=policy,
        parent_ref="sha-xy",
    )
    assert res_syn.valid is False
    assert any("python syntax error" in r for r in res_syn.rejection_reasons)


def test_structured_edit_schema_dedup_worker_execution_and_workspace_preservation(
    tmp_path: Path,
) -> None:
    """Test schema validation, duplicate content suppression, worker execution, and cleanup."""
    eval_sha_before = hashlib.sha256(
        Path("src/mergeflow/execution/phase_specs.py").read_bytes()
    ).hexdigest()
    cp1_sha_before = hashlib.sha256(Path("checkpoints/CP1/protocol.json").read_bytes()).hexdigest()
    before_stage_dirs = set(Path(tempfile.gettempdir()).glob("mergeflow_edit_stage_*"))

    # Schema rejects control keys or empty edits
    parsed, st, err = parse_and_validate_response(
        json.dumps(
            {
                "candidate_id": "c1",
                "parent_identity": "xy",
                "repair_hypothesis": "h",
                "edits": [{"path": "app/store.py", "old_text": "a", "new_text": "b", "shell": "x"}],
                "expected_behavioral_effect": "ok",
                "expected_resource_effect": "ok",
                "requested_development_checks": [],
                "known_risks": [],
            }
        ),
        "structured_edit_repair_response",
    )
    assert parsed is None and st.value == "schema_error" and "forbidden_control_keys" in err

    # End-to-end controller run using MockModelProvider in STRUCTURED_EDITS mode
    run = run_agent_scenario(
        scenario_id="MF-001",
        strategy_name=StrategyName.GRAPH_JOINT,
        provider_name="mock",
        repair_representation=RepairRepresentation.STRUCTURED_EDITS,
    )
    assert run.final_state == AgentState.VERIFIED_FOR_SCOPE
    assert len(run.candidates) == 2
    assert run.candidates[1].repair_representation == RepairRepresentation.STRUCTURED_EDITS
    assert len(run.candidates[1].structured_edits) == 1
    assert run.recommendation.measured_dev_cost == 4

    # Duplicate resulting source content across distinct edits rejected via content_hash
    task, _ = build_sanitized_task_export("MF-001")
    inv_msg = json.dumps(
        {
            "hypothesis_id": "H-DUP",
            "affected_symbols": ["ProductStore.apply_bulk_adjustment"],
            "suspected_resources": ["sql_table:products"],
            "evidence_references": ["app/store.py"],
            "expected_failure_mechanism": "Stale cache",
            "requested_diagnostic_probe": None,
            "uncertainty_statement": "Needs test",
        }
    )
    edit_a = json.dumps(
        {
            "candidate_id": "c_narrow",
            "parent_identity": str(task.revisions["XY"]),
            "repair_hypothesis": "Full clear narrow span",
            "edits": [
                {
                    "path": "app/store.py",
                    "old_text": "        self.conn.commit()\n        return int(cur.rowcount)",
                    "new_text": (
                        "        self.conn.commit()\n"
                        "        self._price_cache.clear()\n"
                        "        return int(cur.rowcount)"
                    ),
                }
            ],
            "expected_behavioral_effect": "Clears cache",
            "expected_resource_effect": "May exceed Q",
            "requested_development_checks": [],
            "known_risks": [],
        }
    )
    edit_b_same_content = json.dumps(
        {
            "candidate_id": "c_wide_same_result",
            "parent_identity": str(task.revisions["XY"]),
            "repair_hypothesis": "Full clear wider span producing identical resulting file",
            "edits": [
                {
                    "path": "app/store.py",
                    "old_text": (
                        "            (delta_cents, category),\n"
                        "        )\n"
                        "        self.conn.commit()\n"
                        "        return int(cur.rowcount)"
                    ),
                    "new_text": (
                        "            (delta_cents, category),\n"
                        "        )\n"
                        "        self.conn.commit()\n"
                        "        self._price_cache.clear()\n"
                        "        return int(cur.rowcount)"
                    ),
                }
            ],
            "expected_behavioral_effect": "Clears cache",
            "expected_resource_effect": "May exceed Q",
            "requested_development_checks": [],
            "known_risks": [],
        }
    )
    dup_run = BoundedAgentController().run(
        config=AgentConfiguration(
            scenario_id="MF-001",
            strategy_name=StrategyName.GRAPH_JOINT,
            provider_name="mock",
            model_id="mock",
            is_mock_provider=True,
            execution_backend=ExecutionBackendKind.MOCK_NON_EXECUTING,
            budget=AgentBudget(max_candidates=2, max_duplicate_proposals=1),
            repair_representation=RepairRepresentation.STRUCTURED_EDITS,
        ),
        provider=MockModelProvider(scripted_responses=[inv_msg, edit_a, edit_b_same_content]),
        execution_runner=MockCandidateExecutionRunner(),
    )
    assert any("duplicate" in c.rejected_reason for c in dup_run.candidates)

    # Restricted worker execution integration with deterministic diff from structured edit
    transform = apply_structured_edits_to_diff(
        edits=[
            StructuredFileEdit(
                path="app/store.py",
                old_text="        return int(cur.rowcount)",
                new_text=(
                    "        for pid in self.list_category_ids(category):\n"
                    "            self._price_cache.pop(pid, None)\n"
                    "        return int(cur.rowcount)"
                ),
            )
        ],
        parent_files=task.combined_files,
        allowed_paths=task.allowed_patch_paths,
        policy=ExecutionPolicy(),
        parent_ref=str(task.revisions["XY"]),
        expected_parent_ref=str(task.revisions["XY"]),
    )
    assert transform.valid is True
    harness_dir = tmp_path / "harness"
    harness_dir.mkdir()
    (harness_dir / "worker.py").write_text(
        Path("src/mergeflow/execution/worker.py").read_text(encoding="utf-8"), encoding="utf-8"
    )
    (harness_dir / "phase_spec.py").write_text(
        render_phase_spec_source("dev_workload"), encoding="utf-8"
    )
    with prepare_candidate_workspace(
        candidate_id="worker_se_test",
        parent_ref=str(task.revisions["XY"]),
        parent_files=task.combined_files,
        patch_diff=transform.unified_diff,
        patch_hash=transform.patch_hash,
        allowed_paths=task.allowed_patch_paths,
    ) as (ws_dir, _spec):
        task_file = harness_dir / "task.json"
        task_file.write_text(
            json.dumps(
                {
                    "phase": "dev_workload",
                    "scenario_id": "MF-001",
                    "workspace_dir": str(ws_dir),
                    "harness_dir": str(harness_dir),
                }
            ),
            encoding="utf-8",
        )
        proc = subprocess.run(
            [sys.executable, str(harness_dir / "worker.py"), str(task_file)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert proc.returncode == 0
        pay = json.loads(proc.stdout)
        assert pay["ok"] is True and pay["canary_verified"] is True
        # 1 SELECT in list_category_ids + 4 cache-miss re-reads of updated electronics IDs = 5
        assert pay["measurement"]["primary_cost"] == 5
        assert pay["measurement"]["primary_cost"] <= task.dev_query_budget

    after_stage_dirs = set(Path(tempfile.gettempdir()).glob("mergeflow_edit_stage_*"))
    assert after_stage_dirs == before_stage_dirs
    assert (
        hashlib.sha256(Path("src/mergeflow/execution/phase_specs.py").read_bytes()).hexdigest()
        == eval_sha_before
    )
    assert (
        hashlib.sha256(Path("checkpoints/CP1/protocol.json").read_bytes()).hexdigest()
        == cp1_sha_before
    )
