"""Single-use operator invitations, revocable owner sessions and data controls."""
import hashlib
import hmac
import os
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, SecretStr

from .db import db_session, init_db

COOKIE = "__Host-stockscope"
LIFETIME = 30 * 86400


def durable():
    return os.environ.get("STOCKSCOPE_DURABLE") == "true"


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def invite(legacy=None):
    """Only an operator who verified ownership may designate a legacy record."""
    token = secrets.token_urlsafe(32)
    with db_session() as db:
        if legacy and (legacy.startswith("o_") or db.execute(
                "SELECT 1 FROM recovered WHERE legacy=?", (legacy,)).fetchone()):
            raise ValueError("Not an unclaimed legacy device")
        db.execute("INSERT INTO invitations VALUES(?,?,?)", (digest(token), time.time()+1800, legacy))
    return token


class Credentials(BaseModel):
    username: str = Field(pattern=r"^[a-zA-Z0-9._-]{3,64}$")
    passphrase: SecretStr = Field(min_length=14, max_length=256)
    invite: str = Field(default="", max_length=100)


def origin_check(request):
    origin = request.headers.get("origin")
    if origin and origin != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "Origin rejected")


def current(request: Request):
    with db_session() as db:
        # Join owners so an orphaned session row (e.g. cascade missed)
        # can never authenticate a deleted account.
        row = db.execute("SELECT sessions.* FROM sessions JOIN owners ON owners.id=sessions.owner WHERE token=? AND expires>?",
                         (digest(request.cookies.get(COOKIE,"")),time.time())).fetchone()
    if not row:
        raise HTTPException(401, "Sign in again")
    if request.method not in ("GET", "HEAD"):
        origin_check(request)
        if not secrets.compare_digest(row["csrf"], request.headers.get("x-csrf-token","")):
            raise HTTPException(403,"Refresh your session")
    if not durable():
        raise HTTPException(503, "Private storage unavailable. Durable storage required.")
    return row


def owner(request: Request):
    return current(request)["owner"]


def private_tables(db):
    for table in ("setup_events","setups","money_lots","money_events","money_profile","paper_results"):
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            yield table, "owner"
    for table in ("watchlist","portfolio_positions","alerts","notifications"):
        yield table, "device_id"


