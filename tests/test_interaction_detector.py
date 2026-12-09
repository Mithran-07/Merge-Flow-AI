"""Tests for cross-branch interaction detection, deterministic ranking, and templates."""

from __future__ import annotations

from mergeflow.intelligence.graph import ChangeImpactGraph
from mergeflow.intelligence.interaction_detector import discover_interactions
from mergeflow.intelligence.models import (
    AblationLevel,
    BranchDiffSummary,
    BranchSide,
    CacheAccess,
    CacheOperationKind,
    EvidenceReference,
    InteractionCategory,
    InteractionStatus,
    ResolutionStatus,
    ResourceAccess,
    SourceLocation,
    SqlOperationKind,
    SymbolChange,
    SymbolChangeKind,
    SymbolKind,
)
from mergeflow.intelligence.ranking import compute_heuristic_priority


def _sym_change(branch: BranchSide, qname: str, path: str, line: int) -> SymbolChange:
    return SymbolChange(
        branch=branch,
        base_sha="b" * 40,
        revision_sha=f"{branch.value.lower()}" * 40,
        qualified_name=qname,
        kind=SymbolKind.METHOD,
        change_kind=SymbolChangeKind.MODIFIED,
        path=path,
        old_path=path,
        old_location=SourceLocation(path=path, start_line=line, end_line=line + 3),
        new_location=SourceLocation(path=path, start_line=line, end_line=line + 5),
        textual_changed=True,
        structural_changed=True,
    )


def test_ranking_uncertainty_penalty_and_determinism() -> None:
    """Verify ranking formula lowers score under uncertainty and is strictly deterministic."""
    sx = _sym_change(BranchSide.BRANCH_X, "app.a.fn_x", "app/a.py", 10)
    sy = _sym_change(BranchSide.BRANCH_Y, "app.b.fn_y", "app/b.py", 20)

    s_res, comp_res, expl_res = compute_heuristic_priority(
        category=InteractionCategory.DB_READ_WRITE,
        change_x=sx,
        change_y=sy,
        has_mutation_or_write=True,
        has_uninvalidated_cache_write=False,
        path_edge_count=2,
        direct_evidence_count=2,
        resolution_status=ResolutionStatus.RESOLVED,
    )
    s_unres, comp_unres, _ = compute_heuristic_priority(
        category=InteractionCategory.DB_READ_WRITE,
        change_x=sx,
        change_y=sy,
        has_mutation_or_write=True,
        has_uninvalidated_cache_write=False,
        path_edge_count=2,
        direct_evidence_count=2,
        resolution_status=ResolutionStatus.UNRESOLVED,
    )
    s_repeat, _, _ = compute_heuristic_priority(
        category=InteractionCategory.DB_READ_WRITE,
        change_x=sx,
        change_y=sy,
        has_mutation_or_write=True,
        has_uninvalidated_cache_write=False,
        path_edge_count=2,
        direct_evidence_count=2,
        resolution_status=ResolutionStatus.RESOLVED,
    )
    assert s_res == s_repeat
    assert s_res > s_unres
    assert comp_unres["uncertainty_penalty"] > comp_res["uncertainty_penalty"]
    assert "not a probability" in expl_res


