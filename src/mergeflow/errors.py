"""Explicit exception hierarchy for MergeFlow AI (CP1)."""

from __future__ import annotations

from collections.abc import Sequence


class MergeFlowError(Exception):
    """Base exception for MergeFlow AI runtime and evaluation errors."""


class GitOperationError(MergeFlowError):
    """Raised when a Git command fails or exceeds its timeout."""

    def __init__(
        self,
        message: str,
        *,
        command: Sequence[str] = (),
        returncode: int | None = None,
        stdout: str = "",
        stderr: str = "",
        timed_out: bool = False,
    ) -> None:
        super().__init__(message)
        self.command = tuple(command)
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.timed_out = timed_out


class TextualConflictError(GitOperationError):
    """Raised when a clean Git merge fails due to textual conflicts."""


class PatchValidationError(MergeFlowError):
    """Raised when a candidate patch targets disallowed or unsafe paths."""


class PatchApplicationError(MergeFlowError):
    """Raised when applying a candidate patch cleanly fails."""


class InvalidEvidenceError(MergeFlowError):
    """Raised when required evaluation observations are missing or malformed."""


class BudgetExhaustedError(MergeFlowError):
    """Raised when a search policy attempts an action past its frozen budget."""


class InfrastructureError(MergeFlowError):
    """Raised when repository setup, isolation, or runner mechanics fail."""


class ExecutionUnavailableError(InfrastructureError):
    """Raised when mandatory restricted execution prerequisites are unavailable."""


class ProviderError(MergeFlowError):
    """Raised when a model provider request fails or is unavailable."""


class ProviderTimeoutError(ProviderError):
    """Raised when a model provider call exceeds its configured timeout."""


class ResponseValidationError(MergeFlowError):
    """Raised when structured model output fails JSON or schema validation."""


class ToolAuthorizationError(MergeFlowError):
    """Raised when a controller rejects an unauthorized tool or argument."""


class InvalidStateTransitionError(MergeFlowError):
    """Raised when an invalid agent controller state transition is attempted."""


class UnknownScenarioError(MergeFlowError):
    """Raised when a requested benchmark scenario ID does not exist."""
