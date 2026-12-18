import base64
from contextlib import contextmanager
from hashlib import sha256
import hmac
import os
from secrets import token_urlsafe
from threading import BoundedSemaphore
import time
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet
from fastapi import Depends, Header, HTTPException
import psycopg
from psycopg.rows import dict_row
import pyotp

hasher = PasswordHasher(memory_cost=19456, time_cost=2, parallelism=1)
dummy_hash = hasher.hash(token_urlsafe())
slots = BoundedSemaphore(3)


def cipher():
    return Fernet(base64.urlsafe_b64encode(bytes.fromhex(os.environ["DATA_KEY"])))


def digest(value):
    return sha256(value.encode()).digest()


def index(company, curp):
    return hmac.digest(bytes.fromhex(os.environ["INDEX_KEY"]),
                       f"{company}:{curp}".encode(), "sha256")


@contextmanager
def tenant(company):
    with psycopg.connect(user="attendance_app", password=os.environ["APP_PASSWORD"],
                         connect_timeout=3, row_factory=dict_row,
                         options="-c statement_timeout=5000") as db:
        db.execute("SELECT set_config('hora.company_id',%s,true)", (str(company),))
        yield db


def audit(db, company, actor, action, ref):
    db.execute("""INSERT INTO hora.audit(company_id,actor_ref,action,object_ref)
                  VALUES (%s,%s,%s,%s)""", (company, str(actor), action, str(ref)))


def unauthorized():
    return HTTPException(401, "Acceso no autorizado")


@contextmanager
def session_scope(token):
    try:
        company = UUID(token.split(".", 1)[0])
        if len(token) > 128:
            raise ValueError
    except (ValueError, AttributeError):
        raise unauthorized() from None
    with tenant(company) as db:
        rows = db.execute("""
            SELECT a.id,a.company_id,a.employment_id,s.id session_id,a.login_ref,
                   c.legal_name company_name,c.timezone,
                   (now() AT TIME ZONE c.timezone)::date today,
                   g.role_name,g.site_id,g.project_id
            FROM hora.session s JOIN hora.account a
              ON (a.company_id,a.id)=(s.company_id,s.account_id)
            JOIN hora.company c ON c.id=a.company_id
            JOIN hora.role_grant g ON (g.company_id,g.account_id)=(a.company_id,a.id)
            LEFT JOIN hora.employment e ON (e.company_id,e.id)=(a.company_id,a.employment_id)
            WHERE s.token_hash=%s AND s.revoked_at IS NULL AND s.expires_at>now()
              AND a.disabled_at IS NULL AND g.valid @> now() AND e.ended_on IS NULL
            FOR SHARE OF a,s""", (digest(token),)).fetchall()
        if not rows:
            raise unauthorized()
        user = {k: rows[0][k] for k in ("id", "company_id", "employment_id", "session_id",
                                        "login_ref", "company_name", "timezone", "today")}
        # Solo el supervisor admite ámbito. Una concesión acotada de otro rol no otorga nada.
        user["roles"] = sorted({r["role_name"] for r in rows
                                if r["role_name"] == "supervisor" or not (r["site_id"] or r["project_id"])})
        user["scopes"] = [(r["site_id"], r["project_id"]) for r in rows if r["role_name"] == "supervisor"]
        yield db, user


def has(user, *roles):
    return any(role in user["roles"] for role in roles)


def current(authorization: str = Header(default="")):
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer":
        raise unauthorized()
    with session_scope(token) as ctx:
        yield ctx


def allowed(*roles):
    def access(ctx=Depends(current)):
        if not has(ctx[1], *roles):
            raise HTTPException(403, "Permiso insuficiente")
        return ctx
    return access


def company_by_code(code):
    with psycopg.connect(user="attendance_app", password=os.environ["APP_PASSWORD"],
                         connect_timeout=3, options="-c statement_timeout=5000") as db:
        return db.execute("SELECT hora.company_for_login(%s)", (code,)).fetchone()[0]


def burn_verification():
    """Iguala el coste de un login con empresa inexistente."""
    if not slots.acquire(timeout=2):
        raise HTTPException(429, "Reintenta más tarde")
    try:
        hasher.verify(dummy_hash, token_urlsafe())
    except VerifyMismatchError:
        pass
    finally:
        slots.release()


