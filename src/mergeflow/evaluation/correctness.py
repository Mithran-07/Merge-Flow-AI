"""Correctness evaluator, workload runner, and isolated snapshot loader."""

from __future__ import annotations

import importlib.util
import sqlite3
import sys
import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

from mergeflow.evaluation.query_counter import QueryCounter, create_instrumented_connection
from mergeflow.models import (
    CandidatePatch,
    CorrectnessObservation,
    MetricType,
    RevisionRole,
    TestApplicability,
    TestCaseResult,
    TestOutcomeStatus,
    WorkloadObservation,
)


@dataclass(frozen=True)
class CheckDefinition:
    """Definition of a single behavioral or protected correctness check."""

    test_id: str
    description: str
    runner: Callable[[Path, sqlite3.Connection], None]
    protected: bool = False
    requires_individual_branch_baseline: bool = True


@dataclass(frozen=True)
class WorkloadDefinition:
    """Controlled workload specification executed under isolated SQLite counting."""

    workload_id: str
    description: str
    metric_type: MetricType
    runner: Callable[[Path, sqlite3.Connection, QueryCounter], None]


@dataclass(frozen=True)
class ScenarioSpec:
    """Complete frozen definition of a CP1 controlled integration scenario."""

    scenario_id: str
    title: str
    mechanism_summary: str
    is_repair_control: bool
    control_expectation: str
    expected_classification: str
    allowed_patch_paths: tuple[str, ...]
    base_files: Mapping[str, str]
    branch_x_files: Mapping[str, str]
    branch_y_files: Mapping[str, str]
    dev_checks: tuple[CheckDefinition, ...]
    final_checks: tuple[CheckDefinition, ...]
    revision_required_tests: Mapping[RevisionRole, tuple[str, ...]]
    revision_inapplicable_tests: Mapping[RevisionRole, tuple[str, ...]]
    dev_workload: WorkloadDefinition
    final_workload: WorkloadDefinition
    dev_query_budget: int
    final_query_budget: int
    workload_comparable: bool = True
    candidates: tuple[CandidatePatch, ...] = field(default_factory=tuple)


