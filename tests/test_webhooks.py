"""Webhook signatures and events.

Vectors computed independently with openssl, exactly as Hermaily signs (hermaily src/webhooks_out.rs, sign()):

    printf '%s.%s' "$T" "$BODY" | openssl dgst -sha256 -hmac "$SECRET"

The body is tests/fixtures/delivery.json, byte for byte the same file as in hermaily-node, hermaily-php and
hermaily-rs, so every library is checked against the same signature.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator, Mapping
from typing import Any

import pytest

from hermaily import (
    DEFAULT_WEBHOOK_TOLERANCE,
    EVENT_TYPES,
    WEBHOOK_SIGNATURE_HEADER,
    WebhookPayloadError,
    WebhookSignatureError,
    parse_webhook_event,
    sign_webhook,
    verify_webhook,
    verify_webhook_signature,
)

from .conftest import fixture_bytes

SECRET = "hmwh_test_secret"
T = 1763721723
DELIVERY_SIG = "14afe491d00c29bbc72cd82c46752623c6d7f62417883292558f5d930edea812"
HEADER = f"t={T},v1={DELIVERY_SIG}"
BODY = fixture_bytes("delivery.json")
TEXT = BODY.decode("utf-8")


# ------------------------------------------------------------------ verify_webhook_signature


def test_accepts_the_signature_hermaily_computes() -> None:
    verify_webhook_signature(BODY, HEADER, SECRET, now=T)
    verify_webhook_signature(BODY, HEADER, SECRET, now=T + 10)


def test_accepts_the_vector_of_the_server_test() -> None:
    # hermaily_signature_verifiable in hermaily src/webhooks_out.rs
    verify_webhook_signature(
        '{"a":1}',
        "t=1763721723,v1=75986bced284653d47ce611276e19d005be81f565dfaf3bba0382f60b47353a7",
        "secreto",
        now=1763721723,
    )


def test_accepts_the_raw_body_as_str_bytes_bytearray_or_memoryview() -> None:
    verify_webhook_signature(TEXT, HEADER, SECRET, now=T)
    verify_webhook_signature(bytearray(BODY), HEADER, SECRET, now=T)
    verify_webhook_signature(memoryview(BODY), HEADER, SECRET, now=T)


def test_accepts_the_header_as_bytes() -> None:
    verify_webhook_signature(BODY, HEADER.encode("ascii"), SECRET, now=T)


def test_tolerates_spaces_and_extra_parts_in_the_header() -> None:
    verify_webhook_signature(BODY, f" t={T} , v0=abc , v1={DELIVERY_SIG} ", SECRET, now=T)


def test_accepts_the_header_if_any_of_several_v1_signatures_matches() -> None:
    verify_webhook_signature(BODY, f"t={T},v1={'0' * 64},v1={DELIVERY_SIG}", SECRET, now=T)


@pytest.mark.parametrize(
    ("header", "message"),
    [
        ("", "missing or malformed"),
        (f"v1={DELIVERY_SIG}", "missing or malformed"),
        (f"t={T}", "missing or malformed"),
        (f"t=abc,v1={DELIVERY_SIG}", "missing or malformed"),
        (f"t=-{T},v1={DELIVERY_SIG}", "missing or malformed"),
        (f"t=١٢,v1={DELIVERY_SIG}", "missing or malformed"),  # Arabic-Indic digits are not ASCII
        (f"t={T},v1=", "missing or malformed"),
        (f"t={T},v1={'0' * 64}", "does not match"),
        (f"t={T},v1=abc", "does not match"),
        (f"t={T},v1={DELIVERY_SIG.upper()}", "does not match"),
        (f"t={T},v1=é{DELIVERY_SIG[1:]}", "does not match"),
        (f"t={T + 1},v1={DELIVERY_SIG}", "does not match"),
    ],
    ids=[
        "empty",
        "no-timestamp",
        "no-v1",
        "bad-timestamp",
        "negative-timestamp",
        "non-ascii-digits",
        "empty-v1",
        "wrong-signature",
        "short-signature",
        "uppercase-hex",
        "non-ascii-signature",
        "other-timestamp",
    ],
)
def test_rejects_invalid_headers(header: str, message: str) -> None:
    with pytest.raises(WebhookSignatureError, match=message):
        verify_webhook_signature(BODY, header, SECRET, now=T)


def test_rejects_a_tampered_body() -> None:
    with pytest.raises(WebhookSignatureError):
        verify_webhook_signature(TEXT.replace("delivery", "bounce"), HEADER, SECRET, now=T)
    with pytest.raises(WebhookSignatureError):
        verify_webhook_signature(BODY + b"\n", HEADER, SECRET, now=T)


def test_rejects_a_body_that_was_parsed_and_serialized_again() -> None:
    reserialized = json.dumps(json.loads(BODY), indent=2)
    with pytest.raises(WebhookSignatureError):
        verify_webhook_signature(reserialized, HEADER, SECRET, now=T)


def test_rejects_the_wrong_secret() -> None:
    with pytest.raises(WebhookSignatureError, match="does not match"):
        verify_webhook_signature(BODY, HEADER, "hmwh_other", now=T)


def test_rejects_signatures_outside_the_5_minute_window_both_ways() -> None:
    assert DEFAULT_WEBHOOK_TOLERANCE == 300
    verify_webhook_signature(BODY, HEADER, SECRET, now=T + 300)
    verify_webhook_signature(BODY, HEADER, SECRET, now=T - 300)
    for now in (T + 301, T - 301, T + 3600):
        with pytest.raises(WebhookSignatureError, match="tolerance"):
            verify_webhook_signature(BODY, HEADER, SECRET, now=now)


def test_tolerance_changes_the_window_and_0_disables_it() -> None:
    with pytest.raises(WebhookSignatureError, match="tolerance"):
        verify_webhook_signature(BODY, HEADER, SECRET, now=T + 11, tolerance=10)
    verify_webhook_signature(BODY, HEADER, SECRET, now=T + 86400 * 365, tolerance=0)


def test_uses_the_current_time_by_default() -> None:
    verify_webhook_signature("{}", sign_webhook("{}", SECRET), SECRET)
    old = sign_webhook("{}", SECRET, int(time.time()) - 3600)
    with pytest.raises(WebhookSignatureError, match="tolerance"):
        verify_webhook_signature("{}", old, SECRET)


def test_an_empty_secret_is_a_programming_error_not_an_invalid_signature() -> None:
    with pytest.raises(ValueError, match="secret"):
        verify_webhook_signature(BODY, HEADER, "", now=T)
    with pytest.raises(ValueError, match="secret"):
        sign_webhook(BODY, "")


# ------------------------------------------------------------------ sign_webhook


def test_sign_webhook_builds_the_header_hermaily_would_send() -> None:
    assert sign_webhook(BODY, SECRET, T) == HEADER
    assert sign_webhook(TEXT, SECRET, T) == HEADER
    assert WEBHOOK_SIGNATURE_HEADER == "X-Hermaily-Signature"


# ------------------------------------------------------------------ parse_webhook_event


def test_parse_reads_the_native_format() -> None:
    event = parse_webhook_event(BODY)
    assert event["id"] == "91342"
    assert event["type"] == "delivery"
    assert event["occurred_at"] == "2026-11-21T10:42:03.120Z"
    assert event["recipient"] == "lucia@example.com"
    assert event["message"]["id"] == "0b5e0bd8-61c8-4c4c-9f8f-2d1f1d8e9d11"
    assert event["message"]["from"] == "Acme <hello@acme.example>"
    assert event["message"]["to"] == ["lucia@example.com"]
    assert event["message"]["subject"] == "Your order is on its way"
    assert event["message"]["stream"] == "transactional"
    assert event["message"]["metadata"] == {"order_id": "48213"}
    assert event["data"]["smtp_response"] == "250 2.0.0 OK"
    assert event["data"]["processing_ms"] == 1840


def test_parse_fills_message_tags_from_the_deprecated_tag() -> None:
    # The fixture predates "tags": it only has "tag": "shipping".
    event = parse_webhook_event(BODY)
    assert event["message"]["tags"] == ["shipping"]
    assert event["message"]["tag"] == "shipping"


def test_parse_keeps_message_tags_as_sent_dropping_non_strings() -> None:
    e = json.loads(BODY)
    e["message"]["tags"] = ["shipping", "es", 3]
    assert parse_webhook_event(json.dumps(e))["message"]["tags"] == ["shipping", "es"]


def test_parse_fills_in_missing_optional_parts() -> None:
    event = parse_webhook_event('{"id":"1","type":"open","occurred_at":"2026-11-21T10:42:03Z"}')
    assert event["message"] == {
        "id": "",
        "from": "",
        "to": [],
        "subject": "",
        "tags": [],
        "tag": None,
        "metadata": {},
        "stream": "",
    }
    assert event["recipient"] is None
    assert event["data"] == {}


def test_parse_normalizes_wrongly_typed_message_fields() -> None:
    body = {
        "id": "1",
        "type": "open",
        "occurred_at": "2026-11-21T10:42:03+02:00",
        "message": {"id": 5, "to": "x", "metadata": [], "tag": 7},
        "recipient": None,
        "data": None,
    }
    event = parse_webhook_event(json.dumps(body))
    assert event["message"]["id"] == ""
    assert event["message"]["to"] == []
    assert event["message"]["metadata"] == {}
    assert event["message"]["tag"] is None
    assert event["data"] == {}


def test_parse_accepts_an_event_type_this_version_does_not_know() -> None:
    event = parse_webhook_event(b'{"id":"1","type":"future_type","occurred_at":"2026-11-21T10:42:03.5z"}')
    assert event["type"] == "future_type"
    assert event["type"] not in EVENT_TYPES


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ("nope", "not valid JSON"),
        (b"\xff\xfe", "not valid JSON"),
        ("[]", "not a JSON object"),
        ("null", "not a JSON object"),
        ('{"type":"open","occurred_at":"2026-11-21T10:42:03Z"}', 'lacks "id", "type" or "occurred_at"'),
        (
            '{"id":1,"type":"open","occurred_at":"2026-11-21T10:42:03Z"}',
            'lacks "id", "type" or "occurred_at"',
        ),
        ('{"id":"1","type":"open","occurred_at":"yesterday"}', "not a valid date"),
        ('{"id":"1","type":"open","occurred_at":"2026-13-21T10:42:03Z"}', "not a valid date"),
        ('{"id":"1","type":"open","occurred_at":"2026-11-21T10:42:03Z","message":"x"}', 'invalid "message"'),
        (
            '{"id":"1","type":"open","occurred_at":"2026-11-21T10:42:03Z","recipient":3}',
            'invalid "message", "recipient"',
        ),
        (
            '{"id":"1","type":"open","occurred_at":"2026-11-21T10:42:03Z","data":[]}',
            'invalid "message", "recipient"',
        ),
    ],
)
def test_parse_rejects_malformed_bodies(payload: str | bytes, message: str) -> None:
    with pytest.raises(WebhookPayloadError, match=message):
        parse_webhook_event(payload)


def test_event_types_lists_the_types_of_the_contract() -> None:
    assert EVENT_TYPES == (
        "send",
        "delivery",
        "delivery_delay",
        "bounce",
        "complaint",
        "reject",
        "open",
        "click",
        "rendering_failure",
        "unsubscribe",
    )


# ------------------------------------------------------------------ verify_webhook (verify, then parse)


class FrameworkHeaders(Mapping[str, str]):
    """Like Django's request.headers, Flask/Werkzeug and Starlette headers: case-insensitive get()."""

    def __init__(self, data: dict[str, str]) -> None:
        self._data = {k.lower(): v for k, v in data.items()}

    def __getitem__(self, key: str) -> str:
        return self._data[key.lower()]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)