def test_duplicate_suppression_templates_and_unexecuted_probes() -> None:
    """Verify multiple overlapping signals consolidate per pair with static POTENTIAL status."""
    sx = _sym_change(BranchSide.BRANCH_X, "app.s.Store.read_item", "app/s.py", 10)
    sy = _sym_change(BranchSide.BRANCH_Y, "app.s.Store.bulk_set", "app/s.py", 30)

    ev_x = (
        EvidenceReference(
            revision_sha="x" * 40,
            branch=BranchSide.BRANCH_X,
            path="app/s.py",
            location=SourceLocation(path="app/s.py", start_line=12, end_line=12),
            extraction_method="test",
            summary="reads products and populates _cache",
            resolution_status=ResolutionStatus.RESOLVED,
        ),
    )
    ev_y = (
        EvidenceReference(
            revision_sha="y" * 40,
            branch=BranchSide.BRANCH_Y,
            path="app/s.py",
            location=SourceLocation(path="app/s.py", start_line=32, end_line=32),
            extraction_method="test",
            summary="updates products",
            resolution_status=ResolutionStatus.RESOLVED,
        ),
    )
    sql_x = (
        ResourceAccess(
            revision_sha="x" * 40,
            branch=BranchSide.BRANCH_X,
            symbol=sx.qualified_name,
            resource_id="sql_table:products",
            table_name="products",
            operation=SqlOperationKind.SELECT,
            is_read=True,
            is_write=False,
            in_loop=False,
            path="app/s.py",
            location=SourceLocation(path="app/s.py", start_line=12, end_line=12),
            sql_preview="SELECT val FROM products",
            evidence=ev_x,
            resolution_status=ResolutionStatus.RESOLVED,
        ),
    )
    sql_y = (
        ResourceAccess(
            revision_sha="y" * 40,
            branch=BranchSide.BRANCH_Y,
            symbol=sy.qualified_name,
            resource_id="sql_table:products",
            table_name="products",
            operation=SqlOperationKind.UPDATE,
            is_read=False,
            is_write=True,
            in_loop=False,
            path="app/s.py",
            location=SourceLocation(path="app/s.py", start_line=32, end_line=32),
            sql_preview="UPDATE products SET val = 1",
            evidence=ev_y,
            resolution_status=ResolutionStatus.RESOLVED,
        ),
    )
    cache_x = (
        CacheAccess(
            revision_sha="x" * 40,
            branch=BranchSide.BRANCH_X,
            symbol=sx.qualified_name,
            cache_resource_id="state:app.s.Store._cache",
            operation=CacheOperationKind.POPULATE,
            key_expression="k",
            path="app/s.py",
            location=SourceLocation(path="app/s.py", start_line=14, end_line=14),
            evidence=ev_x,
        ),
    )

    graph = ChangeImpactGraph()
    from mergeflow.intelligence.models import GraphEdgeType, GraphNodeType, ProvenanceKind

    graph.add_node(
        node_id="sql:sql_table:products",
        node_type=GraphNodeType.SQL_RESOURCE,
        label="sql_table:products",
        revision_sha="x" * 40,
        branch=BranchSide.BRANCH_X,
    )
    graph.add_node(
        node_id="cache:state:app.s.Store._cache",
        node_type=GraphNodeType.CACHE_RESOURCE,
        label="state:app.s.Store._cache",
        revision_sha="x" * 40,
        branch=BranchSide.BRANCH_X,
    )
    graph.add_edge(
        source_id="sql:sql_table:products",
        target_id="cache:state:app.s.Store._cache",
        edge_type=GraphEdgeType.POSSIBLE_DATA_DEPENDENCY,
        provenance=ProvenanceKind.HEURISTICALLY_INFERRED,
        resolution_status=ResolutionStatus.PARTIAL,
        revision_sha="x" * 40,
        branch=BranchSide.BRANCH_X,
    )

    diff_empty_x = BranchDiffSummary(
        branch=BranchSide.BRANCH_X,
        base_sha="b" * 40,
        revision_sha="x" * 40,
        file_changes=(),
        added_files=(),
        modified_files=("app/s.py",),
        deleted_files=(),
        renamed_files=(),
        copied_files=(),
        binary_files=(),
    )
    diff_empty_y = BranchDiffSummary(
        branch=BranchSide.BRANCH_Y,
        base_sha="b" * 40,
        revision_sha="y" * 40,
        file_changes=(),
        added_files=(),
        modified_files=("app/s.py",),
        deleted_files=(),
        renamed_files=(),
        copied_files=(),
        binary_files=(),
    )

    res = discover_interactions(
        ablation_level=AblationLevel.FULL_GRAPH,
        diff_x=diff_empty_x,
        diff_y=diff_empty_y,
        symbol_changes_x=(sx,),
        symbol_changes_y=(sy,),
        base_imports=(),
        imports_x=(),
        imports_y=(),
        base_modules_by_path={},
        x_modules_by_path={},
        y_modules_by_path={},
        calls_x=(),
        calls_y=(),
        sql_x=sql_x,
        sql_y=sql_y,
        cache_x=cache_x,
        cache_y=(),
        states_x=(),
        states_y=(),
        dataflow_xy=(),
        graph=graph,
    )
    # Consolidated into ONE unique interaction rather than redundant duplicates
    assert len(res.interactions) == 1
    inter = res.interactions[0]
    assert inter.category == InteractionCategory.CACHE_CONSISTENCY
    assert inter.status == InteractionStatus.POTENTIAL_INTERACTION
    assert inter.hypothesis.status == InteractionStatus.POTENTIAL_INTERACTION
    assert all(p["executed"] is False for p in inter.hypothesis.suggested_probes)
