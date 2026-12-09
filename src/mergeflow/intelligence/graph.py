"""Lightweight, revision-aware directed typed Shared Change-Impact Graph."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

from mergeflow.intelligence.models import (
    BranchDiffSummary,
    BranchSide,
    EvidenceReference,
    GraphEdge,
    GraphEdgeType,
    GraphNode,
    GraphNodeType,
    ProvenanceKind,
    ResolutionStatus,
    SourceLocation,
    SymbolChange,
    SymbolChangeKind,
)
from mergeflow.intelligence.symbol_index import RevisionSymbolIndex

_EDGE_WEIGHT_ORDER = {
    GraphEdgeType.CACHE_INVALIDATE: 0,
    GraphEdgeType.CACHE_POPULATE: 1,
    GraphEdgeType.CACHE_LOOKUP: 2,
    GraphEdgeType.WRITES: 3,
    GraphEdgeType.MUTATES: 4,
    GraphEdgeType.READS: 5,
    GraphEdgeType.CALLS: 6,
    GraphEdgeType.IMPORTS: 7,
    GraphEdgeType.POSSIBLE_DATA_DEPENDENCY: 8,
    GraphEdgeType.CHANGES: 9,
    GraphEdgeType.DEFINES: 10,
    GraphEdgeType.CONTAINS: 11,
}


@dataclass
class _MutableNode:
    node_id: str
    node_type: GraphNodeType
    label: str
    revisions: list[str] = field(default_factory=list)
    branches: list[BranchSide] = field(default_factory=list)
    path: str | None = None
    location: SourceLocation | None = None
    resolution_status: ResolutionStatus = ResolutionStatus.RESOLVED
    uncertainty: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def freeze(self) -> GraphNode:
        return GraphNode(
            node_id=self.node_id,
            node_type=self.node_type,
            label=self.label,
            revisions=tuple(sorted(set(self.revisions))),
            branches=tuple(sorted(set(self.branches), key=lambda b: b.value)),
            path=self.path,
            location=self.location,
            resolution_status=self.resolution_status,
            uncertainty=self.uncertainty,
            metadata=dict(sorted(self.metadata.items())),
        )


@dataclass
class _MutableEdge:
    edge_id: str
    source_id: str
    target_id: str
    edge_type: GraphEdgeType
    provenance: ProvenanceKind
    resolution_status: ResolutionStatus
    revisions: list[str] = field(default_factory=list)
    branches: list[BranchSide] = field(default_factory=list)
    removed_in_branches: list[BranchSide] = field(default_factory=list)
    evidence: list[EvidenceReference] = field(default_factory=list)
    uncertainty: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def freeze(self) -> GraphEdge:
        seen_ev: dict[tuple[str, str, str, int | None, str], EvidenceReference] = {}
        for item in self.evidence:
            key = (
                item.revision_sha,
                item.branch.value,
                item.path,
                item.location.start_line if item.location else None,
                item.summary,
            )
            if key not in seen_ev:
                seen_ev[key] = item
        ordered_ev = tuple(
            sorted(
                seen_ev.values(),
                key=lambda e: (
                    e.branch.value,
                    e.path,
                    e.location.start_line if e.location else 0,
                    e.summary,
                ),
            )
        )
        return GraphEdge(
            edge_id=self.edge_id,
            source_id=self.source_id,
            target_id=self.target_id,
            edge_type=self.edge_type,
            provenance=self.provenance,
            resolution_status=self.resolution_status,
            revisions=tuple(sorted(set(self.revisions))),
            branches=tuple(sorted(set(self.branches), key=lambda b: b.value)),
            removed_in_branches=tuple(sorted(set(self.removed_in_branches), key=lambda b: b.value)),
            evidence=ordered_ev,
            uncertainty=self.uncertainty,
            metadata=dict(sorted(self.metadata.items())),
        )


@dataclass(frozen=True)
class BoundedPathResult:
    """Result of cycle-safe bounded graph path discovery."""

    paths: tuple[tuple[GraphEdge, ...], ...]
    truncated: bool


class ChangeImpactGraph:
    """Directed, typed, revision-aware graph built with standard-library adjacency structures."""

    def __init__(self) -> None:
        self._nodes: dict[str, _MutableNode] = {}
        self._edges: dict[str, _MutableEdge] = {}
        self._outgoing: dict[str, list[str]] = defaultdict(list)
        self._incoming: dict[str, list[str]] = defaultdict(list)

    def add_node(
        self,
        *,
        node_id: str,
        node_type: GraphNodeType,
        label: str,
        revision_sha: str,
        branch: BranchSide,
        path: str | None = None,
        location: SourceLocation | None = None,
        resolution_status: ResolutionStatus = ResolutionStatus.RESOLVED,
        uncertainty: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Create or merge a node while preserving revision and branch provenance."""
        existing = self._nodes.get(node_id)
        if existing is None:
            self._nodes[node_id] = _MutableNode(
                node_id=node_id,
                node_type=node_type,
                label=label,
                revisions=[revision_sha] if revision_sha else [],
                branches=[branch],
                path=path,
                location=location,
                resolution_status=resolution_status,
                uncertainty=uncertainty,
                metadata=dict(metadata or {}),
            )
            return

        if revision_sha and revision_sha not in existing.revisions:
            existing.revisions.append(revision_sha)
        if branch not in existing.branches:
            existing.branches.append(branch)
        if existing.path is None and path is not None:
            existing.path = path
        if existing.location is None and location is not None:
            existing.location = location
        if resolution_status == ResolutionStatus.RESOLVED and (
            existing.resolution_status != ResolutionStatus.RESOLVED
        ):
            existing.resolution_status = ResolutionStatus.RESOLVED
        if uncertainty and not existing.uncertainty:
            existing.uncertainty = uncertainty
        if metadata:
            for k, v in metadata.items():
                existing.metadata.setdefault(k, v)

    def add_edge(
        self,
        *,
        source_id: str,
        target_id: str,
        edge_type: GraphEdgeType,
        provenance: ProvenanceKind,
        resolution_status: ResolutionStatus,
        revision_sha: str,
        branch: BranchSide,
        evidence: tuple[EvidenceReference, ...] = (),
        uncertainty: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> str:
        """Create or merge a directed typed edge with dedup and evidence aggregation."""
        edge_id = f"{edge_type.value}:{source_id}->{target_id}"
        existing = self._edges.get(edge_id)
        if existing is None:
            m = _MutableEdge(
                edge_id=edge_id,
                source_id=source_id,
                target_id=target_id,
                edge_type=edge_type,
                provenance=provenance,
                resolution_status=resolution_status,
                revisions=[revision_sha] if revision_sha else [],
                branches=[branch],
                evidence=list(evidence),
                uncertainty=uncertainty,
                metadata=dict(metadata or {}),
            )
            self._edges[edge_id] = m
            self._outgoing[source_id].append(edge_id)
            self._incoming[target_id].append(edge_id)
            return edge_id

        if revision_sha and revision_sha not in existing.revisions:
            existing.revisions.append(revision_sha)
        if branch not in existing.branches:
            existing.branches.append(branch)
        existing.evidence.extend(evidence)
        if resolution_status == ResolutionStatus.RESOLVED:
            existing.resolution_status = ResolutionStatus.RESOLVED
        if provenance == ProvenanceKind.DIRECT_AST_GIT:
            existing.provenance = ProvenanceKind.DIRECT_AST_GIT
        if uncertainty and uncertainty not in existing.uncertainty:
            existing.uncertainty = (
                f"{existing.uncertainty}; {uncertainty}".strip("; ")
                if existing.uncertainty
                else uncertainty
            )
        if metadata:
            for k, v in metadata.items():
                if k == "in_loop":
                    existing.metadata[k] = bool(existing.metadata.get(k, False)) or bool(v)
                else:
                    existing.metadata.setdefault(k, v)
        return edge_id

    def mark_edge_removed_in_branch(self, edge_id: str, branch: BranchSide) -> None:
        """Record explicitly that an edge present in Base B was removed in branch X or Y."""
        edge = self._edges.get(edge_id)
        if edge is not None and branch not in edge.removed_in_branches:
            edge.removed_in_branches.append(branch)

    def finalize_combined_provenance(self) -> None:
        """Propagate active XY provenance only for edges not removed in X or Y."""
        for edge in self._edges.values():
            if BranchSide.BRANCH_X in edge.removed_in_branches:
                continue
            if BranchSide.BRANCH_Y in edge.removed_in_branches:
                continue
            has_b = BranchSide.BASE in edge.branches
            has_x = BranchSide.BRANCH_X in edge.branches
            has_y = BranchSide.BRANCH_Y in edge.branches
            if (has_b or has_x or has_y) and BranchSide.COMBINED not in edge.branches:
                edge.branches.append(BranchSide.COMBINED)

    def get_node(self, node_id: str) -> GraphNode | None:
        m = self._nodes.get(node_id)
        return m.freeze() if m is not None else None

    def get_edge(self, edge_id: str) -> GraphEdge | None:
        m = self._edges.get(edge_id)
        return m.freeze() if m is not None else None

    def nodes(self) -> tuple[GraphNode, ...]:
        return tuple(self._nodes[nid].freeze() for nid in sorted(self._nodes))

    def edges(self) -> tuple[GraphEdge, ...]:
        return tuple(self._edges[eid].freeze() for eid in sorted(self._edges))

    def outgoing_edges(
        self,
        node_id: str,
        *,
        active_in_combined_only: bool = True,
        allowed_types: set[GraphEdgeType] | None = None,
    ) -> tuple[GraphEdge, ...]:
        out: list[GraphEdge] = []
        for eid in self._outgoing.get(node_id, ()):
            e = self._edges[eid].freeze()
            if active_in_combined_only and (
                BranchSide.BRANCH_X in e.removed_in_branches
                or BranchSide.BRANCH_Y in e.removed_in_branches
            ):
                continue
            if allowed_types is not None and e.edge_type not in allowed_types:
                continue
            out.append(e)
        out.sort(key=lambda e: (_EDGE_WEIGHT_ORDER.get(e.edge_type, 99), e.target_id, e.edge_id))
        return tuple(out)

    def incoming_edges(
        self,
        node_id: str,
        *,
        active_in_combined_only: bool = True,
        allowed_types: set[GraphEdgeType] | None = None,
    ) -> tuple[GraphEdge, ...]:
        out: list[GraphEdge] = []
        for eid in self._incoming.get(node_id, ()):
            e = self._edges[eid].freeze()
            if active_in_combined_only and (
                BranchSide.BRANCH_X in e.removed_in_branches
                or BranchSide.BRANCH_Y in e.removed_in_branches
            ):
                continue
            if allowed_types is not None and e.edge_type not in allowed_types:
                continue
            out.append(e)
        out.sort(key=lambda e: (_EDGE_WEIGHT_ORDER.get(e.edge_type, 99), e.source_id, e.edge_id))
        return tuple(out)

    def find_bounded_paths(
        self,
        start_id: str,
        target_id: str,
        *,
        max_hops: int = 4,
        max_paths: int = 16,
        undirected_resource_bridge: bool = True,
    ) -> BoundedPathResult:
        """Discover bounded cycle-safe paths up to ``max_hops`` edges deterministically."""
        if start_id not in self._nodes or target_id not in self._nodes or start_id == target_id:
            return BoundedPathResult(paths=(), truncated=False)

        found: list[tuple[GraphEdge, ...]] = []
        truncated = False
        queue: deque[tuple[str, tuple[GraphEdge, ...], frozenset[str]]] = deque(
            [(start_id, (), frozenset({start_id}))]
        )
        visited_states = 0
        max_states = max(64, max_paths * 40)

        while queue:
            cur_id, path_edges, visited = queue.popleft()
            visited_states += 1
            if visited_states > max_states:
                truncated = True
                break
            if len(path_edges) >= max_hops:
                continue

            next_steps: list[tuple[GraphEdge, str]] = []
            for edge in self.outgoing_edges(cur_id, active_in_combined_only=True):
                if edge.edge_type in {
                    GraphEdgeType.CHANGES,
                    GraphEdgeType.CONTAINS,
                    GraphEdgeType.DEFINES,
                }:
                    continue
                next_steps.append((edge, edge.target_id))

            # Allow traversing incoming edges from shared resources/states/callees in bounded BFS
            cur_node = self._nodes[cur_id]
            if undirected_resource_bridge and cur_node.node_type in {
                GraphNodeType.SQL_RESOURCE,
                GraphNodeType.CACHE_RESOURCE,
                GraphNodeType.SHARED_STATE,
                GraphNodeType.SYMBOL,
            }:
                for edge in self.incoming_edges(cur_id, active_in_combined_only=True):
                    if edge.edge_type in {
                        GraphEdgeType.CHANGES,
                        GraphEdgeType.CONTAINS,
                        GraphEdgeType.DEFINES,
                    }:
                        continue
                    next_steps.append((edge, edge.source_id))

            next_steps.sort(key=lambda item: (item[0].edge_id, item[1]))
            for edge, nxt_id in next_steps:
                if nxt_id in visited:
                    continue
                new_path = (*path_edges, edge)
                if nxt_id == target_id:
                    found.append(new_path)
                    if len(found) >= max_paths:
                        truncated = True
                        return BoundedPathResult(paths=tuple(found), truncated=truncated)
                elif len(new_path) < max_hops:
                    queue.append((nxt_id, new_path, visited | {nxt_id}))
                else:
                    # Stopped by hop limit before target
                    if nxt_id != target_id:
                        truncated = True

        return BoundedPathResult(paths=tuple(found), truncated=truncated)

    def extract_subgraph(self, seed_node_ids: set[str], *, hops: int = 1) -> ChangeImpactGraph:
        """Return a deterministic subgraph containing ``seed_node_ids`` and bounded neighbors."""
        keep_nodes: set[str] = {nid for nid in seed_node_ids if nid in self._nodes}
        frontier = set(keep_nodes)
        for _ in range(max(0, hops)):
            nxt: set[str] = set()
            for nid in sorted(frontier):
                for e in self.outgoing_edges(nid, active_in_combined_only=False):
                    if e.target_id not in keep_nodes:
                        nxt.add(e.target_id)
                for e in self.incoming_edges(nid, active_in_combined_only=False):
                    if e.source_id not in keep_nodes:
                        nxt.add(e.source_id)
            keep_nodes.update(nxt)
            frontier = nxt

        sub = ChangeImpactGraph()
        for nid in sorted(keep_nodes):
            n = self._nodes[nid].freeze()
            sub._nodes[nid] = _MutableNode(
                node_id=n.node_id,
                node_type=n.node_type,
                label=n.label,
                revisions=list(n.revisions),
                branches=list(n.branches),
                path=n.path,
                location=n.location,
                resolution_status=n.resolution_status,
                uncertainty=n.uncertainty,
                metadata=dict(n.metadata),
            )
        for eid in sorted(self._edges):
            e = self._edges[eid].freeze()
            if e.source_id in keep_nodes and e.target_id in keep_nodes:
                sub._edges[eid] = _MutableEdge(
                    edge_id=e.edge_id,
                    source_id=e.source_id,
                    target_id=e.target_id,
                    edge_type=e.edge_type,
                    provenance=e.provenance,
                    resolution_status=e.resolution_status,
                    revisions=list(e.revisions),
                    branches=list(e.branches),
                    removed_in_branches=list(e.removed_in_branches),
                    evidence=list(e.evidence),
                    uncertainty=e.uncertainty,
                    metadata=dict(e.metadata),
                )
                sub._outgoing[e.source_id].append(eid)
                sub._incoming[e.target_id].append(eid)
        return sub

    def summary_stats(self) -> dict[str, Any]:
        """Compute node and edge counts broken down by type and provenance."""
        node_counts: dict[str, int] = defaultdict(int)
        for n in self._nodes.values():
            node_counts[n.node_type.value] += 1
        edge_counts: dict[str, int] = defaultdict(int)
        prov_counts: dict[str, int] = defaultdict(int)
        removed_edges = 0
        for e in self._edges.values():
            edge_counts[e.edge_type.value] += 1
            prov_counts[e.provenance.value] += 1
            if e.removed_in_branches:
                removed_edges += 1
        return {
            "node_count": len(self._nodes),
            "edge_count": len(self._edges),
            "removed_in_branch_edge_count": removed_edges,
            "nodes_by_type": dict(sorted(node_counts.items())),
            "edges_by_type": dict(sorted(edge_counts.items())),
            "edges_by_provenance": dict(sorted(prov_counts.items())),
        }

    def to_dict(self) -> dict[str, Any]:
        """Serialize nodes, edges, and summary counts deterministically for JSON output."""
        from mergeflow.models import serialize_value

        return {
            "schema_version": "cp2-graph-v1",
            "representation": "unified_revision_aware_directed_graph",
            "summary": self.summary_stats(),
            "nodes": [serialize_value(n) for n in self.nodes()],
            "edges": [serialize_value(e) for e in self.edges()],
        }


def populate_revision_into_graph(
    *,
    graph: ChangeImpactGraph,
    revision_sha: str,
    branch: BranchSide,
    symbol_index: RevisionSymbolIndex,
    diff_summary: BranchDiffSummary | None = None,
    symbol_changes: tuple[SymbolChange, ...] = (),
    imports: tuple[Any, ...] = (),
    calls: tuple[Any, ...] = (),
    shared_states: tuple[Any, ...] = (),
    sql_accesses: tuple[Any, ...] = (),
    cache_accesses: tuple[Any, ...] = (),
    include_symbols: bool = True,
    include_calls_imports: bool = True,
    include_resources: bool = True,
) -> set[str]:
    """Add one revision's nodes and edges into the unified graph; return edge IDs observed."""
    observed_edges: set[str] = set()
    rev_node_id = f"rev:{branch.value}:{revision_sha[:12]}"
    graph.add_node(
        node_id=rev_node_id,
        node_type=GraphNodeType.REVISION,
        label=f"{branch.value}@{revision_sha[:12]}",
        revision_sha=revision_sha,
        branch=branch,
    )

    if diff_summary is not None:
        branch_node_id = f"branch_change:{branch.value}"
        graph.add_node(
            node_id=branch_node_id,
            node_type=GraphNodeType.BRANCH_CHANGE,
            label=f"Branch {branch.value} Changes",
            revision_sha=revision_sha,
            branch=branch,
        )
        for fc in diff_summary.file_changes:
            file_node_id = f"file:{fc.effective_path}"
            graph.add_node(
                node_id=file_node_id,
                node_type=GraphNodeType.FILE,
                label=fc.effective_path,
                revision_sha=revision_sha,
                branch=branch,
                path=fc.effective_path,
                resolution_status=fc.resolution_status,
                uncertainty=fc.uncertainty,
                metadata={"change_type": fc.change_type.value, "is_binary": fc.is_binary},
            )
            eid = graph.add_edge(
                source_id=branch_node_id,
                target_id=file_node_id,
                edge_type=GraphEdgeType.CHANGES,
                provenance=ProvenanceKind.DIRECT_AST_GIT,
                resolution_status=fc.resolution_status,
                revision_sha=revision_sha,
                branch=branch,
                uncertainty=fc.uncertainty,
            )
            observed_edges.add(eid)

        for sc in symbol_changes:
            if sc.change_kind in {SymbolChangeKind.UNCHANGED}:
                continue
            sym_node_id = f"sym:{sc.qualified_name}"
            graph.add_node(
                node_id=sym_node_id,
                node_type=GraphNodeType.SYMBOL,
                label=sc.qualified_name,
                revision_sha=revision_sha,
                branch=branch,
                path=sc.path,
                location=sc.new_location or sc.old_location,
                resolution_status=sc.resolution_status,
                uncertainty=sc.uncertainty,
                metadata={"change_kind": sc.change_kind.value, "kind": sc.kind.value},
            )
            eid = graph.add_edge(
                source_id=branch_node_id,
                target_id=sym_node_id,
                edge_type=GraphEdgeType.CHANGES,
                provenance=ProvenanceKind.DIRECT_AST_GIT,
                resolution_status=sc.resolution_status,
                revision_sha=revision_sha,
                branch=branch,
                evidence=sc.evidence,
                uncertainty=sc.uncertainty,
                metadata={"structural_changed": sc.structural_changed},
            )
            observed_edges.add(eid)

    if not include_symbols:
        return observed_edges

    for rel_path, parsed in sorted(symbol_index.modules_by_path.items()):
        file_node_id = f"file:{rel_path}"
        graph.add_node(
            node_id=file_node_id,
            node_type=GraphNodeType.FILE,
            label=rel_path,
            revision_sha=revision_sha,
            branch=branch,
            path=rel_path,
        )
        mod_node_id = f"mod:{parsed.module_name}"
        graph.add_node(
            node_id=mod_node_id,
            node_type=GraphNodeType.MODULE,
            label=parsed.module_name,
            revision_sha=revision_sha,
            branch=branch,
            path=rel_path,
        )
        eid = graph.add_edge(
            source_id=file_node_id,
            target_id=mod_node_id,
            edge_type=GraphEdgeType.DEFINES,
            provenance=ProvenanceKind.DIRECT_AST_GIT,
            resolution_status=ResolutionStatus.RESOLVED,
            revision_sha=revision_sha,
            branch=branch,
        )
        observed_edges.add(eid)

        for sym in parsed.symbols:
            if sym.identity.kind.value == "module":
                continue
            sym_node_id = f"sym:{sym.identity.qualified_name}"
            graph.add_node(
                node_id=sym_node_id,
                node_type=GraphNodeType.SYMBOL,
                label=sym.identity.qualified_name,
                revision_sha=revision_sha,
                branch=branch,
                path=rel_path,
                location=sym.location,
                metadata={"kind": sym.identity.kind.value},
            )
            parent_q = sym.identity.parent_qualified_name
            parent_id = f"mod:{parent_q}" if parent_q == parsed.module_name else f"sym:{parent_q}"
            c_eid = graph.add_edge(
                source_id=parent_id,
                target_id=sym_node_id,
                edge_type=GraphEdgeType.CONTAINS,
                provenance=ProvenanceKind.DIRECT_AST_GIT,
                resolution_status=ResolutionStatus.RESOLVED,
                revision_sha=revision_sha,
                branch=branch,
            )
            observed_edges.add(c_eid)

    if include_calls_imports:
        for imp in imports:
            src_id = f"mod:{imp.source_module}"
            if imp.resolved_target and imp.resolution_status != ResolutionStatus.UNRESOLVED:
                if imp.resolved_target in symbol_index.symbols_by_qname:
                    tgt_id = f"sym:{imp.resolved_target}"
                    tgt_type = GraphNodeType.SYMBOL
                else:
                    tgt_id = f"mod:{imp.resolved_target}"
                    tgt_type = GraphNodeType.MODULE
                prov = ProvenanceKind.STATICALLY_RESOLVED
            else:
                tgt_id = f"unresolved:import:{imp.imported_module}"
                tgt_type = GraphNodeType.UNRESOLVED_RESOURCE
                prov = ProvenanceKind.UNRESOLVED
            graph.add_node(
                node_id=tgt_id,
                node_type=tgt_type,
                label=imp.resolved_target or imp.imported_module,
                revision_sha=revision_sha,
                branch=branch,
                resolution_status=imp.resolution_status,
                uncertainty=imp.uncertainty,
            )
            i_eid = graph.add_edge(
                source_id=src_id,
                target_id=tgt_id,
                edge_type=GraphEdgeType.IMPORTS,
                provenance=prov,
                resolution_status=imp.resolution_status,
                revision_sha=revision_sha,
                branch=branch,
                evidence=imp.evidence,
                uncertainty=imp.uncertainty,
            )
            observed_edges.add(i_eid)

        for call in calls:
            src_id = f"sym:{call.caller_symbol}"
            if call.target_symbol and call.resolution_status == ResolutionStatus.RESOLVED:
                tgt_id = f"sym:{call.target_symbol}"
                tgt_type = GraphNodeType.SYMBOL
                prov = ProvenanceKind.STATICALLY_RESOLVED
            else:
                tgt_id = f"unresolved:call:{call.call_expression}"
                tgt_type = GraphNodeType.UNRESOLVED_RESOURCE
                prov = ProvenanceKind.UNRESOLVED
            graph.add_node(
                node_id=tgt_id,
                node_type=tgt_type,
                label=call.target_symbol or call.call_expression,
                revision_sha=revision_sha,
                branch=branch,
                resolution_status=call.resolution_status,
                uncertainty=call.uncertainty,
            )
            c_eid = graph.add_edge(
                source_id=src_id,
                target_id=tgt_id,
                edge_type=GraphEdgeType.CALLS,
                provenance=prov,
                resolution_status=call.resolution_status,
                revision_sha=revision_sha,
                branch=branch,
                evidence=call.evidence,
                uncertainty=call.uncertainty,
                metadata={"in_loop": call.in_loop},
            )
            observed_edges.add(c_eid)

    if include_resources:
        cache_ids_by_symbol: dict[str, set[str]] = defaultdict(set)
        sql_read_ids_by_symbol: dict[str, set[str]] = defaultdict(set)

        for ca in cache_accesses:
            src_id = f"sym:{ca.symbol}"
            cache_node_id = f"cache:{ca.cache_resource_id}"
            cache_ids_by_symbol[ca.symbol].add(ca.cache_resource_id)
            graph.add_node(
                node_id=cache_node_id,
                node_type=GraphNodeType.CACHE_RESOURCE,
                label=ca.cache_resource_id,
                revision_sha=revision_sha,
                branch=branch,
                resolution_status=ca.resolution_status,
                uncertainty=ca.uncertainty,
            )
            if ca.operation.value == "lookup":
                etype = GraphEdgeType.CACHE_LOOKUP
            elif ca.operation.value == "populate":
                etype = GraphEdgeType.CACHE_POPULATE
            else:
                etype = GraphEdgeType.CACHE_INVALIDATE
            ca_eid = graph.add_edge(
                source_id=src_id,
                target_id=cache_node_id,
                edge_type=etype,
                provenance=ProvenanceKind.DIRECT_AST_GIT,
                resolution_status=ca.resolution_status,
                revision_sha=revision_sha,
                branch=branch,
                evidence=ca.evidence,
                uncertainty=ca.uncertainty,
            )
            observed_edges.add(ca_eid)

        for ss in shared_states:
            if ss.is_handle_receiver:
                continue
            # Avoid duplicating cache resources already emitted cleanly as CACHE_RESOURCE
            if any(
                ca.cache_resource_id == ss.resource_id and ca.symbol == ss.symbol
                for ca in cache_accesses
            ):
                continue
            src_id = f"sym:{ss.symbol}"
            st_node_id = f"state_node:{ss.resource_id}"
            graph.add_node(
                node_id=st_node_id,
                node_type=GraphNodeType.SHARED_STATE,
                label=ss.resource_id,
                revision_sha=revision_sha,
                branch=branch,
                resolution_status=ss.resolution_status,
                uncertainty=ss.uncertainty,
            )
            if ss.access_kind.value == "read":
                etype = GraphEdgeType.READS
            elif ss.access_kind.value in {"write", "init"}:
                etype = GraphEdgeType.WRITES
            else:
                etype = GraphEdgeType.MUTATES
            ss_eid = graph.add_edge(
                source_id=src_id,
                target_id=st_node_id,
                edge_type=etype,
                provenance=ProvenanceKind.STATICALLY_RESOLVED,
                resolution_status=ss.resolution_status,
                revision_sha=revision_sha,
                branch=branch,
                evidence=ss.evidence,
                uncertainty=ss.uncertainty,
            )
            observed_edges.add(ss_eid)

        for sq in sql_accesses:
            src_id = f"sym:{sq.symbol}"
            if sq.table_name is None or sq.resolution_status == ResolutionStatus.UNRESOLVED:
                res_node_id = f"unresolved_sql:{sq.resource_id}"
                res_node_type = GraphNodeType.UNRESOLVED_RESOURCE
                prov = ProvenanceKind.UNRESOLVED
                etype = GraphEdgeType.READS
            else:
                res_node_id = f"sql:{sq.resource_id}"
                res_node_type = GraphNodeType.SQL_RESOURCE
                prov = (
                    ProvenanceKind.STATICALLY_RESOLVED
                    if sq.resolution_status == ResolutionStatus.RESOLVED
                    else ProvenanceKind.HEURISTICALLY_INFERRED
                )
                etype = GraphEdgeType.WRITES if sq.is_write else GraphEdgeType.READS
                if sq.is_read:
                    sql_read_ids_by_symbol[sq.symbol].add(sq.resource_id)

            graph.add_node(
                node_id=res_node_id,
                node_type=res_node_type,
                label=sq.resource_id,
                revision_sha=revision_sha,
                branch=branch,
                resolution_status=sq.resolution_status,
                uncertainty=sq.uncertainty,
                metadata={"database_context": sq.database_context},
            )
            sq_eid = graph.add_edge(
                source_id=src_id,
                target_id=res_node_id,
                edge_type=etype,
                provenance=prov,
                resolution_status=sq.resolution_status,
                revision_sha=revision_sha,
                branch=branch,
                evidence=sq.evidence,
                uncertainty=sq.uncertainty,
                metadata={"in_loop": sq.in_loop, "operation": sq.operation.value},
            )
            observed_edges.add(sq_eid)

        # Heuristic link: when one symbol reads SQL table T and populates cache C
        for sym_qname, sql_ids in sorted(sql_read_ids_by_symbol.items()):
            for ca in cache_accesses:
                if ca.symbol != sym_qname or ca.operation.value != "populate":
                    continue
                for sql_rid in sorted(sql_ids):
                    p_eid = graph.add_edge(
                        source_id=f"sql:{sql_rid}",
                        target_id=f"cache:{ca.cache_resource_id}",
                        edge_type=GraphEdgeType.POSSIBLE_DATA_DEPENDENCY,
                        provenance=ProvenanceKind.HEURISTICALLY_INFERRED,
                        resolution_status=ResolutionStatus.PARTIAL,
                        revision_sha=revision_sha,
                        branch=branch,
                        evidence=ca.evidence,
                        uncertainty=(
                            f"Heuristic: {sym_qname} reads {sql_rid} and populates "
                            f"{ca.cache_resource_id}; runtime invalidation paths may "
                            "exist elsewhere."
                        ),
                    )
                    observed_edges.add(p_eid)

    return observed_edges