def test_verify_takes_the_header_from_case_insensitive_framework_headers() -> None:
    headers = FrameworkHeaders({"X-Hermaily-Signature": HEADER, "Content-Type": "application/json"})
    assert verify_webhook(BODY, headers, SECRET, now=T)["id"] == "91342"


@pytest.mark.parametrize(
    "headers",
    [
        {"X-Hermaily-Signature": HEADER},
        {"x-hermaily-signature": HEADER},
        {"X-HERMAILY-SIGNATURE": HEADER},
        {"x-hermaily-signature": [HEADER]},
        {"HTTP_X_HERMAILY_SIGNATURE": HEADER},  # Django request.META, WSGI environ
        [("Content-Type", "application/json"), ("x-hermaily-signature", HEADER)],  # ASGI-style pairs
    ],
    ids=["canonical", "lowercase", "uppercase", "list-value", "wsgi-environ", "pairs"],
)
def test_verify_looks_the_header_up_case_insensitively(headers: Any) -> None:
    assert verify_webhook(BODY, headers, SECRET, now=T)["type"] == "delivery"


def test_verify_takes_the_header_value_itself() -> None:
    assert verify_webhook(BODY, HEADER, SECRET, now=T)["id"] == "91342"


def test_verify_accepts_bytes_header_values_as_in_raw_asgi_scopes() -> None:
    headers = [(b"x-hermaily-signature", HEADER.encode("ascii"))]
    assert verify_webhook(BODY, headers, SECRET, now=T)["id"] == "91342"


