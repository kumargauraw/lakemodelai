"""
Pluggable OTP Delivery Service for LakeModel AI (Open-Source Friendly).

Supports 3 zero-lock-in delivery modes:
  1. Email via standard SMTP (set SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, SMTP_FROM)
  2. SMS via Twilio REST API (set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER)
     or a custom SMS webhook (set SMS_WEBHOOK_URL)
  3. Zero-Setup Local/Open-Source Sandbox Preview when no external provider is configured
     (prints OTP to server logs and returns preview code unless OTP_ALLOW_DEV_PREVIEW=false)
"""

from __future__ import annotations

import base64
import json
import os
import smtplib
import threading
import urllib.parse
import urllib.request
from email.message import EmailMessage
from typing import Any


def get_delivery_capabilities() -> dict[str, bool]:
    email_smtp = bool((os.environ.get("SMTP_HOST") or "").strip())
    sms_twilio = bool(
        (os.environ.get("TWILIO_ACCOUNT_SID") or "").strip()
        and (os.environ.get("TWILIO_AUTH_TOKEN") or "").strip()
        and (os.environ.get("TWILIO_FROM_NUMBER") or "").strip()
    )
    sms_webhook = bool((os.environ.get("SMS_WEBHOOK_URL") or "").strip())
    dev_preview_env = os.environ.get("OTP_ALLOW_DEV_PREVIEW")
    if dev_preview_env is not None:
        dev_preview = dev_preview_env.strip().lower() in ("1", "true", "yes")
    else:
        # Default to dev preview when running locally without SMTP/SMS configured so open-source users can start immediately
        dev_preview = not (email_smtp or sms_twilio or sms_webhook)
    return {
        "email_smtp": email_smtp,
        "sms_configured": sms_twilio or sms_webhook,
        "dev_preview_enabled": dev_preview,
    }


def _send_email_smtp(recipient: str, code: str, purpose: str, app_name: str = "LakeModel AI") -> None:
    host = (os.environ.get("SMTP_HOST") or "").strip()
    port = int(os.environ.get("SMTP_PORT") or "587")
    user = (os.environ.get("SMTP_USER") or "").strip()
    password = (os.environ.get("SMTP_PASS") or "").strip()
    sender = (os.environ.get("SMTP_FROM") or user or "noreply@lakemodel.local").strip()
    use_tls = (os.environ.get("SMTP_USE_TLS") or "true").strip().lower() in ("1", "true", "yes")

    msg = EmailMessage()
    action = "finish creating your account" if purpose == "register" else "sign in"
    msg["Subject"] = f"[{app_name}] Your verification code: {code}"
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content(
        f"Hello,\n\n"
        f"Use the 6-digit verification code below to {action} to {app_name}:\n\n"
        f"    {code}\n\n"
        f"This code expires in 10 minutes. If you did not request this code, you can safely ignore this email.\n"
    )
    msg.add_alternative(
        f"""
        <div style="font-family:system-ui,-apple-system,sans-serif;max-width:480px;margin:0 auto;padding:24px;background:#0d1424;color:#e2e8f0;border-radius:12px;">
          <h2 style="margin:0 0 8px;color:#ffffff;">{app_name}</h2>
          <p style="color:#94a3b8;font-size:14px;">Enter this 6-digit code to {action}:</p>
          <div style="margin:20px 0;padding:16px;text-align:center;font-size:28px;font-weight:800;letter-spacing:0.3em;background:#090d16;border:1px solid #334155;border-radius:10px;color:#818cf8;">
            {code}
          </div>
          <p style="color:#64748b;font-size:12px;">Code expires in 10 minutes.</p>
        </div>
        """,
        subtype="html",
    )

    with smtplib.SMTP(host, port, timeout=12) as smtp:
        if use_tls:
            smtp.starttls()
        if user and password:
            smtp.login(user, password)
        smtp.send_message(msg)


