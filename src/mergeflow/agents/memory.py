"""Scoped, append-only experimental run memory and candidate deduplication."""

from __future__ import annotations

import copy
import json
from typing import Any

from mergeflow.agents.diversity import RepairMechanismRecord
from mergeflow.agents.models import (
    AgentMemoryEntry,
    CandidateExperiment,
    CandidateProposal,
    HypothesisRecord,
    StrategyName,
)
from mergeflow.execution.models import DiagnosticProbeResult
from mergeflow.models import serialize_value


class AgentExperimentalMemory:
    """Structured run memory isolated strictly by ``(scenario_id, strategy_name, run_id)``."""

    def __init__(
        self,
        *,
        run_id: str,
        scenario_id: str,
        strategy_name: StrategyName,
    ) -> None:
        self._run_id = run_id
        self._scenario_id = scenario_id
        self._strategy_name = strategy_name
        self._entries: list[AgentMemoryEntry] = []
        self._hypotheses: dict[str, HypothesisRecord] = {}
        self._proposals: list[CandidateProposal] = []
        self._experiments: list[CandidateExperiment] = []
        self._probes: list[DiagnosticProbeResult] = []
        self._seen_patch_hashes: set[str] = set()
        self._seen_content_hashes: set[str] = set()
        self._mechanism_records: list[RepairMechanismRecord] = []
        self._tool_actions: list[dict[str, Any]] = []
        self._model_requests: list[dict[str, Any]] = []
        self._model_responses: list[dict[str, Any]] = []

    @property
    def run_id(self) -> str:
        return self._run_id

    @property
    def scenario_id(self) -> str:
        return self._scenario_id

    @property
    def strategy_name(self) -> StrategyName:
        return self._strategy_name

    @property
    def entries_count(self) -> int:
        return len(self._entries)

    @property
    def seen_patch_hashes(self) -> frozenset[str]:
        return frozenset(self._seen_patch_hashes)

    @property
    def seen_content_hashes(self) -> frozenset[str]:
        return frozenset(self._seen_content_hashes)

    def _append_entry(self, category: str, summary: str, payload: dict[str, Any]) -> None:
        eid = f"MEM-{len(self._entries) + 1:04d}"
        self._entries.append(
            AgentMemoryEntry(
                entry_id=eid,
                run_id=self._run_id,
                scenario_id=self._scenario_id,
                strategy_name=self._strategy_name,
                category=category,
                summary=summary,
                payload=copy.deepcopy(payload),
            )
        )

    def record_hypothesis(self, hypothesis: HypothesisRecord) -> None:
        self._hypotheses[hypothesis.hypothesis_id] = hypothesis
        self._append_entry(
            "hypothesis",
            f"{hypothesis.hypothesis_id}: {hypothesis.evidence_state.value}",
            serialize_value(hypothesis),
        )

    def record_probe(self, probe: DiagnosticProbeResult) -> None:
        self._probes.append(probe)
        self._append_entry(
            "diagnostic_probe",
            f"{probe.probe_id}: supports={probe.supports_hypothesis}",
            serialize_value(probe),
        )

    def record_proposal(self, proposal: CandidateProposal) -> None:
        self._proposals.append(proposal)
        self._seen_patch_hashes.add(proposal.patch_hash)
        self._append_entry(
            "candidate_proposal",
            f"{proposal.candidate_id}: valid={proposal.validation_result.valid}",
            {
                "candidate_id": proposal.candidate_id,
                "parent_candidate_id": proposal.parent_candidate_id,
                "patch_hash": proposal.patch_hash,
                "modified_paths": list(proposal.modified_paths),
                "repair_hypothesis": proposal.repair_hypothesis,
            },
        )

    def record_mechanism(self, record: RepairMechanismRecord) -> None:
        self._mechanism_records.append(record)

    def mechanism_records(self) -> tuple[RepairMechanismRecord, ...]:
        return tuple(self._mechanism_records)

    def is_duplicate_patch(self, patch_hash: str) -> bool:
        return patch_hash in self._seen_patch_hashes

    def is_duplicate_content(self, content_hash: str | None) -> bool:
        if not content_hash:
            return False
        return content_hash in self._seen_content_hashes

    def record_experiment(self, exp: CandidateExperiment) -> None:
        self._experiments.append(exp)
        self._seen_patch_hashes.add(exp.patch_hash)
        if exp.content_hash:
            self._seen_content_hashes.add(exp.content_hash)
        q_val = (
            exp.workload.measurement.primary_cost
            if exp.workload is not None and exp.workload.measurement is not None
            else None
        )
        passed = exp.correctness.all_required_passed if exp.correctness is not None else None
        self._append_entry(
            "candidate_experiment",
            (
                f"{exp.candidate_id}: valid={exp.validation_passed}, "
                f"correct={passed}, q={q_val}, reason={exp.rejected_reason}"
            ),
            {
                "candidate_id": exp.candidate_id,
                "patch_hash": exp.patch_hash,
                "content_hash": exp.content_hash,
                "validation_passed": exp.validation_passed,
                "correctness_passed": passed,
                "failed_tests": list(exp.correctness.failed_tests) if exp.correctness else [],
                "measured_query_cost": q_val,
                "rejected_reason": exp.rejected_reason,
                "diagnostics": list(exp.diagnostics[:3]),
                "repair_hypothesis": exp.proposed_hypothesis,
            },
        )

    def record_tool_action(self, action_payload: dict[str, Any]) -> None:
        self._tool_actions.append(copy.deepcopy(action_payload))

    def record_model_call(self, req_summary: dict[str, Any], resp_summary: dict[str, Any]) -> None:
        self._model_requests.append(copy.deepcopy(req_summary))
        self._model_responses.append(copy.deepcopy(resp_summary))

    def hypotheses(self) -> tuple[HypothesisRecord, ...]:
        return tuple(self._hypotheses.values())

    def experiments(self) -> tuple[CandidateExperiment, ...]:
        return tuple(self._experiments)

    def entries(self) -> tuple[AgentMemoryEntry, ...]:
        return tuple(self._entries)

    def model_requests_summary(self) -> tuple[dict[str, Any], ...]:
        return tuple(copy.deepcopy(x) for x in self._model_requests)

    def model_responses_summary(self) -> tuple[dict[str, Any], ...]:
        return tuple(copy.deepcopy(x) for x in self._model_responses)

    def build_bounded_summary(
        self,
        *,
        max_entries: int = 8,
        max_chars: int = 4000,
    ) -> dict[str, Any]:
        """Return bounded, immutable history digest with explicit truncation disclosure."""
        serialized = [serialize_value(e) for e in self._entries]
        total = len(serialized)
        kept = list(serialized[-max_entries:]) if max_entries > 0 else []
        omitted = total - len(kept)

        while kept and len(json.dumps(kept, ensure_ascii=True)) > max_chars:
            kept.pop(0)
            omitted += 1

        return {
            "scope": {
                "run_id": self._run_id,
                "scenario_id": self._scenario_id,
                "strategy_name": self._strategy_name.value,
            },
            "total_entries": total,
            "returned_entries": len(kept),
            "omitted_entries": omitted,
            "truncated": omitted > 0,
            "entries": kept,
        }

    def history_for_model(
        self,
        *,
        max_entries: int = 6,
        allow_performance: bool = True,
    ) -> tuple[dict[str, Any], ...]:
        """Return clean list of recent observations formatted cleanly for ModelRequest."""
        summary = self.build_bounded_summary(max_entries=max_entries, max_chars=3200)
        if allow_performance:
            return tuple(summary["entries"])
        redacted: list[dict[str, Any]] = []
        for entry in summary["entries"]:
            copied = copy.deepcopy(entry)
            if copied.get("category") == "candidate_experiment":
                pay = copied.get("payload", {})
                if isinstance(pay, dict):
                    pay["measured_query_cost"] = None
                    pay.pop("resource_attribution", None)
                    pay.pop("performance_feedback", None)
                # Strip q=<n> from human-readable summary string in Stage 1
                raw_sum = str(copied.get("summary", ""))
                if ", q=" in raw_sum:
                    left, _, right = raw_sum.partition(", q=")
                    _, _, tail = right.partition(", ")
                    copied["summary"] = f"{left}, {tail}" if tail else left
            redacted.append(copied)
        return tuple(redacted)
