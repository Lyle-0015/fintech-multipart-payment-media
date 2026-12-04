import base64
import json
import os
import time
import urllib.request
import urllib.error
from dataclasses import dataclass, asdict
from typing import Any

BASE_URL = "https://api.infrai.cc"
BUCKET = "fintech-media"


class InfraiError(RuntimeError):
    pass


def _call(method: str, path: str, body: Any = None) -> dict:
    key = os.environ.get("INFRAI_API_KEY")
    if not key:
        raise RuntimeError("INFRAI_API_KEY is required")
    payload = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        BASE_URL + path,
        data=payload,
        method=method,
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                envelope = json.loads(response.read())
                if not envelope.get("ok"):
                    error = envelope.get("error", {})
                    raise InfraiError(error.get("code", "request_failed"))
                return envelope.get("data", {})
        except urllib.error.HTTPError as exc:
            envelope = json.loads(exc.read())
            if not envelope.get("ok"):
                error = envelope.get("error", {})
                if exc.code == 429 and attempt < 3:
                    time.sleep(float(exc.headers.get("Retry-After", 2 ** attempt)))
                    continue
                raise InfraiError(error.get("code", "request_failed"))
            raise


@dataclass(frozen=True)
class PaymentEvent:
    payment_id: str
    customer_id: str
    amount_cents: int
    media_key: str


def risk_action(event: PaymentEvent) -> str:
    """Keep high-value media reviewable before it is published."""
    return "manual_review" if event.amount_cents >= 100_000 else "publish"


def ensure_bucket() -> None:
    _call("POST", "/v1/storage/bucket/create", {"name": BUCKET})


def cleanup_demo_resources(event: PaymentEvent) -> None:
    audit_key = event.payment_id + "/audit.json"
    for key in (event.media_key, audit_key):
        _call("DELETE", f"/v1/storage/object/delete/{BUCKET}/{key}")
        listing = _call("GET", f"/v1/storage/object/list/{BUCKET}")
        objects = listing.get("objects", listing) if isinstance(listing, dict) else listing
        if any(
            (item.get("key") if isinstance(item, dict) else item) == key
            for item in (objects or [])
        ):
            raise InfraiError(f"cleanup_failed: {BUCKET}/{key}")
    _call("DELETE", f"/v1/storage/bucket/delete/{BUCKET}")


def upload_payment_media(event: PaymentEvent, content: bytes, part_size: int = 5 * 1024 * 1024) -> dict:
    ensure_bucket()
    # The REST sequence represented by infrai.storage.multipart.create.
    created = _call("POST", f"/v1/storage/multipart/create/{BUCKET}", {"key": event.media_key})
    upload_id = created["upload_id"]
    try:
        parts = []
        for number, start in enumerate(range(0, len(content), part_size), 1):
            signed = _call(
                "POST",
                f"/v1/storage/multipart/presign_part/{upload_id}/{number}",
                {"upload_id": upload_id, "part_number": number},
            )
            request = urllib.request.Request(signed["url"], data=content[start : start + part_size], method="PUT")
            with urllib.request.urlopen(request, timeout=60) as response:
                parts.append({"part_number": number, "etag": response.headers.get("ETag", "")})
        _call("POST", f"/v1/storage/multipart/complete/{upload_id}", {"parts": parts})
    except Exception:
        _call("DELETE", f"/v1/storage/multipart/abort/{upload_id}")
        raise
    decision = risk_action(event)
    audit = {"event": asdict(event), "action": decision, "upload_id": upload_id}
    audit_key = event.payment_id + "/audit.json"
    _call("PUT", f"/v1/storage/object/put/{BUCKET}/{audit_key}", {
        "data_base64": base64.b64encode(json.dumps(audit).encode()).decode(),
        "content_type": "application/json",
    })
    return {"payment_id": event.payment_id, "media_key": event.media_key, "action": decision, "audit_key": audit_key}


if __name__ == "__main__":
    sample = PaymentEvent("pay_demo_001", "customer_42", 125_000, "payments/pay_demo_001.mp4")
    try:
        print(json.dumps(upload_payment_media(sample, b"demo media bytes"), indent=2))
    finally:
        cleanup_demo_resources(sample)
