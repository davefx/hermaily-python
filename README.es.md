# Hermaily para Python

Cliente oficial para Python de [Hermaily](https://hermaily.com), correo transaccional y masivo alojado en la Unión
Europea.

- `Hermaily` y `AsyncHermaily` llaman a la API nativa (`https://api.hermaily.com/v1`): envían un mensaje o un lote,
  siguen un mensaje, consultan el dominio de la clave y añaden contactos con prueba de consentimiento.
- `verify_webhook()` comprueba la firma `X-Hermaily-Signature` de un webhook y lee el evento.

Con tipos completos (`py.typed`, `TypedDict` para cada petición y respuesta) y con [httpx](https://www.python-httpx.org/)
como única dependencia.

[Read in English](README.md)

## Requisitos

- Python 3.10 o posterior
- Una clave de API de Hermaily (`hm_...`) de un dominio verificado: https://app.hermaily.com/api-keys

## Instalación

```bash
pip install hermaily
```

## Enviar un mensaje

```python
import os
from hermaily import Hermaily

hermaily = Hermaily(os.environ["HERMAILY_API_KEY"], lang="es")

enviado = hermaily.send({
    "from": "Acme <hola@acme.example>",
    "to": ["lucia@example.com"],
    "subject": "Tu pedido va de camino",
    "html": "<p>Hola, Lucía: tu pedido 48213 ha salido.</p>",
    "text": "Hola, Lucía: tu pedido 48213 ha salido.",
    "tags": ["envios"],
    "metadata": {"order_id": "48213"},
})

print(enviado["id"], enviado["status"])  # "0b5e0bd8-...", "queued"
```

La petición es el `SendRequest` de la propia API como diccionario, con los mismos nombres de campo (ver
https://hermaily.com/openapi.yaml): `from`, `to`, `cc`, `bcc`, `reply_to`, `subject`, `html`, `text`, `headers`,
`attachments` (`filename`, `content` en base64, `content_type`, `content_id` para imágenes en línea), `tags` (hasta
10), `metadata`, `stream` (`transactional` o `broadcast`), `track_opens` y `track_clicks`. Las direcciones pueden ir
como cadena, como cadena separada por comas o como lista, y se acepta `Nombre <correo>`. Las respuestas también son
diccionarios, tipados como `TypedDict` (`hermaily.types`), así que el editor y mypy conocen cada campo.

Que `send()` vuelva sin error significa aceptado, no entregado. `status` es `queued` (se enviará), `held` (un envío
masivo retenido para revisión manual) o `suppressed` (todos los destinatarios están en la lista de supresión y no se
envía nada). Sigue el mensaje con `get_message()` o con webhooks.

Un adjunto es el fichero en base64:

```python
import base64
from pathlib import Path

pdf = base64.b64encode(Path("factura-48213.pdf").read_bytes()).decode("ascii")
hermaily.send({
    "from": "Acme <facturas@acme.example>",
    "to": "lucia@example.com",
    "subject": "Tu factura",
    "text": "Te la adjunto.",
    "attachments": [{"filename": "factura-48213.pdf", "content": pdf}],
})
```

### asyncio

`AsyncHermaily` tiene los mismos métodos, como corrutinas:

```python
import asyncio
import os
from hermaily import AsyncHermaily

async def main() -> None:
    async with AsyncHermaily(os.environ["HERMAILY_API_KEY"], lang="es") as hermaily:
        enviado = await hermaily.send({
            "from": "Acme <hola@acme.example>",
            "to": "lucia@example.com",
            "subject": "Tu pedido va de camino",
            "text": "Hola, Lucía: tu pedido 48213 ha salido.",
        })
        print(enviado["id"])

asyncio.run(main())
```

### Otras operaciones

```python
from hermaily import is_batch_error

# Hasta 500 mensajes; un resultado por mensaje, en orden. La llamada va bien aunque fallen algunos.
resultado = hermaily.send_batch([mensaje1, mensaje2])
for entrada in resultado["data"]:
    if is_batch_error(entrada):
        print(entrada["error"]["code"], entrada["error"]["message"])
    else:
        print(entrada["id"])

# Estado de un mensaje y todos sus eventos (entrega, rebote, apertura, clic...)
mensaje = hermaily.get_message(enviado["id"])
print(mensaje["status"], mensaje["events"])

# El dominio de la clave, si está verificado y si la cuenta puede enviar
dominio = hermaily.get_domain()  # {"domain", "verified", "stream", "account_status", "can_send"}

# Añadir o actualizar un contacto, con prueba de consentimiento
contacto = hermaily.upsert_contact({
    "email": "lucia@example.com",
    "first_name": "Lucía",
    "list_ids": ["5d9a3c1e-..."],
    "consent_text": "Quiero recibir el boletín mensual",
    "consent_ip": "203.0.113.7",
    "consent_source": "formulario-alta",
})
```

| Método | Endpoint |
| --- | --- |
| `send(message)` | `POST /v1/send` |
| `send_batch(messages)` | `POST /v1/send/batch` |
| `get_message(id)` | `GET /v1/messages/{id}` |
| `get_domain()` | `GET /v1/domain` |
| `upsert_contact(contact)` | `POST /v1/contacts` |

Todos los métodos admiten el argumento con nombre `timeout` (en segundos), solo para esa llamada. `send_batch()`
lanza `ValueError` sin llamar a la API si le pasas más de 500 mensajes.

### Opciones

```python
Hermaily(
    os.environ["HERMAILY_API_KEY"],  # obligatoria
    lang="es",          # idioma de los mensajes de error de la API: "en" (por defecto) o "es"
    timeout=10.0,       # segundos por petición, 30 por defecto; None espera indefinidamente
    base_url="https://api.hermaily.com",  # por defecto
    http_client=None,   # tu propio httpx.Client (httpx.AsyncClient para AsyncHermaily)
)
```

La clave va en `Authorization: Bearer`. El cliente envía `User-Agent: hermaily-python/<versión>`.

Usa el cliente como gestor de contexto (`with` / `async with`), o llama a `close()` / `await aclose()`, para liberar
sus conexiones. Si le pasas `http_client` (para proxies, transportes propios o límites de conexiones), es tuyo: el
cliente de Hermaily no lo cierra, y aplica su propio `timeout` a cada petición.

## Errores

Cuando la API responde con un error, el método lanza `HermailyError`:

```python
from hermaily import HermailyError

try:
    hermaily.send(mensaje)
except HermailyError as err:
    print(err.status, err.code, err.message, err.request_id)
    raise
```

| Atributo | |
| --- | --- |
| `status` | estado HTTP (`0` si no hubo respuesta) |
| `code` | `unauthorized`, `forbidden`, `not_found`, `validation`, `conflict`, `rate_limited`, `quota_exceeded`, `internal`, o `None` |
| `message` | el mensaje de Hermaily, en el idioma elegido con `lang` (también `str(err)`) |
| `request_id` | el `x-request-id` de la respuesta, si lo hay; indícalo al pedir soporte |
| `body` | la respuesta, como JSON ya leído o como texto |
| `retry_after` | segundos que esperar antes de reintentar, de la cabecera `Retry-After` de una respuesta `rate_limited`; si no, `None` |

Programa contra `code`, no contra el texto. `code` es `None` cuando la respuesta no traía el objeto de error de
Hermaily: un cuerpo que la API no puede leer se rechaza con `400`, `415` o `422` y una explicación en texto plano,
que acaba en `message`. Una respuesta `2xx` que no es JSON también lanza `HermailyError`, en vez de pasar en silencio.

`HermailyConnectionError` (una subclase, con `status` `0`) significa que no hubo respuesta: fallo de red o de DNS, o
se agotó el tiempo (`timed_out` es `True`). La excepción original de `httpx` queda encadenada en `__cause__`.

El cliente no reintenta. `rate_limited` (HTTP 429) es el límite por minuto del plan (o, mientras una cuenta nueva se
calienta, su límite diario) y llega con la cabecera `Retry-After` con los segundos que hay que esperar, disponibles en
`err.retry_after`. `internal` se puede reintentar sin problema. Para reintentar sin enviar un correo dos veces, mira
[Envíos idempotentes y reintentos](https://hermaily.com/es/guias/idempotencia-y-reintentos/).

## Webhooks

Hermaily firma cada webhook con `X-Hermaily-Signature: t=<segundos unix>,v1=<hex HMAC-SHA256(secreto, "<t>." + cuerpo)>`.
`verify_webhook()` la comprueba sobre el cuerpo en crudo en tiempo constante, rechaza firmas de más de 5 minutos
(se cambia con `tolerance`, en segundos; `0` desactiva la comprobación) y devuelve el evento. Todos los formatos de
webhook llevan esta cabecera, así que `verify_webhook_signature()` sirve sea cual sea el formato que elegiste en el
panel; `verify_webhook()` y `parse_webhook_event()` leen el formato nativo.

La firma cubre exactamente los bytes recibidos: lee el cuerpo en crudo, nunca lo conviertas a objeto y lo vuelvas a
serializar.

**Django**

```python
from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from hermaily import WebhookSignatureError, verify_webhook

@csrf_exempt
@require_POST
def webhook_hermaily(request):
    try:
        evento = verify_webhook(request.body, request.headers, settings.HERMAILY_WEBHOOK_SECRET)
    except WebhookSignatureError:
        return HttpResponse(status=401)

    if evento["type"] == "bounce":
        ...  # evento["recipient"], evento["data"]["diagnostic"], evento["message"]["metadata"]["order_id"]
    return HttpResponse(status=204)
```

**Flask**

```python
import os
from flask import Flask, request
from hermaily import WebhookSignatureError, verify_webhook

app = Flask(__name__)

@app.post("/webhooks/hermaily")
def webhook_hermaily():
    try:
        evento = verify_webhook(request.get_data(), request.headers, os.environ["HERMAILY_WEBHOOK_SECRET"])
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
async def webhook_hermaily(request: Request) -> Response:
    cuerpo = await request.body()
    try:
        evento = verify_webhook(cuerpo, request.headers, os.environ["HERMAILY_WEBHOOK_SECRET"])
    except WebhookSignatureError:
        return Response(status_code=401)
    ...
    return Response(status_code=204)
```

El argumento de cabeceras puede ser el objeto de cabeceras del framework (`request.headers` o `request.META` de
Django, `request.headers` de Flask y Starlette), un diccionario (se busca sin distinguir mayúsculas), una lista de
pares `(nombre, valor)` (ASGI) o el propio valor de la cabecera. El cuerpo en crudo puede ser `bytes` o `str`.

| Función | |
| --- | --- |
| `verify_webhook(payload, headers, secret, *, tolerance=300)` | comprueba y después lee; devuelve un `WebhookEvent` |
| `verify_webhook_signature(payload, signature_header, secret, *, tolerance=300)` | solo la firma, cualquier formato |
| `parse_webhook_event(payload)` | solo lee el formato nativo |
| `sign_webhook(payload, secret, timestamp=None)` | la cabecera que enviaría Hermaily, para probar tu endpoint |

Una firma no válida lanza `WebhookSignatureError` (responde `401`); un cuerpo bien firmado que no es un evento
nativo lanza `WebhookPayloadError`. Un secreto vacío es un error de programación y lanza `ValueError`.

Un `WebhookEvent` es un diccionario con `id`, `type`, `occurred_at`, `recipient`, `data` (detalles según el tipo:
`smtp_response`, `diagnostic`, `url`...) y `message` (`id`, `from`, `to`, `subject`, `tags`, `metadata`, `stream`);
las partes opcionales que falten se rellenan con valores vacíos. Tipos de evento: `send`, `delivery`,
`delivery_delay`, `bounce`, `complaint`, `reject`, `open`, `click`, `rendering_failure`, `unsubscribe` (exportados
como `EVENT_TYPES`). La entrega es al menos una vez: usa `evento["id"]` para descartar duplicados. Cualquier `2xx` en
menos de 10 segundos cuenta como entregado; lo demás se reintenta con espera exponencial durante aproximadamente un día y medio.

Para probar tu propio endpoint, firma un cuerpo como lo haría Hermaily:

```python
from hermaily import sign_webhook

cuerpo = b'{"id":"1","type":"delivery","occurred_at":"2026-11-21T10:42:03Z"}'
cabeceras = {"X-Hermaily-Signature": sign_webhook(cuerpo, "hmwh_test_secret")}
```

## O por SMTP, sin instalar nada

Si solo necesitas enviar desde Django, su backend SMTP de serie funciona con el relé SMTP de Hermaily y no necesita
ninguna dependencia:

```python
# settings.py
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.hermaily.com"
EMAIL_PORT = 587          # STARTTLS; o 465 con EMAIL_USE_SSL = True
EMAIL_USE_TLS = True
EMAIL_HOST_USER = "apikey"
EMAIL_HOST_PASSWORD = os.environ["HERMAILY_API_KEY"]
DEFAULT_FROM_EMAIL = "Acme <hola@acme.example>"
```

Los mismos datos valen para `smtplib` o cualquier biblioteca SMTP. Por SMTP, añade una cabecera `X-Hermaily-Tag` por
etiqueta y `X-Hermaily-Stream: broadcast` para el envío masivo (en Django, `EmailMessage(headers={...})`). El relé
SMTP no tiene campo de metadatos ni reescribe enlaces (no hay seguimiento de clics); para eso, usa la API.

## Desarrollo

```bash
python -m venv .venv
.venv/bin/pip install --group dev -e .   # pip 25.1 o posterior
.venv/bin/pytest --cov                   # pruebas, exige cobertura del 100 %
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/mypy                           # --strict, sobre src/
.venv/bin/python -m build && .venv/bin/twine check --strict dist/* && .venv/bin/python scripts/check_dist.py
```

## Licencia

MIT. Ver [LICENSE](LICENSE).