def _send_sms_twilio(phone: str, code: str, app_name: str = "LakeModel AI") -> None:
    sid = (os.environ.get("TWILIO_ACCOUNT_SID") or "").strip()
    token = (os.environ.get("TWILIO_AUTH_TOKEN") or "").strip()
    from_num = (os.environ.get("TWILIO_FROM_NUMBER") or "").strip()
    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
    body = urllib.parse.urlencode(
        {
            "To": phone,
            "From": from_num,
            "Body": f"{app_name} verification code: {code} (valid for 10 minutes).",
        }
    ).encode("utf-8")
    auth_hdr = base64.b64encode(f"{sid}:{token}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Basic {auth_hdr}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        if resp.status >= 400:
            raise RuntimeError(f"Twilio SMS error HTTP {resp.status}")


def _send_sms_webhook(phone: str, code: str, purpose: str, app_name: str = "LakeModel AI") -> None:
    url = (os.environ.get("SMS_WEBHOOK_URL") or "").strip()
    payload = json.dumps(
        {
            "to": phone,
            "code": code,
            "purpose": purpose,
            "message": f"{app_name} verification code: {code} (valid for 10 minutes).",
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        if resp.status >= 400:
            raise RuntimeError(f"SMS webhook error HTTP {resp.status}")


def dispatch_otp(channel: str, contact: str, code: str, purpose: str) -> dict[str, Any]:
    """
    Delivers a 6-digit OTP over the configured channel (SMTP / Twilio / Webhook),
    or falls back to zero-setup local sandbox preview when no external provider is configured.
    """
    caps = get_delivery_capabilities()

    if channel == "email" and caps["email_smtp"]:
        _send_email_smtp(contact, code, purpose)
        return {
            "delivered": True,
            "delivery_mode": "smtp_email",
            "message": f"A 6-digit verification code was emailed to {contact}.",
            "dev_otp_preview": None,
        }

    if channel == "phone" and caps["sms_configured"]:
        if (os.environ.get("TWILIO_ACCOUNT_SID") or "").strip():
            _send_sms_twilio(contact, code)
            mode = "twilio_sms"
        else:
            _send_sms_webhook(contact, code, purpose)
            mode = "sms_webhook"
        return {
            "delivered": True,
            "delivery_mode": mode,
            "message": f"A 6-digit verification code was sent via SMS to {contact}.",
            "dev_otp_preview": None,
        }

    # Zero-setup open-source / local sandbox mode
    print(f"[LakeModel AI OTP] channel={channel} contact={contact} purpose={purpose} code={code}", flush=True)
    if caps["dev_preview_enabled"]:
        return {
            "delivered": True,
            "delivery_mode": "dev_preview",
            "message": (
                f"Local Open-Source Mode: No external {'SMTP email' if channel == 'email' else 'SMS'} provider configured yet. "
                f"Use the 6-digit verification code displayed below (also logged in the backend console)."
            ),
            "dev_otp_preview": code,
        }

    raise RuntimeError(
        f"No {'SMTP email' if channel == 'email' else 'SMS'} delivery provider is configured and OTP_ALLOW_DEV_PREVIEW is disabled."
    )


def _send_admin_signup_email(user_info: dict[str, Any], app_name: str = "LakeModel AI") -> None:
    """Sends a new-user registration alert via configured SMTP to ADMIN_NOTIFY_EMAIL (comma-separated supported)."""
    raw_recipients = (os.environ.get("ADMIN_NOTIFY_EMAIL") or "").strip()
    host = (os.environ.get("SMTP_HOST") or "").strip()
    if not raw_recipients or not host:
        return

    recipients = [r.strip() for r in raw_recipients.split(",") if r.strip()]
    if not recipients:
        return

    port = int(os.environ.get("SMTP_PORT") or "587")
    user = (os.environ.get("SMTP_USER") or "").strip()
    password = (os.environ.get("SMTP_PASS") or "").strip()
    sender = (os.environ.get("SMTP_FROM") or user or "noreply@lakemodel.local").strip()
    use_tls = (os.environ.get("SMTP_USE_TLS") or "true").strip().lower() in ("1", "true", "yes")

    full_name = str(user_info.get("full_name") or "Unknown")
    email = str(user_info.get("email") or "—")
    phone = str(user_info.get("phone") or "—")
    organization = str(user_info.get("organization") or "—")
    role = str(user_info.get("role") or "Data Architect")
    channel = str(user_info.get("channel") or "email").upper()
    signed_up_at = str(user_info.get("created_at") or "")
    total_users = user_info.get("total_users", "")
    user_agent = str(user_info.get("user_agent") or "—")
    contact_label = email if email != "—" else phone

    msg = EmailMessage()
    msg["Subject"] = f"[{app_name}] New User Signup: {full_name} ({contact_label})"
    msg["From"] = sender
    msg["To"] = ", ".join(recipients)
    msg.set_content(
        f"New user registered on {app_name}:\n\n"
        f"Full Name:     {full_name}\n"
        f"Email:         {email}\n"
        f"Phone:         {phone}\n"
        f"Organization:  {organization}\n"
        f"Role:          {role}\n"
        f"OTP Channel:   {channel}\n"
        f"Signed Up UTC: {signed_up_at}\n"
        f"Total Users:   {total_users}\n"
        f"User-Agent:    {user_agent}\n"
    )
    msg.add_alternative(
        f"""
        <div style="font-family:system-ui,-apple-system,sans-serif;max-width:540px;margin:0 auto;padding:24px;background:#0d1424;color:#e2e8f0;border-radius:12px;border:1px solid #1e293b;">
          <div style="font-size:11px;text-transform:uppercase;letter-spacing:0.08em;color:#38bdf8;font-weight:700;margin-bottom:4px;">New Public Preview Signup</div>
          <h2 style="margin:0 0 16px;color:#ffffff;font-size:18px;">{full_name} joined {app_name}</h2>
          <table style="width:100%;border-collapse:collapse;font-size:13px;">
            <tr><td style="padding:7px 0;color:#94a3b8;width:130px;">Email</td><td style="padding:7px 0;color:#f8fafc;font-family:monospace;">{email}</td></tr>
            <tr><td style="padding:7px 0;color:#94a3b8;">Phone</td><td style="padding:7px 0;color:#f8fafc;font-family:monospace;">{phone}</td></tr>
            <tr><td style="padding:7px 0;color:#94a3b8;">Organization</td><td style="padding:7px 0;color:#f8fafc;">{organization}</td></tr>
            <tr><td style="padding:7px 0;color:#94a3b8;">Role</td><td style="padding:7px 0;color:#f8fafc;">{role}</td></tr>
            <tr><td style="padding:7px 0;color:#94a3b8;">Verified Via</td><td style="padding:7px 0;color:#34d399;font-weight:600;">{channel} OTP</td></tr>
            <tr><td style="padding:7px 0;color:#94a3b8;">Signed Up (UTC)</td><td style="padding:7px 0;color:#cbd5e1;font-family:monospace;">{signed_up_at}</td></tr>
            <tr><td style="padding:7px 0;color:#94a3b8;">Total Users</td><td style="padding:7px 0;color:#818cf8;font-weight:700;">{total_users}</td></tr>
          </table>
          <div style="margin-top:14px;padding-top:12px;border-top:1px solid #1e293b;font-size:11px;color:#64748b;word-break:break-word;">
            User-Agent: {user_agent}
          </div>
        </div>
        """,
        subtype="html",
    )

    with smtplib.SMTP(host, port, timeout=12) as smtp:
        if use_tls:
            smtp.starttls()
        if user and password:
            smtp.login(user, password)
        smtp.send_message(msg)


def notify_new_signup_async(user_info: dict[str, Any], app_name: str = "LakeModel AI") -> None:
    """Fire-and-forget signup alert so registration latency is unaffected and SMTP errors never block users."""
    if not (os.environ.get("ADMIN_NOTIFY_EMAIL") or "").strip():
        return
    if not (os.environ.get("SMTP_HOST") or "").strip():
        return

    def _worker() -> None:
        try:
            _send_admin_signup_email(user_info, app_name=app_name)
        except Exception as exc:
            print(f"[LakeModel AI] Admin signup alert failed (non-blocking): {exc}", flush=True)

    threading.Thread(target=_worker, daemon=True).start()
