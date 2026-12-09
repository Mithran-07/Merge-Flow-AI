"""Acyclic candidate lineage tracking and bounded repair action planner for CP5."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class RepairActionMode(StrEnum):
    """Bounded search actions over XY and verified correct-but-expensive candidates."""

    NEW_FROM_XY = "new_from_xy"
    REFINEMENT_OF_CANDIDATE = "refinement_of_candidate"
    REPLACEMENT_FROM_XY = "replacement_from_xy"


@dataclass(frozen=True)
class CandidateLineageNode:
    """Single node in the run's acyclic candidate lineage DAG."""

    candidate_id: str
    parent_candidate_id: str  # "XY" or prior verified candidate_id
    repair_action_mode: RepairActionMode
    base_state_id: str
    patch_sha256: str
    incremental_diff_sha256: str
    resulting_content_sha256: str | None
    dev_correctness_passed: bool
    protected_preserved: bool
    dev_workload_passed: bool
    dev_metric_value: int | None
    depth: int = 1
    rejected_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "parent_candidate_id": self.parent_candidate_id,
            "repair_action_mode": self.repair_action_mode.value,
            "base_state_id": self.base_state_id,
            "patch_sha256": self.patch_sha256,
            "incremental_diff_sha256": self.incremental_diff_sha256,
            "resulting_content_sha256": self.resulting_content_sha256,
            "dev_correctness_passed": self.dev_correctness_passed,
            "protected_preserved": self.protected_preserved,
            "dev_workload_passed": self.dev_workload_passed,
            "dev_metric_value": self.dev_metric_value,
            "depth": self.depth,
            "rejected_reason": self.rejected_reason,
        }


class CandidateLineageGraph:
    """Deterministic DAG enforcing cycle-free candidate derivation from XY."""

    def __init__(self, *, root_state_id: str = "XY") -> None:
        self._root_state_id = root_state_id
        self._nodes: dict[str, CandidateLineageNode] = {}
        self._order: list[str] = []

    @property
    def root_state_id(self) -> str:
        return self._root_state_id

    @property
    def nodes(self) -> tuple[CandidateLineageNode, ...]:
        return tuple(self._nodes[cid] for cid in self._order)

    def get(self, candidate_id: str) -> CandidateLineageNode | None:
        return self._nodes.get(candidate_id)

    def children_of(self, parent_candidate_id: str) -> tuple[CandidateLineageNode, ...]:
        return tuple(
            self._nodes[cid]
            for cid in self._order
            if self._nodes[cid].parent_candidate_id == parent_candidate_id
        )

    def add_node(self, node: CandidateLineageNode) -> CandidateLineageNode:
        cid = node.candidate_id.strip()
        pid = node.parent_candidate_id.strip()
        if not cid or cid == "XY":
            raise ValueError(f"Invalid candidate node ID: {node.candidate_id!r}")
        if cid in self._nodes:
            raise ValueError(f"Duplicate lineage node ID: {cid!r}")
        if cid == pid:
            raise ValueError(f"Self-loop forbidden in candidate lineage: {cid!r}")

        if pid != "XY":
            if pid not in self._nodes:
                raise ValueError(f"Unknown parent candidate {pid!r} for {cid!r}")
            # Walk ancestors to guarantee cycle freedom even under external edits
            seen: set[str] = {cid}
            curr: str | None = pid
            while curr is not None and curr != "XY":
                if curr in seen:
                    raise ValueError(f"Cycle detected in candidate lineage ending at {curr!r}")
                seen.add(curr)
                parent_node = self._nodes.get(curr)
                curr = parent_node.parent_candidate_id if parent_node is not None else None
            depth = self._nodes[pid].depth + 1
        else:
            depth = 1

        stored = CandidateLineageNode(
            candidate_id=cid,
            parent_candidate_id=pid,
            repair_action_mode=node.repair_action_mode,
            base_state_id=node.base_state_id,
            patch_sha256=node.patch_sha256,
            incremental_diff_sha256=node.incremental_diff_sha256,
            resulting_content_sha256=node.resulting_content_sha256,
            dev_correctness_passed=node.dev_correctness_passed,
            protected_preserved=node.protected_preserved,
            dev_workload_passed=node.dev_workload_passed,
            dev_metric_value=node.dev_metric_value,
            depth=depth,
            rejected_reason=node.rejected_reason,
        )
        self._nodes[cid] = stored
        self._order.append(cid)
        return stored

    def lineage_path(self, candidate_id: str) -> tuple[str, ...]:
        if candidate_id == "XY":
            return ("XY",)
        path: list[str] = []
        curr: str | None = candidate_id
        guard = 0
        while curr is not None and guard <= len(self._nodes) + 2:
            guard += 1
            path.append(curr)
            if curr == "XY":
                break
            node = self._nodes.get(curr)
            curr = node.parent_candidate_id if node is not None else None
        path.reverse()
        return tuple(path)

    def max_depth(self) -> int:
        return max((n.depth for n in self._nodes.values()), default=0)

    def refinement_count(self) -> int:
        return sum(1 for n in self._nodes.values() if n.parent_candidate_id != "XY")

    def to_dict(self) -> dict[str, Any]:
        return {
            "root_state_id": self._root_state_id,
            "node_count": len(self._nodes),
            "refinement_count": self.refinement_count(),
            "max_depth": self.max_depth(),
            "nodes": [self._nodes[cid].to_dict() for cid in self._order],
        }


