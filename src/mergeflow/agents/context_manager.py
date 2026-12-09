"""Prioritized context budget manager and anchor-indexed source renderer for CP5 agents."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from mergeflow.agents.models import InvestigationSummary, StrategyName
from mergeflow.agents.prompts import strategy_uses_graph
from mergeflow.execution.models import SanitizedTaskExport
from mergeflow.execution.source_anchors import SourceAnchor, SourceAnchorTable
from mergeflow.intelligence.models import ChangeIntelligenceReport
from mergeflow.models import serialize_value
from mergeflow.repository.workspace import compute_unified_diff

DEFAULT_RETRIEVAL_HINT = (
    "Large files or secondary details may be abbreviated to stay within context budget. "
    "Use read-only retrieval tools (list_editable_symbols, inspect_source_anchor, "
    "read_symbol_source, inspect_current_candidate) to inspect exact code before editing."
)


@dataclass(frozen=True)
class ContextBudgetSpec:
    """Explicit character-budget limits enforcing bounded, fair prompt assembly."""

    max_prompt_chars: int = 12000
    max_source_chars: int = 4800
    max_anchor_catalog_chars: int = 1800
    max_diff_chars: int = 1800
    max_graph_chars: int = 1600
    max_history_chars: int = 1400
    max_perf_chars: int = 1200
    max_diagnostics_chars: int = 900
    max_statement_anchors_in_prompt: int = 8


@dataclass(frozen=True)
class ContextAllocationReport:
    """Audit record documenting context allocation, deduplication, and truncations."""

    total_chars: int
    budget_chars: int
    section_chars: Mapping[str, int]
    included_sections: tuple[str, ...]
    truncated_sections: tuple[str, ...]
    omitted_sections: tuple[str, ...]
    deduplicated_items: int
    retrieval_hint: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_chars": self.total_chars,
            "budget_chars": self.budget_chars,
            "section_chars": dict(self.section_chars),
            "included_sections": list(self.included_sections),
            "truncated_sections": list(self.truncated_sections),
            "omitted_sections": list(self.omitted_sections),
            "deduplicated_items": self.deduplicated_items,
            "retrieval_hint": self.retrieval_hint,
        }


def _truncate_text(text: str, max_chars: int) -> tuple[str, bool]:
    if max_chars <= 0:
        return "", bool(text)
    if len(text) <= max_chars:
        return text, False
    marker = "\n... [truncated; use retrieval tools for full details]"
    keep = max(0, max_chars - len(marker))
    return text[:keep] + marker, True


def _json_len(value: Any) -> int:
    return len(json.dumps(serialize_value(value), ensure_ascii=True, separators=(",", ":")))


def render_anchor_indexed_source(
    source_files: Mapping[str, str],
    anchor_table: SourceAnchorTable,
    *,
    allowed_paths: tuple[str, ...] | None = None,
    include_statements: bool = False,
    max_chars: int = 4500,
    max_statement_anchors: int = 8,
) -> tuple[dict[str, str], list[dict[str, Any]], bool]:
    """Render compact source files with 12-char callable anchors and callable-first catalog."""
    target_paths = (
        sorted(p for p in source_files if p in set(allowed_paths))
        if allowed_paths is not None
        else sorted(source_files)
    )
    rendered_files: dict[str, str] = {}
    callable_catalog: list[dict[str, Any]] = []
    stmt_catalog: list[dict[str, Any]] = []
    truncated = False
    remaining = max_chars

    for path in target_paths:
        text = source_files[path]
        file_anchors = anchor_table.by_path(path)
        by_start_line: dict[int, list[SourceAnchor]] = {}
        for anc in file_anchors:
            sha12 = anc.source_sha256[:12]
            entry = {
                "anchor_id": anc.anchor_id,
                "path": anc.path,
                "symbol": anc.symbol,
                "recommended_operation": anc.operation_hint,
                "lines": f"{anc.line_start}-{anc.line_end}",
                "expected_source_sha256": sha12,
            }
            if anc.scope_kind in {"function", "method"}:
                by_start_line.setdefault(anc.line_start, []).append(anc)
                callable_catalog.append(entry)
            elif include_statements and len(stmt_catalog) < max_statement_anchors:
                stmt_catalog.append(entry)

        lines_out: list[str] = []
        for lno, raw_line in enumerate(text.splitlines(), start=1):
            for anc in by_start_line.get(lno, ()):
                lines_out.append(
                    f"# @ANCHOR id={anc.anchor_id} op={anc.operation_hint} "
                    f"sha={anc.source_sha256[:12]} L{anc.line_start}-{anc.line_end}"
                )
            lines_out.append(f"{lno:03d}: {raw_line}")

        joined = "\n".join(lines_out)
        if remaining <= 120:
            rendered_files[path] = "... [omitted due to source budget; call read_symbol_source]"
            truncated = True
            continue
        clipped, was_clipped = _truncate_text(joined, remaining)
        if was_clipped:
            truncated = True
        rendered_files[path] = clipped
        remaining = max(0, remaining - len(clipped))

    catalog = callable_catalog + stmt_catalog
    return rendered_files, catalog, truncated


def _sanitize_graph_context(
    intel_report: ChangeIntelligenceReport,
    *,
    max_chars: int,
) -> tuple[dict[str, Any], dict[str, Any] | None, int, bool]:
    ctx_dict = serialize_value(intel_report.investigation_context)
    dedup_count = 0

    cleaned_symbols = []
    for sym in ctx_dict.get("selected_symbols", []):
        if isinstance(sym, dict):
            reduced = {
                k: sym[k]
                for k in ("symbol", "qualified_name", "path", "kind", "branch_roles")
                if k in sym
            }
            if not reduced:
                reduced = {
                    k: v
                    for k, v in sym.items()
                    if k not in {"source_snippet", "source_text", "body", "raw_source"}
                }
            if len(reduced) < len(sym):
                dedup_count += 1
            cleaned_symbols.append(reduced)

    interactions: list[dict[str, Any]] = []
    for raw_i in list(ctx_dict.get("ranked_interactions", []))[:3]:
        if not isinstance(raw_i, dict):
            continue
        compact_i = {
            k: raw_i[k]
            for k in (
                "interaction_id",
                "category",
                "score",
                "branch_x_symbol",
                "branch_y_symbol",
                "shared_resource",
                "hypothesis_summary",
            )
            if k in raw_i
        }
        if "hypothesis_summary" in compact_i and isinstance(compact_i["hypothesis_summary"], str):
            compact_i["hypothesis_summary"] = compact_i["hypothesis_summary"][:180]
        interactions.append(compact_i or raw_i)

    edges = [
        {k: e[k] for k in ("source", "target", "kind") if k in e} if isinstance(e, dict) else e
        for e in list(ctx_dict.get("important_edges", []))[:8]
    ]
    payload: dict[str, Any] = {
        "schema_version": ctx_dict.get("schema_version"),
        "shared_resources": list(ctx_dict.get("shared_resources", []))[:8],
        "ranked_interactions": interactions,
        "important_edges": edges,
        "selected_symbols": cleaned_symbols[:8],
    }
    truncated = False
    while _json_len(payload) > max_chars and (
        payload["important_edges"]
        or payload["selected_symbols"]
        or len(payload["shared_resources"]) > 2
        or len(payload["ranked_interactions"]) > 1
    ):
        truncated = True
        if payload["important_edges"]:
            payload["important_edges"] = payload["important_edges"][:-2]
        elif payload["selected_symbols"]:
            payload["selected_symbols"] = payload["selected_symbols"][:-2]
        elif len(payload["shared_resources"]) > 2:
            payload["shared_resources"] = payload["shared_resources"][:-2]
        elif len(payload["ranked_interactions"]) > 1:
            payload["ranked_interactions"] = payload["ranked_interactions"][:-1]

    top_interaction = interactions[0] if interactions else None
    return payload, top_interaction, dedup_count, truncated


def _redact_perf_fields(val: Any) -> Any:
    perf_tokens = ("q_", "cost", "budget", "contrast", "excess", "query", "workload")
    if isinstance(val, dict):
        return {
            str(k): _redact_perf_fields(v)
            for k, v in val.items()
            if not any(tok in str(k).lower() for tok in perf_tokens)
        }
    if isinstance(val, list):
        return [_redact_perf_fields(item) for item in val]
    return val


def assemble_prioritized_context(
    *,
    task: SanitizedTaskExport,
    strategy_name: StrategyName,
    intel_report: ChangeIntelligenceReport | None,
    anchor_table: SourceAnchorTable,
    active_source_files: Mapping[str, str],
    parent_ref: str,
    parent_candidate_id: str | None = None,
    investigation_summary: InvestigationSummary | None = None,
    performance_feedback: Mapping[str, Any] | None = None,
    failed_mechanisms_summary: str = "",
    repair_directive: Mapping[str, Any] | None = None,
    budget_spec: ContextBudgetSpec | None = None,
    allow_performance: bool = True,
    prompt_version: str = "cp5-prompts-v1.2.0",
) -> tuple[dict[str, Any], ContextAllocationReport]:
    """Assemble deduplicated, budget-bounded, strategy-fair model context."""
    budget = budget_spec or ContextBudgetSpec()
    truncated_sections: list[str] = []
    omitted_sections: list[str] = []
    dedup_items = 0

    rendered_sources, anchor_catalog, src_trunc = render_anchor_indexed_source(
        active_source_files,
        anchor_table,
        allowed_paths=task.allowed_patch_paths,
        include_statements=False,
        max_chars=budget.max_source_chars,
        max_statement_anchors=budget.max_statement_anchors_in_prompt,
    )
    if src_trunc:
        truncated_sections.append("anchor_indexed_sources")

    while anchor_catalog and _json_len(anchor_catalog) > budget.max_anchor_catalog_chars:
        anchor_catalog.pop()
        if "anchor_catalog" not in truncated_sections:
            truncated_sections.append("anchor_catalog")

    raw_bx = compute_unified_diff(task.base_files, task.branch_x_files)
    raw_by = compute_unified_diff(task.base_files, task.branch_y_files)
    half_diff = max(400, budget.max_diff_chars // 2)
    diff_bx, bx_trunc = _truncate_text(raw_bx, half_diff)
    diff_by, by_trunc = _truncate_text(raw_by, half_diff)
    if bx_trunc or by_trunc:
        truncated_sections.append("branch_diffs")

    # Also keep raw active sources for backward-compatible inspection when small enough,
    # avoiding sending duplicate copies if already rendered in anchor_indexed_sources.
    dedup_items += len(rendered_sources)

    use_graph = strategy_uses_graph(strategy_name)
    intel_payload: dict[str, Any] | None = None
    top_interaction: dict[str, Any] | None = None
    if use_graph and intel_report is not None:
        intel_payload, top_interaction, g_dedup, g_trunc = _sanitize_graph_context(
            intel_report,
            max_chars=budget.max_graph_chars,
        )
        dedup_items += g_dedup
        if g_trunc:
            truncated_sections.append("change_intelligence_context")
    else:
        omitted_sections.append("change_intelligence_context")

    perf_payload: dict[str, Any] | None = None
    if allow_performance and performance_feedback is not None:
        perf_payload = dict(serialize_value(performance_feedback))
        if _json_len(perf_payload) > budget.max_perf_chars:
            perf_payload["step_breakdown"] = list(perf_payload.get("step_breakdown", []))[:4]
            perf_payload["top_sql_patterns"] = list(perf_payload.get("top_sql_patterns", []))[:4]
            truncated_sections.append("performance_feedback")
    else:
        omitted_sections.append("performance_feedback")

    hist_summary, hist_trunc = _truncate_text(failed_mechanisms_summary, budget.max_history_chars)
    if hist_trunc:
        truncated_sections.append("failed_mechanisms_summary")
    if not hist_summary:
        omitted_sections.append("failed_mechanisms_summary")

    inv_payload: dict[str, Any] | None = None
    if investigation_summary is not None:
        inv_raw = serialize_value(investigation_summary)
        if isinstance(inv_raw, dict):
            inv_payload = {
                "summary_text": inv_raw.get("summary_text", ""),
                "observed_facts": list(inv_raw.get("observed_facts", []))[:6],
                "static_inferences": list(inv_raw.get("static_inferences", []))[:6],
                "runtime_observations": list(inv_raw.get("runtime_observations", []))[:6],
                "unresolved_questions": list(inv_raw.get("unresolved_questions", []))[:4],
            }
            if _json_len(inv_payload) > budget.max_diagnostics_chars:
                inv_payload["runtime_observations"] = inv_payload["runtime_observations"][:2]
                inv_payload["static_inferences"] = inv_payload["static_inferences"][:2]
                truncated_sections.append("investigation_summary")

    four_rev = (
        dict(task.four_revision_dev_summary)
        if allow_performance
        else dict(_redact_perf_fields(dict(task.four_revision_dev_summary)))
    )

    ctx: dict[str, Any] = {
        "prompt_version": prompt_version,
        "scenario_id": task.scenario_id,
        "title": task.title,
        "strategy_name": strategy_name.value,
        "parent_ref": parent_ref,
        "active_parent_candidate_id": parent_candidate_id or "XY",
        "revisions": dict(task.revisions),
        "allowed_patch_paths": list(task.allowed_patch_paths),
        "untrusted_source_notice": "UNTRUSTED_REPOSITORY_SOURCE_DATA",
        "anchor_indexed_sources": rendered_sources,
        "anchor_catalog": anchor_catalog,
        "branch_x_diff": diff_bx,
        "branch_y_diff": diff_by,
        "dev_requirements": [
            {
                "test_id": chk.test_id,
                "description": chk.description,
                "protected": chk.protected,
            }
            for chk in task.dev_checks
        ],
        "required_dev_checks": list(task.required_combined_checks),
        "dev_workload": (
            {
                "workload_id": task.dev_workload_id,
                "metric_type": task.dev_workload_metric.value,
                "description": task.dev_workload_description,
                "dev_query_budget": task.dev_query_budget,
            }
            if allow_performance
            else {
                "metric_type": task.dev_workload_metric.value,
                "note": (
                    "Stage 1 correctness phase active; "
                    "dev workload cost withheld until correctness passes."
                ),
            }
        ),
        "available_diagnostic_ids": [d.probe_id for d in task.available_diagnostics],
        "four_revision_dev_summary": four_rev,
        "change_intelligence_context": intel_payload,
        "top_interaction": top_interaction,
        "repair_directive": dict(repair_directive) if repair_directive else None,
        "performance_feedback": perf_payload,
        "failed_mechanisms_summary": hist_summary or None,
        "investigation_summary": inv_payload,
    }

    # Global ceiling enforcement (preserve anchor_catalog & active sources ahead of extras)
    ceiling = max(1200, budget.max_prompt_chars - 300)
    trim_order = [
        "top_interaction",
        "investigation_summary",
        "failed_mechanisms_summary",
        "branch_y_diff",
        "branch_x_diff",
        "change_intelligence_context",
        "four_revision_dev_summary",
        "dev_requirements",
        "anchor_indexed_sources",
        "anchor_catalog",
    ]
    while _json_len(ctx) > ceiling and trim_order:
        key = trim_order[0]
        val = ctx.get(key)
        if val is None or val == "" or val == [] or val == {}:
            trim_order.pop(0)
            continue
        if key == "anchor_catalog" and isinstance(val, list) and len(val) > 2:
            val.pop()
            if key not in truncated_sections:
                truncated_sections.append(key)
            continue
        if key == "anchor_indexed_sources" and isinstance(val, dict):
            longest_p = max(val, key=lambda p: len(val[p])) if val else None
            if longest_p and len(val[longest_p]) > 350:
                val[longest_p], _ = _truncate_text(
                    val[longest_p], max(200, len(val[longest_p]) // 2)
                )
                if key not in truncated_sections:
                    truncated_sections.append(key)
                continue
        if isinstance(val, str) and len(val) > 350:
            ctx[key], _ = _truncate_text(val, len(val) // 2)
            if key not in truncated_sections:
                truncated_sections.append(key)
            continue
        if isinstance(val, list) and len(val) > 1:
            val.pop()
            if key not in truncated_sections:
                truncated_sections.append(key)
            continue
        ctx[key] = None
        if key not in omitted_sections:
            omitted_sections.append(key)
        trim_order.pop(0)

    section_chars = {k: _json_len(v) for k, v in ctx.items() if v is not None}
    total_chars = _json_len(ctx)
    included = tuple(k for k, v in ctx.items() if v is not None)
    hint = DEFAULT_RETRIEVAL_HINT if (truncated_sections or len(omitted_sections) > 2) else ""
    ctx["retrieval_hint"] = hint

    report = ContextAllocationReport(
        total_chars=_json_len(ctx),
        budget_chars=budget.max_prompt_chars,
        section_chars=section_chars,
        included_sections=included,
        truncated_sections=tuple(dict.fromkeys(truncated_sections)),
        omitted_sections=tuple(dict.fromkeys(omitted_sections)),
        deduplicated_items=dedup_items,
        retrieval_hint=hint
        or f"Fits within budget ({total_chars}/{budget.max_prompt_chars} chars).",
    )
    return ctx, report
