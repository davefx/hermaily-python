"""Clients of Hermaily's native API (``/v1``): :class:`Hermaily` (sync) and :class:`AsyncHermaily` (asyncio)."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from types import TracebackType
from typing import TYPE_CHECKING, Any, Literal, cast
from urllib.parse import quote

import httpx

from ._version import __version__
from .errors import HermailyConnectionError, HermailyError
from .types import (
    Accepted,
    BatchResult,
    ContactCreated,
    ContactRequest,
    ErrorBody,
    KeyDomain,
    Message,
    SendRequest,
)

if TYPE_CHECKING:
    from typing import TypeGuard

    from typing_extensions import Self

__all__ = [
    "DEFAULT_BASE_URL",
    "DEFAULT_TIMEOUT",
    "MAX_BATCH_SIZE",
    "AsyncHermaily",
    "Hermaily",
    "Lang",
    "is_batch_error",
]

DEFAULT_BASE_URL = "https://api.hermaily.com"
#: Seconds to wait for an answer by default.
DEFAULT_TIMEOUT = 30.0
#: Most messages ``POST /v1/send/batch`` accepts in one request.
MAX_BATCH_SIZE = 500

Lang = Literal["en", "es"]


class _Unset:
    def __repr__(self) -> str:  # pragma: no cover - only for help() output
        return "<client default>"


_UNSET: Any = _Unset()


def is_batch_error(entry: Accepted | ErrorBody) -> TypeGuard[ErrorBody]:
    """Whether an entry of ``BatchResult["data"]`` is an error rather than an accepted message."""
    return isinstance(entry, dict) and "error" in entry


class _Base:
    """What the sync and async clients share: options, request building and answer handling."""

    base_url: str
    lang: Lang
    timeout: float | None

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        lang: Lang = "en",
        timeout: float | None = DEFAULT_TIMEOUT,
    ) -> None:
        if not isinstance(api_key, str) or api_key == "":
            raise ValueError("Hermaily: api_key is required (create one at https://app.hermaily.com/api-keys).")
        if lang not in ("en", "es"):
            raise ValueError(f'Hermaily: lang must be "en" or "es", got {lang!r}.')
        self._api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.lang = lang
        self.timeout = timeout

    def __repr__(self) -> str:
        return f"{type(self).__name__}(base_url={self.base_url!r}, lang={self.lang!r}, timeout={self.timeout!r})"

    def _build(self, method: str, path: str, body: Any, timeout: float | None) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
            "Accept-Language": self.lang,
            "User-Agent": f"hermaily-python/{__version__}",
        }
        kwargs: dict[str, Any] = {
            "method": method,
            "url": self.base_url + path,
            "headers": headers,
            "timeout": self.timeout if timeout is _UNSET else timeout,
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
            kwargs["content"] = json.dumps(body, ensure_ascii=False).encode("utf-8")
        return kwargs

    def _connection_error(self, exc: httpx.RequestError, timeout: float | None) -> HermailyConnectionError:
        if isinstance(exc, httpx.TimeoutException):
            within = "in time" if timeout is None else f"within {timeout:g} seconds"
            return HermailyConnectionError(f"Hermaily did not answer {within}.", timed_out=True)
        return HermailyConnectionError(f"Could not reach Hermaily at {self.base_url}: {exc}", timed_out=False)

    @staticmethod
    def _batch(messages: Iterable[SendRequest]) -> list[SendRequest]:
        if isinstance(messages, (str, bytes, Mapping)) or not isinstance(messages, Iterable):
            raise TypeError("Hermaily: send_batch() takes a list of messages.")
        batch = list(messages)
        if len(batch) > MAX_BATCH_SIZE:
            raise ValueError(f"Hermaily: a batch holds at most {MAX_BATCH_SIZE} messages, got {len(batch)}.")
        return batch

    @staticmethod
    def _handle(response: httpx.Response) -> Any:
        text = response.text
        request_id = response.headers.get("x-request-id")
        data: Any = None
        is_json = False
        if text != "":
            try:
                data = json.loads(text)
                is_json = True
            except ValueError:
                # Bodies the API could not parse are rejected with a plain-text explanation.
                pass

        if response.is_success:
            if not is_json:
                raise HermailyError(
                    f"Unexpected answer from Hermaily: {_describe(text, response.status_code)}",
                    status=response.status_code,
                    request_id=request_id,
                    body=text,
                )
            return data

        retry_after = _retry_after(response.headers.get("retry-after"))
        detail = _error_detail(data) if is_json else None
        if detail is not None:
            code, message = detail
            raise HermailyError(
                message,
                status=response.status_code,
                code=code,
                request_id=request_id,
                body=data,
                retry_after=retry_after,
            )
        raise HermailyError(
            _describe(text, response.status_code),
            status=response.status_code,
            request_id=request_id,
            body=data if is_json else text,
            retry_after=retry_after,
        )


def _retry_after(value: str | None) -> int | None:
    """Seconds of a ``Retry-After`` header; Hermaily always sends a number, so HTTP dates give ``None``."""
    if value is None or not (value.strip().isascii() and value.strip().isdigit()):
        return None
    return int(value.strip())


class Hermaily(_Base):
    """Synchronous client of Hermaily's native API.

    Every method returns the API's JSON answer and raises :class:`~hermaily.HermailyError` (or
    :class:`~hermaily.HermailyConnectionError`) otherwise. Requests are not retried.

    :param api_key: API key of a verified domain (``hm_...``), from https://app.hermaily.com/api-keys.
    :param base_url: default ``https://api.hermaily.com``.
    :param lang: language of the API's error messages, ``"en"`` (default) or ``"es"``; sent as ``Accept-Language``.
    :param timeout: seconds to wait for each request (default 30); ``None`` waits forever.
    :param http_client: an ``httpx.Client`` to use (proxies, custom transports). It is not closed by
        :meth:`close`; the client's own ``timeout`` is applied to every request.
    """

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        lang: Lang = "en",
        timeout: float | None = DEFAULT_TIMEOUT,
        http_client: httpx.Client | None = None,
    ) -> None:
        super().__init__(api_key, base_url=base_url, lang=lang, timeout=timeout)
        self._owns_http = http_client is None
        self._http = http_client if http_client is not None else httpx.Client()

    def send(self, message: SendRequest, *, timeout: float | None = _UNSET) -> Accepted:
        """Queues one message (``POST /v1/send``).

        Returning means accepted, not delivered: check ``status`` (``queued``, ``held`` or ``suppressed``) and
        follow the message with :meth:`get_message` or webhooks.
        """
        return cast(Accepted, self._request("POST", "/v1/send", message, timeout))

    def send_batch(self, messages: Iterable[SendRequest], *, timeout: float | None = _UNSET) -> BatchResult:
        """Sends up to 500 messages (``POST /v1/send/batch``).

        Each one is admitted on its own: ``data`` has one entry per message, in order, which is either an accepted
        message or an error object (see :func:`is_batch_error`). The call succeeds even when some or all entries
        failed.
        """
        return cast(BatchResult, self._request("POST", "/v1/send/batch", self._batch(messages), timeout))

    def get_message(self, id: str, *, timeout: float | None = _UNSET) -> Message:
        """Current status of a message of the key's domain and every event recorded for it."""
        return cast(Message, self._request("GET", f"/v1/messages/{quote(id, safe='')}", None, timeout))

    def get_domain(self, *, timeout: float | None = _UNSET) -> KeyDomain:
        """The key's domain, whether it is verified and whether the account can send (``GET /v1/domain``)."""
        return cast(KeyDomain, self._request("GET", "/v1/domain", None, timeout))

    def upsert_contact(self, contact: ContactRequest, *, timeout: float | None = _UNSET) -> ContactCreated:
        """Creates the contact in the key's domain, or updates it, with proof of consent (``POST /v1/contacts``).

        A contact who unsubscribed is refused with code ``conflict`` (HTTP 409).
        """
        return cast(ContactCreated, self._request("POST", "/v1/contacts", contact, timeout))

    def close(self) -> None:
        """Closes the underlying ``httpx.Client`` if this object created it."""
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def _request(self, method: str, path: str, body: Any, timeout: float | None) -> Any:
        kwargs = self._build(method, path, body, timeout)
        try:
            response = self._http.request(**kwargs)
        except httpx.RequestError as exc:
            raise self._connection_error(exc, kwargs["timeout"]) from exc
        return self._handle(response)


