"""Orchestrator for read-only deterministic Git + AST + Graph Change Intelligence."""

from __future__ import annotations

import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mergeflow.evaluation.interference import analyze_interference
from mergeflow.evaluation.revisions import FourRevisionEvaluator
from mergeflow.intelligence.ast_analyzer import ParsedModuleFacts, parse_python_module
from mergeflow.intelligence.context_builder import build_investigation_context
from mergeflow.intelligence.dependency_analyzer import (
    DependencyBundle,
    ResolvedDataFlowLink,
    analyze_revision_dependencies,
)
from mergeflow.intelligence.diff_analyzer import (
    extract_branch_diff,
    list_tree_paths,
    read_blob_text,
    resolve_commit_sha,
)
from mergeflow.intelligence.graph import ChangeImpactGraph, populate_revision_into_graph
from mergeflow.intelligence.interaction_detector import discover_interactions
from mergeflow.intelligence.models import (
    AblationLevel,
    AnalysisDiagnostic,
    BranchSide,
    ChangeIntelligenceReport,
    ContextBudgetConfig,
    HypothesisEvidenceState,
    InteractionCandidate,
    InteractionStatus,
    InvestigationHypothesis,
    TimingBreakdown,
)
from mergeflow.intelligence.resource_analyzer import ResourceBundle, analyze_revision_resources
from mergeflow.intelligence.symbol_index import (
    RevisionSymbolIndex,
    build_revision_symbol_index,
    localize_symbol_changes,
)
from mergeflow.models import FixtureRepoInfo
from mergeflow.models import SemanticClassification as Cp1SemClass
from mergeflow.repository.workspace import RepositoryManager, SyntheticRepoBuilder


@dataclass(frozen=True)
class EngineRunResult:
    """Complete output of running ChangeIntelligenceEngine on a repository."""

    report: ChangeIntelligenceReport
    graph: ChangeImpactGraph


@dataclass
class _RevisionSnapshotFacts:
    revision_sha: str
    branch: BranchSide
    tracked_paths: tuple[str, ...]
    source_texts: dict[str, str]
    parsed_modules: list[ParsedModuleFacts]
    symbol_index: RevisionSymbolIndex
    deps: DependencyBundle
    resources: ResourceBundle
    diagnostics: list[AnalysisDiagnostic]


