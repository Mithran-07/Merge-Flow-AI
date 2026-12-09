"""Synthetic Git fixture repository builder and disposable worktree manager."""

from __future__ import annotations

import difflib
import shutil
import tempfile
from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

from mergeflow.errors import (
    GitOperationError,
    InfrastructureError,
    PatchApplicationError,
    PatchValidationError,
)
from mergeflow.models import FixtureRepoInfo, RunOutcome
from mergeflow.repository.git import (
    SYNTHETIC_AUTHOR_EMAIL,
    SYNTHETIC_AUTHOR_NAME,
    SYNTHETIC_COMMIT_DATE,
    assert_disposable_fixture_path,
    run_git,
)

_SYNTHETIC_COMMIT_ENV = {
    "GIT_AUTHOR_NAME": SYNTHETIC_AUTHOR_NAME,
    "GIT_AUTHOR_EMAIL": SYNTHETIC_AUTHOR_EMAIL,
    "GIT_AUTHOR_DATE": SYNTHETIC_COMMIT_DATE,
    "GIT_COMMITTER_NAME": SYNTHETIC_AUTHOR_NAME,
    "GIT_COMMITTER_EMAIL": SYNTHETIC_AUTHOR_EMAIL,
    "GIT_COMMITTER_DATE": SYNTHETIC_COMMIT_DATE,
}


def compute_unified_diff(
    base_files: Mapping[str, str],
    patched_files: Mapping[str, str],
) -> str:
    """Produce a deterministic Git-compatible unified diff between two file trees."""
    all_paths = sorted(set(base_files) | set(patched_files))
    chunks: list[str] = []
    for rel_path in all_paths:
        before = base_files.get(rel_path)
        after = patched_files.get(rel_path)
        if before == after:
            continue
        before_lines = [] if before is None else before.splitlines(keepends=True)
        after_lines = [] if after is None else after.splitlines(keepends=True)
        from_file = "/dev/null" if before is None else f"a/{rel_path}"
        to_file = "/dev/null" if after is None else f"b/{rel_path}"
        diff_lines = list(
            difflib.unified_diff(
                before_lines,
                after_lines,
                fromfile=from_file,
                tofile=to_file,
                n=3,
            )
        )
        if not diff_lines:
            continue
        chunks.append(f"diff --git a/{rel_path} b/{rel_path}\n")
        chunks.extend(diff_lines)
        if not chunks[-1].endswith("\n"):
            chunks.append("\n")
    return "".join(chunks)


def _normalize_diff_path(raw_token: str) -> str:
    token = raw_token.strip().split("\t", 1)[0]
    if token == "/dev/null":
        return token
    if token.startswith(("a/", "b/")):
        return token[2:]
    raise PatchValidationError(f"Patch path must use a/ or b/ prefix: {token!r}")


def extract_patch_target_paths(patch_diff: str) -> tuple[str, ...]:
    """Parse and validate target file paths declared inside a unified diff."""
    if not patch_diff.strip():
        raise PatchValidationError("Candidate patch diff is empty.")

    targets: list[str] = []
    seen: set[str] = set()
    for line in patch_diff.splitlines():
        if line.startswith("diff --git "):
            parts = line.split()
            if len(parts) < 4:
                raise PatchValidationError(f"Malformed diff header: {line!r}")
            for raw in (parts[2], parts[3]):
                rel = _normalize_diff_path(raw)
                if rel != "/dev/null" and rel not in seen:
                    seen.add(rel)
                    targets.append(rel)
        elif line.startswith(("--- ", "+++ ")):
            raw = line[4:]
            rel = _normalize_diff_path(raw)
            if rel != "/dev/null" and rel not in seen:
                seen.add(rel)
                targets.append(rel)
        elif line.startswith(("rename from ", "rename to ", "copy from ", "copy to ")):
            rel = line.split(" ", 2)[2].strip()
            if rel not in seen:
                seen.add(rel)
                targets.append(rel)

    if not targets:
        raise PatchValidationError("No target file paths found inside candidate patch diff.")

    for path in targets:
        if path.startswith(("/", "\\")) or ".." in Path(path).parts or "\\" in path:
            raise PatchValidationError(f"Unsafe target path in candidate patch: {path!r}")

    return tuple(targets)


def validate_patch_targets(
    patch_diff: str,
    allowed_paths: Collection[str],
) -> tuple[str, ...]:
    """Ensure every file touched by ``patch_diff`` is permitted by ``allowed_paths``."""
    targets = extract_patch_target_paths(patch_diff)
    allowed_set = {Path(p).as_posix() for p in allowed_paths}
    disallowed = [p for p in targets if Path(p).as_posix() not in allowed_set]
    if disallowed:
        raise PatchValidationError(
            f"Candidate patch targets disallowed path(s): {', '.join(disallowed)}"
        )
    return targets


def _sync_worktree_files(repo_dir: Path, desired_files: Mapping[str, str]) -> None:
    """Replace tracked non-.git files inside a disposable fixture repository."""
    for child in list(repo_dir.iterdir()):
        if child.name == ".git":
            continue
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()

    for rel_path, content in desired_files.items():
        rel_obj = Path(rel_path)
        if rel_obj.is_absolute() or ".." in rel_obj.parts:
            raise InfrastructureError(f"Unsafe fixture file path: {rel_path!r}")
        dest = repo_dir / rel_obj
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")


