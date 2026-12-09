"""Restricted, typed 18-tool registry with state and strategy authorization."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from mergeflow.agents.budgets import AgentBudgetTracker
from mergeflow.agents.memory import AgentExperimentalMemory
from mergeflow.agents.models import (
    AgentRole,
    AgentState,
    ToolRequest,
    ToolResult,
)
from mergeflow.agents.prompts import strategy_uses_graph, strategy_uses_joint_feedback
from mergeflow.execution.models import DiagnosticProbeResult, SanitizedTaskExport
from mergeflow.execution.policy import is_forbidden_path
from mergeflow.execution.source_anchors import SourceAnchorTable, build_source_anchor_table
from mergeflow.intelligence.models import ChangeIntelligenceReport
from mergeflow.models import serialize_value

ALLOWED_TOOL_NAMES: tuple[str, ...] = (
    "get_changed_files",
    "read_source",
    "inspect_symbol",
    "inspect_dependencies",
    "inspect_interaction",
    "list_editable_symbols",
    "inspect_source_anchor",
    "read_symbol_source",
    "inspect_current_candidate",
    "inspect_related_symbols",
    "inspect_resource_access",
    "request_diagnostic",
    "propose_patch",
    "run_correctness",
    "measure_queries",
    "read_experiment_history",
    "get_remaining_budget",
    "escalate",
)

_COMMON_PROGRESSIVE_TOOLS = {
    "list_editable_symbols",
    "inspect_source_anchor",
    "read_symbol_source",
    "inspect_current_candidate",
}
_GRAPH_PROGRESSIVE_TOOLS = {"inspect_related_symbols", "inspect_resource_access"}

_TOOLS_ALLOWED_BY_STATE: dict[AgentState, frozenset[str]] = {
    AgentState.CONTEXT_READY: frozenset(
        {
            "get_changed_files",
            "read_source",
            "inspect_symbol",
            "inspect_dependencies",
            "inspect_interaction",
            *_COMMON_PROGRESSIVE_TOOLS,
            *_GRAPH_PROGRESSIVE_TOOLS,
            "read_experiment_history",
            "get_remaining_budget",
            "escalate",
        }
    ),
    AgentState.INVESTIGATING: frozenset(
        {
            "get_changed_files",
            "read_source",
            "inspect_symbol",
            "inspect_dependencies",
            "inspect_interaction",
            *_COMMON_PROGRESSIVE_TOOLS,
            *_GRAPH_PROGRESSIVE_TOOLS,
            "request_diagnostic",
            "read_experiment_history",
            "get_remaining_budget",
            "escalate",
        }
    ),
    AgentState.HYPOTHESIS_FORMED: frozenset(
        {
            "get_changed_files",
            "read_source",
            "inspect_symbol",
            "inspect_dependencies",
            "inspect_interaction",
            *_COMMON_PROGRESSIVE_TOOLS,
            *_GRAPH_PROGRESSIVE_TOOLS,
            "read_experiment_history",
            "get_remaining_budget",
            "escalate",
        }
    ),
    AgentState.PROPOSING_REPAIR: frozenset(
        {
            "get_changed_files",
            "read_source",
            "inspect_symbol",
            "inspect_dependencies",
            "inspect_interaction",
            *_COMMON_PROGRESSIVE_TOOLS,
            *_GRAPH_PROGRESSIVE_TOOLS,
            "propose_patch",
            "read_experiment_history",
            "get_remaining_budget",
            "escalate",
        }
    ),
    AgentState.RUNNING_DEVELOPMENT_EXPERIMENT: frozenset(
        {
            "run_correctness",
            "measure_queries",
            "read_experiment_history",
            "get_remaining_budget",
            "escalate",
        }
    ),
    AgentState.REVIEWING_FEEDBACK: frozenset(
        {
            "get_changed_files",
            "read_source",
            "inspect_symbol",
            "inspect_dependencies",
            "inspect_interaction",
            *_COMMON_PROGRESSIVE_TOOLS,
            *_GRAPH_PROGRESSIVE_TOOLS,
            "request_diagnostic",
            "measure_queries",
            "read_experiment_history",
            "get_remaining_budget",
            "escalate",
        }
    ),
}

_GRAPH_ONLY_TOOLS = frozenset(
    {
        "inspect_symbol",
        "inspect_dependencies",
        "inspect_interaction",
        "inspect_related_symbols",
        "inspect_resource_access",
    }
)


class AgentToolRegistry:
    """Controller-owned restricted tool gateway enforcing scope, path, and budget boundaries."""

    def __init__(
        self,
        *,
        task: SanitizedTaskExport,
        intel_report: ChangeIntelligenceReport | None,
        memory: AgentExperimentalMemory,
        budget_tracker: AgentBudgetTracker,
        diagnostic_executor: Callable[[str], DiagnosticProbeResult] | None = None,
    ) -> None:
        self._task = task
        self._intel = intel_report
        self._memory = memory
        self._budget = budget_tracker
        self._diag_exec = diagnostic_executor
        self._rejected_log: list[dict[str, Any]] = []
        self._sequential_correctness_passed = False
        self._active_parent_id = "XY"
        self._active_files: dict[str, str] = dict(task.combined_files)
        self._active_anchor_table: SourceAnchorTable = build_source_anchor_table(
            files_by_path=self._active_files,
            parent_ref="XY",
            allowed_paths=task.allowed_patch_paths,
        )
        self._active_dev_summary: dict[str, Any] = {
            "active_candidate_id": "XY",
            "modified_paths": [],
        }

    @property
    def rejected_requests(self) -> tuple[dict[str, Any], ...]:
        return tuple(self._rejected_log)

    def mark_functional_correctness_observed(self, passed: bool) -> None:
        if passed:
            self._sequential_correctness_passed = True

    def set_active_candidate_state(
        self,
        *,
        candidate_id: str,
        files: Mapping[str, str],
        anchor_table: SourceAnchorTable | None = None,
        dev_summary: Mapping[str, Any] | None = None,
    ) -> None:
        """Bind progressive retrieval tools to either XY or an admissible parent candidate."""
        self._active_parent_id = candidate_id
        self._active_files = dict(files)
        self._active_anchor_table = anchor_table or build_source_anchor_table(
            files_by_path=self._active_files,
            parent_ref=candidate_id,
            allowed_paths=self._task.allowed_patch_paths,
        )
        self._active_dev_summary = (
            dict(dev_summary)
            if dev_summary
            else {
                "active_candidate_id": candidate_id,
                "modified_paths": [],
            }
        )

    def list_permitted_tools(self, state: AgentState) -> tuple[str, ...]:
        state_tools = _TOOLS_ALLOWED_BY_STATE.get(state, frozenset())
        use_graph = strategy_uses_graph(self._memory.strategy_name)
        joint_fb = strategy_uses_joint_feedback(self._memory.strategy_name)
        permitted = []
        for name in ALLOWED_TOOL_NAMES:
            if name not in state_tools:
                continue
            if name in _GRAPH_ONLY_TOOLS and not use_graph:
                continue
            if (
                name == "measure_queries"
                and not joint_fb
                and not self._sequential_correctness_passed
            ):
                continue
            permitted.append(name)
        return tuple(permitted)

    def _reject(self, req: ToolRequest, reason: str) -> ToolResult:
        self._rejected_log.append(
            {
                "tool_name": req.tool_name,
                "role": req.role.value,
                "state": req.requested_in_state.value,
                "arguments": dict(req.arguments),
                "reason": reason,
            }
        )
        return ToolResult(
            tool_name=req.tool_name, allowed=False, payload={}, rejected_reason=reason
        )

    def execute(self, req: ToolRequest) -> ToolResult:
        """Validate permissions, arguments, and budget limits before executing one tool."""
        if req.tool_name not in ALLOWED_TOOL_NAMES:
            return self._reject(req, f"unauthorized_or_unknown_tool:{req.tool_name}")

        state_tools = _TOOLS_ALLOWED_BY_STATE.get(req.requested_in_state, frozenset())
        if req.tool_name not in state_tools:
            return self._reject(
                req,
                f"tool_disallowed_in_state:{req.tool_name}@{req.requested_in_state.value}",
            )

        if req.tool_name in _GRAPH_ONLY_TOOLS and not strategy_uses_graph(
            self._memory.strategy_name
        ):
            return self._reject(req, f"graph_tool_unavailable_in_diff_strategy:{req.tool_name}")

        if (
            req.tool_name == "measure_queries"
            and not strategy_uses_joint_feedback(self._memory.strategy_name)
            and not self._sequential_correctness_passed
        ):
            return self._reject(req, "sequential_stage1_blocks_measure_queries_before_correct")

        if not isinstance(req.arguments, dict):
            return self._reject(req, "invalid_arguments_not_object")

        if set(req.arguments) & {"max_candidates", "max_total_units", "max_model_calls"}:
            return self._reject(req, "budget_modification_prohibited")

        ok_budget, b_reason = self._budget.can_consume_tool_call()
        if not ok_budget:
            return self._reject(req, b_reason)
        self._budget.record_tool_call()

        if req.tool_name == "get_changed_files":
            paths = sorted(set(self._task.base_files) | set(self._task.combined_files))
            return ToolResult(
                tool_name=req.tool_name,
                allowed=True,
                payload={
                    "changed_files": paths,
                    "allowed_patch_paths": list(self._task.allowed_patch_paths),
                },
            )

        if req.tool_name == "read_source":
            rel_path = str(req.arguments.get("path", "")).strip()
            revision = str(req.arguments.get("revision", "XY")).strip().upper()
            if not rel_path or is_forbidden_path(rel_path):
                return self._reject(req, f"forbidden_or_invalid_source_path:{rel_path}")
            rev_map = {
                "B": self._task.base_files,
                "X": self._task.branch_x_files,
                "Y": self._task.branch_y_files,
                "XY": self._task.combined_files,
            }.get(revision)
            if rev_map is None:
                return self._reject(req, f"invalid_revision:{revision}")
            if rel_path not in rev_map:
                return self._reject(req, f"path_outside_authorized_task_export:{rel_path}")
            lines = rev_map[rel_path].splitlines()
            start = max(1, int(req.arguments.get("start_line", 1)))
            end = min(len(lines), int(req.arguments.get("end_line", start + 119)))
            excerpt = "\n".join(lines[start - 1 : end])
            return ToolResult(
                tool_name=req.tool_name,
                allowed=True,
                payload={
                    "trust_level": "UNTRUSTED_REPOSITORY_SOURCE_DATA",
                    "revision": revision,
                    "path": rel_path,
                    "start_line": start,
                    "end_line": end,
                    "content": excerpt,
                },
            )

        if req.tool_name == "inspect_symbol":
            assert self._intel is not None
            sym = str(req.arguments.get("symbol", "")).strip()
            matches = [
                serialize_value(sc)
                for sc in (*self._intel.symbol_changes_x, *self._intel.symbol_changes_y)
                if not sym or sym in sc.qualified_name
            ][:8]
            return ToolResult(tool_name=req.tool_name, allowed=True, payload={"symbols": matches})

        if req.tool_name == "inspect_dependencies":
            assert self._intel is not None
            ctx_edges = serialize_value(self._intel.investigation_context.important_edges)[:12]
            return ToolResult(tool_name=req.tool_name, allowed=True, payload={"edges": ctx_edges})

        if req.tool_name == "inspect_interaction":
            assert self._intel is not None
            iid = str(req.arguments.get("interaction_id", "")).strip()
            items = serialize_value(self._intel.investigation_context.ranked_interactions)
            if iid:
                items = [x for x in items if x.get("interaction_id") == iid]
            return ToolResult(
                tool_name=req.tool_name, allowed=True, payload={"interactions": items[:4]}
            )

        if req.tool_name == "request_diagnostic":
            probe_id = str(req.arguments.get("probe_id", "")).strip()
            valid_ids = {d.probe_id for d in self._task.available_diagnostics}
            if probe_id not in valid_ids:
                return self._reject(req, f"unapproved_diagnostic_probe:{probe_id}")
            ok_diag, d_reason = self._budget.can_consume_diagnostic()
            if not ok_diag:
                return self._reject(req, d_reason)
            if self._diag_exec is None:
                return self._reject(req, "diagnostic_executor_not_bound")
            self._budget.record_diagnostic_run()
            res = self._diag_exec(probe_id)
            return ToolResult(
                tool_name=req.tool_name,
                allowed=True,
                payload={"diagnostic": serialize_value(res)},
            )

        if req.tool_name == "list_editable_symbols":
            path_filter = str(req.arguments.get("path", "")).strip()
            if path_filter and is_forbidden_path(path_filter):
                return self._reject(req, f"forbidden_or_invalid_source_path:{path_filter}")
            symbols = [
                {
                    "anchor_id": a.anchor_id,
                    "path": a.path,
                    "symbol": a.symbol,
                    "scope_kind": a.scope_kind,
                    "recommended_operation": a.operation_hint,
                    "line_start": a.line_start,
                    "line_end": a.line_end,
                    "expected_source_sha256": a.source_sha256,
                    "signature_line": a.signature_line,
                }
                for a in self._active_anchor_table.symbol_anchors()
                if not path_filter or a.path == path_filter
            ][:40]
            return ToolResult(
                tool_name=req.tool_name,
                allowed=True,
                payload={
                    "active_candidate_id": self._active_parent_id,
                    "symbols": symbols,
                },
            )

        if req.tool_name == "inspect_source_anchor":
            aid = str(req.arguments.get("anchor_id", "")).strip()
            anc = self._active_anchor_table.get(aid)
            if anc is None:
                return self._reject(req, f"unknown_source_anchor:{aid}")
            if is_forbidden_path(anc.path) or anc.path not in self._task.allowed_patch_paths:
                return self._reject(req, f"path_outside_allowed_patch_paths:{anc.path}")
            payload = anc.to_model_dict(include_source=True)
            payload["expected_source_sha256"] = payload.pop("source_sha256")
            payload["trust_level"] = "UNTRUSTED_REPOSITORY_SOURCE_DATA"
            return ToolResult(tool_name=req.tool_name, allowed=True, payload=payload)

        if req.tool_name == "read_symbol_source":
            sym = str(req.arguments.get("symbol", "")).strip()
            if not sym:
                return self._reject(req, "missing_symbol_argument")
            matched = [
                a
                for a in self._active_anchor_table.symbol_anchors()
                if a.symbol == sym or a.symbol.endswith(f".{sym}") or a.short_name == sym
            ]
            if not matched:
                return self._reject(req, f"unknown_symbol:{sym}")
            anc = matched[0]
            return ToolResult(
                tool_name=req.tool_name,
                allowed=True,
                payload={
                    "trust_level": "UNTRUSTED_REPOSITORY_SOURCE_DATA",
                    "active_candidate_id": self._active_parent_id,
                    "anchor_id": anc.anchor_id,
                    "path": anc.path,
                    "symbol": anc.symbol,
                    "line_start": anc.line_start,
                    "line_end": anc.line_end,
                    "expected_source_sha256": anc.source_sha256,
                    "source_text": anc.source_excerpt[:4000],
                },
            )

        if req.tool_name == "inspect_current_candidate":
            allow_perf = (
                strategy_uses_joint_feedback(self._memory.strategy_name)
                or self._sequential_correctness_passed
            )
            summary = dict(self._active_dev_summary)
            if not allow_perf:
                for pkey in (
                    "measured_query_cost",
                    "dev_query_budget",
                    "delta_from_budget",
                    "performance_feedback",
                    "resource_attribution",
                ):
                    summary.pop(pkey, None)
                summary["performance_withheld_stage_1"] = True
            return ToolResult(
                tool_name=req.tool_name,
                allowed=True,
                payload={
                    "active_candidate_id": self._active_parent_id,
                    "editable_paths": list(self._task.allowed_patch_paths),
                    "summary": summary,
                },
            )

        if req.tool_name == "inspect_related_symbols":
            assert self._intel is not None
            sym = str(req.arguments.get("symbol", "")).strip()
            edges = serialize_value(self._intel.investigation_context.important_edges)
            if sym:
                edges = [
                    e
                    for e in edges
                    if sym in str(e.get("source", "")) or sym in str(e.get("target", ""))
                ]
            return ToolResult(
                tool_name=req.tool_name,
                allowed=True,
                payload={"related_edges": edges[:12]},
            )

        if req.tool_name == "inspect_resource_access":
            assert self._intel is not None
            res_q = str(req.arguments.get("resource", "")).strip()
            shared = list(serialize_value(self._intel.investigation_context.shared_resources))
            if res_q:
                shared = [r for r in shared if res_q in str(r)]
            return ToolResult(
                tool_name=req.tool_name,
                allowed=True,
                payload={"shared_resources": shared[:16]},
            )

        if req.tool_name == "read_experiment_history":
            return ToolResult(
                tool_name=req.tool_name,
                allowed=True,
                payload=self._memory.build_bounded_summary(),
            )

        if req.tool_name == "get_remaining_budget":
            return ToolResult(
                tool_name=req.tool_name,
                allowed=True,
                payload={"remaining": self._budget.remaining_dict()},
            )

        if req.tool_name == "escalate":
            return ToolResult(
                tool_name=req.tool_name,
                allowed=True,
                payload={
                    "escalate_reason": str(req.arguments.get("reason", "explicit_escalation"))
                },
            )

        # propose_patch / run_correctness / measure_queries are controller-mediated actions.
        return ToolResult(tool_name=req.tool_name, allowed=True, payload={"delegated": True})


def make_tool_request(
    tool_name: str,
    arguments: dict[str, Any] | None,
    *,
    state: AgentState,
    role: AgentRole,
) -> ToolRequest:
    """Helper constructing an explicit ToolRequest record."""
    return ToolRequest(
        tool_name=tool_name,
        arguments=dict(arguments or {}),
        requested_in_state=state,
        role=role,
    )
