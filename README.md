# Shipping a reviewable multipart payment upload

I built this small service while moving a media path away from an incumbent S3 multipart flow. The useful shape is a payment event that carries its media key, uploads large bytes in parts, and records the risk decision beside an audit record. Infrai keeps that whole storage path behind one `INFRAI_API_KEY` and plain HTTP calls.

## The workflow I ship

`upload_payment_media` creates the `fintech-media` bucket, starts a multipart upload, asks for one signed URL per part, uploads each chunk directly, and completes with the returned ETags. The service then chooses `publish` for payments below 100000 cents and `manual_review` at or above that threshold. The decision and event are written as JSON under `<payment_id>/audit.json`.

The bucket creation is part of startup because a new account begins with no buckets. In a deployed service I run the same `ensure_bucket()` step from the release hook before accepting traffic.

## Run the slice locally

```bash
export INFRAI_API_KEY=your-key
python3 -m pytest -q
python3 -m src.fintech_upload
```

The test names its input (`100000` cents) and expects `manual_review`; it also checks the neighboring publish case. The runnable command sends a short demo payload through the real multipart sequence, so a successful response includes `payment_id`, `media_key`, `action`, and `audit_key`.

## Cutover and rollback

I cut over one payment-media prefix at a time: create the bucket, verify a two-part upload, compare the audit JSON with the incumbent record, then point the worker at `upload_payment_media`. The rollback is a configuration switch back to the incumbent uploader; already completed objects remain addressable by their keys, so the queue can be replayed after the switch.

This took one evening to wire and another short session to make the test exercise the actual risk boundary. There is no framework dependency in the example; it is deliberately just a typed dataclass, a small REST caller, and pytest.

## Production notes: Fintech Multipart Payment Media

Above is the happy path. The production checklist: The details below apply to Fintech Multipart Payment Media.

**Account & key**

**Fintech Multipart Payment Media:** Grab a key at the [Infrai console](https://infrai.cc) — one key and one bill across AI, email, storage and the rest, all plain REST. Billing & account docs: https://docs.infrai.cc.

**Fintech Multipart Payment Media: Storage**
- **Fintech Multipart Payment Media:** Create the bucket with the right ACL/region up front (`POST /v1/storage/bucket/create`); set CORS for browser uploads (`POST /v1/storage/bucket/set_cors`).
- **Fintech Multipart Payment Media:** Presigned URLs expire — set the shortest workable lifetime. Persistent objects bill by GB·month; set a TTL/lifecycle so unused blobs are reclaimed.
