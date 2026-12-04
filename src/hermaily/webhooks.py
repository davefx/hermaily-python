"""Verification of Hermaily's webhook signatures and parsing of native-format events.

Hermaily signs every webhook, in every format, with
``X-Hermaily-Signature: t=<unix seconds>,v1=<hex HMAC-SHA256(secret, "<t>." + raw body)>``.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any, Protocol, Union, cast

from .types import WebhookEvent, WebhookMessage

__all__ = [
    "DEFAULT_WEBHOOK_TOLERANCE",
    "EVENT_TYPES",
    "WEBHOOK_SIGNATURE_HEADER",
    "RawBody",
    "WebhookHeaders",
    "WebhookPayloadError",
    "WebhookSignatureError",
    "parse_webhook_event",
    "sign_webhook",
    "verify_webhook",
    "verify_webhook_signature",
]

#: Header that carries the signature of every webhook, in every format.
WEBHOOK_SIGNATURE_HEADER = "X-Hermaily-Signature"
#: Default maximum age (or clock skew) of a signature, in seconds.
DEFAULT_WEBHOOK_TOLERANCE = 300

#: Event types of the native webhook format, as listed in the contract.
EVENT_TYPES = (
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

#: The raw request body: exactly the bytes received, never a parsed and re-serialized object.
RawBody = Union[str, bytes, bytearray, memoryview]


class SupportsHeaderGet(Protocol):
    """Any headers object with ``get(name)``: Django ``request.headers``, Flask/Werkzeug, Starlette."""

    def get(self, key: str) -> Any: ...


#: Where to find the signature: the header value itself, a headers object of a web framework (looked up with
#: its own ``get``), any mapping (looked up case-insensitively, also ``HTTP_X_HERMAILY_SIGNATURE`` as in
#: Django's ``request.META`` or a WSGI environ), or a list of ``(name, value)`` pairs (ASGI).
WebhookHeaders = Union[str, bytes, SupportsHeaderGet, Mapping[Any, Any], Iterable[tuple[Any, Any]]]

_HEADER_NAMES = ("x-hermaily-signature", "http-x-hermaily-signature")
_TIMESTAMP = re.compile(r"[0-9]+")
_DATE_TIME = re.compile(
    r"(\d{4})-(\d{2})-(\d{2})[Tt ](\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(?:[Zz]|[+-](\d{2}):(\d{2}))",
    re.ASCII,
)


class WebhookSignatureError(Exception):
    """The signature is missing, malformed, too old or does not match: answer 401 and ignore the request."""


class WebhookPayloadError(Exception):
    """The body is correctly signed but is not a native-format event."""


def verify_webhook_signature(
    payload: RawBody,
    signature_header: str | bytes,
    secret: str,
    *,
    tolerance: int = DEFAULT_WEBHOOK_TOLERANCE,
    now: int | None = None,
) -> None:
    """Checks the ``X-Hermaily-Signature`` value against the raw body, in constant time.

    Rejects timestamps more than ``tolerance`` seconds away from ``now`` (default the current time; ``0``
    disables the check). Several ``v1`` values are accepted if any matches. Raises
    :class:`WebhookSignatureError`. Works for every webhook format.
    """
    _check_secret(secret)
    header = signature_header.decode("latin-1") if isinstance(signature_header, bytes) else signature_header

    timestamp: int | None = None
    signatures: list[bytes] = []
    for part in str(header or "").split(","):
        key, _, value = part.partition("=")
        key, value = key.strip(), value.strip()
        if key == "t" and _TIMESTAMP.fullmatch(value):
            timestamp = int(value)
        elif key == "v1" and value != "":
            signatures.append(value.encode("utf-8"))
    if timestamp is None or not signatures:
        raise WebhookSignatureError("The X-Hermaily-Signature header is missing or malformed.")

    current = int(time.time()) if now is None else now
    if tolerance > 0 and abs(current - timestamp) > tolerance:
        raise WebhookSignatureError("The webhook signature timestamp is outside the tolerance window.")

    expected = _compute(payload, timestamp, secret).encode("ascii")
    # Compare every candidate so the time taken does not depend on which one matched.
    matched = False
    for signature in signatures:
        matched |= hmac.compare_digest(signature, expected)
    if not matched:
        raise WebhookSignatureError("The webhook signature does not match.")


def parse_webhook_event(payload: RawBody) -> WebhookEvent:
    """Reads a native-format webhook body into a :class:`~hermaily.types.WebhookEvent`.

    Missing optional parts are filled in (``message`` fields with empty values, ``recipient`` with ``None``,
    ``data`` with ``{}``) so handlers do not need to check them. Raises :class:`WebhookPayloadError`.
    """
    raw = bytes(payload) if isinstance(payload, (bytearray, memoryview)) else payload
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise WebhookPayloadError("The webhook body is not valid JSON.") from exc
    if not isinstance(data, dict):
        raise WebhookPayloadError("The webhook body is not a JSON object.")

    event_id, event_type, occurred_at = data.get("id"), data.get("type"), data.get("occurred_at")
    message = data.get("message")
    message = {} if message is None else message
    details = data.get("data")
    details = {} if details is None else details
    recipient = data.get("recipient")
    if not (isinstance(event_id, str) and isinstance(event_type, str) and isinstance(occurred_at, str)):
        raise WebhookPayloadError('The webhook body lacks "id", "type" or "occurred_at".')
    if (
        not isinstance(message, dict)
        or not isinstance(details, dict)
        or (recipient is not None and not isinstance(recipient, str))
    ):
        raise WebhookPayloadError('The webhook body has an invalid "message", "recipient" or "data".')
    if not _is_date_time(occurred_at):
        raise WebhookPayloadError('The webhook "occurred_at" is not a valid date.')

    return {
        "id": event_id,
        "type": event_type,
        "occurred_at": occurred_at,
        "message": _read_message(message),
        "recipient": recipient,
        "data": details,
    }


def verify_webhook(
    payload: RawBody,
    headers: WebhookHeaders,
    secret: str,
    *,
    tolerance: int = DEFAULT_WEBHOOK_TOLERANCE,
    now: int | None = None,
) -> WebhookEvent:
    """Verifies the signature over the raw body, then parses the native-format event.

    ``headers`` is the request's headers (Django ``request.headers`` or ``request.META``, Flask
    ``request.headers``, Starlette/FastAPI ``request.headers``, a dict, ASGI pairs) or the header value itself.
    Raises :class:`WebhookSignatureError` (answer 401) or :class:`WebhookPayloadError`.
    """
    verify_webhook_signature(payload, _signature_from(headers), secret, tolerance=tolerance, now=now)
    return parse_webhook_event(payload)


def sign_webhook(payload: RawBody, secret: str, timestamp: int | None = None) -> str:
    """Builds the ``X-Hermaily-Signature`` value Hermaily would send, to test your own endpoint."""
    _check_secret(secret)
    t = int(time.time()) if timestamp is None else timestamp
    return f"t={t},v1={_compute(payload, t, secret)}"


def _compute(payload: RawBody, timestamp: int, secret: str) -> str:
    body = payload.encode("utf-8") if isinstance(payload, str) else bytes(payload)
    mac = hmac.new(secret.encode("utf-8"), f"{timestamp}.".encode("ascii"), hashlib.sha256)
    mac.update(body)
    return mac.hexdigest()


def _check_secret(secret: str) -> None:
    if not isinstance(secret, str) or secret == "":
        raise ValueError("The Hermaily webhook secret cannot be empty.")


def _signature_from(headers: WebhookHeaders) -> str | bytes:
    if isinstance(headers, (str, bytes)):
        return headers
    get = getattr(headers, "get", None)
    if callable(get):
        # Framework headers objects are case-insensitive on their own.
        value = get(WEBHOOK_SIGNATURE_HEADER)
        if value is not None:
            return _first(value)
    # Otherwise look the name up case-insensitively, in a mapping, anything with items() (Werkzeug) or pairs.
    items = getattr(headers, "items", None)
    pairs = cast("Iterable[Any]", items() if callable(items) else headers)
    for name, value in pairs:
        key = name.decode("latin-1") if isinstance(name, bytes) else str(name)
        if key.lower().replace("_", "-") in _HEADER_NAMES:
            return _first(value)
    return ""


def _first(value: Any) -> str | bytes:
    if isinstance(value, (list, tuple)):
        return _first(value[0]) if value else ""
    return value if isinstance(value, bytes) else str(value)


def _is_date_time(value: str) -> bool:
    match = _DATE_TIME.fullmatch(value)
    if match is None:
        return False
    year, month, day, hour, minute, second = (int(g) for g in match.groups()[:6])
    try:
        datetime(year, month, day, hour, minute, min(second, 59))  # 60 is a leap second
    except ValueError:
        return False
    tz_hour, tz_minute = match.group(7), match.group(8)
    return tz_hour is None or (int(tz_hour) < 24 and int(tz_minute) < 60)


def _read_message(m: dict[str, Any]) -> WebhookMessage:
    def string(v: Any) -> str:
        return v if isinstance(v, str) else ""

    def strings(v: Any) -> list[str]:
        return [x for x in v if isinstance(x, str)] if isinstance(v, list) else []

    tag = m.get("tag") if isinstance(m.get("tag"), str) else None
    tags = strings(m.get("tags"))
    if not tags and tag:
        tags = [tag]
    metadata = m.get("metadata")
    return {
        "id": string(m.get("id")),
        "from": string(m.get("from")),
        "to": strings(m.get("to")),
        "subject": string(m.get("subject")),
        "tags": tags,
        "tag": tag,
        "metadata": metadata if isinstance(metadata, dict) else {},
        "stream": string(m.get("stream")),
    }
