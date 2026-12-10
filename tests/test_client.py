"""The synchronous client, against a recording httpx.MockTransport (and real sockets for network failures)."""

from __future__ import annotations

import time
from importlib.metadata import version
from typing import Any

import httpx
import pytest

import hermaily
from hermaily import (
    MAX_BATCH_SIZE,
    Hermaily,
    HermailyConnectionError,
    HermailyError,
    is_batch_error,
)

from .conftest import ACCEPTED, KEY, Answer, FakeApi

MESSAGE: dict[str, Any] = {
    "from": "Acme <hello@acme.example>",
    "to": ["lucia@example.com"],
    "cc": "ana@example.com",
    "reply_to": "support@acme.example",
    "subject": "Your order is on its way",
    "html": "<p>Hi Lucía, your order 48213 has shipped.</p>",
    "text": "Hi Lucía, your order 48213 has shipped.",
    "tags": ["shipping", "es"],
    "metadata": {"order_id": "48213"},
    "headers": {"X-Entity-Ref-ID": "48213"},
    "attachments": [{"filename": "a.txt", "content": "aGVsbG8=", "content_type": "text/plain"}],
    "stream": "transactional",
    "track_opens": True,
    "track_clicks": False,
}
SIMPLE: dict[str, Any] = {"from": "a@acme.example", "to": "b@example.com", "subject": "s", "text": "t"}


def client_for(api: FakeApi, **kwargs: Any) -> Hermaily:
    return Hermaily(KEY, http_client=httpx.Client(transport=api.transport()), **kwargs)


# ------------------------------------------------------------------ request shape


def test_send_posts_the_send_request_with_bearer_auth_and_json() -> None:
    api = FakeApi(Answer(202, ACCEPTED))
    res = client_for(api).send(MESSAGE)

    assert res == ACCEPTED
    req = api.last
    assert req.method == "POST"
    assert req.url == "https://api.hermaily.com/v1/send"
    assert req.headers["authorization"] == f"Bearer {KEY}"
    assert req.headers["content-type"] == "application/json"
    assert req.headers["accept"] == "application/json"
    assert req.headers["accept-language"] == "en"
    assert req.headers["user-agent"] == f"hermaily-python/{hermaily.__version__}"
    assert req.json == MESSAGE


def test_the_body_is_utf8_json_with_non_ascii_characters_kept() -> None:
    api = FakeApi(Answer(202, ACCEPTED))
    client_for(api).send(MESSAGE)
    assert "Lucía".encode() in api.last.content


def test_lang_es_asks_for_spanish_error_messages() -> None:
    api = FakeApi(Answer(202, ACCEPTED))
    client_for(api, lang="es").send(SIMPLE)
    assert api.last.headers["accept-language"] == "es"


def test_base_url_is_used_and_a_trailing_slash_ignored() -> None:
    api = FakeApi(Answer(202, ACCEPTED))
    client_for(api, base_url="http://localhost:8080/").send(SIMPLE)
    assert api.last.url == "http://localhost:8080/v1/send"


# ------------------------------------------------------------------ every /v1 operation


def test_send_batch_posts_a_list_and_returns_one_entry_per_message() -> None:
    error = {"error": {"code": "validation", "message": "Subject is empty"}}
    api = FakeApi(Answer(200, {"data": [ACCEPTED, error]}))
    batch = [
        {"from": "a@acme.example", "to": "b@example.com", "subject": "one", "text": "1"},
        {"from": "a@acme.example", "to": "c@example.com", "subject": "", "text": "2"},
    ]
    res = client_for(api).send_batch(batch)

    assert api.last.method == "POST"
    assert api.last.path == "/v1/send/batch"
    assert api.last.headers["authorization"] == f"Bearer {KEY}"
    assert api.last.json == batch
    assert res == {"data": [ACCEPTED, error]}
    assert is_batch_error(res["data"][0]) is False
    assert is_batch_error(res["data"][1]) is True


def test_send_batch_accepts_any_sequence_or_iterable() -> None:
    api = FakeApi(Answer(200, {"data": [ACCEPTED]}))
    client_for(api).send_batch((SIMPLE,))
    assert api.last.json == [SIMPLE]
    client_for(api).send_batch(m for m in [SIMPLE])
    assert api.last.json == [SIMPLE]


