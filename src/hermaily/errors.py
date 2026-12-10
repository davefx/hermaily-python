"""Errors raised by the API client."""

from __future__ import annotations

from typing import Any


class HermailyError(Exception):
    """The API answered with an error, or with something that is not the expected JSON.

    - ``status``: HTTP status (``0`` for a :class:`HermailyConnectionError`).
    - ``code``: Hermaily's error code (``validation``, ``rate_limited``...), or ``None`` when the answer did not
      carry the JSON error object (a body the API could not parse is rejected with a plain-text explanation).
    - ``message``: Hermaily's message, in the language chosen with ``lang``.
    - ``request_id``: the ``x-request-id`` of the answer, if present; quote it when asking for support.
    - ``body``: the answer, parsed as JSON when possible, otherwise as text.
    - ``retry_after``: the seconds to wait before retrying, from the ``Retry-After`` header that comes with every
      ``rate_limited`` (HTTP 429) answer; ``None`` when the answer has no such header.
    """

    def __init__(
        self,
        message: str,
        *,
        status: int,
        code: str | None = None,
        request_id: str | None = None,
        body: Any = None,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.request_id = request_id
        self.body = body
        self.retry_after = retry_after

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(status={self.status!r}, code={self.code!r}, "
            f"message={self.message!r}, request_id={self.request_id!r}, "
            f"retry_after={self.retry_after!r})"
        )


class HermailyConnectionError(HermailyError):
    """The request never got an answer: network failure, DNS, TLS, or the timeout reached (``timed_out``).

    The original ``httpx`` exception is chained as ``__cause__``.
    """

    def __init__(self, message: str, *, timed_out: bool) -> None:
        super().__init__(message, status=0)
        self.timed_out = timed_out
