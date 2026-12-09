"""Static candidate metadata views and relationship helpers (no hidden outcomes)."""

from __future__ import annotations

from collections.abc import Sequence

from mergeflow.models import CandidatePatch, CandidateStaticMetadata


def strip_to_static_metadata(
    candidates: Sequence[CandidatePatch],
) -> tuple[CandidateStaticMetadata, ...]:
    """Extract only static candidate metadata safe for search-policy visibility."""
    return tuple(candidate.metadata for candidate in candidates)


class CandidateGraph:
    """Lightweight read-only index over static candidate family and refinement edges."""

    def __init__(self, metadata: Sequence[CandidateStaticMetadata]) -> None:
        self._items = tuple(metadata)
        self._by_id = {item.candidate_id: item for item in self._items}
        self._index_by_id = {item.candidate_id: idx for idx, item in enumerate(self._items)}
        self._children: dict[str, list[str]] = {item.candidate_id: [] for item in self._items}
        for item in self._items:
            if item.refines_candidate_id and item.refines_candidate_id in self._children:
                self._children[item.refines_candidate_id].append(item.candidate_id)

    def initial_order(self) -> tuple[CandidateStaticMetadata, ...]:
        """Return candidates in frozen initial order."""
        return self._items

    def order_index(self, candidate_id: str) -> int:
        """Return the frozen initial position index for deterministic tie-breaking."""
        return self._index_by_id[candidate_id]

    def get(self, candidate_id: str) -> CandidateStaticMetadata:
        """Return static metadata for a candidate ID."""
        return self._by_id[candidate_id]

    def refinement_children(self, candidate_id: str) -> tuple[str, ...]:
        """Return candidate IDs declaring ``refines_candidate_id == candidate_id``."""
        return tuple(self._children.get(candidate_id, ()))

    def related_ids(self, candidate_id: str) -> tuple[str, ...]:
        """Return direct refinement children plus declared static related neighbors."""
        meta = self._by_id[candidate_id]
        ordered: list[str] = []
        for cid in (*self.refinement_children(candidate_id), *meta.related_candidate_ids):
            if cid in self._by_id and cid != candidate_id and cid not in ordered:
                ordered.append(cid)
        return tuple(ordered)