def test_send_batch_refuses_more_than_500_messages_before_calling_the_api() -> None:
    api = FakeApi(Answer(200, {"data": []}))
    with pytest.raises(ValueError, match="at most 500"):
        client_for(api).send_batch([SIMPLE] * (MAX_BATCH_SIZE + 1))
    assert api.requests == []
    assert MAX_BATCH_SIZE == 500


def test_send_batch_refuses_a_single_message_or_a_string() -> None:
    api = FakeApi(Answer(200, {"data": []}))
    with pytest.raises(TypeError):
        client_for(api).send_batch(SIMPLE)
    with pytest.raises(TypeError):
        client_for(api).send_batch("nope")
    assert api.requests == []


def test_get_message_gets_the_message_without_a_body_escaping_the_id() -> None:
    message = {
        "id": ACCEPTED["id"],
        "stream": "transactional",
        "from": "Acme <hello@acme.example>",
        "to": ["lucia@example.com"],
        "subject": "Your order is on its way",
        "status": "delivered",
        "tags": ["shipping"],
        "tag": "shipping",
        "created_at": "2026-11-21T10:42:01.000Z",
        "sent_at": "2026-11-21T10:42:02.000Z",
        "open_count": 0,
        "click_count": 0,
        "queue_reason": None,
        "events": [
            {
                "type": "delivery",
                "recipient": "lucia@example.com",
                "occurred_at": "2026-11-21T10:42:03.120Z",
                "data": {},
            }
        ],
    }
    api = FakeApi(Answer(200, message))
    client = client_for(api)
    assert client.get_message(ACCEPTED["id"]) == message
    client.get_message("a/b?c d")

    assert api.requests[0].method == "GET"
    assert api.requests[0].path == f"/v1/messages/{ACCEPTED['id']}"
    assert api.requests[0].content == b""
    assert "content-type" not in api.requests[0].headers
    assert api.requests[1].path == "/v1/messages/a%2Fb%3Fc%20d"


def test_get_domain_gets_the_key_domain() -> None:
    domain = {
        "domain": "acme.example",
        "verified": True,
        "stream": None,
        "account_status": "active",
        "can_send": True,
    }
    api = FakeApi(Answer(200, domain))
    assert client_for(api).get_domain() == domain
    assert api.last.method == "GET"
    assert api.last.path == "/v1/domain"
    assert api.last.headers["authorization"] == f"Bearer {KEY}"


def test_upsert_contact_posts_the_contact_and_returns_the_201_body() -> None:
    contact = {
        "email": "lucia@example.com",
        "first_name": "Lucía",
        "attributes": {"plan": "pro"},
        "list_ids": ["5d9a3c1e-0000-4000-8000-000000000002"],
        "consent_text": "I want the monthly newsletter",
        "consent_ip": "203.0.113.7",
        "consent_at": "2026-11-21T10:00:00Z",
        "consent_source": "signup-form",
    }
    api = FakeApi(Answer(201, {"id": "5d9a3c1e-0000-4000-8000-000000000001"}))
    assert client_for(api).upsert_contact(contact) == {"id": "5d9a3c1e-0000-4000-8000-000000000001"}
    assert api.last.method == "POST"
    assert api.last.path == "/v1/contacts"
    assert api.last.json == contact


# ------------------------------------------------------------------ errors

ERROR_CASES = [
    (401, "unauthorized", "Invalid API key"),
    (402, "quota_exceeded", "Monthly quota used up"),
    (403, "forbidden", "This API key can only send through the transactional stream"),
    (404, "not_found", "Not found"),
    (409, "conflict", "The contact unsubscribed"),
    (422, "validation", "The sender's domain (acme.example) is not verified in this account"),
    (429, "rate_limited", "Limit of 600 emails per minute exceeded"),
    (500, "internal", "Unexpected error"),
]


@pytest.mark.parametrize(("status", "code", "message"), ERROR_CASES)
def test_an_error_answer_becomes_hermaily_error_with_its_code(status: int, code: str, message: str) -> None:
    body = {"error": {"code": code, "message": message}}
    api = FakeApi(Answer(status, body, {"x-request-id": "req-123"}))
    with pytest.raises(HermailyError) as info:
        client_for(api).send(SIMPLE)
    err = info.value
    assert type(err) is HermailyError
    assert err.status == status
    assert err.code == code
    assert err.message == message
    assert str(err) == message
    assert err.request_id == "req-123"
    assert err.body == body