def router_for(limiter):
    router = APIRouter()

    @router.post("/session")
    def login(data: Credentials, request: Request, response: Response):
        origin_check(request)
        if request.headers.get("x-stockscope") != "1":
            raise HTTPException(403,"Use the StockScope sign-in form")
        if not durable():
            raise HTTPException(503,"Private storage unavailable. Durable storage required.")
        username = data.username.lower()
        if not limiter.allow("login:"+username) or not limiter.allow("ip:"+request.client.host):
            raise HTTPException(429, "Wait a minute before signing in again")
        now = time.time()
        with db_session() as db:
            account = db.execute("SELECT * FROM owners WHERE username=?", (username,)).fetchone()
            salt = account["salt"] if account else secrets.token_bytes(16)
            check = hashlib.pbkdf2_hmac("sha256",data.passphrase.get_secret_value().encode(),salt,600000)
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM sessions WHERE expires<=? OR token=?", (now,digest(request.cookies.get(COOKIE,""))))
            db.execute("DELETE FROM invitations WHERE expires<=?", (now,))
            if data.invite:
                grant = db.execute("DELETE FROM invitations WHERE token=? RETURNING legacy",
                                   (digest(data.invite),)).fetchone()
                if not grant or db.execute("SELECT 1 FROM owners WHERE username=?", (username,)).fetchone():
                    raise HTTPException(403,"Check your invitation and choose an unused name")
                uid = "o_"+secrets.token_hex(16)
                db.execute("INSERT INTO owners VALUES(?,?,?,?,0)",(uid,username,salt,check))
                old = grant["legacy"]
                if old:
                    if db.execute("SELECT 1 FROM recovered WHERE legacy=?", (old,)).fetchone():
                        raise HTTPException(409,"Already recovered")
                    db.execute("INSERT INTO recovered VALUES(?,?)",(uid,old))
                    db.execute("DELETE FROM invitations WHERE legacy=?",(old,))
            elif account and hmac.compare_digest(account["verifier"],check):
                uid = account["id"]
            elif not account and not db.execute("SELECT 1 FROM owners LIMIT 1").fetchone():
                # First-owner bootstrap: a fresh deployment has no operator
                # terminal to mint an invite (e.g. iPhone-only on Fly), so
                # the very first account may be created without one. The
                # zero-owners check runs inside BEGIN IMMEDIATE, which
                # serializes writers, so concurrent first creations cannot
                # both succeed; once any owner exists this path is closed
                # permanently and creation is invite-only again.
                uid = "o_"+secrets.token_hex(16)
                db.execute("INSERT INTO owners VALUES(?,?,?,?,0)",(uid,username,salt,check))
            else:
                raise HTTPException(401,"Check your name and passphrase")
            token, csrf = secrets.token_urlsafe(32),secrets.token_urlsafe(32)
            db.execute("INSERT INTO sessions VALUES(?,?,?,?)",(digest(token),uid,csrf,now+LIFETIME))
        response.set_cookie(COOKIE,token,max_age=LIFETIME,secure=True,httponly=True,samesite="strict")
        return {"csrf":csrf}

    @router.get("/session")
    def session(request: Request):
        try:
            return {"csrf":current(request)["csrf"],"bootstrap_available":False}
        except HTTPException as error:
            if error.status_code != 401:
                raise
            # Boolean only: lets the PWA show first-account creation on a
            # fresh deployment without leaking anything about accounts.
            with db_session() as db:
                available = not db.execute("SELECT 1 FROM owners LIMIT 1").fetchone()
            return JSONResponse(status_code=401,content={
                "detail":"Sign in again","bootstrap_available":bool(available)})

    @router.delete("/session")
    def logout(request: Request,response: Response,all_sessions: bool=False,uid: str=Depends(owner)):
        with db_session() as db:
            db.execute("DELETE FROM sessions WHERE owner=? AND (token=? OR ?)",
                       (uid,digest(request.cookies[COOKIE]),all_sessions))
        response.delete_cookie(COOKIE,secure=True,httponly=True,samesite="strict")
        return {"ended":True}

    @router.get("/account")
    def export(uid: str=Depends(owner)):
        with db_session() as db:
            # Recovered legacy rows still sit under the old device id until
            # venue reconciliation; they are the owner's data and belong in
            # the export exactly as deletion already treats them.
            legacy = [r[0] for r in db.execute("SELECT legacy FROM recovered WHERE owner=?",(uid,))]
            result = {}
            for table,key in private_tables(db):
                ids = [uid]+legacy if key == "device_id" else [uid]
                marks = ",".join("?"*len(ids))
                result[table] = [dict(r) for r in db.execute(
                    f"SELECT * FROM {table} WHERE {key} IN ({marks})", ids)]
            result["recovered_legacy"] = legacy
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='monitor_profiles'").fetchone():
                from . import monitor
                result["monitor"] = monitor.export(db,uid)
            return result

    @router.delete("/account")
    def delete(response: Response,uid: str=Depends(owner)):
        with db_session() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='monitor_profiles'").fetchone():
                from . import monitor
                monitor.purge(db,uid)
            ids = [uid]+[r[0] for r in db.execute("SELECT legacy FROM recovered WHERE owner=?",(uid,))]
            for account in ids:
                for table,key in private_tables(db):
                    db.execute(f"DELETE FROM {table} WHERE {key}=?", (account,))
                db.execute("DELETE FROM devices WHERE device_id=?",(account,))
                db.execute("DELETE FROM invitations WHERE legacy=?",(account,))
            # Explicit, not cascade-dependent: every installation's session
            # and the recovery link die with the account.
            db.execute("DELETE FROM sessions WHERE owner=?",(uid,))
            db.execute("DELETE FROM recovered WHERE owner=?",(uid,))
            db.execute("DELETE FROM owners WHERE id=?",(uid,))
        response.delete_cookie(COOKIE,secure=True,httponly=True,samesite="strict")
        return {"deleted":True}

    return router


if __name__ == "__main__":
    import argparse
    args = argparse.ArgumentParser()
    args.add_argument("--verified-device",help="After independent verification only. Prompts for venue review.")
    init_db()
    print(invite(args.parse_args().verified_device))
