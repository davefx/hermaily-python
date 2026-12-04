"""Types of Hermaily's public API, as published in https://hermaily.com/openapi.yaml.

Field names are the API's own (snake_case): what you pass is the JSON body, what you get is the JSON answer, as
plain dicts typed with ``TypedDict``. Types with a ``from`` field use the functional syntax because ``from`` is a
Python keyword; you still write ``{"from": ...}``.
"""

from typing import Any, Literal, Optional, TypedDict, Union

#: One address, a comma-separated string, or a list. ``Name <email>`` is accepted.
Addresses = Union[str, list[str]]

Stream = Literal["transactional", "broadcast"]

#: Stream names accepted in a request: the two streams and their synonyms.
StreamName = Literal["transactional", "broadcast", "outbound", "tx", "broadcasts", "bulk", "marketing"]

#: ``queued``: will be sent. ``held``: a broadcast message held for manual review. ``suppressed``: every
#: recipient is on the suppression list; nothing is sent.
AcceptedStatus = Literal["queued", "held", "suppressed"]

ErrorCode = Literal[
    "unauthorized",
    "forbidden",
    "not_found",
    "validation",
    "conflict",
    "rate_limited",
    "quota_exceeded",
    "internal",
]

MessageStatus = Literal[
    "queued",
    "sending",
    "sent",
    "deferred",
    "delivered",
    "held",
    "suppressed",
    "rejected",
    "failed",
    "bounced",
    "complained",
]

EventType = Literal[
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
]

AccountStatus = Literal["pending", "active", "paused", "suspended", "closed"]

#: Details that depend on the event type. Common keys: ``smtp_response``, ``remote_mta_ip`` (delivery);
#: ``bounce_type``, ``bounce_subtype``, ``diagnostic``, ``status`` (bounce); ``feedback_type`` (complaint);
#: ``delay_type``, ``diagnostic`` (delivery_delay); ``reason`` (reject); ``url`` (click); ``user_agent``, ``ip``
#: (open, click); ``machine`` (open). Webhooks also include ``first`` and ``permanent``.
EventData = dict[str, Any]


class _AttachmentRequired(TypedDict):
    filename: str
    #: File contents in base64.
    content: str


class Attachment(_AttachmentRequired, total=False):
    #: MIME type. Guessed from the file extension when missing.
    content_type: str
    #: With a Content-ID the file is embedded inline; reference it from the HTML as ``cid:<content_id>``.
    content_id: str


_SendRequestRequired = TypedDict("_SendRequestRequired", {"from": str, "to": Addresses, "subject": str})


class SendRequest(_SendRequestRequired, total=False):
    """Body of ``POST /v1/send`` (and each entry of ``POST /v1/send/batch``)."""

    cc: Addresses
    bcc: Addresses
    reply_to: Addresses
    #: HTML body. Send ``html``, ``text`` or both.
    html: str
    #: Plain-text body.
    text: str
    #: Extra headers for the message.
    headers: dict[str, str]
    attachments: list[Attachment]
    #: Up to 10 tags, each up to 128 characters.
    tags: list[str]
    #: Deprecated: use ``tags``. If both are sent they are merged, ``tag`` first.
    tag: str
    #: Your own data. It comes back in every webhook for the message, as ``message.metadata``.
    metadata: dict[str, Any]
    #: Sending stream (default ``transactional``).
    stream: StreamName
    #: Track opens for this message. Defaults to the sending domain's setting.
    track_opens: bool
    #: Rewrite links to track clicks. Defaults to the sending domain's setting.
    track_clicks: bool


class Accepted(TypedDict):
    """Answer of ``POST /v1/send`` (``202``): accepted, not delivered."""

    id: str
    to: list[str]
    submitted_at: str
    status: AcceptedStatus


class ErrorDetail(TypedDict):
    code: ErrorCode
    #: Human-readable, in the language asked for with ``lang``.
    message: str


class ErrorBody(TypedDict):
    """The error object of the native endpoints: ``{"error": {"code", "message"}}``."""

    error: ErrorDetail


class BatchResult(TypedDict):
    """Answer of ``POST /v1/send/batch``: one entry per message, in request order."""

    data: list[Union[Accepted, ErrorBody]]


class MessageEvent(TypedDict):
    type: EventType
    recipient: Optional[str]
    occurred_at: str
    data: EventData


_MessageRequired = TypedDict(
    "_MessageRequired",
    {
        "id": str,
        "stream": Stream,
        "from": str,
        "to": list[str],
        "subject": str,
        "status": MessageStatus,
        "created_at": str,
        "open_count": int,
        "click_count": int,
        "events": list[MessageEvent],
    },
)


class Message(_MessageRequired, total=False):
    """Answer of ``GET /v1/messages/{id}``. ``events`` holds every event recorded, oldest first."""

    #: The message's tags, in order (empty if none).
    tags: list[str]
    #: Deprecated: the first tag, or ``None``. Use ``tags``.
    tag: Optional[str]
    sent_at: Optional[str]
    #: Why a ``queued`` message is still waiting (``daily_limit`` on the free plan), or ``None``.
    queue_reason: Optional[Literal["daily_limit"]]


class KeyDomain(TypedDict):
    """Answer of ``GET /v1/domain``: the key's domain and whether it can send."""

    domain: str
    verified: bool
    #: Stream the key is restricted to, or ``None`` if it can use both.
    stream: Optional[Stream]
    account_status: AccountStatus
    #: ``True`` when the domain is verified and the account can send.
    can_send: bool


class _ContactRequestRequired(TypedDict):
    email: str
    #: The exact text the person agreed to (proof of consent).
    consent_text: str


class ContactRequest(_ContactRequestRequired, total=False):
    """Body of ``POST /v1/contacts``."""

    first_name: str
    last_name: str
    #: Custom fields, usable as variables in campaigns. Values are stored as text.
    attributes: dict[str, Any]
    #: Lists of your account to add the contact to.
    list_ids: list[str]
    #: IP address from which consent was given.
    consent_ip: str
    #: When consent was given (date-time). Defaults to now.
    consent_at: str
    #: Where it was collected, for example ``signup-form``. Defaults to ``api``.
    consent_source: str


class ContactCreated(TypedDict):
    """Answer of ``POST /v1/contacts`` (``201``)."""

    id: str


WebhookMessage = TypedDict(
    "WebhookMessage",
    {
        "id": str,
        "from": str,
        "to": list[str],
        "subject": str,
        "tags": list[str],
        "tag": Optional[str],
        "metadata": dict[str, Any],
        "stream": str,
    },
)
"""The message an event refers to. Missing parts are filled with empty values by ``parse_webhook_event``."""


class WebhookEvent(TypedDict):
    """One event of the native webhook format. Delivery is at least once: use ``id`` to discard duplicates."""

    id: str
    #: One of ``EVENT_TYPES``, or a type this version of the library does not know yet.
    type: str
    occurred_at: str
    message: WebhookMessage
    recipient: Optional[str]
    data: EventData