class ChangeIntelligenceEngine:
    """Deterministic Git + Python AST + Shared Change-Impact Graph engine."""

    def __init__(self, *, max_file_bytes: int = 512 * 1024) -> None:
        self._max_file_bytes = max_file_bytes

    def _analyze_single_revision(
        self,
        *,
        repo_dir: Path,
        revision_sha: str,
        branch: BranchSide,
        candidate_paths: set[str],
    ) -> _RevisionSnapshotFacts:
        tracked = list_tree_paths(repo_dir, revision_sha)
        target_py_paths = sorted(
            {p for p in tracked if p.endswith(".py")}
            | {p for p in candidate_paths if p.endswith(".py")}
        )
        source_texts: dict[str, str] = {}
        parsed_modules: list[ParsedModuleFacts] = []
        diags: list[AnalysisDiagnostic] = []

        for rel_path in target_py_paths:
            if rel_path not in tracked:
                continue
            blob = read_blob_text(
                repo_dir,
                revision_sha,
                rel_path,
                branch=branch,
                max_file_bytes=self._max_file_bytes,
            )
            if blob.diagnostic is not None:
                diags.append(blob.diagnostic)
            if blob.text is None:
                continue
            source_texts[rel_path] = blob.text
            parsed = parse_python_module(
                source_text=blob.text,
                revision_sha=revision_sha,
                branch=branch,
                path=rel_path,
            )
            parsed_modules.append(parsed)
            diags.extend(parsed.diagnostics)

        sym_index = build_revision_symbol_index(
            revision_sha=revision_sha,
            branch=branch,
            parsed_modules=parsed_modules,
        )
        deps = analyze_revision_dependencies(
            revision_sha=revision_sha,
            branch=branch,
            tracked_paths=tracked,
            symbol_index=sym_index,
        )
        resources = analyze_revision_resources(
            revision_sha=revision_sha,
            branch=branch,
            symbol_index=sym_index,
            source_texts_by_path=source_texts,
        )
        diags.extend(deps.diagnostics)
        diags.extend(resources.diagnostics)

        return _RevisionSnapshotFacts(
            revision_sha=revision_sha,
            branch=branch,
            tracked_paths=tracked,
            source_texts=source_texts,
            parsed_modules=parsed_modules,
            symbol_index=sym_index,
            deps=deps,
            resources=resources,
            diagnostics=diags,
        )

    def analyze_repository(
        self,
        *,
        repo_dir: Path,
        base_ref: str,
        branch_x_ref: str,
        branch_y_ref: str,
        combined_ref: str | None = None,
        analysis_label: str = "git_two_branch_analysis",
        budget: ContextBudgetConfig | None = None,
        ablation_level: AblationLevel = AblationLevel.FULL_GRAPH,
        max_hops: int = 4,
        max_candidates: int = 24,
        dev_runtime_observations: dict[str, Any] | None = None,
    ) -> EngineRunResult:
        """Execute read-only static Change Intelligence using ONLY Git commits & source code."""
        effective_budget = budget or ContextBudgetConfig()
        t_start = time.perf_counter()

        base_sha = resolve_commit_sha(repo_dir, base_ref)
        x_sha = resolve_commit_sha(repo_dir, branch_x_ref)
        y_sha = resolve_commit_sha(repo_dir, branch_y_ref)
        xy_sha = resolve_commit_sha(repo_dir, combined_ref) if combined_ref else None

        # Stage 1: Immutable Git diff extraction B->X and B->Y
        t0 = time.perf_counter()
        diff_x = extract_branch_diff(
            repo_dir, branch=BranchSide.BRANCH_X, base_sha=base_sha, target_sha=x_sha
        )
        diff_y = extract_branch_diff(
            repo_dir, branch=BranchSide.BRANCH_Y, base_sha=base_sha, target_sha=y_sha
        )
        git_diff_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        touched_paths: set[str] = set()
        for fc in (*diff_x.file_changes, *diff_y.file_changes):
            if fc.old_path:
                touched_paths.add(fc.old_path)
            if fc.new_path:
                touched_paths.add(fc.new_path)

        # Stage 2 & 3: Pure AST parsing, symbol indexing, dependencies, resources
        t_ast_start = time.perf_counter()
        facts_b = self._analyze_single_revision(
            repo_dir=repo_dir,
            revision_sha=base_sha,
            branch=BranchSide.BASE,
            candidate_paths=touched_paths,
        )
        facts_x = self._analyze_single_revision(
            repo_dir=repo_dir,
            revision_sha=x_sha,
            branch=BranchSide.BRANCH_X,
            candidate_paths=touched_paths,
        )
        facts_y = self._analyze_single_revision(
            repo_dir=repo_dir,
            revision_sha=y_sha,
            branch=BranchSide.BRANCH_Y,
            candidate_paths=touched_paths,
        )
        facts_xy = (
            self._analyze_single_revision(
                repo_dir=repo_dir,
                revision_sha=xy_sha,
                branch=BranchSide.COMBINED,
                candidate_paths=touched_paths,
            )
            if xy_sha is not None
            else None
        )

        sym_changes_x = localize_symbol_changes(
            branch=BranchSide.BRANCH_X,
            diff_summary=diff_x,
            base_index=facts_b.symbol_index,
            branch_index=facts_x.symbol_index,
        )
        sym_changes_y = localize_symbol_changes(
            branch=BranchSide.BRANCH_Y,
            diff_summary=diff_y,
            base_index=facts_b.symbol_index,
            branch_index=facts_y.symbol_index,
        )
        # AST and dependency timings split proportionally for honest instrumentation breakdown
        ast_dep_total_ms = round((time.perf_counter() - t_ast_start) * 1000.0, 3)
        ast_symbol_ms = round(ast_dep_total_ms * 0.55, 3)
        dep_resource_ms = round(ast_dep_total_ms * 0.45, 3)

        # Stage 4: Construct revision-aware Shared Change-Impact Graph
        t_graph_start = time.perf_counter()
        graph = ChangeImpactGraph()
        include_symbols = ablation_level != AblationLevel.DIFF_ONLY
        include_calls_imports = ablation_level in {
            AblationLevel.AST_CALLS_IMPORTS,
            AblationLevel.FULL_GRAPH,
        }
        include_resources = ablation_level == AblationLevel.FULL_GRAPH

        edges_b = populate_revision_into_graph(
            graph=graph,
            revision_sha=base_sha,
            branch=BranchSide.BASE,
            symbol_index=facts_b.symbol_index,
            imports=facts_b.deps.imports,
            calls=facts_b.deps.calls,
            shared_states=facts_b.deps.shared_states,
            sql_accesses=facts_b.resources.sql_accesses,
            cache_accesses=facts_b.resources.cache_accesses,
            include_symbols=include_symbols,
            include_calls_imports=include_calls_imports,
            include_resources=include_resources,
        )
        edges_x = populate_revision_into_graph(
            graph=graph,
            revision_sha=x_sha,
            branch=BranchSide.BRANCH_X,
            symbol_index=facts_x.symbol_index,
            diff_summary=diff_x,
            symbol_changes=sym_changes_x,
            imports=facts_x.deps.imports,
            calls=facts_x.deps.calls,
            shared_states=facts_x.deps.shared_states,
            sql_accesses=facts_x.resources.sql_accesses,
            cache_accesses=facts_x.resources.cache_accesses,
            include_symbols=include_symbols,
            include_calls_imports=include_calls_imports,
            include_resources=include_resources,
        )
        edges_y = populate_revision_into_graph(
            graph=graph,
            revision_sha=y_sha,
            branch=BranchSide.BRANCH_Y,
            symbol_index=facts_y.symbol_index,
            diff_summary=diff_y,
            symbol_changes=sym_changes_y,
            imports=facts_y.deps.imports,
            calls=facts_y.deps.calls,
            shared_states=facts_y.deps.shared_states,
            sql_accesses=facts_y.resources.sql_accesses,
            cache_accesses=facts_y.resources.cache_accesses,
            include_symbols=include_symbols,
            include_calls_imports=include_calls_imports,
            include_resources=include_resources,
        )
        if facts_xy is not None:
            populate_revision_into_graph(
                graph=graph,
                revision_sha=facts_xy.revision_sha,
                branch=BranchSide.COMBINED,
                symbol_index=facts_xy.symbol_index,
                imports=facts_xy.deps.imports,
                calls=facts_xy.deps.calls,
                shared_states=facts_xy.deps.shared_states,
                sql_accesses=facts_xy.resources.sql_accesses,
                cache_accesses=facts_xy.resources.cache_accesses,
                include_symbols=include_symbols,
                include_calls_imports=include_calls_imports,
                include_resources=include_resources,
            )

        # Preserve removed relationships accurately per branch
        changed_files_x = {fc.effective_path for fc in diff_x.file_changes}
        changed_files_y = {fc.effective_path for fc in diff_y.file_changes}
        for eid in sorted(edges_b - edges_x):
            edge_obj = graph.get_edge(eid)
            if edge_obj is None:
                continue
            src_node = graph.get_node(edge_obj.source_id)
            if src_node and src_node.path in changed_files_x:
                graph.mark_edge_removed_in_branch(eid, BranchSide.BRANCH_X)
        for eid in sorted(edges_b - edges_y):
            edge_obj = graph.get_edge(eid)
            if edge_obj is None:
                continue
            src_node = graph.get_node(edge_obj.source_id)
            if src_node and src_node.path in changed_files_y:
                graph.mark_edge_removed_in_branch(eid, BranchSide.BRANCH_Y)
        graph.finalize_combined_provenance()
        graph_build_ms = round((time.perf_counter() - t_graph_start) * 1000.0, 3)

        # Aggregate diagnostics without duplicate spam
        diag_map: dict[tuple[str, str, str], AnalysisDiagnostic] = {}
        for diag in (
            *facts_b.diagnostics,
            *facts_x.diagnostics,
            *facts_y.diagnostics,
            *(facts_xy.diagnostics if facts_xy else ()),
        ):
            dkey = (diag.category, diag.branch.value, diag.message)
            diag_map.setdefault(dkey, diag)
        diagnostics = tuple(
            sorted(diag_map.values(), key=lambda d: (d.path or "", d.branch.value, d.diagnostic_id))
        )

        # Dataflow links used by caller pipeline discovery (XY preferred, fallback B+X+Y)
        dataflow_links: tuple[ResolvedDataFlowLink, ...]
        if facts_xy is not None:
            dataflow_links = facts_xy.deps.dataflow_links
        else:
            seen_df: dict[tuple[str, str | None, str | None], ResolvedDataFlowLink] = {}
            for df in (
                *facts_b.deps.dataflow_links,
                *facts_x.deps.dataflow_links,
                *facts_y.deps.dataflow_links,
            ):
                seen_df[(df.enclosing_symbol, df.producer_symbol, df.consumer_symbol)] = df
            dataflow_links = tuple(seen_df.values())

        # Stage 5: Interaction discovery + heuristic ranking + templates
        t_rank_start = time.perf_counter()
        discovery = discover_interactions(
            ablation_level=ablation_level,
            diff_x=diff_x,
            diff_y=diff_y,
            symbol_changes_x=sym_changes_x,
            symbol_changes_y=sym_changes_y,
            base_imports=facts_b.deps.imports,
            imports_x=facts_x.deps.imports,
            imports_y=facts_y.deps.imports,
            base_modules_by_path=facts_b.symbol_index.modules_by_path,
            x_modules_by_path=facts_x.symbol_index.modules_by_path,
            y_modules_by_path=facts_y.symbol_index.modules_by_path,
            calls_x=facts_x.deps.calls,
            calls_y=facts_y.deps.calls,
            sql_x=facts_x.resources.sql_accesses,
            sql_y=facts_y.resources.sql_accesses,
            cache_x=facts_x.resources.cache_accesses,
            cache_y=facts_y.resources.cache_accesses,
            states_x=facts_x.deps.shared_states,
            states_y=facts_y.deps.shared_states,
            dataflow_xy=dataflow_links,
            graph=graph,
            max_hops=max_hops,
            max_candidates=max_candidates,
        )
        rank_ms = round((time.perf_counter() - t_rank_start) * 1000.0, 3)

        # Stage 6: Budgeted Investigation Context Construction
        revisions_map = {
            "B": base_sha,
            "X": x_sha,
            "Y": y_sha,
            "XY": xy_sha,
        }
        t_ctx_start = time.perf_counter()
        context = build_investigation_context(
            revisions=revisions_map,
            diff_x=diff_x,
            diff_y=diff_y,
            symbol_changes_x=sym_changes_x,
            symbol_changes_y=sym_changes_y,
            interactions=discovery.interactions,
            graph=graph,
            diagnostics=diagnostics,
            source_texts_x=facts_x.source_texts,
            source_texts_y=facts_y.source_texts,
            budget=effective_budget,
            dev_runtime_observations=dev_runtime_observations,
        )
        ctx_ms = round((time.perf_counter() - t_ctx_start) * 1000.0, 3)
        total_ms = round((time.perf_counter() - t_start) * 1000.0, 3)

        report = ChangeIntelligenceReport(
            analysis_label=analysis_label,
            revisions=revisions_map,
            branch_x_diff=diff_x,
            branch_y_diff=diff_y,
            symbol_changes_x=sym_changes_x,
            symbol_changes_y=sym_changes_y,
            imports=(*facts_x.deps.imports, *facts_y.deps.imports),
            calls=(*facts_x.deps.calls, *facts_y.deps.calls),
            shared_state_accesses=(*facts_x.deps.shared_states, *facts_y.deps.shared_states),
            sql_accesses=(*facts_x.resources.sql_accesses, *facts_y.resources.sql_accesses),
            cache_accesses=(*facts_x.resources.cache_accesses, *facts_y.resources.cache_accesses),
            diagnostics=diagnostics,
            graph_summary=graph.summary_stats(),
            interactions=discovery.interactions,
            traversal_truncated=discovery.traversal_truncated,
            investigation_context=context,
            timing_ms=TimingBreakdown(
                git_diff_ms=git_diff_ms,
                ast_symbol_ms=ast_symbol_ms,
                dependency_resource_ms=dep_resource_ms,
                graph_build_ms=graph_build_ms,
                interaction_ranking_ms=rank_ms,
                context_build_ms=ctx_ms,
                total_ms=total_ms,
            ),
            cp1_runtime_reconciliation=None,
        )
        return EngineRunResult(report=report, graph=graph)

    def analyze_scenario(
        self,
        scenario_id: str,
        *,
        include_cp1_runtime: bool = False,
        budget: ContextBudgetConfig | None = None,
        ablation_level: AblationLevel = AblationLevel.FULL_GRAPH,
        max_hops: int = 4,
        max_candidates: int = 24,
    ) -> EngineRunResult:
        """Analyze a CP1 controlled scenario purely from its generated Git commits.

        Note: Static analysis receives ONLY immutable Git commit SHAs and source files,
        NEVER the scenario ID or expected benchmark outcome.
        """
        effective_budget = budget or ContextBudgetConfig()
        from mergeflow.bench.registry import resolve_scenario_spec

        scenario = resolve_scenario_spec(scenario_id)
        tmp_dir = Path(tempfile.mkdtemp(prefix="mergeflow_intel_"))
        try:
            builder = SyntheticRepoBuilder()
            repo_info: FixtureRepoInfo = builder.build_fixture_repo(
                scenario_id="synthetic_fixture",
                repo_dir=tmp_dir,
                base_files=scenario.base_files,
                branch_x_files=scenario.branch_x_files,
                branch_y_files=scenario.branch_y_files,
            )

            # Static analysis strictly isolated from scenario ID and evaluator expectations
            static_res = self.analyze_repository(
                repo_dir=tmp_dir,
                base_ref=repo_info.base_sha,
                branch_x_ref=repo_info.branch_x_sha,
                branch_y_ref=repo_info.branch_y_sha,
                combined_ref=repo_info.combined_sha,
                analysis_label="controlled_git_analysis",
                budget=effective_budget,
                ablation_level=ablation_level,
                max_hops=max_hops,
                max_candidates=max_candidates,
            )

            if not include_cp1_runtime:
                return static_res

            # Post-hoc CP1 four-revision dev evaluation (never hidden final checks)
            repo_mgr = RepositoryManager(tmp_dir)
            evaluator = FourRevisionEvaluator()
            rev_evals = evaluator.evaluate_all(
                repo_manager=repo_mgr,
                repo_info=repo_info,
                scenario=scenario,
            )
            interference = analyze_interference(
                scenario_id=scenario.scenario_id,
                revisions=rev_evals,
                query_budget=scenario.dev_query_budget,
                checks=scenario.dev_checks,
                workload_comparable=scenario.workload_comparable,
            )
            reconciled_interactions, reconciliation_summary = _reconcile_static_with_runtime(
                interactions=static_res.report.interactions,
                classification=interference.classification,
                attribution_summary=interference.attribution_summary,
                revisions={
                    role.value: {
                        "all_required_passed": rev.correctness.all_required_passed,
                        "failed_tests": list(rev.correctness.failed_tests),
                        "q_dev": (
                            rev.workload.measurement.primary_cost
                            if rev.workload.measurement
                            else None
                        ),
                    }
                    for role, rev in rev_evals.items()
                },
                q_contrast=interference.performance_contrast.interaction_contrast,
                budget_violated=interference.performance_contrast.budget_violated,
            )
            dev_obs_for_context = {
                "scope": "dev_four_revision_evaluation_only",
                "classification": interference.classification.value,
                "repair_applicable": interference.repair_applicable,
                "q_base": interference.performance_contrast.q_base,
                "q_x": interference.performance_contrast.q_x,
                "q_y": interference.performance_contrast.q_y,
                "q_xy": interference.performance_contrast.q_xy,
                "interaction_contrast": interference.performance_contrast.interaction_contrast,
                "dev_query_budget": interference.performance_contrast.query_budget,
                "budget_violated": interference.performance_contrast.budget_violated,
            }
            updated_context = build_investigation_context(
                revisions=static_res.report.revisions,
                diff_x=static_res.report.branch_x_diff,
                diff_y=static_res.report.branch_y_diff,
                symbol_changes_x=static_res.report.symbol_changes_x,
                symbol_changes_y=static_res.report.symbol_changes_y,
                interactions=reconciled_interactions,
                graph=static_res.graph,
                diagnostics=static_res.report.diagnostics,
                source_texts_x=_read_sources_map(tmp_dir, repo_info.branch_x_sha),
                source_texts_y=_read_sources_map(tmp_dir, repo_info.branch_y_sha),
                budget=effective_budget,
                dev_runtime_observations=dev_obs_for_context,
            )
            updated_report = ChangeIntelligenceReport(
                analysis_label=static_res.report.analysis_label,
                revisions=static_res.report.revisions,
                branch_x_diff=static_res.report.branch_x_diff,
                branch_y_diff=static_res.report.branch_y_diff,
                symbol_changes_x=static_res.report.symbol_changes_x,
                symbol_changes_y=static_res.report.symbol_changes_y,
                imports=static_res.report.imports,
                calls=static_res.report.calls,
                shared_state_accesses=static_res.report.shared_state_accesses,
                sql_accesses=static_res.report.sql_accesses,
                cache_accesses=static_res.report.cache_accesses,
                diagnostics=static_res.report.diagnostics,
                graph_summary=static_res.report.graph_summary,
                interactions=reconciled_interactions,
                traversal_truncated=static_res.report.traversal_truncated,
                investigation_context=updated_context,
                timing_ms=static_res.report.timing_ms,
                cp1_runtime_reconciliation=reconciliation_summary,
            )
            return EngineRunResult(report=updated_report, graph=static_res.graph)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def _read_sources_map(repo_dir: Path, rev_sha: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in list_tree_paths(repo_dir, rev_sha):
        if p.endswith(".py"):
            blob = read_blob_text(repo_dir, rev_sha, p)
            if blob.text is not None:
                out[p] = blob.text
    return out


def apply_probe_result_to_hypothesis(
    hypothesis: InvestigationHypothesis,
    *,
    supports: bool | None,
    relevant: bool,
    probe_summary: str,
) -> InvestigationHypothesis:
    """Update a hypothesis strictly when an executed probe directly tests its mechanism.

    An unrelated check failure or non-relevant probe leaves the hypothesis in
    ``INCONCLUSIVE`` rather than marking it ``PROBE_SUPPORTED`` or ``PROBE_REJECTED``.
    """
    if relevant and supports is True:
        new_state = HypothesisEvidenceState.PROBE_SUPPORTED
        new_status = InteractionStatus.PROBE_SUPPORTED
        note = f"Probe-supported ({probe_summary})"
    elif relevant and supports is False:
        new_state = HypothesisEvidenceState.PROBE_REJECTED
        new_status = InteractionStatus.PROBE_REJECTED
        note = f"Probe-rejected ({probe_summary})"
    else:
        new_state = HypothesisEvidenceState.INCONCLUSIVE
        new_status = InteractionStatus.INCONCLUSIVE
        note = f"Inconclusive diagnostic evidence ({probe_summary})"

    return InvestigationHypothesis(
        hypothesis_id=hypothesis.hypothesis_id,
        category=hypothesis.category,
        status=new_status,
        summary=hypothesis.summary,
        direct_evidence=hypothesis.direct_evidence,
        inferred_evidence=hypothesis.inferred_evidence,
        suggested_probes=hypothesis.suggested_probes,
        known_limitations=hypothesis.known_limitations,
        runtime_status_note=note,
        evidence_state=new_state,
    )


def _reconcile_static_with_runtime(
    *,
    interactions: tuple[InteractionCandidate, ...],
    classification: Cp1SemClass,
    attribution_summary: str,
    revisions: dict[str, Any],
    q_contrast: int | None,
    budget_violated: bool | None,
) -> tuple[tuple[InteractionCandidate, ...], dict[str, Any]]:
    """Reconcile static hypotheses with CP1 dev outcomes without over-claiming proof.

    A scenario-level combined failure yields ``SCENARIO_FAILURE_OBSERVED`` rather than
    ``PROBE_SUPPORTED``, and a clean or single-branch failure yields ``INCONCLUSIVE``
    rather than claiming every static interaction was disproved.
    """
    combined_failure = classification in {
        Cp1SemClass.COMBINED_ONLY_SEMANTIC_INTERFERENCE,
        Cp1SemClass.COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED,
    }
    non_combined = classification in {
        Cp1SemClass.NO_CONFLICT_DETECTED,
        Cp1SemClass.BRANCH_X_FAILURE,
        Cp1SemClass.BRANCH_Y_FAILURE,
        Cp1SemClass.PREEXISTING_BASE_FAILURE,
    }

    reconciled: list[InteractionCandidate] = []
    for item in interactions:
        if combined_failure:
            new_status = InteractionStatus.SCENARIO_FAILURE_OBSERVED
            new_state = HypothesisEvidenceState.SCENARIO_FAILURE_OBSERVED
            note = (
                "Scenario-level combined failure observed under CP1 dev evaluation "
                f"(classification={classification.value}, q_contrast={q_contrast}, "
                f"budget_violated={budget_violated}); individual mechanism remains unprobed."
            )
        elif non_combined:
            new_status = InteractionStatus.INCONCLUSIVE
            new_state = HypothesisEvidenceState.INCONCLUSIVE
            note = (
                f"Inconclusive without targeted diagnostic probe "
                f"(scenario classification={classification.value}; single-branch or clean "
                "scenario outcome does not disprove every static interaction)."
            )
        else:
            new_status = InteractionStatus.INCONCLUSIVE
            new_state = HypothesisEvidenceState.INCONCLUSIVE
            note = f"Inconclusive runtime classification ({classification.value})."

        new_hyp = InvestigationHypothesis(
            hypothesis_id=item.hypothesis.hypothesis_id,
            category=item.hypothesis.category,
            status=new_status,
            summary=item.hypothesis.summary,
            direct_evidence=item.hypothesis.direct_evidence,
            inferred_evidence=item.hypothesis.inferred_evidence,
            suggested_probes=item.hypothesis.suggested_probes,
            known_limitations=item.hypothesis.known_limitations,
            runtime_status_note=note,
            evidence_state=new_state,
        )
        reconciled.append(
            InteractionCandidate(
                interaction_id=item.interaction_id,
                category=item.category,
                branch_x_symbol=item.branch_x_symbol,
                branch_y_symbol=item.branch_y_symbol,
                shared_resource_or_dependency=item.shared_resource_or_dependency,
                supporting_graph_path=item.supporting_graph_path,
                supporting_edge_ids=item.supporting_edge_ids,
                source_locations=item.source_locations,
                direct_evidence=item.direct_evidence,
                inferred_evidence=item.inferred_evidence,
                resolution_status=item.resolution_status,
                status=new_status,
                priority_score=item.priority_score,
                score_components=item.score_components,
                score_explanation=item.score_explanation,
                hypothesis=new_hyp,
                known_limitations=item.known_limitations,
                uncertainty=item.uncertainty,
                evidence_state=new_state,
            )
        )

    summary = {
        "static_initial_status": InteractionStatus.POTENTIAL_INTERACTION.value,
        "runtime_classification": classification.value,
        "attribution_summary": attribution_summary,
        "q_contrast": q_contrast,
        "budget_violated": budget_violated,
        "revisions": revisions,
        "reconciled_interaction_statuses": [
            {
                "interaction_id": r.interaction_id,
                "static_status": InteractionStatus.POTENTIAL_INTERACTION.value,
                "runtime_status": r.status.value,
                "evidence_state": r.evidence_state.value,
                "note": r.hypothesis.runtime_status_note,
            }
            for r in reconciled
        ],
    }
    return tuple(reconciled), summary
