"""Email templates: distinct transactional layouts for each email dotrix sends, in HTML and plain text.

Each email kind uses its own visual accent, category badge, optional metadata card or item list,
one clear action button (with the full URL written out for clients that block buttons), and a
tailored footer. Everything put into HTML is escaped here, so callers pass plain text.

The layout uses tables and inline styles only so email clients render it reliably without
external CSS, web fonts, or remote images.
"""
from __future__ import annotations

import html
from dataclasses import dataclass, field
from typing import Literal

from dotrix_engine.brand import PRODUCT_NAME

from .email import EmailMessage

PRODUCT = PRODUCT_NAME
BRAND = "#15110c"  # brand ink in light mode

EmailVariant = Literal["default", "welcome", "verify", "security", "invite", "approval", "digest", "activity"]


@dataclass(frozen=True)
class _Theme:
    accent: str
    badge_bg: str
    badge_fg: str
    button_bg: str
    callout_bg: str
    callout_border: str


_THEMES: dict[EmailVariant, _Theme] = {
    "default": _Theme(
        accent=BRAND, badge_bg="#f4f4f5", badge_fg="#27272a",
        button_bg=BRAND, callout_bg="#f8f4ed", callout_border="#d6cfc2",
    ),
    "welcome": _Theme(
        accent="#166534", badge_bg="#dcfce7", badge_fg="#166534",
        button_bg="#166534", callout_bg="#f0fdf4", callout_border="#bbf7d0",
    ),
    "verify": _Theme(
        accent="#1d4ed8", badge_bg="#dbeafe", badge_fg="#1e40af",
        button_bg="#1d4ed8", callout_bg="#eff6ff", callout_border="#bfdbfe",
    ),
    "security": _Theme(
        accent="#b45309", badge_bg="#fef3c7", badge_fg="#92400e",
        button_bg=BRAND, callout_bg="#fffbeb", callout_border="#fde68a",
    ),
    "invite": _Theme(
        accent="#6d28d9", badge_bg="#ede9fe", badge_fg="#5b21b6",
        button_bg="#6d28d9", callout_bg="#f5f3ff", callout_border="#ddd6fe",
    ),
    "approval": _Theme(
        accent="#c2410c", badge_bg="#ffedd5", badge_fg="#9a3412",
        button_bg="#c2410c", callout_bg="#fff7ed", callout_border="#fed7aa",
    ),
    "digest": _Theme(
        accent="#0f766e", badge_bg="#ccfbf1", badge_fg="#115e59",
        button_bg="#0f766e", callout_bg="#f0fdfa", callout_border="#99f6e4",
    ),
    "activity": _Theme(
        accent="#334155", badge_bg="#f1f5f9", badge_fg="#334155",
        button_bg=BRAND, callout_bg="#f8fafc", callout_border="#e2e8f0",
    ),
}


@dataclass(frozen=True)
class EmailContent:
    subject: str
    heading: str
    paragraphs: list[str] = field(default_factory=list)
    action_label: str | None = None
    action_url: str | None = None
    note: str | None = None  # small print under the action: expiry, "ignore this if…"
    variant: EmailVariant = "default"
    badge: str | None = None
    preheader: str | None = None
    details: list[tuple[str, str]] = field(default_factory=list)
    items: list[str] = field(default_factory=list)
    callout: str | None = None
    footer: str | None = None


def render(to: str, content: EmailContent) -> EmailMessage:
    return EmailMessage(to=to, subject=content.subject, body=_text(content), html=_html(content))


def _text(content: EmailContent) -> str:
    parts = [content.heading, *content.paragraphs]
    if content.details:
        parts.append("\n".join(f"{label}: {value}" for label, value in content.details))
    if content.items:
        parts.append("\n".join(f"- {item}" for item in content.items))
    if content.callout:
        parts.append(content.callout)
    if content.action_url:
        parts.append(f"{content.action_label}: {content.action_url}")
    if content.note:
        parts.append(content.note)
    parts.append(f"— {PRODUCT}")
    return "\n\n".join(parts)


