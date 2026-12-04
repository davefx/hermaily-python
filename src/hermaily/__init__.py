"""Official Python client for Hermaily, transactional and broadcast email hosted in the European Union.

- :class:`Hermaily` and :class:`AsyncHermaily` call the native API (``https://api.hermaily.com/v1``).
- :func:`verify_webhook` checks the ``X-Hermaily-Signature`` of a webhook and reads the event.
"""

from ._version import __version__
from .client import (
    DEFAULT_BASE_URL,
    DEFAULT_TIMEOUT,
    MAX_BATCH_SIZE,
    AsyncHermaily,
    Hermaily,
    Lang,
    is_batch_error,
)
from .errors import HermailyConnectionError, HermailyError
from .webhooks import (
    DEFAULT_WEBHOOK_TOLERANCE,
    EVENT_TYPES,
    WEBHOOK_SIGNATURE_HEADER,
    RawBody,
    WebhookHeaders,
    WebhookPayloadError,
    WebhookSignatureError,
    parse_webhook_event,
    sign_webhook,
    verify_webhook,
    verify_webhook_signature,
)

__all__ = [
    "DEFAULT_BASE_URL",
    "DEFAULT_TIMEOUT",
    "DEFAULT_WEBHOOK_TOLERANCE",
    "EVENT_TYPES",
    "MAX_BATCH_SIZE",
    "WEBHOOK_SIGNATURE_HEADER",
    "AsyncHermaily",
    "Hermaily",
    "HermailyConnectionError",
    "HermailyError",
    "Lang",
    "RawBody",
    "WebhookHeaders",
    "WebhookPayloadError",
    "WebhookSignatureError",
    "__version__",
    "is_batch_error",
    "parse_webhook_event",
    "sign_webhook",
    "verify_webhook",
    "verify_webhook_signature",
]