# Intentos fallidos por cuenta. Al llegar al límite solo administración reactiva el acceso.
LOGIN_ATTEMPTS = 5
ACCOUNT_LOCKED = ("Cuenta bloqueada por intentos fallidos. "
                  "Administración debe reactivar el acceso")


def authenticate(data, activate=False):
    if not slots.acquire(timeout=2):
        raise HTTPException(429, "Reintenta más tarde")
    try:
        locked_out = False
        with tenant(data.company_id) as db:
            row = db.execute("""
                SELECT *,blocked_until>now() blocked,invitation_until>now() pending
                FROM hora.account WHERE login_ref=%s AND disabled_at IS NULL
                FOR UPDATE""", (data.login,)).fetchone()
            if row and row["blocked"]:
                locked_out = True
            elif activate:
                valid = (row and row["pending"] and row["invitation_hash"] and
                         hmac.compare_digest(row["invitation_hash"], digest(data.code)))
                if valid:
                    seed = pyotp.random_base32()
                    db.execute("""UPDATE hora.account SET password_hash=%s,otp_key=%s,
                        invitation_hash=NULL,invitation_until=NULL,failures=0,blocked_until=NULL
                        WHERE id=%s""", (hasher.hash(data.password.get_secret_value()), cipher().encrypt(seed.encode()), row["id"]))
                    audit(db, data.company_id, row["id"], "account.activated", row["id"])
                    return {"totp_secret": seed}
                if row and not row["invitation_hash"]:
                    raise unauthorized()
                if row:
                    locked = db.execute("""UPDATE hora.account SET failures=failures+1,
                        blocked_until=CASE WHEN failures+1 >= %s THEN timestamptz '9999-12-31'
                                           ELSE blocked_until END
                        WHERE id=%s RETURNING blocked_until > now() AS locked""",
                                        (LOGIN_ATTEMPTS, row["id"])).fetchone()
                    audit(db, data.company_id, "anonymous", "auth.denied", row["id"])
                    if locked and locked["locked"]:
                        locked_out = True
            else:
                try:
                    hasher.verify((row and row["password_hash"]) or dummy_hash, data.password.get_secret_value())
                    password_ok = True
                except VerifyMismatchError:
                    password_ok = False
                step = int(time.time()) // 30
                if (row and password_ok and row["otp_key"]
                        and (row["otp_step"] or 0) < step
                        and pyotp.TOTP(cipher().decrypt(row["otp_key"]).decode()).verify(
                            data.otp, for_time=step * 30)):
                    token = f"{data.company_id}.{token_urlsafe(32)}"
                    db.execute("""UPDATE hora.account SET otp_step=%s,failures=0,
                                  blocked_until=NULL WHERE id=%s""", (step, row["id"]))
                    session = db.execute("""INSERT INTO hora.session
                        (company_id,account_id,token_hash,expires_at)
                        VALUES (%s,%s,%s,now()+interval '8 hours') RETURNING id""",
                        (data.company_id, row["id"], digest(token))).fetchone()
                    audit(db, data.company_id, row["id"], "session.opened", session["id"])
                    return {"access_token": token, "token_type": "bearer", "expires_in": 28800}
                if row:
                    locked = db.execute("""UPDATE hora.account SET failures=failures+1,
                        blocked_until=CASE WHEN failures+1 >= %s THEN timestamptz '9999-12-31'
                                           ELSE blocked_until END
                        WHERE id=%s RETURNING blocked_until > now() AS locked""",
                                        (LOGIN_ATTEMPTS, row["id"])).fetchone()
                    audit(db, data.company_id, "anonymous", "auth.denied", row["id"])
                    if locked and locked["locked"]:
                        db.execute("""UPDATE hora.session SET revoked_at=now()
                            WHERE account_id=%s AND revoked_at IS NULL""", (row["id"],))
                        audit(db, data.company_id, "anonymous", "account.locked", row["id"])
                        locked_out = True
        # El fallo o el bloqueo deben quedar guardados antes de responder.
        if locked_out:
            raise HTTPException(429, ACCOUNT_LOCKED)
        raise unauthorized()
    finally:
        slots.release()
