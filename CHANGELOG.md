# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- `HermailyError.retry_after`: the seconds of the `Retry-After` header that Hermaily sends with every `rate_limited`
  (HTTP 429) answer, or `None`.

### Fixed

- The READMEs said that `rate_limited` comes without a `Retry-After` header; it always carries one.

## [0.1.0] - 2026-12-04

### Added

- `Hermaily` (sync) and `AsyncHermaily` (asyncio) clients for the native API: `send()` (`POST /v1/send`),
  `send_batch()` (`POST /v1/send/batch`, up to 500 messages, with `is_batch_error()`), `get_message()`
  (`GET /v1/messages/{id}`), `get_domain()` (`GET /v1/domain`) and `upsert_contact()` (`POST /v1/contacts`), with
  `TypedDict`s for every request and answer of the contract.
- Options `api_key`, `base_url`, `lang` (`en` or `es` error messages, sent as `Accept-Language`), `timeout` and
  `http_client`; per-call `timeout`; context-manager support.
- `HermailyError` with `status`, `code`, `message`, `request_id` (`x-request-id`) and `body`, and
  `HermailyConnectionError` for network failures and timeouts (`timed_out`).
- Webhooks: `verify_webhook()`, `verify_webhook_signature()` (`X-Hermaily-Signature`, constant-time comparison,
  timestamp tolerance), `parse_webhook_event()` with a typed `WebhookEvent`, and `sign_webhook()` for tests. Headers
  from Django, Flask/Werkzeug, Starlette/FastAPI, plain dicts, WSGI environs and ASGI pairs.
- Python 3.10 to 3.14; `httpx` is the only dependency.
