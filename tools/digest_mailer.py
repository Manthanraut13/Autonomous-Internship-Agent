"""
tools/digest_mailer.py
----------------------
Phase 5 transactional email digest builder & sender (§5, §9, §12).
Builds plain-language HTML/text digests with `?ref=digest&nid=<id>` click
tracking links and dispatches via Resend, SendGrid, or Gmail SMTP fallback.
"""

from __future__ import annotations

import html
import logging
import smtplib
from email.message import EmailMessage
from typing import Any, Dict, List, Optional, Tuple

import httpx

from config.settings import settings

logger = logging.getLogger(__name__)


def build_digest_content(
    user_name: Optional[str],
    matches: List[Dict[str, Any]],
    notification_id: str,
    app_base_url: Optional[str] = None,
) -> Tuple[str, str, str]:
    """Return `(subject, html_body, text_body)` for a user's match digest."""
    base_url = (app_base_url or settings.app_base_url or "http://localhost:8000").rstrip("/")
    greeting = f"Hi {html.escape(user_name)}" if user_name else "Hi there"
    count = len(matches)
    subject = f"{count} new internship match{'es' if count != 1 else ''} ready for review"

    html_rows: List[str] = []
    text_rows: List[str] = []
    for item in matches[:15]:
        mid = str(item["match_id"])
        title = str(item.get("title") or "Role")
        company = str(item.get("company") or "Company")
        location = str(item.get("location") or "Location not specified")
        ai_score = item.get("ai_score")
        quick_score = item.get("quick_score")
        if ai_score is not None:
            badge = f"AI Review: {int(round(float(ai_score)))}/100"
        else:
            badge = f"Quick Match: {int(round(float(quick_score or 0)))}/100"

        link = f"{base_url}/matches/{mid}?ref=digest&nid={notification_id}"
        html_rows.append(
            f"""
            <li style="margin-bottom:14px;padding:12px 14px;border:1px solid #d4dde8;border-radius:10px;background:#f8f9ff;">
              <div style="font-weight:700;font-size:15px;color:#0f1c2b;">
                <a href="{html.escape(link)}" style="color:#136299;text-decoration:none;">{html.escape(title)}</a>
              </div>
              <div style="font-size:13px;color:#4a6080;margin-top:2px;">
                {html.escape(company)} &middot; {html.escape(location)} &middot; <strong>{html.escape(badge)}</strong>
              </div>
            </li>
            """.strip()
        )
        text_rows.append(f"- {title} at {company} ({location}) [{badge}]\n  {link}")

    html_body = f"""
    <html>
      <body style="font-family:Arial,sans-serif;background:#eef2f7;color:#0f1c2b;padding:24px;">
        <div style="max-width:600px;margin:0 auto;background:#ffffff;border:1px solid #d4dde8;border-radius:14px;padding:24px;">
          <h2 style="margin-top:0;color:#0f1c2b;">{greeting},</h2>
          <p style="font-size:14px;color:#4a6080;">
            We found <strong>{count}</strong> new match{'es' if count != 1 else ''} for your profile:
          </p>
          <ul style="list-style:none;padding:0;margin:18px 0;">
            {''.join(html_rows)}
          </ul>
          <p style="font-size:12px;color:#7a95b0;margin-top:20px;">
            Manage your digest schedule anytime in <a href="{html.escape(base_url)}/account" style="color:#136299;">Account Settings</a>.
          </p>
        </div>
      </body>
    </html>
    """.strip()

    text_body = (
        f"{greeting},\n\n"
        f"We found {count} new match{'es' if count != 1 else ''} for your profile:\n\n"
        + "\n".join(text_rows)
        + f"\n\nManage digest settings: {base_url}/account\n"
    )
    return subject, html_body, text_body


def send_digest_email(
    to_email: str,
    subject: str,
    html_body: str,
    text_body: str,
) -> Tuple[str, Optional[str]]:
    """Send a digest email via configured provider; returns `(status, error)`."""
    if not to_email or "@" not in to_email:
        return "failed", "Invalid recipient email"

    email_key = (settings.email_api_key or "").strip()
    sendgrid_key = (settings.sendgrid_api_key or "").strip()
    from_addr = (settings.email_from_address or settings.sender_email or settings.gmail_user or "").strip()

    # 1. Resend REST API (or generic EMAIL_API_KEY)
    if email_key and not email_key.startswith("SG.") and from_addr:
        try:
            resp = httpx.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {email_key}"},
                json={
                    "from": from_addr,
                    "to": [to_email],
                    "subject": subject,
                    "html": html_body,
                    "text": text_body,
                },
                timeout=15.0,
            )
            if 200 <= resp.status_code < 300:
                return "sent", None
            return "failed", f"Email provider HTTP {resp.status_code}: {resp.text[:200]}"
        except Exception as exc:
            return "failed", str(exc)[:300]

    # 2. SendGrid v3 REST API
    sg_token = sendgrid_key or (email_key if email_key.startswith("SG.") else "")
    if sg_token and from_addr:
        try:
            resp = httpx.post(
                "https://api.sendgrid.com/v3/mail/send",
                headers={"Authorization": f"Bearer {sg_token}"},
                json={
                    "personalizations": [{"to": [{"email": to_email}]}],
                    "from": {"email": from_addr},
                    "subject": subject,
                    "content": [
                        {"type": "text/plain", "value": text_body},
                        {"type": "text/html", "value": html_body},
                    ],
                },
                timeout=15.0,
            )
            if 200 <= resp.status_code < 300:
                return "sent", None
            return "failed", f"SendGrid HTTP {resp.status_code}: {resp.text[:200]}"
        except Exception as exc:
            return "failed", str(exc)[:300]

    # 3. Gmail SMTP App Password fallback
    smtp_user = (settings.gmail_user or from_addr or "").strip()
    smtp_pass = (settings.gmail_app_password or "").strip()
    if smtp_user and smtp_pass:
        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = smtp_user
            msg["To"] = to_email
            msg.set_content(text_body)
            msg.add_alternative(html_body, subtype="html")
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(smtp_user, smtp_pass)
                server.send_message(msg)
            return "sent", None
        except Exception as exc:
            return "failed", str(exc)[:300]

    return "pending_provider", None
