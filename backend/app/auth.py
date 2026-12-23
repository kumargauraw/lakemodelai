import hashlib
import hmac
import os
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import SessionLocal, get_db
from app.models import OtpChallenge, UserAccount, UserSession
from app.services.otp_delivery import dispatch_otp, get_delivery_capabilities, notify_new_signup_async

router = APIRouter(prefix="/api/auth", tags=["auth"])

SESSION_COOKIE_NAME = "lakemodel_session"
SESSION_TTL_DAYS = 14
OTP_TTL_MINUTES = 10
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN_SEC = 10


@dataclass
class RequestUser:
    authenticated: bool
    mode: str  # "otp_session" | "cloudflare_access" | "databricks_obo" | "header_auth" | "local_dev"
    email: str
    display_name: str
    username: str
    role: str  # "Admin" | "Principal Architect" | "Data Architect" | "Data Modeler" | "Viewer"
    phone: str = ""
    organization: str = ""
    user_id: str | None = None
    obo_token: str | None = None
    databricks_host: str = ""


class RegisterRequestOtpIn(BaseModel):
    full_name: str
    contact: str  # email address or phone number
    organization: str = ""
    role: str = "Data Architect"


class LoginRequestOtpIn(BaseModel):
    contact: str  # email address or phone number


class VerifyOtpIn(BaseModel):
    challenge_id: str
    contact: str
    code: str


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _hash_value(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _humanize_email(email: str) -> str:
    if not email:
        return "Local Architect"
    local_part = email.split("@", 1)[0]
    parts = [p for p in local_part.replace(".", " ").replace("_", " ").replace("-", " ").split() if p]
    return " ".join(p.capitalize() for p in parts) or email


def _normalize_host(raw: str) -> str:
    h = (raw or "").strip().rstrip("/")
    if h and not h.startswith(("http://", "https://")):
        h = f"https://{h}"
    return h


def parse_and_normalize_contact(raw_contact: str) -> tuple[str, str]:
    """
    Normalizes an email address or phone number and returns (channel, normalized_contact).
    Raises ValueError if neither a valid email nor a valid phone number.
    """
    raw = (raw_contact or "").strip()
    if not raw:
        raise ValueError("Please enter an email address or phone number.")

    if "@" in raw:
        email = raw.lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$", email):
            raise ValueError("Please enter a valid email address (e.g., alex@company.com).")
        return "email", email

    # Phone number normalization
    cleaned = re.sub(r"[\s\-\(\)\.]+", "", raw)
    has_plus = cleaned.startswith("+")
    digits = cleaned[1:] if has_plus else cleaned
    if not digits.isdigit() or len(digits) < 7 or len(digits) > 15:
        raise ValueError("Enter a valid email address or phone number (7–15 digits, e.g., +15551234567).")
    normalized_phone = f"+{digits}" if has_plus else (f"+1{digits}" if len(digits) == 10 else f"+{digits}")
    return "phone", normalized_phone


def _find_user_by_contact(db: Session, channel: str, contact: str) -> UserAccount | None:
    if channel == "email":
        return db.query(UserAccount).filter(UserAccount.email == contact).first()
    return db.query(UserAccount).filter(UserAccount.phone == contact).first()


def _resolve_session_user(request: Request) -> RequestUser | None:
    """Checks HttpOnly cookie or Authorization: Bearer token against UserSession table."""
    raw_token = (request.cookies.get(SESSION_COOKIE_NAME) or "").strip()
    if not raw_token:
        auth_hdr = (request.headers.get("authorization") or "").strip()
        if auth_hdr.lower().startswith("bearer "):
            raw_token = auth_hdr[7:].strip()
    if not raw_token:
        return None

    token_h = _hash_value(raw_token)
    db = SessionLocal()
    try:
        sess = (
            db.query(UserSession)
            .filter(UserSession.token_hash == token_h, UserSession.revoked == False)  # noqa: E712
            .first()
        )
        if not sess:
            return None
        if _ensure_aware(sess.expires_at) <= _now():
            return None
        user = db.query(UserAccount).filter(UserAccount.id == sess.user_id).first()
        if not user:
            return None
        return RequestUser(
            authenticated=True,
            mode="otp_session",
            user_id=user.id,
            email=user.email or "",
            phone=user.phone or "",
            organization=user.organization or "",
            display_name=user.full_name,
            username=user.email or user.phone or user.full_name,
            role=user.role or "Data Architect",
            obo_token=None,
            databricks_host=_normalize_host(os.environ.get("DATABRICKS_HOST", "")),
        )
    except Exception:
        return None
    finally:
        db.close()


def get_request_user(request: Request) -> RequestUser:
    """
    Platform-independent user identity resolver:
    1. Signed-in Email/Phone OTP Session (HttpOnly cookie `lakemodel_session` or Bearer token)
    2. Cloudflare Access (Cf-Access-Authenticated-User-Email)
    3. Databricks Apps OAuth / Okta OBO (X-Forwarded-Email / X-Forwarded-Access-Token)
    4. Reverse-proxy SSO header (X-Remote-User / X-Auth-User-Email)
    5. Unauthenticated / Local Dev fallback
    """
    sess_user = _resolve_session_user(request)
    if sess_user is not None:
        return sess_user

    cf_email = (request.headers.get("cf-access-authenticated-user-email") or "").strip()
    fwd_email = (request.headers.get("x-forwarded-email") or "").strip()
    fwd_user = (
        request.headers.get("x-forwarded-preferred-username")
        or request.headers.get("x-forwarded-user")
        or ""
    ).strip()
    fwd_token = (request.headers.get("x-forwarded-access-token") or "").strip() or None
    proxy_email = (request.headers.get("x-auth-user-email") or request.headers.get("x-remote-user") or "").strip()
    dbx_host = _normalize_host(os.environ.get("DATABRICKS_HOST", ""))

    if cf_email:
        return RequestUser(
            authenticated=True,
            mode="cloudflare_access",
            email=cf_email,
            display_name=_humanize_email(cf_email),
            username=cf_email,
            role="Principal Architect",
            obo_token=fwd_token,
            databricks_host=dbx_host,
        )

    if fwd_email or fwd_user or fwd_token:
        email = fwd_email or (fwd_user if "@" in fwd_user else "")
        return RequestUser(
            authenticated=True,
            mode="databricks_obo",
            email=email,
            display_name=_humanize_email(email or fwd_user),
            username=fwd_user or email,
            role="Principal Architect",
            obo_token=fwd_token,
            databricks_host=dbx_host,
        )

    if proxy_email:
        return RequestUser(
            authenticated=True,
            mode="header_auth",
            email=proxy_email,
            display_name=_humanize_email(proxy_email),
            username=proxy_email,
            role="Principal Architect",
            obo_token=None,
            databricks_host=dbx_host,
        )

    local_actor = (request.headers.get("x-lakemodel-user") or "").strip()
    if local_actor:
        return RequestUser(
            authenticated=False,
            mode="local_dev",
            email=f"{local_actor.lower().replace(' ', '.')}@enterprise.local",
            display_name=local_actor,
            username=local_actor.lower().replace(" ", "."),
            role="Principal Architect",
            obo_token=None,
            databricks_host=dbx_host,
        )

    return RequestUser(
        authenticated=False,
        mode="local_dev",
        email="priya.nair@enterprise.local",
        display_name="Priya Nair",
        username="priya.nair",
        role="Principal Architect",
        obo_token=None,
        databricks_host=dbx_host,
    )


def resolve_verified_actor(request: Request, requested_name: str | None) -> str:
    """
    Enterprise separation-of-duties helper:
    - When authenticated behind SSO/Zero-Trust (Cloudflare Access, Databricks OAuth, proxy SSO),
      ALWAYS enforce the verified server-side identity unless DEMO_PERSONA_SWITCHER=true.
    - When signed in via Email/Phone OTP: uses the signed-in user's identity by default;
      allows persona switching only if DEMO_PERSONA_SWITCHER=true.
    - In unauthenticated local_dev mode, allows persona switching for local testing.
    """
    user = get_request_user(request)
    allow_switcher = os.environ.get("DEMO_PERSONA_SWITCHER", "false").lower() == "true"
    if user.authenticated and not allow_switcher:
        return user.display_name if user.mode == "otp_session" else (user.email or user.display_name)
    return (requested_name or "").strip() or user.display_name


def _create_otp_challenge(
    db: Session,
    channel: str,
    contact: str,
    purpose: str,
    full_name: str = "",
    organization: str = "",
    role: str = "Data Architect",
) -> tuple[OtpChallenge, dict]:
    # Lightweight resend cooldown check (prevents accidental double-click flooding)
    recent = (
        db.query(OtpChallenge)
        .filter(
            OtpChallenge.contact == contact,
            OtpChallenge.consumed_at.is_(None),
        )
        .order_by(OtpChallenge.created_at.desc())
        .first()
    )
    if recent and (_now() - _ensure_aware(recent.created_at)).total_seconds() < OTP_RESEND_COOLDOWN_SEC:
        wait_s = max(1, int(OTP_RESEND_COOLDOWN_SEC - (_now() - _ensure_aware(recent.created_at)).total_seconds()))
        raise HTTPException(
            status_code=429,
            detail=f"A verification code was just sent. Please wait {wait_s}s before requesting another code.",
        )

    code = f"{secrets.randbelow(1_000_000):06d}"
    chal = OtpChallenge(
        contact=contact,
        channel=channel,
        purpose=purpose,
        code_hash="",
        full_name=full_name.strip(),
        organization=organization.strip(),
        role=role.strip() or "Data Architect",
        attempts=0,
        expires_at=_now() + timedelta(minutes=OTP_TTL_MINUTES),
    )
    db.add(chal)
    db.flush()
    chal.code_hash = _hash_value(f"{chal.id}:{code}")
    db.commit()
    db.refresh(chal)

    try:
        delivery = dispatch_otp(channel, contact, code, purpose)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to deliver OTP: {exc}")

    return chal, delivery


@router.get("/me")
def get_current_user_info(request: Request, db: Session = Depends(get_db)):
    u = get_request_user(request)
    allow_switcher = (not u.authenticated) or (os.environ.get("DEMO_PERSONA_SWITCHER", "false").lower() == "true")
    auth_gate_enabled = os.environ.get("LAKEMODEL_DISABLE_AUTH_GATE", "false").strip().lower() not in ("1", "true", "yes")
    registered_count = db.query(UserAccount).count()
    return {
        "authenticated": u.authenticated,
        "mode": u.mode,
        "user_id": u.user_id,
        "email": u.email,
        "phone": u.phone,
        "organization": u.organization,
        "display_name": u.display_name,
        "username": u.username,
        "role": u.role,
        "has_obo_token": bool(u.obo_token),
        "allow_persona_switcher": allow_switcher,
        "auth_gate_enabled": auth_gate_enabled,
        "registered_users_count": registered_count,
        "otp_delivery": get_delivery_capabilities(),
        "env": os.environ.get("APP_ENV", "local"),
    }


@router.post("/register/request-otp")
def register_request_otp(payload: RegisterRequestOtpIn, db: Session = Depends(get_db)):
    """Step 1 of Registration: validates name + email/phone and dispatches a 6-digit OTP."""
    full_name = (payload.full_name or "").strip()
    if len(full_name) < 2:
        raise HTTPException(status_code=400, detail="Please enter your full name (at least 2 characters).")

    try:
        channel, normalized = parse_and_normalize_contact(payload.contact)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    existing = _find_user_by_contact(db, channel, normalized)
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"An account with this {channel} ({normalized}) is already registered. Switch to Sign In to receive a login OTP.",
        )

    chal, delivery = _create_otp_challenge(
        db,
        channel=channel,
        contact=normalized,
        purpose="register",
        full_name=full_name,
        organization=payload.organization,
        role=payload.role,
    )
    return {
        "challenge_id": chal.id,
        "channel": channel,
        "contact": normalized,
        "purpose": "register",
        "expires_in_seconds": OTP_TTL_MINUTES * 60,
        **delivery,
    }


