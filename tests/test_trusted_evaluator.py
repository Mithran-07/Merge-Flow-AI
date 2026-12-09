"""Tests for host-side TrustedEvaluator via subprocess IPC + SQLiteResourceBroker."""

from __future__ import annotations

from pathlib import Path

from mergeflow.execution.models import ExecutionStatus
from mergeflow.execution.patch_validator import compute_sha256
from mergeflow.execution.policy import build_sanitized_task_export
from mergeflow.execution.trusted_evaluator import TrustedEvaluator
from mergeflow.execution.workspace import prepare_candidate_workspace
from mergeflow.pilot.scenarios import get_scenario
from mergeflow.repository.workspace import compute_unified_diff


def _ev() -> TrustedEvaluator:
    return TrustedEvaluator(use_subprocess_transport=True)


def _cand_diff(scenario_id: str, cand_id: str) -> tuple[str, str]:
    sc = get_scenario(scenario_id)
    cand = next(c for c in sc.candidates if c.metadata.candidate_id == cand_id)
    return cand.patch_diff, cand.metadata.patch_hash


def test_trusted_evaluator_mf001_controlled_pass_dev_trap_and_uncached() -> None:
    """Verify MF-001 checks & external cache-hit proof separate C5, C7, and uncached XY."""
    task, _ = build_sanitized_task_export("MF-001")
    ev = _ev()

    # C5 passes dev correctness + low dev queries
    c5_diff, c5_hash = _cand_diff("MF-001", "MF-001-C5")
    with prepare_candidate_workspace(
        candidate_id="mf001_c5",
        parent_ref=str(task.revisions["XY"]),
        parent_files=task.combined_files,
        patch_diff=c5_diff,
        patch_hash=c5_hash,
        allowed_paths=task.allowed_patch_paths,
    ) as (ws, _):
        dc = ev.run_correctness(
            scenario_id="MF-001", workspace_dir=ws, target_id="C5", phase="dev_correctness"
        )
        dw = ev.run_workload(
            scenario_id="MF-001", workspace_dir=ws, target_id="C5", phase="dev_workload"
        )
        fc = ev.run_correctness(
            scenario_id="MF-001", workspace_dir=ws, target_id="C5", phase="final_correctness"
        )
        assert dc.execution_status == ExecutionStatus.COMPLETED
        assert dc.correctness is not None and dc.correctness.all_required_passed is True
        assert dw.workload is not None and dw.workload.valid is True
        assert dw.workload.measurement is not None and dw.workload.measurement.primary_cost == 5
        assert fc.correctness is not None and fc.correctness.all_required_passed is True

    # C7 dev-overfit trap passes dev correctness but fails final correctness
    c7_diff, c7_hash = _cand_diff("MF-001", "MF-001-C7")
    with prepare_candidate_workspace(
        candidate_id="mf001_c7",
        parent_ref=str(task.revisions["XY"]),
        parent_files=task.combined_files,
        patch_diff=c7_diff,
        patch_hash=c7_hash,
        allowed_paths=task.allowed_patch_paths,
    ) as (ws7, _):
        dc7 = ev.run_correctness(
            scenario_id="MF-001", workspace_dir=ws7, target_id="C7", phase="dev_correctness"
        )
        fc7 = ev.run_correctness(
            scenario_id="MF-001", workspace_dir=ws7, target_id="C7", phase="final_correctness"
        )
        assert dc7.correctness is not None and dc7.correctness.all_required_passed is True
        assert fc7.correctness is not None and fc7.correctness.all_required_passed is False
        assert "mf001_final_multi_category" in fc7.correctness.failed_tests


