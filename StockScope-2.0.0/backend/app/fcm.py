"""Optional Firebase Cloud Messaging sender (HTTP v1). No-op unless FCM_SERVICE_ACCOUNT_JSON is configured."""
from __future__ import annotations

import json
import logging

import httpx

from .config import FCM_SERVICE_ACCOUNT_JSON

log = logging.getLogger("stockscope.fcm")


def configured() -> bool:
    return bool(FCM_SERVICE_ACCOUNT_JSON)


def send_push(token: str, title: str, body: str) -> bool:
    if not configured():
        return False
    from google.oauth2 import service_account  # type: ignore  (optional dependency: google-auth)
    from google.auth.transport.requests import Request  # type: ignore
    info = json.loads(FCM_SERVICE_ACCOUNT_JSON)
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/firebase.messaging"])
    creds.refresh(Request())
    url = f"https://fcm.googleapis.com/v1/projects/{info['project_id']}/messages:send"
    r = httpx.post(url, headers={"Authorization": f"Bearer {creds.token}"}, timeout=10,
                   json={"message": {"token": token, "notification": {"title": title, "body": body}}})
    if r.status_code >= 300:
        log.warning("FCM send failed: %s %s", r.status_code, r.text[:200])
        return False
    return True