@router.post("/login/request-otp")
def login_request_otp(payload: LoginRequestOtpIn, db: Session = Depends(get_db)):
    """Step 1 of Sign In: checks registered email/phone and dispatches a 6-digit login OTP."""
    try:
        channel, normalized = parse_and_normalize_contact(payload.contact)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    existing = _find_user_by_contact(db, channel, normalized)
    if not existing:
        raise HTTPException(
            status_code=404,
            detail=f"No account found for {normalized}. Click 'Create Account' to register with your {channel} in seconds.",
        )

    chal, delivery = _create_otp_challenge(
        db,
        channel=channel,
        contact=normalized,
        purpose="login",
        full_name=existing.full_name,
        organization=existing.organization,
        role=existing.role,
    )
    return {
        "challenge_id": chal.id,
        "channel": channel,
        "contact": normalized,
        "purpose": "login",
        "expires_in_seconds": OTP_TTL_MINUTES * 60,
        **delivery,
    }


@router.post("/verify-otp")
def verify_otp(payload: VerifyOtpIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """
    Step 2 of Registration / Sign In:
    Verifies the 6-digit OTP in constant time, creates/loads UserAccount, issues a 14-day HttpOnly session cookie.
    """
    code = re.sub(r"\s+", "", (payload.code or "").strip())
    if not re.match(r"^\d{6}$", code):
        raise HTTPException(status_code=400, detail="Please enter the 6-digit numeric verification code.")

    chal = db.query(OtpChallenge).filter(OtpChallenge.id == payload.challenge_id).first()
    if not chal:
        raise HTTPException(status_code=400, detail="Verification session not found. Please request a new OTP.")
    if chal.consumed_at is not None:
        raise HTTPException(status_code=400, detail="This verification code has already been used. Request a new OTP.")
    if _ensure_aware(chal.expires_at) <= _now():
        raise HTTPException(status_code=400, detail="This verification code has expired. Please request a new OTP.")
    if chal.attempts >= OTP_MAX_ATTEMPTS:
        raise HTTPException(status_code=429, detail="Too many incorrect attempts. Please request a fresh OTP.")

    try:
        _, normalized = parse_and_normalize_contact(payload.contact)
    except ValueError:
        normalized = payload.contact.strip().lower()
    if normalized != chal.contact:
        raise HTTPException(status_code=400, detail="Contact does not match this verification challenge.")

    expected_hash = _hash_value(f"{chal.id}:{code}")
    if not hmac.compare_digest(expected_hash, chal.code_hash):
        chal.attempts += 1
        db.commit()
        remaining = max(0, OTP_MAX_ATTEMPTS - chal.attempts)
        raise HTTPException(
            status_code=401,
            detail=f"Incorrect verification code. {remaining} attempt(s) remaining.",
        )

    # Mark OTP consumed
    chal.consumed_at = _now()

    # Load or create UserAccount
    user = _find_user_by_contact(db, chal.channel, chal.contact)
    is_new_user = user is None
    if not user:
        user = UserAccount(
            full_name=chal.full_name or _humanize_email(chal.contact),
            email=chal.contact if chal.channel == "email" else None,
            phone=chal.contact if chal.channel == "phone" else None,
            organization=chal.organization or "",
            role=chal.role or "Data Architect",
            is_verified=True,
            last_login_at=_now(),
        )
        db.add(user)
        db.flush()
    else:
        user.is_verified = True
        user.last_login_at = _now()

    # Issue persistent cryptographically random session token
    raw_token = secrets.token_urlsafe(32)
    sess = UserSession(
        user_id=user.id,
        token_hash=_hash_value(raw_token),
        expires_at=_now() + timedelta(days=SESSION_TTL_DAYS),
        revoked=False,
        user_agent=(request.headers.get("user-agent") or "")[:280],
    )
    db.add(sess)
    db.commit()
    db.refresh(user)

    if is_new_user:
        total_users = db.query(UserAccount).count()
        notify_new_signup_async(
            {
                "full_name": user.full_name,
                "email": user.email or "",
                "phone": user.phone or "",
                "organization": user.organization or "",
                "role": user.role,
                "channel": chal.channel,
                "created_at": _now().strftime("%Y-%m-%d %H:%M:%S UTC"),
                "total_users": total_users,
                "user_agent": (request.headers.get("user-agent") or "")[:280],
            }
        )

    is_https = (
        request.url.scheme == "https"
        or (request.headers.get("x-forwarded-proto") or "").lower() == "https"
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=is_https,
        max_age=SESSION_TTL_DAYS * 86400,
        path="/",
    )
    return {
        "authenticated": True,
        "mode": "otp_session",
        "session_token": raw_token,
        "user": {
            "id": user.id,
            "full_name": user.full_name,
            "email": user.email or "",
            "phone": user.phone or "",
            "organization": user.organization or "",
            "role": user.role,
        },
    }


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    raw_token = (request.cookies.get(SESSION_COOKIE_NAME) or "").strip()
    if not raw_token:
        auth_hdr = (request.headers.get("authorization") or "").strip()
        if auth_hdr.lower().startswith("bearer "):
            raw_token = auth_hdr[7:].strip()
    if raw_token:
        token_h = _hash_value(raw_token)
        db.query(UserSession).filter(UserSession.token_hash == token_h).update({"revoked": True})
        db.commit()
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"logged_out": True}
