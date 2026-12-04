"""Checked by mypy --strict (not run): the types users see. Each `type: ignore` must be needed (warn_unused_ignores)."""

from __future__ import annotations

from hermaily import AsyncHermaily, Hermaily, HermailyError, is_batch_error, verify_webhook
from hermaily.types import Accepted, ErrorBody, KeyDomain, Message, SendRequest, WebhookEvent


def sync_usage(client: Hermaily) -> None:
    message: SendRequest = {"from": "Acme <hello@acme.example>", "to": ["lucia@example.com"], "subject": "Hi"}
    sent: Accepted = client.send({**message, "text": "Hello", "tags": ["x"], "stream": "broadcast"})
    status: str = sent["status"]
    domain: KeyDomain = client.get_domain(timeout=5)
    can_send: bool = domain["can_send"]
    found: Message = client.get_message(sent["id"])
    print(status, can_send, found["events"][0]["type"])

    for entry in client.send_batch([message]).get("data", []):
        if is_batch_error(entry):
            narrowed: ErrorBody = entry
            print(narrowed["error"]["code"])

    client.send({"from": "a@acme.example", "to": "b@example.com"})  # type: ignore[typeddict-item]
    client.send({**message, "stream": "nope"})  # type: ignore[typeddict-item]
    client.upsert_contact({"email": "lucia@example.com"})  # type: ignore[typeddict-item]
    Hermaily("hm_x", lang="fr")  # type: ignore[arg-type]


async def async_usage(client: AsyncHermaily) -> None:
    sent: Accepted = await client.send({"from": "a@acme.example", "to": "b@example.com", "subject": "s"})
    print(sent["id"])
    try:
        await client.get_domain()
    except HermailyError as err:
        code: str | None = err.code
        print(code, err.status, err.request_id)


def webhook_usage(body: bytes, headers: dict[str, str]) -> None:
    event: WebhookEvent = verify_webhook(body, headers, "secret")
    sender: str = event["message"]["from"]
    print(sender, event["data"].get("diagnostic"))