def _html(content: EmailContent) -> str:
    e = html.escape
    theme = _THEMES.get(content.variant, _THEMES["default"])

    preheader = ""
    if content.preheader:
        preheader = (
            '<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent">'
            f"{e(content.preheader)}</div>"
        )

    badge = ""
    if content.badge:
        badge = (
            '<span style="display:inline-block;padding:4px 10px;border-radius:999px;'
            f"background:{theme.badge_bg};color:{theme.badge_fg};font-size:11px;font-weight:700;"
            f'letter-spacing:.6px;text-transform:uppercase">{e(content.badge)}</span>'
        )

    paragraphs = "".join(
        f'<p style="margin:0 0 16px;font-size:15px;line-height:1.6;color:#15110c">{e(p)}</p>'
        for p in content.paragraphs
    )

    details_html = ""
    if content.details:
        rows = "".join(
            '<tr>'
            f'<td style="padding:8px 12px;font-size:13px;color:#4e606f;border-bottom:1px solid #ece8e0;width:34%">{e(k)}</td>'
            f'<td style="padding:8px 12px;font-size:13px;font-weight:600;color:#15110c;border-bottom:1px solid #ece8e0">{e(v)}</td>'
            "</tr>"
            for k, v in content.details
        )
        details_html = (
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            'style="margin:0 0 20px;background:#faf8f4;border:1px solid #ece8e0;border-radius:10px;border-collapse:separate">'
            f"{rows}</table>"
        )

    items_html = ""
    if content.items:
        rows = "".join(
            '<tr><td style="padding:10px 14px;font-size:14px;line-height:1.5;color:#15110c;'
            f'border-bottom:1px solid #ece8e0">{e(item)}</td></tr>'
            for item in content.items
        )
        items_html = (
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            'style="margin:0 0 20px;background:#faf8f4;border:1px solid #ece8e0;border-radius:10px;border-collapse:separate">'
            f"{rows}</table>"
        )

    callout_html = ""
    if content.callout:
        callout_html = (
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            f'style="margin:0 0 20px;background:{theme.callout_bg};border-left:3px solid {theme.accent};'
            f'border-top:1px solid {theme.callout_border};border-right:1px solid {theme.callout_border};'
            f'border-bottom:1px solid {theme.callout_border};border-radius:8px">'
            f'<tr><td style="padding:12px 14px;font-size:13px;line-height:1.5;color:#15110c">{e(content.callout)}</td></tr>'
            "</table>"
        )

    action = ""
    if content.action_url and content.action_label:
        url = e(content.action_url, quote=True)
        action = (
            '<table role="presentation" cellspacing="0" cellpadding="0" style="margin:8px 0 20px">'
            f'<tr><td style="border-radius:999px;background:{theme.button_bg}">'
            f'<a href="{url}" style="display:inline-block;padding:12px 22px;font-size:15px;font-weight:600;'
            f'color:#ffffff;text-decoration:none;border-radius:999px">{e(content.action_label)}</a>'
            "</td></tr></table>"
            '<p style="margin:0 0 16px;font-size:13px;line-height:1.5;color:#4e606f">'
            f'Or copy this link into your browser:<br><a href="{url}" style="color:{theme.accent};word-break:break-all">{url}</a></p>'
        )

    note = (
        f'<p style="margin:0;font-size:13px;line-height:1.5;color:#4e606f">{e(content.note)}</p>' if content.note else ""
    )
    footer_text = content.footer or f"Sent by {PRODUCT}. You get this email because of your account or an invitation."
    return (
        "<!doctype html>"
        '<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{e(content.subject)}</title></head>"
        '<body style="margin:0;padding:0;background:#f8f4ed">'
        f"{preheader}"
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f8f4ed">'
        '<tr><td align="center" style="padding:32px 16px">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="max-width:540px;background:#ffffff;border-radius:16px;border:1px solid #e4e4e7;overflow:hidden">'
        f'<tr><td style="height:4px;background:{theme.accent};font-size:0;line-height:0">&nbsp;</td></tr>'
        '<tr><td style="padding:28px 32px 8px;font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,Helvetica,Arial,sans-serif">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 0 22px"><tr>'
        f'<td style="font-size:15px;font-weight:700;color:{BRAND};letter-spacing:.2px">{PRODUCT}</td>'
        f'<td align="right">{badge}</td>'
        "</tr></table>"
        f'<h1 style="margin:0 0 16px;font-size:21px;line-height:1.3;color:#15110c">{e(content.heading)}</h1>'
        f"{paragraphs}{details_html}{items_html}{callout_html}{action}{note}"
        "</td></tr>"
        '<tr><td style="padding:16px 32px 28px;border-top:1px solid #f1ede5;font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,Helvetica,Arial,sans-serif">'
        f'<p style="margin:0;font-size:12px;line-height:1.5;color:#4e606f">{e(footer_text)}</p>'
        "</td></tr></table></td></tr></table></body></html>"
    )


