"""Encrypted installation records and allow-listed standard Web Push."""
import base64
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import requests
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import HTTPException
from py_vapid import Vapid
from pywebpush import WebPushException, webpush


def _decode(value):
    return base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)


def _cipher():
    return Fernet(os.environ["STOCKSCOPE_PUSH_KEY"].encode())


def _vapid():
    key = os.environ["VAPID_PRIVATE_KEY"]
    if Path(key).is_file():
        return Vapid.from_pem(Path(key).read_bytes())
    return Vapid.from_string(key)


def public_key():
    try:
        _cipher()
        key = os.environ["VAPID_PUBLIC_KEY"]
        encoded = _vapid().public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        if _decode(key) == encoded and os.environ["VAPID_SUBJECT"].startswith(("mailto:", "https://")):
            return key
    except Exception:
        pass  # diagnostics intentionally omit keys and file paths
    return None


def _validate(data):
    endpoint = data["endpoint"]
    parsed = urlsplit(endpoint)
    host = parsed.hostname or ""
    allowed = (host in {"web.push.apple.com", "fcm.googleapis.com", "updates.push.services.mozilla.com"}
               or host.endswith(".push.apple.com"))
    if not (allowed and parsed.scheme == "https" and parsed.netloc == host and len(parsed.path) > 1
            and len(endpoint) <= 4096 and not parsed.fragment):
        raise ValueError
    keys = data["keys"]
    public = _decode(keys["p256dh"])
    if len(public) != 65 or len(_decode(keys["auth"])) != 16:
        raise ValueError
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public)
    return {"endpoint": endpoint, "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]}}


def subscribe(db, owner, data, now):
    if not public_key():
        raise HTTPException(503, "Web Push needs server configuration. Your inbox still works.")
    try:
        install = str(UUID(data["installation"]))
        sub = _validate(data["subscription"])
    except (ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(400, "Invalid push subscription") from None
    digest = hashlib.sha256(sub["endpoint"].encode()).hexdigest()
    sealed = _cipher().encrypt(json.dumps(sub).encode())
    # Never transfer a subscription to another signed-in user.
    db.execute("BEGIN IMMEDIATE")
    existing = db.execute("SELECT * FROM monitor_devices WHERE digest=?", (digest,)).fetchone()
    if existing and existing["owner"] != owner:
        raise HTTPException(409, "Remove the previous subscription on this device first.")
    db.execute("DELETE FROM monitor_devices WHERE owner=? AND digest=? AND installation!=?", (owner, digest, install))
    db.execute("""INSERT INTO monitor_devices VALUES (?,?,?,?,?)
        ON CONFLICT(owner,installation) DO UPDATE SET digest=excluded.digest, sealed=excluded.sealed,
        seen=excluded.seen""", (owner, install, digest, sealed, now))


class _NoRedirect(requests.Session):
    def post(self, url, **kwargs):
        return super().post(url, allow_redirects=False, **kwargs)


def send(sealed, payload, ttl):
    """Use only numeric status codes. Never serialize exceptions containing capabilities."""
    try:
        sub = _validate(json.loads(_cipher().decrypt(sealed)))
        with _NoRedirect() as session:
            response = webpush(subscription_info=sub, data=json.dumps(payload),
                               vapid_private_key=_vapid(), vapid_claims={"sub": os.environ["VAPID_SUBJECT"]},
                               requests_session=session, timeout=5, ttl=ttl)
        return response.status_code
    except WebPushException as error:
        return getattr(error.response, "status_code", 503)
    except Exception:
        return 503
