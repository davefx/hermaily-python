"""The asynchronous client: the same operations and error semantics as the synchronous one."""

from __future__ import annotations

import time
from typing import Any

import httpx
import pytest

import hermaily
from hermaily import AsyncHermaily, HermailyConnectionError, HermailyError, is_batch_error

from .conftest import ACCEPTED, KEY, Answer, FakeApi

pytestmark = pytest.mark.anyio

SIMPLE: dict[str, Any] = {"from": "a@acme.example", "to": "b@example.com", "subject": "s", "text": "t"}


def client_for(api: FakeApi, **kwargs: Any) -> AsyncHermaily:
    return AsyncHermaily(KEY, http_client=httpx.AsyncClient(transport=api.async_transport()), **kwargs)


async def test_send_posts_with_the_same_headers_as_the_sync_client() -> None:
    api = FakeApi(Answer(202, ACCEPTED))
    res = await client_for(api, lang="es").send(SIMPLE)
    assert res == ACCEPTED
    assert api.last.method == "POST"
    assert api.last.url == "https://api.hermaily.com/v1/send"
    assert api.last.headers["authorization"] == f"Bearer {KEY}"
    assert api.last.headers["content-type"] == "application/json"
    assert api.last.headers["accept"] == "application/json"
    assert api.last.headers["accept-language"] == "es"
    assert api.last.headers["user-agent"] == f"hermaily-python/{hermaily.__version__}"
    assert api.last.json == SIMPLE


async def test_send_batch_returns_mixed_results() -> None:
    error = {"error": {"code": "validation", "message": "Subject is empty"}}
    api = FakeApi(Answer(200, {"data": [ACCEPTED, error]}))
    res = await client_for(api).send_batch([SIMPLE, {**SIMPLE, "subject": ""}])
    assert api.last.path == "/v1/send/batch"
    assert len(api.last.json) == 2
    assert [is_batch_error(e) for e in res["data"]] == [False, True]


async def test_send_batch_refuses_more_than_500_messages_before_calling_the_api() -> None:
    api = FakeApi(Answer(200, {"data": []}))
    with pytest.raises(ValueError, match="at most 500"):
        await client_for(api).send_batch([SIMPLE] * 501)
    with pytest.raises(TypeError):
        await client_for(api).send_batch(SIMPLE)
    assert api.requests == []


async def test_get_message_get_domain_and_upsert_contact() -> None:
    api = FakeApi(
        Answer(200, {"id": ACCEPTED["id"], "status": "delivered", "events": []}),
        Answer(
            200,
            {
                "domain": "acme.example",
                "verified": True,
                "stream": None,
                "account_status": "active",
                "can_send": True,
            },
        ),
        Answer(201, {"id": "c1"}),
    )
    client = client_for(api)
    assert (await client.get_message("a/b"))["status"] == "delivered"
    assert (await client.get_domain())["can_send"] is True
    contact = {"email": "lucia@example.com", "consent_text": "Yes"}
    assert await client.upsert_contact(contact) == {"id": "c1"}

    assert [(r.method, r.path) for r in api.requests] == [
        ("GET", "/v1/messages/a%2Fb"),
        ("GET", "/v1/domain"),
        ("POST", "/v1/contacts"),
    ]
    assert api.requests[0].content == b""
    assert api.requests[2].json == contact


async def test_an_error_answer_becomes_hermaily_error() -> None:
    body = {"error": {"code": "rate_limited", "message": "Limit of 600 emails per minute exceeded"}}
    api = FakeApi(Answer(429, body, {"x-request-id": "req-9"}))
    with pytest.raises(HermailyError) as info:
        await client_for(api).send(SIMPLE)
    assert (info.value.status, info.value.code, info.value.request_id) == (429, "rate_limited", "req-9")
    assert info.value.message == "Limit of 600 emails per minute exceeded"


async def test_a_429_carries_the_retry_after_seconds() -> None:
    body = {"error": {"code": "rate_limited", "message": "Limit of 600 emails per minute exceeded"}}
    api = FakeApi(Answer(429, body, {"Retry-After": "7"}))
    with pytest.raises(HermailyError) as info:
        await client_for(api).send(SIMPLE)
    assert info.value.retry_after == 7


async def test_retry_after_is_none_without_the_header() -> None:
    body = {"error": {"code": "rate_limited", "message": "Limit of 600 emails per minute exceeded"}}
    api = FakeApi(Answer(429, body))
    with pytest.raises(HermailyError) as info:
        await client_for(api).send(SIMPLE)
    assert info.value.retry_after is None


async def test_a_plain_text_rejection_has_code_none() -> None:
    api = FakeApi(Answer(415, "Expected request with `Content-Type: application/json`"))
    with pytest.raises(HermailyError) as info:
        await client_for(api).send(SIMPLE)
    assert info.value.code is None
    assert info.value.body == "Expected request with `Content-Type: application/json`"


async def test_a_2xx_answer_that_is_not_json_is_an_error() -> None:
    api = FakeApi(Answer(200, ""))
    with pytest.raises(HermailyError) as info:
        await client_for(api).get_domain()
    assert info.value.status == 200
    assert info.value.message == "Unexpected answer from Hermaily: HTTP 200"


async def test_a_network_error_is_a_connection_error(closed_port: str) -> None:
    async with AsyncHermaily(KEY, base_url=closed_port) as client:
        with pytest.raises(HermailyConnectionError) as info:
            await client.get_domain()
    assert info.value.status == 0
    assert info.value.timed_out is False


async def test_a_real_timeout_is_a_connection_error_with_timed_out(silent_server: str) -> None:
    async with AsyncHermaily(KEY, base_url=silent_server, timeout=60) as client:
        started = time.monotonic()
        with pytest.raises(HermailyConnectionError) as info:
            await client.get_domain(timeout=0.1)
    assert info.value.timed_out is True
    assert time.monotonic() - started < 2


async def test_async_context_manager_closes_its_own_client_but_not_a_passed_one() -> None:
    async with AsyncHermaily(KEY) as client:
        inner = client._http
    assert inner.is_closed

    http = httpx.AsyncClient(transport=FakeApi(Answer(200, {})).async_transport())
    async with AsyncHermaily(KEY, http_client=http) as client:
        await client.get_domain()
    assert not http.is_closed
    await http.aclose()


async def test_aclose_closes_its_own_client() -> None:
    client = AsyncHermaily(KEY)
    await client.aclose()
    assert client._http.is_closed


async def test_validation_and_repr_match_the_sync_client() -> None:
    with pytest.raises(ValueError, match="api_key"):
        AsyncHermaily("")
    with pytest.raises(ValueError, match="lang"):
        AsyncHermaily(KEY, lang="de")
    client = AsyncHermaily(KEY, base_url="https://example.test/")
    assert client.base_url == "https://example.test"
    assert KEY not in repr(client)
    await client.aclose()
