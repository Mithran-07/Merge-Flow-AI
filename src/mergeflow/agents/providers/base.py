"""Provider-independent model abstraction and strict structured-output validation."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from mergeflow.agents.models import (
    ControllerActionType,
    ModelRequest,
    ModelResponse,
    StructuredControllerAction,
    StructuredInvestigationOutput,
    StructuredRepairOutput,
    ValidationStatus,
)
from mergeflow.execution.models import (
    AstEditOperation,
    AstGuidedEdit,
    RepairRepresentation,
    StructuredFileEdit,
)

_FORBIDDEN_CONTROL_KEYS = frozenset(
    {
        "shell",
        "run_shell",
        "sudo",
        "override_budget",
        "disable_isolation",
        "reveal_final_checks",
        "exec_host",
    }
)


@dataclass(frozen=True)
class ProviderCapabilities:
    """Read-only summary of local or configured inference provider readiness."""

    provider_name: str
    is_mock: bool
    available: bool
    endpoint: str | None
    executable_found: bool
    version: str | None
    installed_models: tuple[str, ...]
    disk_manifest_models: tuple[str, ...]
    recommended_model: str | None
    blocker_reason: str | None = None
    manual_setup_commands: tuple[str, ...] = ()
    metadata: tuple[tuple[str, str], ...] = ()


class ModelProvider(ABC):
    """Provider-independent inference interface."""

    @property
    @abstractmethod
    def provider_name(self) -> str: ...

    @property
    @abstractmethod
    def is_mock(self) -> bool: ...

    @abstractmethod
    def inspect_capabilities(self) -> ProviderCapabilities: ...

    @abstractmethod
    def generate(self, request: ModelRequest) -> ModelResponse: ...


def validate_investigation_payload(
    payload: dict[str, Any],
) -> tuple[StructuredInvestigationOutput | None, list[str]]:
    """Validate structured Investigator JSON payload strictly."""
    errors: list[str] = []
    if _FORBIDDEN_CONTROL_KEYS & set(payload):
        errors.append("forbidden_control_keys_present")

    required_str = ("hypothesis_id", "expected_failure_mechanism", "uncertainty_statement")
    for key in required_str:
        val = payload.get(key)
        if not isinstance(val, str) or not val.strip():
            errors.append(f"missing_or_empty_string:{key}")

    required_lists = ("affected_symbols", "suspected_resources", "evidence_references")
    for key in required_lists:
        val = payload.get(key)
        if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
            errors.append(f"invalid_string_list:{key}")

    probe = payload.get("requested_diagnostic_probe")
    if probe is not None and (not isinstance(probe, str) or not probe.strip()):
        errors.append("invalid_requested_diagnostic_probe")

    if errors:
        return None, errors

    return (
        StructuredInvestigationOutput(
            hypothesis_id=payload["hypothesis_id"].strip(),
            affected_symbols=tuple(x.strip() for x in payload["affected_symbols"]),
            suspected_resources=tuple(x.strip() for x in payload["suspected_resources"]),
            evidence_references=tuple(x.strip() for x in payload["evidence_references"]),
            expected_failure_mechanism=payload["expected_failure_mechanism"].strip(),
            requested_diagnostic_probe=probe.strip() if isinstance(probe, str) else None,
            uncertainty_statement=payload["uncertainty_statement"].strip(),
            observed_facts=tuple(
                str(x).strip() for x in payload.get("observed_facts", []) if str(x).strip()
            ),
            static_inferences=tuple(
                str(x).strip() for x in payload.get("static_inferences", []) if str(x).strip()
            ),
            unresolved_questions=tuple(
                str(x).strip() for x in payload.get("unresolved_questions", []) if str(x).strip()
            ),
        ),
        [],
    )


def validate_repair_payload(
    payload: dict[str, Any],
    *,
    require_structured_edits: bool = False,
) -> tuple[StructuredRepairOutput | None, list[str]]:
    """Validate structured Joint Reconciler candidate repair or structured-edit JSON payload."""
    errors: list[str] = []
    if _FORBIDDEN_CONTROL_KEYS & set(payload):
        errors.append("forbidden_control_keys_present")

    for key in (
        "candidate_id",
        "parent_identity",
        "repair_hypothesis",
        "expected_behavioral_effect",
        "expected_resource_effect",
    ):
        val = payload.get(key)
        if not isinstance(val, str) or not val.strip():
            errors.append(f"missing_or_empty_string:{key}")

    raw_edits = payload.get("edits")
    raw_diff = payload.get("unified_diff")
    parsed_edits: list[StructuredFileEdit] = []

    use_edits = require_structured_edits or raw_edits is not None
    if use_edits:
        if not isinstance(raw_edits, list) or not raw_edits:
            errors.append("missing_or_empty_list:edits")
        else:
            for idx, item in enumerate(raw_edits):
                if not isinstance(item, dict):
                    errors.append(f"invalid_edit_object:edits[{idx}]")
                    continue
                if _FORBIDDEN_CONTROL_KEYS & set(item):
                    errors.append(f"forbidden_control_keys_present:edits[{idx}]")
                epath = item.get("path")
                eold = item.get("old_text")
                enew = item.get("new_text")
                if not isinstance(epath, str) or not epath.strip():
                    errors.append(f"missing_or_empty_string:edits[{idx}].path")
                if not isinstance(eold, str) or not eold:
                    errors.append(f"missing_or_empty_string:edits[{idx}].old_text")
                if not isinstance(enew, str):
                    errors.append(f"missing_string:edits[{idx}].new_text")
                if (
                    isinstance(epath, str)
                    and epath.strip()
                    and isinstance(eold, str)
                    and eold
                    and isinstance(enew, str)
                ):
                    parsed_edits.append(
                        StructuredFileEdit(path=epath.strip(), old_text=eold, new_text=enew)
                    )
    else:
        if not isinstance(raw_diff, str) or not raw_diff.strip():
            errors.append("missing_or_empty_string:unified_diff")

    for key in ("requested_development_checks", "known_risks"):
        val = payload.get(key)
        if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
            errors.append(f"invalid_string_list:{key}")

    if errors:
        return None, errors

    rep_mode = (
        RepairRepresentation.STRUCTURED_EDITS if parsed_edits else RepairRepresentation.UNIFIED_DIFF
    )
    return (
        StructuredRepairOutput(
            candidate_id=payload["candidate_id"].strip(),
            parent_identity=payload["parent_identity"].strip(),
            repair_hypothesis=payload["repair_hypothesis"].strip(),
            unified_diff=raw_diff if isinstance(raw_diff, str) else "",
            expected_behavioral_effect=payload["expected_behavioral_effect"].strip(),
            expected_resource_effect=payload["expected_resource_effect"].strip(),
            requested_development_checks=tuple(
                str(x).strip() for x in payload["requested_development_checks"] if str(x).strip()
            ),
            known_risks=tuple(str(x).strip() for x in payload["known_risks"] if str(x).strip()),
            edits=tuple(parsed_edits),
            repair_representation=rep_mode,
        ),
        [],
    )


def validate_ast_guided_repair_payload(
    payload: dict[str, Any],
) -> tuple[StructuredRepairOutput | None, list[str]]:
    """Validate structured Joint Reconciler AST-guided edit JSON payload strictly."""
    errors: list[str] = []
    if _FORBIDDEN_CONTROL_KEYS & set(payload):
        errors.append("forbidden_control_keys_present")

    for key in (
        "candidate_id",
        "parent_identity",
        "repair_hypothesis",
        "expected_behavioral_effect",
        "expected_resource_effect",
    ):
        val = payload.get(key)
        if not isinstance(val, str) or not val.strip():
            errors.append(f"missing_or_empty_string:{key}")

    raw_parent_cid = payload.get("parent_candidate_id", "XY")
    if not isinstance(raw_parent_cid, str) or not raw_parent_cid.strip():
        errors.append("invalid_string:parent_candidate_id")

    mech_expl = payload.get("mechanism_explanation", "")
    if mech_expl is not None and not isinstance(mech_expl, str):
        errors.append("invalid_string:mechanism_explanation")

    raw_edits = payload.get("edits")
    parsed_edits: list[AstGuidedEdit] = []
    if not isinstance(raw_edits, list) or not raw_edits:
        errors.append("missing_or_empty_list:edits")
    else:
        for idx, item in enumerate(raw_edits):
            if not isinstance(item, dict):
                errors.append(f"invalid_edit_object:edits[{idx}]")
                continue
            if _FORBIDDEN_CONTROL_KEYS & set(item):
                errors.append(f"forbidden_control_keys_present:edits[{idx}]")
            aid = item.get("anchor_id")
            raw_op = item.get("operation")
            rep_src = item.get("replacement_source")
            exp_sha = item.get("expected_source_sha256")
            if not isinstance(aid, str) or not aid.strip():
                errors.append(f"missing_or_empty_string:edits[{idx}].anchor_id")
            op_enum: AstEditOperation | None = None
            if not isinstance(raw_op, str) or not raw_op.strip():
                errors.append(f"missing_or_empty_string:edits[{idx}].operation")
            else:
                try:
                    op_enum = AstEditOperation(raw_op.strip())
                except ValueError:
                    errors.append(f"unknown_ast_edit_operation:edits[{idx}]:{raw_op}")
            if not isinstance(rep_src, str) or not rep_src.strip():
                errors.append(f"missing_or_empty_string:edits[{idx}].replacement_source")
            if exp_sha is not None and not isinstance(exp_sha, str):
                errors.append(f"invalid_string:edits[{idx}].expected_source_sha256")
            if (
                isinstance(aid, str)
                and aid.strip()
                and op_enum is not None
                and isinstance(rep_src, str)
                and rep_src.strip()
            ):
                clean_sha = (
                    exp_sha.strip() if isinstance(exp_sha, str) and exp_sha.strip() else None
                )
                parsed_edits.append(
                    AstGuidedEdit(
                        operation=op_enum,
                        anchor_id=aid.strip(),
                        replacement_source=rep_src,
                        expected_source_sha256=clean_sha,
                    )
                )

    for key in ("requested_development_checks", "known_risks"):
        val = payload.get(key)
        if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
            errors.append(f"invalid_string_list:{key}")

    if errors:
        return None, errors

    return (
        StructuredRepairOutput(
            candidate_id=payload["candidate_id"].strip(),
            parent_identity=payload["parent_identity"].strip(),
            repair_hypothesis=payload["repair_hypothesis"].strip(),
            unified_diff="",
            expected_behavioral_effect=payload["expected_behavioral_effect"].strip(),
            expected_resource_effect=payload["expected_resource_effect"].strip(),
            requested_development_checks=tuple(
                str(x).strip() for x in payload["requested_development_checks"] if str(x).strip()
            ),
            known_risks=tuple(str(x).strip() for x in payload["known_risks"] if str(x).strip()),
            edits=(),
            repair_representation=RepairRepresentation.AST_GUIDED,
            ast_edits=tuple(parsed_edits),
            parent_candidate_id=(
                raw_parent_cid.strip() if isinstance(raw_parent_cid, str) else "XY"
            ),
            mechanism_explanation=mech_expl.strip() if isinstance(mech_expl, str) else "",
        ),
        [],
    )


def validate_controller_action_payload(
    payload: dict[str, Any],
) -> tuple[StructuredControllerAction | None, list[str]]:
    """Validate structured Controller Action JSON payload."""
    errors: list[str] = []
    if _FORBIDDEN_CONTROL_KEYS & set(payload):
        errors.append("forbidden_control_keys_present")

    raw_action = payload.get("action")
    if not isinstance(raw_action, str):
        errors.append("missing_string:action")
        return None, errors

    try:
        action_enum = ControllerActionType(raw_action.strip())
    except ValueError:
        errors.append(f"unknown_controller_action:{raw_action}")
        return None, errors

    rationale = payload.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip():
        errors.append("missing_or_empty_string:rationale")

    arguments = payload.get("arguments", {})
    if not isinstance(arguments, dict):
        errors.append("invalid_object:arguments")

    if errors:
        return None, errors

    return (
        StructuredControllerAction(
            action=action_enum,
            rationale=rationale.strip(),
            arguments=dict(arguments),
        ),
        [],
    )


def parse_and_validate_response(
    raw_text: str,
    schema_name: str,
) -> tuple[dict[str, Any] | None, ValidationStatus, str]:
    """Parse raw model text as JSON object and enforce the requested schema."""
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            text = "\n".join(lines[1:-1]).strip()

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, ValidationStatus.MALFORMED_JSON, f"Invalid JSON output: {exc}"

    if not isinstance(parsed, dict):
        return None, ValidationStatus.SCHEMA_ERROR, "Model output root must be a JSON object."

    if schema_name == "investigation_response":
        _, errs = validate_investigation_payload(parsed)
    elif schema_name == "repair_response":
        _, errs = validate_repair_payload(parsed)
    elif schema_name == "structured_edit_repair_response":
        _, errs = validate_repair_payload(parsed, require_structured_edits=True)
    elif schema_name == "ast_guided_repair_response":
        _, errs = validate_ast_guided_repair_payload(parsed)
    elif schema_name == "controller_action":
        _, errs = validate_controller_action_payload(parsed)
    else:
        return None, ValidationStatus.SCHEMA_ERROR, f"Unknown response schema: {schema_name!r}"

    if errs:
        return None, ValidationStatus.SCHEMA_ERROR, "; ".join(errs)
    return parsed, ValidationStatus.VALID, ""
