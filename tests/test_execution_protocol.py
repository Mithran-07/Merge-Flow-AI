"""Tests for CP4 typed JSON-line execution protocol and frame validation."""

from __future__ import annotations

import json

import pytest

from mergeflow.execution.protocol import (
    ALLOWED_WORKER_MESSAGE_TYPES,
    PROTOCOL_VERSION,
    MessageType,
    ProtocolEnvelope,
    ProtocolLimits,
    ProtocolViolationError,
    decode_envelope,
    encode_envelope,
)


def _sample_env(
    *,
    msg_type: MessageType = MessageType.APPLICATION_RESULT,
    payload: dict | None = None,
    run_id: str = "run-1",
    request_id: str = "req-1",
    seq: int = 2,
    proto_ver: str = PROTOCOL_VERSION,
) -> ProtocolEnvelope:
    return ProtocolEnvelope(
        protocol_version=proto_ver,
        run_id=run_id,
        request_id=request_id,
        seq=seq,
        msg_type=msg_type,
        payload=payload if payload is not None else {"return_value": 42, "attrs": {}},
    )


def test_encode_and_decode_roundtrip_and_allowed_worker_types() -> None:
    """Valid worker envelopes round-trip cleanly with exact field preservation."""
    env = _sample_env()
    wire = encode_envelope(env)
    assert wire.endswith(b"\n")
    decoded = decode_envelope(
        wire,
        expected_run_id="run-1",
        allowed_types=ALLOWED_WORKER_MESSAGE_TYPES,
    )
    assert decoded == env


def test_decode_rejects_malformed_nan_non_utf8_and_empty_frames() -> None:
    """Malformed JSON, NaN/Infinity constants, invalid UTF-8, and blanks raise violations."""
    with pytest.raises(ProtocolViolationError, match="empty_frame"):
        decode_envelope(b"   \n")
    with pytest.raises(ProtocolViolationError, match="invalid_utf8"):
        decode_envelope(b"\xff\xfe\xfd\n")
    with pytest.raises(ProtocolViolationError, match="malformed_json"):
        decode_envelope(b"{not-valid-json\n")
    nan_frame = json.dumps(
        {
            "protocol_version": PROTOCOL_VERSION,
            "run_id": "r",
            "request_id": "q",
            "seq": 1,
            "msg_type": MessageType.APPLICATION_RESULT.value,
            "payload": {"v": float("nan")},
        },
        allow_nan=True,
    )
    with pytest.raises(ProtocolViolationError, match="invalid_json_constant"):
        decode_envelope(nan_frame)


def test_encode_and_decode_enforce_size_nesting_and_type_bounds() -> None:
    """Enforce frame byte limits, primitive-only payloads, and nesting bounds."""
    tight = ProtocolLimits(max_message_bytes=160, max_nesting_depth=2)
    oversized = _sample_env(payload={"blob": "A" * 300})
    with pytest.raises(ProtocolViolationError, match="message_too_large"):
        encode_envelope(oversized, limits=tight)
    with pytest.raises(ProtocolViolationError, match="message_too_large"):
        decode_envelope(b"x" * 200, limits=tight)

    deep = _sample_env(payload={"a": {"b": {"c": {"d": 1}}}})
    with pytest.raises(ProtocolViolationError, match="excessive_nesting"):
        encode_envelope(deep, limits=tight)

    non_prim = _sample_env(payload={"bad": {1, 2, 3}})
    with pytest.raises(ProtocolViolationError, match="unsupported_type"):
        encode_envelope(non_prim, limits=tight)


def test_decode_rejects_header_mismatches_and_disallowed_message_types() -> None:
    """Protocol version, run_id, extra keys, and host-only message types are rejected."""
    host_only = encode_envelope(_sample_env(msg_type=MessageType.SHUTDOWN))
    with pytest.raises(ProtocolViolationError):
        decode_envelope(host_only, allowed_types=ALLOWED_WORKER_MESSAGE_TYPES)

    wrong_run = encode_envelope(_sample_env(run_id="other-run"))
    with pytest.raises(ProtocolViolationError, match="run_id_mismatch"):
        decode_envelope(wrong_run, expected_run_id="run-1")

    wrong_ver = encode_envelope(_sample_env(proto_ver="legacy-v0"))
    with pytest.raises(ProtocolViolationError, match="protocol_version_mismatch"):
        decode_envelope(wrong_ver)

    extra_keys = json.dumps(
        {
            "protocol_version": PROTOCOL_VERSION,
            "run_id": "run-1",
            "request_id": "req-1",
            "seq": 1,
            "msg_type": MessageType.APPLICATION_RESULT.value,
            "payload": {},
            "forged_passed": True,
        }
    )
    with pytest.raises(ProtocolViolationError, match="invalid_envelope_keys"):
        decode_envelope(extra_keys)