# -- the emails ---------------------------------------------------------------------------


def verify_email(to: str, link: str) -> EmailMessage:
    return render(to, EmailContent(
        variant="verify",
        badge="Email verification",
        preheader=f"Confirm your email address to activate your {PRODUCT} account.",
        subject=f"Verify your {PRODUCT} email",
        heading="Confirm your email address",
        paragraphs=["Confirm this address to finish setting up your account and enable email notifications."],
        action_label="Verify email",
        action_url=link,
        note="If you didn't create an account, you can ignore this email.",
        footer=f"Sent by {PRODUCT} to verify {to}.",
    ))


def reset_password(to: str, link: str, ttl_minutes: int) -> EmailMessage:
    return render(to, EmailContent(
        variant="security",
        badge="Security",
        preheader=f"Reset your {PRODUCT} password within {ttl_minutes} minutes.",
        subject=f"Reset your {PRODUCT} password",
        heading="Reset your password",
        paragraphs=["Someone (hopefully you) asked to reset the password for this account."],
        callout=f"For your security, this link expires in {ttl_minutes} minutes and works once.",
        action_label="Choose a new password",
        action_url=link,
        note=f"This link expires in {ttl_minutes} minutes and works once. "
        "If you didn't ask for this, you can ignore this email: your password stays the same.",
        footer=f"Security notice from {PRODUCT}. Never share this link with anyone.",
    ))


def magic_link(to: str, link: str, ttl_minutes: int) -> EmailMessage:
    return render(to, EmailContent(
        variant="security",
        badge="Sign-in link",
        preheader=f"One-time sign-in link for {PRODUCT} (valid for {ttl_minutes} minutes).",
        subject=f"Your {PRODUCT} sign-in link",
        heading=f"Sign in to {PRODUCT}",
        paragraphs=["Use the button below to sign in. No password needed."],
        callout=f"Single-use link: valid for {ttl_minutes} minutes.",
        action_label="Sign in",
        action_url=link,
        note=f"This link expires in {ttl_minutes} minutes and works once. "
        "If you didn't ask to sign in, you can ignore this email.",
        footer=f"Sign-in request for {to} on {PRODUCT}.",
    ))


def finish_signup(to: str, link: str, ttl_minutes: int) -> EmailMessage:
    """For someone who asked for a sign-in link but has no account yet."""
    return render(to, EmailContent(
        variant="welcome",
        badge="Welcome",
        preheader=f"Finish creating your {PRODUCT} account in one step.",
        subject=f"Finish creating your {PRODUCT} account",
        heading=f"Welcome to {PRODUCT}",
        paragraphs=[
            "There's no account for this address yet. Use the button below to create one: "
            "you'll just add your name. No password needed."
        ],
        items=[
            "Explore an idea, start a new codebase, or connect an existing repository",
            "Chat with Nova and hand coding work to Kai with full approval control",
        ],
        action_label="Create my account",
        action_url=link,
        note=f"This link expires in {ttl_minutes} minutes and works once. "
        "If you didn't ask for this, you can ignore this email: no account is created.",
        footer=f"Welcome to {PRODUCT}. If you didn't request this link, no account will be created.",
    ))