def load_snapshot_module(snapshot_dir: Path, rel_path: str) -> ModuleType:
    """Load a Python module from a disposable snapshot with an ephemeral module name.

    Removes any newly added module entries from ``sys.modules`` immediately after
    execution so different Git revisions or candidate patches never leak cached code.
    """
    module_path = (snapshot_dir / rel_path).resolve()
    snap_root = snapshot_dir.resolve()
    if snap_root not in module_path.parents:
        raise ValueError(f"Module path {rel_path!r} escapes snapshot root {snap_root}")
    if not module_path.is_file():
        raise FileNotFoundError(f"Expected module {rel_path!r} not found in snapshot")

    ephemeral_name = f"_mergeflow_snap_{uuid.uuid4().hex}"
    spec = importlib.util.spec_from_file_location(ephemeral_name, str(module_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not construct module spec for {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[ephemeral_name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(ephemeral_name, None)
    return module


def evaluate_correctness_suite(
    *,
    target_id: str,
    snapshot_dir: Path,
    checks: Sequence[CheckDefinition],
    required_test_ids: Collection[str],
    inapplicable_test_ids: Collection[str] = (),
    missing_override_ids: Collection[str] = (),
) -> CorrectnessObservation:
    """Execute applicable checks on fresh SQLite databases and classify all outcomes."""
    checks_by_id = {c.test_id: c for c in checks}
    inapplicable_set = set(inapplicable_test_ids)
    missing_override_set = set(missing_override_ids)

    ordered_ids: list[str] = list(required_test_ids)
    for chk in checks:
        if chk.test_id not in ordered_ids:
            ordered_ids.append(chk.test_id)

    results: list[TestCaseResult] = []
    applicable_ids: list[str] = []
    passed_ids: list[str] = []
    failed_ids: list[str] = []
    inapplicable_ids: list[str] = []
    missing_ids: list[str] = []
    errors: list[str] = []
    infra_error = False

    for test_id in ordered_ids:
        chk = checks_by_id.get(test_id)
        is_protected = chk.protected if chk is not None else False

        if test_id in inapplicable_set:
            inapplicable_ids.append(test_id)
            results.append(
                TestCaseResult(
                    test_id=test_id,
                    applicability=TestApplicability.INAPPLICABLE,
                    status=TestOutcomeStatus.INAPPLICABLE,
                    protected=is_protected,
                    detail="Explicitly inapplicable to this revision",
                )
            )
            continue

        applicable_ids.append(test_id)
        if chk is None or test_id in missing_override_set:
            missing_ids.append(test_id)
            results.append(
                TestCaseResult(
                    test_id=test_id,
                    applicability=TestApplicability.APPLICABLE,
                    status=TestOutcomeStatus.MISSING,
                    protected=is_protected,
                    detail="Required test definition is missing",
                )
            )
            continue

        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        try:
            chk.runner(snapshot_dir, conn)
        except AssertionError as exc:
            failed_ids.append(test_id)
            results.append(
                TestCaseResult(
                    test_id=test_id,
                    applicability=TestApplicability.APPLICABLE,
                    status=TestOutcomeStatus.FAILED,
                    protected=chk.protected,
                    detail=str(exc) or "Assertion failed",
                )
            )
        except Exception as exc:  # noqa: BLE001
            infra_error = True
            failed_ids.append(test_id)
            msg = f"{type(exc).__name__}: {exc}"
            errors.append(f"{test_id}: {msg}")
            results.append(
                TestCaseResult(
                    test_id=test_id,
                    applicability=TestApplicability.APPLICABLE,
                    status=TestOutcomeStatus.ERROR,
                    protected=chk.protected,
                    detail=msg,
                )
            )
        else:
            passed_ids.append(test_id)
            results.append(
                TestCaseResult(
                    test_id=test_id,
                    applicability=TestApplicability.APPLICABLE,
                    status=TestOutcomeStatus.PASSED,
                    protected=chk.protected,
                    detail="Passed",
                )
            )
        finally:
            conn.close()

    execution_valid = not infra_error and len(missing_ids) == 0
    all_required_passed = (
        execution_valid
        and len(applicable_ids) > 0
        and len(failed_ids) == 0
        and len(missing_ids) == 0
    )
    protected_preserved = not any(
        r.protected
        and r.status
        in {TestOutcomeStatus.FAILED, TestOutcomeStatus.MISSING, TestOutcomeStatus.ERROR}
        for r in results
    )

    return CorrectnessObservation(
        target_id=target_id,
        execution_valid=execution_valid,
        all_required_passed=all_required_passed,
        protected_preserved=protected_preserved,
        applicable_tests=tuple(applicable_ids),
        passed_tests=tuple(passed_ids),
        failed_tests=tuple(failed_ids),
        inapplicable_tests=tuple(inapplicable_ids),
        missing_tests=tuple(missing_ids),
        results=tuple(results),
        error_diagnostic="; ".join(errors),
    )


def execute_workload(
    *,
    target_id: str,
    snapshot_dir: Path,
    workload: WorkloadDefinition,
) -> WorkloadObservation:
    """Execute a controlled workload on a fresh instrumented SQLite connection."""
    conn, counter = create_instrumented_connection(":memory:", initial_phase="setup")
    try:
        workload.runner(snapshot_dir, conn, counter)
    except Exception as exc:  # noqa: BLE001
        return WorkloadObservation(
            target_id=target_id,
            workload_id=workload.workload_id,
            valid=False,
            measurement=None,
            error_diagnostic=f"{type(exc).__name__}: {exc}",
        )
    finally:
        conn.close()

    measurement = counter.snapshot(metric_type=workload.metric_type, phase="measured")
    return WorkloadObservation(
        target_id=target_id,
        workload_id=workload.workload_id,
        valid=True,
        measurement=measurement,
        error_diagnostic="",
    )