class SyntheticRepoBuilder:
    """Creates disposable, real Git repositories for two-branch integration scenarios."""

    def __init__(self, main_repo_root: Path | None = None) -> None:
        self._main_repo_root = main_repo_root

    def build_fixture_repo(
        self,
        *,
        scenario_id: str,
        repo_dir: Path,
        base_files: Mapping[str, str],
        branch_x_files: Mapping[str, str],
        branch_y_files: Mapping[str, str],
    ) -> FixtureRepoInfo:
        """Build real Git commits B, X, Y and real merged XY (or detect conflict)."""
        safe_dir = assert_disposable_fixture_path(repo_dir, self._main_repo_root)
        safe_dir.mkdir(parents=True, exist_ok=True)

        run_git(["init", "-b", "main"], cwd=safe_dir)
        run_git(["config", "user.name", SYNTHETIC_AUTHOR_NAME], cwd=safe_dir)
        run_git(["config", "user.email", SYNTHETIC_AUTHOR_EMAIL], cwd=safe_dir)
        run_git(["config", "commit.gpgsign", "false"], cwd=safe_dir)

        _sync_worktree_files(safe_dir, base_files)
        run_git(["add", "-A"], cwd=safe_dir)
        run_git(
            ["commit", "--allow-empty", "-m", f"{scenario_id}: base revision B"],
            cwd=safe_dir,
            env=_SYNTHETIC_COMMIT_ENV,
        )
        base_sha = run_git(["rev-parse", "HEAD"], cwd=safe_dir).stdout.strip()

        run_git(["checkout", "-b", "branch-x", base_sha], cwd=safe_dir)
        _sync_worktree_files(safe_dir, branch_x_files)
        run_git(["add", "-A"], cwd=safe_dir)
        run_git(
            ["commit", "--allow-empty", "-m", f"{scenario_id}: branch X feature"],
            cwd=safe_dir,
            env=_SYNTHETIC_COMMIT_ENV,
        )
        branch_x_sha = run_git(["rev-parse", "HEAD"], cwd=safe_dir).stdout.strip()

        run_git(["checkout", "-b", "branch-y", base_sha], cwd=safe_dir)
        _sync_worktree_files(safe_dir, branch_y_files)
        run_git(["add", "-A"], cwd=safe_dir)
        run_git(
            ["commit", "--allow-empty", "-m", f"{scenario_id}: branch Y feature"],
            cwd=safe_dir,
            env=_SYNTHETIC_COMMIT_ENV,
        )
        branch_y_sha = run_git(["rev-parse", "HEAD"], cwd=safe_dir).stdout.strip()

        manager = RepositoryManager(safe_dir, main_repo_root=self._main_repo_root)
        merge_base_sha = manager.resolve_merge_base("branch-x", "branch-y")
        if merge_base_sha != base_sha:
            raise InfrastructureError(
                f"{scenario_id}: unexpected merge-base {merge_base_sha} != {base_sha}"
            )
        is_independent, reason = manager.validate_independent_ancestry(
            "branch-x",
            "branch-y",
            expected_base=base_sha,
        )
        if not is_independent:
            raise InfrastructureError(f"{scenario_id}: invalid branch ancestry: {reason}")

        run_git(["checkout", "-b", "integrated-xy", "branch-x"], cwd=safe_dir)
        merge_res = run_git(
            ["merge", "--no-edit", "branch-y"],
            cwd=safe_dir,
            env=_SYNTHETIC_COMMIT_ENV,
            check=False,
        )
        if merge_res.returncode != 0:
            conflict_out = run_git(
                ["diff", "--name-only", "--diff-filter=U"],
                cwd=safe_dir,
                check=False,
            ).stdout
            conflict_files = tuple(
                line.strip() for line in conflict_out.splitlines() if line.strip()
            )
            run_git(["merge", "--abort"], cwd=safe_dir, check=False)
            diag = (merge_res.stderr or merge_res.stdout).strip()
            return FixtureRepoInfo(
                scenario_id=scenario_id,
                repo_dir=str(safe_dir),
                base_sha=base_sha,
                branch_x_sha=branch_x_sha,
                branch_y_sha=branch_y_sha,
                merge_base_sha=merge_base_sha,
                combined_sha=None,
                merge_clean=False,
                outcome=RunOutcome.UNSUPPORTED_TEXTUAL_CONFLICT,
                conflict_files=conflict_files,
                diagnostics=diag or "Textual merge conflict detected; automatic merge aborted.",
            )

        combined_sha = run_git(["rev-parse", "HEAD"], cwd=safe_dir).stdout.strip()
        return FixtureRepoInfo(
            scenario_id=scenario_id,
            repo_dir=str(safe_dir),
            base_sha=base_sha,
            branch_x_sha=branch_x_sha,
            branch_y_sha=branch_y_sha,
            merge_base_sha=merge_base_sha,
            combined_sha=combined_sha,
            merge_clean=True,
            outcome=None,
            conflict_files=(),
            diagnostics="",
        )