def welcome(to: str, *, name: str, app_url: str) -> EmailMessage:
    """Onboarding welcome email after account creation."""
    greeting = f"Hi {name}," if name.strip() else "Welcome aboard,"
    return render(to, EmailContent(
        variant="welcome",
        badge="Welcome",
        preheader=f"Your {PRODUCT} workspace is ready — start your first project.",
        subject=f"Welcome to {PRODUCT}",
        heading=f"Welcome to {PRODUCT}",
        paragraphs=[
            f"{greeting} your account is ready. Pick where you want to start in your personal workspace:",
        ],
        items=[
            "Explore an idea in Chat with Nova",
            "Start a new codebase from a starter template",
            "Connect an existing GitHub repository and code with Kai",
        ],
        action_label=f"Open {PRODUCT}",
        action_url=app_url,
        footer=f"Sent by {PRODUCT}. Manage email preferences anytime in Settings → Notifications.",
    ))


def invite(to: str, *, inviter: str, workspace: str, role: str, link: str, ttl_days: int) -> EmailMessage:
    return render(to, EmailContent(
        variant="invite",
        badge="Workspace invite",
        preheader=f"{inviter} invited you to join {workspace} on {PRODUCT}.",
        subject=f"{inviter} invited you to {workspace} on {PRODUCT}",
        heading=f"Join {workspace}",
        paragraphs=[f"{inviter} invited you to join {workspace} as {role}."],
        details=[
            ("Workspace", workspace),
            ("Invited by", inviter),
            ("Role", role),
            ("Expires", f"In {ttl_days} day{'s' if ttl_days != 1 else ''}"),
        ],
        action_label="Accept the invite",
        action_url=link,
        note=f"This invite expires in {ttl_days} days and only works for {to}.",
        footer=f"Sent by {PRODUCT} on behalf of {inviter}.",
    ))


def approval_waiting(to: str, *, subject: str, lines: list[str], link: str, count: int) -> EmailMessage:
    plural = "s" if count != 1 else ""
    return render(to, EmailContent(
        variant="approval",
        badge="Approval needed",
        preheader=f"{count} item{plural} waiting for your decision in {PRODUCT}.",
        subject=subject,
        heading="Waiting for your decision",
        paragraphs=[f"You have {count} pending decision{plural} waiting in your inbox before work continues."],
        items=lines,
        action_label="Review in inbox",
        action_url=link,
        note="Sent as things happen, a minute apart at most. Choose immediately, daily, or off in Settings → Notifications.",
        footer=f"Sent by {PRODUCT}. Update notification delivery in Settings → Notifications.",
    ))


def daily_digest(to: str, *, subject: str, lines: list[str], link: str, total: int, waiting: int) -> EmailMessage:
    summary = f"You have {total} unread notification{'s' if total != 1 else ''}"
    if waiting:
        summary += f", including {waiting} waiting for your decision"
    summary += "."
    return render(to, EmailContent(
        variant="digest",
        badge="Daily digest",
        preheader=summary,
        subject=subject,
        heading=f"Today in {PRODUCT}",
        paragraphs=[summary],
        items=lines,
        action_label="Open notifications",
        action_url=link,
        note="A daily digest of what you haven't read. Choose immediately, daily, or off in Settings → Notifications.",
        footer=f"Daily digest from {PRODUCT}. Change frequency anytime in Settings → Notifications.",
    ))


def notification_update(to: str, *, subject: str, lines: list[str], link: str) -> EmailMessage:
    return render(to, EmailContent(
        variant="activity",
        badge="Update",
        preheader=subject,
        subject=subject,
        heading="What's new",
        items=lines,
        action_label="Open notifications",
        action_url=link,
        note="Sent as things happen, a minute apart at most. Choose immediately, daily, or off in Settings → Notifications.",
        footer=f"Sent by {PRODUCT}. Update notification delivery in Settings → Notifications.",
    ))
