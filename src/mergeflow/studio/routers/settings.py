"""Bounded runtime preferences endpoint preventing execution-boundary tampering."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from mergeflow.agents.models import StrategyName
from mergeflow.execution.models import RepairRepresentation
from mergeflow.studio.dependencies import CsrfStudioDep, StudioDep
from mergeflow.studio.errors import StudioError
from mergeflow.studio.schemas import SettingsModel, SettingsPatchRequest

router = APIRouter(prefix="/settings", tags=["settings"])

_DEFAULTS = SettingsModel().model_dump()


@router.get("", response_model=SettingsModel)
def get_settings(studio: StudioDep) -> SettingsModel:
    raw = studio.persistence.get_preferences(_DEFAULTS)
    return SettingsModel(**raw)


@router.patch("", response_model=SettingsModel)
def update_settings(req: SettingsPatchRequest, studio: CsrfStudioDep) -> SettingsModel:
    updates: dict[str, Any] = {}
    if req.theme is not None:
        if req.theme not in {"dark", "light"}:
            raise StudioError(
                code="INVALID_SETTING",
                message="Theme must be 'dark' or 'light'.",
                status_code=400,
            )
        updates["theme"] = req.theme
    if req.default_model is not None:
        models_info = studio.runtime_service.get_models()
        allowed = set(models_info.installed_models) | {
            "qwen2.5-coder:7b",
            "qwen2.5:3b-instruct",
            "mock-deterministic-v1",
        }
        if req.default_model not in allowed:
            raise StudioError(
                code="INVALID_SETTING",
                message=f"Model {req.default_model!r} is not installed/permitted locally.",
                status_code=400,
            )
        updates["default_model"] = req.default_model
    if req.default_strategy is not None:
        try:
            StrategyName(req.default_strategy)
        except ValueError as exc:
            raise StudioError(
                code="INVALID_SETTING",
                message=f"Unsupported strategy: {req.default_strategy!r}",
                status_code=400,
            ) from exc
        updates["default_strategy"] = req.default_strategy
    if req.default_repair_representation is not None:
        try:
            RepairRepresentation(req.default_repair_representation)
        except ValueError as exc:
            raise StudioError(
                code="INVALID_SETTING",
                message=f"Unsupported repair representation: {req.default_repair_representation!r}",
                status_code=400,
            ) from exc
        updates["default_repair_representation"] = req.default_repair_representation
    if req.default_max_candidates is not None:
        updates["default_max_candidates"] = req.default_max_candidates
    if req.default_wall_clock_seconds is not None:
        updates["default_wall_clock_seconds"] = req.default_wall_clock_seconds
    if req.compact_tables is not None:
        updates["compact_tables"] = req.compact_tables
    if req.default_event_filter is not None:
        if req.default_event_filter not in {
            "all",
            "investigation",
            "model",
            "tools",
            "repairs",
            "evaluation",
            "verification",
            "errors",
        }:
            raise StudioError(
                code="INVALID_SETTING",
                message="Invalid event filter preset.",
                status_code=400,
            )
        updates["default_event_filter"] = req.default_event_filter

    if updates:
        studio.persistence.update_preferences(updates)
    return SettingsModel(**studio.persistence.get_preferences(_DEFAULTS))