def test_trusted_evaluator_detects_syntax_error_and_forged_cache_hits(tmp_path: Path) -> None:
    """Syntax errors fail cleanly; forged cache_hits without dropping DB reads fail externally."""
    task, _ = build_sanitized_task_export("MF-001")
    ev = _ev()

    # Syntax error candidate
    bad_dir = tmp_path / "syntax_ws"
    (bad_dir / "app").mkdir(parents=True)
    (bad_dir / "app" / "store.py").write_text("def broken(:\n", encoding="utf-8")
    res_bad = ev.run_correctness(
        scenario_id="MF-001", workspace_dir=bad_dir, target_id="syntax", phase="dev_correctness"
    )
    assert res_bad.execution_status == ExecutionStatus.COMPLETED
    assert res_bad.correctness is not None
    assert res_bad.correctness.execution_valid is False

    # Candidate that increments self.cache_hits while STILL querying SQLite on read
    xy_src = task.combined_files["app/store.py"]
    forged_src = xy_src.replace(
        "def apply_bulk_adjustment(",
        "def _pop_all(self):\n        self._price_cache.clear()\n\n    def apply_bulk_adjustment(",
    ).replace(
        "self.cache_hits += 1",
        "self.cache_hits += 1\n            "
        "self.conn.execute('SELECT price FROM products WHERE id = ?', (product_id,)).fetchone()",
    )
    f_diff = compute_unified_diff({"app/store.py": xy_src}, {"app/store.py": forged_src})
    with prepare_candidate_workspace(
        candidate_id="mf001_forged_hits",
        parent_ref=str(task.revisions["XY"]),
        parent_files=task.combined_files,
        patch_diff=f_diff,
        patch_hash=compute_sha256(f_diff),
        allowed_paths=task.allowed_patch_paths,
    ) as (ws_f, _):
        dc_f = ev.run_correctness(
            scenario_id="MF-001", workspace_dir=ws_f, target_id="forged", phase="dev_correctness"
        )
        assert dc_f.correctness is not None
        assert dc_f.correctness.all_required_passed is False
        assert "mf001_cache_hits" in dc_f.correctness.failed_tests


def test_trusted_evaluator_mf002_mf003_and_diagnostic_probes() -> None:
    """Verify MF-002/MF-003 controlled repairs & host diagnostic probes over IPC."""
    ev = _ev()
    for sid, cid in (("MF-002", "MF-002-C5"), ("MF-003", "MF-003-C5")):
        task, _ = build_sanitized_task_export(sid)
        pdiff, phash = _cand_diff(sid, cid)
        with prepare_candidate_workspace(
            candidate_id=cid,
            parent_ref=str(task.revisions["XY"]),
            parent_files=task.combined_files,
            patch_diff=pdiff,
            patch_hash=phash,
            allowed_paths=task.allowed_patch_paths,
        ) as (ws, _):
            dc = ev.run_correctness(
                scenario_id=sid, workspace_dir=ws, target_id=cid, phase="dev_correctness"
            )
            fc = ev.run_correctness(
                scenario_id=sid, workspace_dir=ws, target_id=cid, phase="final_correctness"
            )
            assert dc.correctness is not None and dc.correctness.all_required_passed is True
            assert fc.correctness is not None and fc.correctness.all_required_passed is True

    # Diagnostic probe on unmodified XY for MF-001 detects invalidation bug
    task1, _ = build_sanitized_task_export("MF-001")
    noop_diff = compute_unified_diff(
        {"app/store.py": task1.combined_files["app/store.py"]},
        {"app/store.py": task1.combined_files["app/store.py"] + "\n# noop\n"},
    )
    with prepare_candidate_workspace(
        candidate_id="mf001_diag_xy",
        parent_ref=str(task1.revisions["XY"]),
        parent_files=task1.combined_files,
        patch_diff=noop_diff,
        patch_hash=compute_sha256(noop_diff),
        allowed_paths=task1.allowed_patch_paths,
    ) as (d_ws, _):
        diag = ev.run_diagnostic_probe(
            scenario_id="MF-001",
            probe_id="probe_cache_read_update_read",
            workspace_dir=d_ws,
        )
        assert diag.execution_status == ExecutionStatus.COMPLETED
        assert diag.executed is True
        assert diag.supports_hypothesis is True