@dataclass(frozen=True)
class RepairPlanDirective:
    """Controller planning decision passed into the Joint Reconciler for one turn."""

    mode: RepairActionMode
    parent_candidate_id: str  # "XY" or admissible parent candidate ID
    base_ref: str
    objective_summary: str
    duplicate_escape: bool
    sampling_temperature: float
    sampling_seed: int
    rationale: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode.value,
            "parent_candidate_id": self.parent_candidate_id,
            "base_ref": self.base_ref,
            "objective_summary": self.objective_summary,
            "duplicate_escape": self.duplicate_escape,
            "sampling_temperature": self.sampling_temperature,
            "sampling_seed": self.sampling_seed,
            "rationale": self.rationale,
        }


class BoundedRepairPlanner:
    """Selects deterministic repair parent, objective, and duplicate-escape sampling."""

    def __init__(
        self,
        *,
        max_refinements_per_parent: int = 2,
        max_lineage_depth: int = 3,
        duplicate_escape_temperature: float = 0.2,
    ) -> None:
        self._max_refinements_per_parent = max_refinements_per_parent
        self._max_lineage_depth = max_lineage_depth
        self._duplicate_escape_temperature = duplicate_escape_temperature

    def best_correct_expensive_parent(
        self,
        lineage: CandidateLineageGraph,
    ) -> CandidateLineageNode | None:
        """Select lowest-cost functionally correct parent eligible for further refinement."""
        admissible: list[CandidateLineageNode] = []
        for node in lineage.nodes:
            if not (node.dev_correctness_passed and node.protected_preserved):
                continue
            if node.dev_workload_passed:
                continue
            if node.dev_metric_value is None:
                continue
            if node.depth >= self._max_lineage_depth:
                continue
            if len(lineage.children_of(node.candidate_id)) >= self._max_refinements_per_parent:
                continue
            admissible.append(node)
        if not admissible:
            return None
        admissible.sort(key=lambda n: (int(n.dev_metric_value or 10**9), n.depth, n.candidate_id))
        return admissible[0]

    def plan_next(
        self,
        *,
        iteration_index: int,
        base_seed: int | None,
        base_temperature: float,
        xy_ref: str,
        lineage: CandidateLineageGraph,
        allow_performance_refinement: bool,
        consecutive_duplicates: int,
        dev_budget: int,
        consecutive_stagnation: int = 0,
    ) -> RepairPlanDirective:
        """Choose the next bounded repair action deterministically."""
        seed = (base_seed if base_seed is not None else 42) + iteration_index * 17
        parent = (
            self.best_correct_expensive_parent(lineage) if allow_performance_refinement else None
        )
        effective_escape = max(consecutive_duplicates, consecutive_stagnation)

        if parent is not None and consecutive_duplicates == 0 and consecutive_stagnation <= 1:
            is_stag_escape = consecutive_stagnation == 1
            eff_temp = (
                max(float(base_temperature), self._duplicate_escape_temperature)
                if is_stag_escape
                else float(base_temperature)
            )
            eff_seed = seed + 31 if is_stag_escape else seed
            obj_suffix = (
                " Previous attempt stagnated with unchanged code; modify the bottleneck "
                "logic directly instead of echoing existing statements."
                if is_stag_escape
                else ""
            )
            return RepairPlanDirective(
                mode=RepairActionMode.REFINEMENT_OF_CANDIDATE,
                parent_candidate_id=parent.candidate_id,
                base_ref=parent.candidate_id,
                objective_summary=(
                    f"Preserve 100% functional correctness of parent {parent.candidate_id} "
                    f"while reducing attributed cost from {parent.dev_metric_value} "
                    f"to <= {dev_budget}.{obj_suffix}"
                ),
                duplicate_escape=is_stag_escape,
                sampling_temperature=eff_temp,
                sampling_seed=eff_seed,
                rationale=(
                    f"Selected admissible correct-but-expensive parent {parent.candidate_id} "
                    f"(metric={parent.dev_metric_value}, budget={dev_budget}"
                    + (", stagnation-escape=True)." if is_stag_escape else ").")
                ),
            )

        if effective_escape > 0:
            is_stag = consecutive_duplicates == 0
            return RepairPlanDirective(
                mode=RepairActionMode.REPLACEMENT_FROM_XY,
                parent_candidate_id="XY",
                base_ref=xy_ref,
                objective_summary=(
                    "Previous proposal stagnated with unchanged or invalid identical edits; "
                    "synthesize a distinct non-empty modification directly on XY."
                    if is_stag
                    else (
                        "Previous proposal duplicated an existing candidate; synthesize a "
                        "strictly distinct repair mechanism from XY."
                    )
                ),
                duplicate_escape=True,
                sampling_temperature=max(
                    float(base_temperature), self._duplicate_escape_temperature
                ),
                sampling_seed=seed + 31 * effective_escape,
                rationale=(
                    (
                        f"Stagnation-escape triggered after {consecutive_stagnation} "
                        "unchanged/identical invalid attempt(s)"
                        if is_stag
                        else f"Duplicate-escape triggered after {consecutive_duplicates} "
                        "duplicate attempt(s)"
                    )
                    + f" with bounded temperature={self._duplicate_escape_temperature}."
                ),
            )

        return RepairPlanDirective(
            mode=RepairActionMode.NEW_FROM_XY,
            parent_candidate_id="XY",
            base_ref=xy_ref,
            objective_summary=(
                "Synthesize an original candidate patch on XY satisfying all Branch X and Branch Y "
                "correctness requirements"
                + (
                    f" within dev query budget <= {dev_budget}."
                    if allow_performance_refinement
                    else "."
                )
            ),
            duplicate_escape=False,
            sampling_temperature=float(base_temperature),
            sampling_seed=seed,
            rationale="Default bounded proposal anchored to merged revision XY.",
        )
