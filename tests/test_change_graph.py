"""Tests for the revision-aware Shared Change-Impact Graph."""

from __future__ import annotations

import json

from mergeflow.intelligence.graph import ChangeImpactGraph
from mergeflow.intelligence.models import (
    BranchSide,
    EvidenceReference,
    GraphEdgeType,
    GraphNodeType,
    ProvenanceKind,
    ResolutionStatus,
    SourceLocation,
)


def test_graph_uniqueness_provenance_and_revision_removed_edges() -> None:
    """Verify node/edge deduplication, evidence aggregation, removed edges, and determinism."""
    g = ChangeImpactGraph()
    ev_b = (
        EvidenceReference(
            revision_sha="b" * 40,
            branch=BranchSide.BASE,
            path="app/a.py",
            location=SourceLocation(path="app/a.py", start_line=10, end_line=10),
            extraction_method="python_ast_call",
            summary="b call",
            resolution_status=ResolutionStatus.RESOLVED,
        ),
    )
    ev_x = (
        EvidenceReference(
            revision_sha="x" * 40,
            branch=BranchSide.BRANCH_X,
            path="app/a.py",
            location=SourceLocation(path="app/a.py", start_line=10, end_line=10),
            extraction_method="python_ast_call",
            summary="x call",
            resolution_status=ResolutionStatus.RESOLVED,
        ),
    )

    g.add_node(
        node_id="sym:app.a.fn1",
        node_type=GraphNodeType.SYMBOL,
        label="app.a.fn1",
        revision_sha="b" * 40,
        branch=BranchSide.BASE,
    )
    g.add_node(
        node_id="sym:app.a.fn1",
        node_type=GraphNodeType.SYMBOL,
        label="app.a.fn1",
        revision_sha="x" * 40,
        branch=BranchSide.BRANCH_X,
    )
    g.add_node(
        node_id="sym:app.a.fn2",
        node_type=GraphNodeType.SYMBOL,
        label="app.a.fn2",
        revision_sha="b" * 40,
        branch=BranchSide.BASE,
    )

    eid1 = g.add_edge(
        source_id="sym:app.a.fn1",
        target_id="sym:app.a.fn2",
        edge_type=GraphEdgeType.CALLS,
        provenance=ProvenanceKind.STATICALLY_RESOLVED,
        resolution_status=ResolutionStatus.RESOLVED,
        revision_sha="b" * 40,
        branch=BranchSide.BASE,
        evidence=ev_b,
    )
    eid2 = g.add_edge(
        source_id="sym:app.a.fn1",
        target_id="sym:app.a.fn2",
        edge_type=GraphEdgeType.CALLS,
        provenance=ProvenanceKind.STATICALLY_RESOLVED,
        resolution_status=ResolutionStatus.RESOLVED,
        revision_sha="x" * 40,
        branch=BranchSide.BRANCH_X,
        evidence=ev_x,
    )
    assert eid1 == eid2
    g.mark_edge_removed_in_branch(eid1, BranchSide.BRANCH_Y)
    g.finalize_combined_provenance()

    node = g.get_node("sym:app.a.fn1")
    assert node is not None
    assert set(node.branches) == {BranchSide.BASE, BranchSide.BRANCH_X}
    edge = g.get_edge(eid1)
    assert edge is not None
    assert len(edge.evidence) == 2
    assert edge.removed_in_branches == (BranchSide.BRANCH_Y,)
    assert BranchSide.COMBINED not in edge.branches
    assert g.outgoing_edges("sym:app.a.fn1", active_in_combined_only=True) == ()
    assert len(g.outgoing_edges("sym:app.a.fn1", active_in_combined_only=False)) == 1

    d1 = json.dumps(g.to_dict(), sort_keys=True)
    d2 = json.dumps(g.to_dict(), sort_keys=True)
    assert d1 == d2


def test_graph_cycles_bounded_traversal_truncation_and_empty_graph() -> None:
    """Verify cycle safety, bounded hops/path truncation, subgraph, and empty graphs."""
    empty = ChangeImpactGraph()
    assert empty.summary_stats()["node_count"] == 0
    assert empty.find_bounded_paths("a", "b").paths == ()

    g = ChangeImpactGraph()
    for name in ("n0", "n1", "n2", "n3", "n4", "n5"):
        g.add_node(
            node_id=f"sym:{name}",
            node_type=GraphNodeType.SYMBOL,
            label=name,
            revision_sha="a" * 40,
            branch=BranchSide.BRANCH_X,
        )
    # Chain of length 5 plus cycle n1 -> n0
    for idx in range(5):
        g.add_edge(
            source_id=f"sym:n{idx}",
            target_id=f"sym:n{idx + 1}",
            edge_type=GraphEdgeType.CALLS,
            provenance=ProvenanceKind.STATICALLY_RESOLVED,
            resolution_status=ResolutionStatus.RESOLVED,
            revision_sha="a" * 40,
            branch=BranchSide.BRANCH_X,
        )
    g.add_edge(
        source_id="sym:n1",
        target_id="sym:n0",
        edge_type=GraphEdgeType.CALLS,
        provenance=ProvenanceKind.STATICALLY_RESOLVED,
        resolution_status=ResolutionStatus.RESOLVED,
        revision_sha="a" * 40,
        branch=BranchSide.BRANCH_X,
    )
    g.finalize_combined_provenance()

    # Cycle safe within 3 hops -> n5 unreachable within max_hops=3 and marks truncated=True
    short_res = g.find_bounded_paths(
        "sym:n0", "sym:n5", max_hops=3, undirected_resource_bridge=False
    )
    assert short_res.paths == ()
    assert short_res.truncated is True

    # Reach n3 cleanly within max_hops=3
    reach_res = g.find_bounded_paths(
        "sym:n0", "sym:n3", max_hops=3, undirected_resource_bridge=False
    )
    assert len(reach_res.paths) == 1
    assert len(reach_res.paths[0]) == 3

    sub = g.extract_subgraph({"sym:n0"}, hops=1)
    assert sub.summary_stats()["node_count"] == 2
