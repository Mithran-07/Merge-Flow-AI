"""Model provider interfaces and implementations (mock test double + local Ollama)."""

from __future__ import annotations

from mergeflow.agents.providers.base import (
    ModelProvider,
    ProviderCapabilities,
    parse_and_validate_response,
    validate_controller_action_payload,
    validate_investigation_payload,
    validate_repair_payload,
)
from mergeflow.agents.providers.mock import MockModelProvider
from mergeflow.agents.providers.ollama import (
    DEFAULT_OLLAMA_ENDPOINT,
    OllamaProvider,
    inspect_ollama_capabilities,
    inspect_ollama_model_details,
)

__all__ = [
    "DEFAULT_OLLAMA_ENDPOINT",
    "ModelProvider",
    "MockModelProvider",
    "OllamaProvider",
    "ProviderCapabilities",
    "inspect_ollama_capabilities",
    "inspect_ollama_model_details",
    "parse_and_validate_response",
    "validate_controller_action_payload",
    "validate_investigation_payload",
    "validate_repair_payload",
]