class AsyncHermaily(_Base):
    """Asynchronous client of Hermaily's native API, with the same methods as :class:`Hermaily`.

    :param http_client: an ``httpx.AsyncClient`` to use. It is not closed by :meth:`aclose`.
    """

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        lang: Lang = "en",
        timeout: float | None = DEFAULT_TIMEOUT,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        super().__init__(api_key, base_url=base_url, lang=lang, timeout=timeout)
        self._owns_http = http_client is None
        self._http = http_client if http_client is not None else httpx.AsyncClient()

    async def send(self, message: SendRequest, *, timeout: float | None = _UNSET) -> Accepted:
        """Queues one message (``POST /v1/send``). See :meth:`Hermaily.send`."""
        return cast(Accepted, await self._request("POST", "/v1/send", message, timeout))

    async def send_batch(self, messages: Iterable[SendRequest], *, timeout: float | None = _UNSET) -> BatchResult:
        """Sends up to 500 messages (``POST /v1/send/batch``). See :meth:`Hermaily.send_batch`."""
        return cast(BatchResult, await self._request("POST", "/v1/send/batch", self._batch(messages), timeout))

    async def get_message(self, id: str, *, timeout: float | None = _UNSET) -> Message:
        """Current status of a message and every event recorded for it (``GET /v1/messages/{id}``)."""
        return cast(Message, await self._request("GET", f"/v1/messages/{quote(id, safe='')}", None, timeout))

    async def get_domain(self, *, timeout: float | None = _UNSET) -> KeyDomain:
        """The key's domain, whether it is verified and whether the account can send (``GET /v1/domain``)."""
        return cast(KeyDomain, await self._request("GET", "/v1/domain", None, timeout))

    async def upsert_contact(self, contact: ContactRequest, *, timeout: float | None = _UNSET) -> ContactCreated:
        """Creates or updates a contact with proof of consent (``POST /v1/contacts``)."""
        return cast(ContactCreated, await self._request("POST", "/v1/contacts", contact, timeout))

    async def aclose(self) -> None:
        """Closes the underlying ``httpx.AsyncClient`` if this object created it."""
        if self._owns_http:
            await self._http.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def _request(self, method: str, path: str, body: Any, timeout: float | None) -> Any:
        kwargs = self._build(method, path, body, timeout)
        try:
            response = await self._http.request(**kwargs)
        except httpx.RequestError as exc:
            raise self._connection_error(exc, kwargs["timeout"]) from exc
        return self._handle(response)


def _error_detail(data: Any) -> tuple[str, str] | None:
    if not isinstance(data, dict):
        return None
    error = data.get("error")
    if not isinstance(error, dict):
        return None
    code, message = error.get("code"), error.get("message")
    if isinstance(code, str) and isinstance(message, str):
        return code, message
    return None


def _describe(text: str, status: int) -> str:
    trimmed = text.strip()[:500]
    return f"HTTP {status}" if trimmed == "" else f"{trimmed} (HTTP {status})"
