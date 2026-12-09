"""Real Git fixture generation and disposable snapshot management for CP1."""

from __future__ import annotations

from mergeflow.repository.git import (
    SYNTHETIC_AUTHOR_EMAIL,
    SYNTHETIC_AUTHOR_NAME,
    GitCommandResult,
    assert_disposable_fixture_path,
    run_git,
)
from mergeflow.repository.workspace import (
    RepositoryManager,
    SyntheticRepoBuilder,
    compute_unified_diff,
    extract_patch_target_paths,
    validate_patch_targets,
)

__all__ = [
    "SYNTHETIC_AUTHOR_EMAIL",
    "SYNTHETIC_AUTHOR_NAME",
    "GitCommandResult",
    "RepositoryManager",
    "SyntheticRepoBuilder",
    "assert_disposable_fixture_path",
    "compute_unified_diff",
    "extract_patch_target_paths",
    "run_git",
    "validate_patch_targets",
]
