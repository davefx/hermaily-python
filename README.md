# Hermaily for Python

Official Python client for [Hermaily](https://hermaily.com), transactional and broadcast email hosted in the
European Union.

- `Hermaily` and `AsyncHermaily` call the native API (`https://api.hermaily.com/v1`): send one message or a batch,
  follow a message, check the key's domain and add contacts with proof of consent.
- `verify_webhook()` checks the `X-Hermaily-Signature` of a webhook and reads the event.

Fully typed (`py.typed`, `TypedDict` for every request and answer), with [httpx](https://www.python-httpx.org/) as
its only dependency.

[Leer en español](README.es.md)

## Requirements

- Python 3.10 or later
- A Hermaily API key (`hm_...`) for a verified domain: https://app.hermaily.com/api-keys

## Install

```bash
pip install hermaily
```

## Send a message

```python
import os
from hermaily import Hermaily

hermaily = Hermaily(os.environ["HERMAILY_API_KEY"])

sent = hermaily.send({
    "from": "Acme <hello@acme.example>",
    "to": ["lucia@example.com"],
    "subject": "Your order is on its way",
    "html": "<p>Hi Lucía, your order 48213 has shipped.</p>",
    "text": "Hi Lucía, your order 48213 has shipped.",
    "tags": ["shipping"],
    "metadata": {"order_id": "48213"},
})

print(sent["id"], sent["status"])  # "0b5e0bd8-...", "queued"
```

The request is the API's own `SendRequest` as a dict, with the same field names (see
https://hermaily.com/openapi.yaml): `from`, `to`, `cc`, `bcc`, `reply_to`, `subject`, `html`, `text`, `headers`,
`attachments` (`filename`, base64 `content`, `content_type`, `content_id` for inline images), `tags` (up to 10),
`metadata`, `stream` (`transactional` or `broadcast`), `track_opens` and `track_clicks`. Addresses can be a string,
a comma-separated string or a list, and `Name <email>` is accepted. Answers are plain dicts too, typed as
`TypedDict`s (`hermaily.types`), so your editor and mypy know every field.

A returned `send()` means accepted, not delivered. `status` is `queued` (it will be sent), `held` (a broadcast held
for manual review) or `suppressed` (every recipient is on the suppression list, so nothing is sent). Follow the
message with `get_message()` or with webhooks.

An attachment is the file in base64:

```python
import base64
from pathlib import Path

pdf = base64.b64encode(Path("invoice-48213.pdf").read_bytes()).decode("ascii")
hermaily.send({
    "from": "Acme <billing@acme.example>",
    "to": "lucia@example.com",
    "subject": "Your invoice",
    "text": "Attached.",
    "attachments": [{"filename": "invoice-48213.pdf", "content": pdf}],
})
```

### asyncio

`AsyncHermaily` has the same methods, as coroutines:

```python
import asyncio
import os
from hermaily import AsyncHermaily

async def main() -> None:
    async with AsyncHermaily(os.environ["HERMAILY_API_KEY"]) as hermaily:
        sent = await hermaily.send({
            "from": "Acme <hello@acme.example>",
            "to": "lucia@example.com",
            "subject": "Your order is on its way",
            "text": "Hi Lucía, your order 48213 has shipped.",
        })
        print(sent["id"])

asyncio.run(main())
```

### Other operations

```python
from hermaily import is_batch_error

# Up to 500 messages; one result per message, in order. The call succeeds even if some entries failed.
result = hermaily.send_batch([message1, message2])
for entry in result["data"]:
    if is_batch_error(entry):
        print(entry["error"]["code"], entry["error"]["message"])
    else:
        print(entry["id"])

# Status of a message and every event recorded for it (delivery, bounce, open, click...)
message = hermaily.get_message(sent["id"])
print(message["status"], message["events"])

# The key's domain, whether it is verified and whether the account can send
domain = hermaily.get_domain()  # {"domain", "verified", "stream", "account_status", "can_send"}

# Add or update a contact, with proof of consent
contact = hermaily.upsert_contact({
    "email": "lucia@example.com",
    "first_name": "Lucía",
    "list_ids": ["5d9a3c1e-..."],
    "consent_text": "I want to receive the monthly newsletter",
    "consent_ip": "203.0.113.7",
    "consent_source": "signup-form",
})
```

| Method | Endpoint |
| --- | --- |
| `send(message)` | `POST /v1/send` |
| `send_batch(messages)` | `POST /v1/send/batch` |
| `get_message(id)` | `GET /v1/messages/{id}` |
| `get_domain()` | `GET /v1/domain` |
| `upsert_contact(contact)` | `POST /v1/contacts` |

Every method takes an optional keyword argument `timeout` (seconds) for that call only. `send_batch()` raises
`ValueError` before calling the API if you pass more than 500 messages.

### Options

```python
Hermaily(
    os.environ["HERMAILY_API_KEY"],  # required
    lang="es",          # language of API error messages: "en" (default) or "es"
    timeout=10.0,       # seconds per request, default 30; None waits forever
    base_url="https://api.hermaily.com",  # default
    http_client=None,   # your own httpx.Client (httpx.AsyncClient for AsyncHermaily)
)
```

The key goes in `Authorization: Bearer`. The client sends `User-Agent: hermaily-python/<version>`.

Use the client as a context manager (`with` / `async with`), or call `close()` / `await aclose()`, to release its
connections. If you pass `http_client` (for proxies, custom transports or connection limits), you own it: the
Hermaily client does not close it, and applies its own `timeout` to every request.

## Errors

When the API answers with an error, the method raises `HermailyError`:

```python
from hermaily import HermailyError

try:
    hermaily.send(message)
except HermailyError as err:
    print(err.status, err.code, err.message, err.request_id)
    raise
```

| Attribute | |
| --- | --- |
| `status` | HTTP status (`0` if there was no answer) |
| `code` | `unauthorized`, `forbidden`, `not_found`, `validation`, `conflict`, `rate_limited`, `quota_exceeded`, `internal`, or `None` |
| `message` | Hermaily's message, in the language set with `lang` (also `str(err)`) |
| `request_id` | the `x-request-id` of the answer, if present; quote it when asking for support |
| `body` | the answer, as parsed JSON or text |
| `retry_after` | seconds to wait before retrying, from the `Retry-After` header of a `rate_limited` answer; otherwise `None` |

Write your code against `code`, not against the text. `code` is `None` when the answer did not carry Hermaily's
error object: a body the API cannot parse is rejected with `400`, `415` or `422` and a plain-text explanation, which
ends up in `message`. A `2xx` answer that is not JSON also raises `HermailyError`, rather than passing silently.

`HermailyConnectionError` (a subclass, with `status` `0`) means there was no answer: network or DNS failure, or the
timeout reached (`timed_out` is `True`). The original `httpx` exception is chained as `__cause__`.

The client does not retry. `rate_limited` (HTTP 429) is the plan's per-minute limit (or, while a new account warms
up, its daily limit) and comes with a `Retry-After` header holding the seconds to wait, available as
`err.retry_after`. `internal` is safe to retry. To retry without sending an email twice, see
[Idempotent sending and retries](https://hermaily.com/guides/idempotency-and-retries/).

## Webhooks

Hermaily signs every webhook with `X-Hermaily-Signature: t=<unix seconds>,v1=<hex HMAC-SHA256(secret, "<t>." + body)>`.
`verify_webhook()` checks it over the raw body in constant time, rejects signatures older than 5 minutes
(configurable with `tolerance`, in seconds; `0` disables the check) and returns the event. Every webhook format
carries this header, so `verify_webhook_signature()` works whichever format you chose in the dashboard;
`verify_webhook()` and `parse_webhook_event()` read the native format.

The signature covers the exact bytes received: read the body raw, never parse it and serialize it again.

**Django**

```python
from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from hermaily import WebhookSignatureError, verify_webhook

@csrf_exempt
@require_POST
def hermaily_webhook(request):
    try:
        event = verify_webhook(request.body, request.headers, settings.HERMAILY_WEBHOOK_SECRET)
    except WebhookSignatureError:
        return HttpResponse(status=401)

    if event["type"] == "bounce":
        ...  # event["recipient"], event["data"]["diagnostic"], event["message"]["metadata"]["order_id"]
    return HttpResponse(status=204)
```

**Flask**

```python
import os
from flask import Flask, request
from hermaily import WebhookSignatureError, verify_webhook

app = Flask(__name__)

@app.post("/webhooks/hermaily")
def hermaily_webhook():
    try:
        event = verify_webhook(request.get_data(), request.headers, os.environ["HERMAILY_WEBHOOK_SECRET"])
    except WebhookSignatureError:
        return "", 401
    ...
    return "", 204
```

**FastAPI**

```python
import os
from fastapi import FastAPI, Request, Response
from hermaily import WebhookSignatureError, verify_webhook

app = FastAPI()

@app.post("/webhooks/hermaily")
async def hermaily_webhook(request: Request) -> Response:
    body = await request.body()
    try:
        event = verify_webhook(body, request.headers, os.environ["HERMAILY_WEBHOOK_SECRET"])
    except WebhookSignatureError:
        return Response(status_code=401)
    ...
    return Response(status_code=204)
```

The headers argument can be the framework's headers object (Django `request.headers` or `request.META`, Flask and
Starlette `request.headers`), a dict (looked up without regard to case), a list of `(name, value)` pairs (ASGI) or
the header value itself. The raw body can be `bytes` or `str`.

| Function | |
| --- | --- |
| `verify_webhook(payload, headers, secret, *, tolerance=300)` | verifies, then parses; returns a `WebhookEvent` |
| `verify_webhook_signature(payload, signature_header, secret, *, tolerance=300)` | only the signature, any format |
| `parse_webhook_event(payload)` | only parses the native format |
| `sign_webhook(payload, secret, timestamp=None)` | the header Hermaily would send, to test your endpoint |

An invalid signature raises `WebhookSignatureError` (answer `401`); a signed body that is not a native event raises
`WebhookPayloadError`. An empty secret is a programming error and raises `ValueError`.

A `WebhookEvent` is a dict with `id`, `type`, `occurred_at`, `recipient`, `data` (type-dependent details:
`smtp_response`, `diagnostic`, `url`...) and `message` (`id`, `from`, `to`, `subject`, `tags`, `metadata`,
`stream`); missing optional parts are filled with empty values. Event types: `send`, `delivery`, `delivery_delay`,
`bounce`, `complaint`, `reject`, `open`, `click`, `rendering_failure`, `unsubscribe` (exported as `EVENT_TYPES`).
Delivery is at least once: use `event["id"]` to discard duplicates. Any `2xx` within 10 seconds counts as
delivered; anything else is retried with exponential backoff for about a day and a half.

To test your own endpoint, sign a body as Hermaily would:

```python
from hermaily import sign_webhook

body = b'{"id":"1","type":"delivery","occurred_at":"2026-11-21T10:42:03Z"}'
headers = {"X-Hermaily-Signature": sign_webhook(body, "hmwh_test_secret")}
```

## Or SMTP, with no extra package

If you only need to send from Django, its built-in SMTP backend works with Hermaily's SMTP relay and needs no
dependency at all:

```python
# settings.py
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.hermaily.com"
EMAIL_PORT = 587          # STARTTLS; or 465 with EMAIL_USE_SSL = True
EMAIL_USE_TLS = True
EMAIL_HOST_USER = "apikey"
EMAIL_HOST_PASSWORD = os.environ["HERMAILY_API_KEY"]
DEFAULT_FROM_EMAIL = "Acme <hello@acme.example>"
```

The same settings work with Python's `smtplib` or any SMTP library. Over SMTP, add an `X-Hermaily-Tag` header per
tag and `X-Hermaily-Stream: broadcast` for the broadcast stream (in Django, `EmailMessage(headers={...})`). The SMTP
relay has no metadata field and does not rewrite links (no click tracking); use the API for those.

## Development

```bash
python -m venv .venv
.venv/bin/pip install --group dev -e .   # pip 25.1 or later
.venv/bin/pytest --cov                   # tests, 100% coverage required
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/mypy                           # --strict, on src/
.venv/bin/python -m build && .venv/bin/twine check --strict dist/* && .venv/bin/python scripts/check_dist.py
```

## License

MIT. See [LICENSE](LICENSE).