def test_a_429_carries_the_retry_after_seconds() -> None:
    body = {"error": {"code": "rate_limited", "message": "Limit of 600 emails per minute exceeded"}}
    api = FakeApi(Answer(429, body, {"Retry-After": "7"}))
    with pytest.raises(HermailyError) as info:
        client_for(api).send(SIMPLE)
    assert info.value.retry_after == 7


@pytest.mark.parametrize("headers", [{}, {"Retry-After": "soon"}, {"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}])
def test_retry_after_is_none_without_a_number_of_seconds(headers: dict[str, str]) -> None:
    body = {"error": {"code": "rate_limited", "message": "Limit of 600 emails per minute exceeded"}}
    api = FakeApi(Answer(429, body, headers))
    with pytest.raises(HermailyError) as info:
        client_for(api).send(SIMPLE)
    assert info.value.retry_after is None


def test_a_plain_text_rejection_keeps_the_text_with_code_none() -> None:
    text = "Failed to deserialize the JSON body: missing field `subject`"
    api = FakeApi(Answer(422, text))
    with pytest.raises(HermailyError) as info:
        client_for(api).send({"from": "a@acme.example", "to": "b@example.com"})
    err = info.value
    assert err.status == 422
    assert err.code is None
    assert err.message == f"{text} (HTTP 422)"
    assert err.request_id is None
    assert err.body == text


def test_json_that_is_not_the_error_object_has_code_none_and_keeps_the_json() -> None:
    api = FakeApi(Answer(400, {"message": "something else"}))
    with pytest.raises(HermailyError) as info:
        client_for(api).get_domain()
    assert info.value.code is None
    assert info.value.body == {"message": "something else"}
    assert info.value.message == '{"message": "something else"} (HTTP 400)'


@pytest.mark.parametrize(
    "body",
    [
        {"error": "boom"},
        {"error": {"code": 1, "message": "x"}},
        {"error": {"code": "internal"}},
        ["error"],
    ],
)
def test_a_malformed_error_object_has_code_none(body: Any) -> None:
    api = FakeApi(Answer(500, body))
    with pytest.raises(HermailyError) as info:
        client_for(api).get_domain()
    assert info.value.code is None
    assert info.value.body == body


def test_an_empty_error_body_still_gives_a_useful_message() -> None:
    api = FakeApi(Answer(502, None))
    with pytest.raises(HermailyError) as info:
        client_for(api).get_domain()
    assert info.value.status == 502
    assert info.value.code is None
    assert info.value.message == "HTTP 502"
    assert info.value.body == ""


def test_a_long_plain_text_body_is_trimmed_in_the_message() -> None:
    api = FakeApi(Answer(500, "x" * 2000))
    with pytest.raises(HermailyError) as info:
        client_for(api).get_domain()
    assert info.value.message == "x" * 500 + " (HTTP 500)"
    assert info.value.body == "x" * 2000


def test_a_2xx_answer_that_is_not_json_is_an_error_not_a_silent_success() -> None:
    api = FakeApi(Answer(202, "ok"))
    with pytest.raises(HermailyError) as info:
        client_for(api).send(SIMPLE)
    assert info.value.status == 202
    assert info.value.code is None
    assert info.value.message == "Unexpected answer from Hermaily: ok (HTTP 202)"


def test_a_network_error_is_a_connection_error_with_status_0() -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Name or service not known", request=request)

    client = Hermaily(KEY, http_client=httpx.Client(transport=httpx.MockTransport(fail)))
    with pytest.raises(HermailyConnectionError) as info:
        client.get_domain()
    err = info.value
    assert isinstance(err, HermailyError)
    assert err.status == 0
    assert err.code is None
    assert err.timed_out is False
    assert err.request_id is None
    assert isinstance(err.__cause__, httpx.ConnectError)
    assert "Could not reach Hermaily at https://api.hermaily.com" in err.message
    assert "Name or service not known" in err.message


def test_a_refused_connection_is_a_connection_error(closed_port: str) -> None:
    with Hermaily(KEY, base_url=closed_port) as client, pytest.raises(HermailyConnectionError) as info:
        client.get_domain()
    assert info.value.timed_out is False
    assert info.value.status == 0


def test_a_timeout_from_the_transport_is_a_connection_error_with_timed_out() -> None:
    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    client = Hermaily(KEY, timeout=7, http_client=httpx.Client(transport=httpx.MockTransport(slow)))
    with pytest.raises(HermailyConnectionError) as info:
        client.get_domain()
    assert info.value.timed_out is True
    assert info.value.status == 0
    assert info.value.message == "Hermaily did not answer within 7 seconds."
    assert isinstance(info.value.__cause__, httpx.ReadTimeout)


def test_the_timeout_option_stops_a_real_slow_server(silent_server: str) -> None:
    with Hermaily(KEY, base_url=silent_server, timeout=0.1) as client:
        started = time.monotonic()
        with pytest.raises(HermailyConnectionError) as info:
            client.get_domain()
    assert info.value.timed_out is True
    assert time.monotonic() - started < 2


def test_a_per_call_timeout_overrides_the_client_one(silent_server: str) -> None:
    with Hermaily(KEY, base_url=silent_server, timeout=60) as client:
        started = time.monotonic()
        with pytest.raises(HermailyConnectionError) as info:
            client.get_domain(timeout=0.1)
    assert info.value.timed_out is True
    assert "0.1 seconds" in info.value.message
    assert time.monotonic() - started < 2


def test_the_timeout_is_passed_to_httpx_and_none_waits_forever() -> None:
    seen: list[Any] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request.extensions["timeout"])
        return httpx.Response(200, json={})

    client = Hermaily(KEY, timeout=12.5, http_client=httpx.Client(transport=httpx.MockTransport(record)))
    client.get_domain()
    client.get_domain(timeout=None)
    assert seen[0] == {"connect": 12.5, "read": 12.5, "write": 12.5, "pool": 12.5}
    assert seen[1] == {"connect": None, "read": None, "write": None, "pool": None}


def test_requests_are_not_retried() -> None:
    api = FakeApi(Answer(500, {"error": {"code": "internal", "message": "Unexpected error"}}))
    with pytest.raises(HermailyError):
        client_for(api).send(SIMPLE)
    assert len(api.requests) == 1


# ------------------------------------------------------------------ configuration and lifecycle


def test_the_api_key_is_required() -> None:
    with pytest.raises(ValueError, match="api_key"):
        Hermaily("")
    with pytest.raises(ValueError, match="api_key"):
        Hermaily(None)


def test_lang_must_be_en_or_es() -> None:
    with pytest.raises(ValueError, match="lang"):
        Hermaily(KEY, lang="fr")


def test_the_options_are_readable() -> None:
    client = Hermaily(KEY, base_url="https://example.test/", lang="es", timeout=5)
    assert client.base_url == "https://example.test"
    assert client.lang == "es"
    assert client.timeout == 5
    client.close()


def test_the_api_key_does_not_leak_in_repr() -> None:
    client = Hermaily(KEY)
    assert KEY not in repr(client)
    assert KEY not in str(client)
    client.close()


def test_context_manager_closes_its_own_http_client() -> None:
    with Hermaily(KEY) as client:
        inner = client._http
    assert inner.is_closed


def test_a_passed_http_client_is_not_closed() -> None:
    http = httpx.Client(transport=FakeApi(Answer(200, {})).transport())
    with Hermaily(KEY, http_client=http) as client:
        client.get_domain()
    assert not http.is_closed
    http.close()


def test_the_version_matches_the_package_metadata() -> None:
    assert hermaily.__version__ == version("hermaily")


def test_errors_have_a_readable_repr() -> None:
    err = HermailyError("Invalid API key", status=401, code="unauthorized", request_id="req-1")
    assert repr(err) == (
        "HermailyError(status=401, code='unauthorized', message='Invalid API key', request_id='req-1', "
        "retry_after=None)"
    )
    conn = HermailyConnectionError("down", timed_out=False)
    assert repr(conn).startswith("HermailyConnectionError(status=0, code=None")


def test_the_public_api() -> None:
    assert set(hermaily.__all__) == {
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
    }
    for name in hermaily.__all__:
        assert hasattr(hermaily, name)
    assert hermaily.DEFAULT_BASE_URL == "https://api.hermaily.com"
    assert hermaily.DEFAULT_TIMEOUT == 30.0