@pytest.mark.parametrize("headers", [{}, FrameworkHeaders({}), {"x-hermaily-signature": []}, []])
def test_verify_a_missing_header_is_an_invalid_signature(headers: Any) -> None:
    with pytest.raises(WebhookSignatureError, match="missing or malformed"):
        verify_webhook(BODY, headers, SECRET, now=T)


def test_verify_checks_the_signature_before_parsing() -> None:
    with pytest.raises(WebhookSignatureError):
        verify_webhook("nope", f"t={T},v1={'0' * 64}", SECRET, now=T)


def test_verify_a_validly_signed_body_that_is_not_an_event_is_a_payload_error() -> None:
    header = sign_webhook("[]", SECRET, T)
    with pytest.raises(WebhookPayloadError):
        verify_webhook("[]", header, SECRET, now=T)


def test_verify_rejects_tampered_expired_and_wrongly_keyed_deliveries() -> None:
    with pytest.raises(WebhookSignatureError):
        verify_webhook(TEXT.replace("48213", "48214"), HEADER, SECRET, now=T)
    with pytest.raises(WebhookSignatureError):
        verify_webhook(BODY, HEADER, SECRET, now=T + 301)
    with pytest.raises(WebhookSignatureError):
        verify_webhook(BODY, HEADER, "hmwh_other", now=T)


def test_verify_honours_tolerance() -> None:
    assert verify_webhook(BODY, HEADER, SECRET, now=T + 1000, tolerance=0)["id"] == "91342"
    with pytest.raises(WebhookSignatureError):
        verify_webhook(BODY, HEADER, SECRET, now=T + 20, tolerance=10)


def test_the_two_errors_are_distinct_exceptions() -> None:
    assert not issubclass(WebhookSignatureError, WebhookPayloadError)
    assert not issubclass(WebhookPayloadError, WebhookSignatureError)
    assert issubclass(WebhookSignatureError, Exception)