class RepositoryManager:
    """Manages ref resolution, disposable snapshots, and patch application in a fixture repo."""

    def __init__(self, repo_dir: Path, main_repo_root: Path | None = None) -> None:
        self._repo_dir = assert_disposable_fixture_path(repo_dir, main_repo_root)
        self._main_repo_root = main_repo_root

    @property
    def repo_dir(self) -> Path:
        """Return the validated disposable fixture repository path."""
        return self._repo_dir

    def resolve_ref(self, ref: str) -> str:
        """Resolve a Git ref to a full commit SHA, raising GitOperationError on failure."""
        result = run_git(["rev-parse", "--verify", f"{ref}^{{commit}}"], cwd=self._repo_dir)
        return result.stdout.strip()

    def resolve_merge_base(self, ref_x: str, ref_y: str) -> str:
        """Resolve the common merge base commit SHA for two refs."""
        result = run_git(["merge-base", ref_x, ref_y], cwd=self._repo_dir)
        return result.stdout.strip()

    def is_ancestor(self, ancestor_ref: str, descendant_ref: str) -> bool:
        """Return True if ``ancestor_ref`` is an ancestor of ``descendant_ref``."""
        result = run_git(
            ["merge-base", "--is-ancestor", ancestor_ref, descendant_ref],
            cwd=self._repo_dir,
            check=False,
        )
        if result.returncode == 0:
            return True
        if result.returncode == 1:
            return False
        raise GitOperationError(
            f"Ancestry check failed between {ancestor_ref} and {descendant_ref}",
            command=result.command,
            returncode=result.returncode,
            stdout=result.stdout,
            stderr=result.stderr,
        )

    def validate_independent_ancestry(
        self,
        ref_x: str,
        ref_y: str,
        *,
        expected_base: str | None = None,
    ) -> tuple[bool, str]:
        """Verify two branches diverge from a common base without being ancestors."""
        sha_x = self.resolve_ref(ref_x)
        sha_y = self.resolve_ref(ref_y)
        merge_base = self.resolve_merge_base(sha_x, sha_y)
        if expected_base is not None:
            expected_sha = self.resolve_ref(expected_base)
            if merge_base != expected_sha:
                return False, f"merge-base {merge_base} != expected base {expected_sha}"
        if sha_x == sha_y:
            return False, "branch X and branch Y resolve to the same commit"
        if self.is_ancestor(sha_x, sha_y):
            return False, f"{ref_x} is an ancestor of {ref_y}"
        if self.is_ancestor(sha_y, sha_x):
            return False, f"{ref_y} is an ancestor of {ref_x}"
        return True, "independent_branches"

    @contextmanager
    def checkout_disposable_snapshot(self, commit_sha: str) -> Iterator[Path]:
        """Materialize a fresh detached worktree snapshot and remove it on exit."""
        resolved_sha = self.resolve_ref(commit_sha)
        temp_parent = Path(tempfile.mkdtemp(prefix="mergeflow_snap_"))
        snap_dir = temp_parent / "worktree"
        added = False
        try:
            run_git(
                ["worktree", "add", "--detach", str(snap_dir), resolved_sha],
                cwd=self._repo_dir,
            )
            added = True
            yield snap_dir
        finally:
            if added:
                run_git(
                    ["worktree", "remove", "--force", str(snap_dir)],
                    cwd=self._repo_dir,
                    check=False,
                )
                run_git(["worktree", "prune"], cwd=self._repo_dir, check=False)
            shutil.rmtree(temp_parent, ignore_errors=True)

    def apply_candidate_patch(
        self,
        snapshot_dir: Path,
        patch_diff: str,
        allowed_paths: Collection[str],
    ) -> tuple[str, ...]:
        """Validate target paths and apply a candidate unified diff inside a snapshot."""
        safe_snap = assert_disposable_fixture_path(snapshot_dir, self._main_repo_root)
        declared_targets = validate_patch_targets(patch_diff, allowed_paths)

        try:
            run_git(["apply", "--check", "-"], cwd=safe_snap, input_text=patch_diff)
            run_git(["apply", "-"], cwd=safe_snap, input_text=patch_diff)
        except GitOperationError as exc:
            raise PatchApplicationError(f"Failed to apply candidate patch: {exc}") from exc

        status_res = run_git(["status", "--porcelain"], cwd=safe_snap)
        changed_paths: list[str] = []
        for raw_line in status_res.stdout.splitlines():
            if len(raw_line) >= 4:
                path_part = raw_line[3:].strip()
                if " -> " in path_part:
                    path_part = path_part.split(" -> ", 1)[1].strip()
                changed_paths.append(Path(path_part).as_posix())

        allowed_set = {Path(p).as_posix() for p in allowed_paths}
        unexpected = [p for p in changed_paths if p not in allowed_set]
        if unexpected:
            raise PatchValidationError(
                f"Applied patch modified disallowed path(s): {', '.join(unexpected)}"
            )
        if not changed_paths:
            raise PatchApplicationError("Candidate patch produced no effective file changes.")
        return declared_targets
