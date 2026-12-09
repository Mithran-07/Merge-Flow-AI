"""Typed, length-bounded JSON-line IPC protocol for CP4 evaluator-worker isolation."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

PROTOCOL_VERSION = "cp4-exec-proto-v1"


class MessageType(StrEnum):
    """Explicitly permitted message categories between TrustedEvaluator and candidate worker."""

    INITIALIZE_APPLICATION = "INITIALIZE_APPLICATION"
    APPLICATION_INITIALIZED = "APPLICATION_INITIALIZED"
    INVOKE_APPLICATION_METHOD = "INVOKE_APPLICATION_METHOD"
    INSPECT_APPLICATION_STATE = "INSPECT_APPLICATION_STATE"
    RESOURCE_REQUEST = "RESOURCE_REQUEST"
    RESOURCE_RESPONSE = "RESOURCE_RESPONSE"
    APPLICATION_RESULT = "APPLICATION_RESULT"
    APPLICATION_ERROR = "APPLICATION_ERROR"
    SHUTDOWN = "SHUTDOWN"
    SHUTDOWN_ACK = "SHUTDOWN_ACK"


ALLOWED_WORKER_MESSAGE_TYPES: frozenset[MessageType] = frozenset(
    {
        MessageType.APPLICATION_INITIALIZED,
        MessageType.RESOURCE_REQUEST,
        MessageType.APPLICATION_RESULT,
        MessageType.APPLICATION_ERROR,
        MessageType.SHUTDOWN_ACK,
    }
)


@dataclass(frozen=True)
class ProtocolLimits:
    """Hard communication resource and size bounds enforced on worker IPC."""

    max_message_bytes: int = 65536
    max_total_bytes: int = 2_097_152
    max_requests: int = 512
    max_resource_requests: int = 256
    per_operation_timeout_seconds: float = 10.0
    overall_deadline_seconds: float = 30.0
    max_stderr_bytes: int = 65536
    max_nesting_depth: int = 12


class ProtocolViolationError(Exception):
    """Raised when an untrusted IPC frame violates schema, bounds, or state rules."""

    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}")


def _reject_json_constant(token: str) -> Any:
    raise ProtocolViolationError("invalid_json_constant", f"Disallowed JSON constant: {token!r}")


def _validate_primitive(value: Any, *, depth: int, max_depth: int) -> None:
    if depth > max_depth:
        raise ProtocolViolationError(
            "excessive_nesting",
            f"Payload nesting depth exceeds max_nesting_depth={max_depth}",
        )
    if value is None or isinstance(value, (bool, int, str)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ProtocolViolationError("non_finite_float", f"Non-finite float {value!r}")
        return
    if isinstance(value, list):
        for item in value:
            _validate_primitive(item, depth=depth + 1, max_depth=max_depth)
        return
    if isinstance(value, dict):
        for k, v in value.items():
            if not isinstance(k, str):
                raise ProtocolViolationError("non_string_key", "JSON object keys must be strings")
            _validate_primitive(v, depth=depth + 1, max_depth=max_depth)
        return
    raise ProtocolViolationError(
        "unsupported_type",
        f"Disallowed non-primitive payload value type: {type(value).__name__}",
    )


@dataclass(frozen=True)
class ProtocolEnvelope:
    """Validated JSON-line protocol envelope."""

    protocol_version: str
    run_id: str
    request_id: str
    seq: int
    msg_type: MessageType
    payload: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "protocol_version": self.protocol_version,
            "run_id": self.run_id,
            "request_id": self.request_id,
            "seq": self.seq,
            "msg_type": self.msg_type.value,
            "payload": self.payload,
        }


_REQUIRED_KEYS = frozenset(
    {"protocol_version", "run_id", "request_id", "seq", "msg_type", "payload"}
)


def encode_envelope(
    envelope: ProtocolEnvelope,
    *,
    limits: ProtocolLimits | None = None,
) -> bytes:
    """Serialize ``envelope`` into a length-validated UTF-8 JSON-line byte frame."""
    lim = limits or ProtocolLimits()
    _validate_primitive(envelope.payload, depth=0, max_depth=lim.max_nesting_depth)
    raw = (
        json.dumps(
            envelope.to_dict(),
            ensure_ascii=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")
    if len(raw) > lim.max_message_bytes:
        raise ProtocolViolationError(
            "message_too_large",
            f"Encoded frame size {len(raw)} bytes exceeds limit {lim.max_message_bytes}",
        )
    return raw


def decode_envelope(
    raw_line: bytes | str,
    *,
    limits: ProtocolLimits | None = None,
    expected_run_id: str | None = None,
    allowed_types: frozenset[MessageType] | None = None,
) -> ProtocolEnvelope:
    """Parse and strictly validate one untrusted JSON-line IPC frame."""
    lim = limits or ProtocolLimits()
    raw_bytes = raw_line.encode("utf-8") if isinstance(raw_line, str) else raw_line
    if len(raw_bytes) > lim.max_message_bytes:
        raise ProtocolViolationError(
            "message_too_large",
            f"Incoming frame size {len(raw_bytes)} bytes exceeds limit {lim.max_message_bytes}",
        )
    try:
        text = raw_bytes.decode("utf-8").strip()
    except UnicodeDecodeError as exc:
        raise ProtocolViolationError("invalid_utf8", f"Invalid UTF-8 frame: {exc}") from exc
    if not text:
        raise ProtocolViolationError("empty_frame", "Received empty IPC frame")

    try:
        obj = json.loads(text, parse_constant=_reject_json_constant)
    except ProtocolViolationError:
        raise
    except json.JSONDecodeError as exc:
        raise ProtocolViolationError("malformed_json", f"Invalid JSON frame: {exc}") from exc

    if not isinstance(obj, dict):
        raise ProtocolViolationError("non_object_frame", "IPC frame must be a JSON object")
    keys = set(obj.keys())
    if keys != _REQUIRED_KEYS:
        missing = sorted(_REQUIRED_KEYS - keys)
        extra = sorted(keys - _REQUIRED_KEYS)
        raise ProtocolViolationError(
            "invalid_envelope_keys",
            f"Envelope keys mismatch: missing={missing}, extra={extra}",
        )

    proto_ver = obj["protocol_version"]
    if proto_ver != PROTOCOL_VERSION:
        raise ProtocolViolationError(
            "protocol_version_mismatch",
            f"Expected {PROTOCOL_VERSION!r}, got {proto_ver!r}",
        )

    run_id = obj["run_id"]
    if not isinstance(run_id, str) or not run_id:
        raise ProtocolViolationError("invalid_run_id", "run_id must be a non-empty string")
    if expected_run_id is not None and run_id != expected_run_id:
        raise ProtocolViolationError(
            "run_id_mismatch",
            f"Expected run_id={expected_run_id!r}, got {run_id!r}",
        )

    request_id = obj["request_id"]
    if not isinstance(request_id, str) or not request_id:
        raise ProtocolViolationError("invalid_request_id", "request_id must be a non-empty string")

    seq = obj["seq"]
    if type(seq) is not int or seq < 1:
        raise ProtocolViolationError("invalid_sequence", f"seq must be int >= 1, got {seq!r}")

    raw_type = obj["msg_type"]
    if not isinstance(raw_type, str):
        raise ProtocolViolationError("invalid_message_type", "msg_type must be a string")
    try:
        msg_type = MessageType(raw_type)
    except ValueError as exc:
        raise ProtocolViolationError(
            "unknown_message_type", f"Unsupported message type: {raw_type!r}"
        ) from exc

    if allowed_types is not None and msg_type not in allowed_types:
        raise ProtocolViolationError(
            "unexpected_message_type",
            f"Message type {msg_type.value!r} not allowed here",
        )

    payload = obj["payload"]
    if not isinstance(payload, dict):
        raise ProtocolViolationError("invalid_payload", "payload must be a JSON object")
    _validate_primitive(payload, depth=0, max_depth=lim.max_nesting_depth)

    return ProtocolEnvelope(
        protocol_version=proto_ver,
        run_id=run_id,
        request_id=request_id,
        seq=seq,
        msg_type=msg_type,
        payload=payload,
    )
