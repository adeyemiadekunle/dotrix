from dotrix_backend.core import email_templates
from dotrix_backend.core.email_templates import EmailContent, render


def test_every_email_has_text_and_html_with_the_link() -> None:
    link = "http://app.test/magic-link?token=abc&x=1"
    for message in (
        email_templates.verify_email("ada@example.com", link),
        email_templates.reset_password("ada@example.com", link, 60),
        email_templates.magic_link("ada@example.com", link, 15),
        email_templates.finish_signup("grace@example.com", link, 15),
        email_templates.invite("bob@example.com", inviter="Ada", workspace="Kunemi", role="member", link=link, ttl_days=7),
    ):
        assert message.subject and message.body and message.html
        assert link in message.body  # plain text: the link as is, on its own
        assert 'href="http://app.test/magic-link?token=abc&amp;x=1"' in message.html  # escaped in HTML
        assert message.html.startswith("<!doctype html>") and "dotrix" in message.html


def test_everything_put_into_html_is_escaped() -> None:
    message = email_templates.invite(
        "bob@example.com", inviter='<script>alert("x")</script>', workspace="R&D <team>", role="member",
        link="http://app.test/invites/accept?token=t", ttl_days=7,
    )
    assert "<script>" not in message.html
    assert "&lt;script&gt;" in message.html and "R&amp;D &lt;team&gt;" in message.html
    assert "R&D <team>" in message.body  # the text part stays readable


def test_the_magic_link_email_says_when_it_expires() -> None:
    message = email_templates.magic_link("ada@example.com", "http://app.test/magic-link?token=t", 15)
    assert message.subject == "Your dotrix sign-in link"
    assert "expires in 15 minutes and works once" in message.body


def test_an_email_without_an_action() -> None:
    message = render("ada@example.com", EmailContent(subject="Hello", heading="Hi", paragraphs=["Just saying."]))
    assert "href" not in message.html and message.body.startswith("Hi\n\nJust saying.")


def test_distinct_templates_have_category_badges_and_structure() -> None:
    link = "https://app.dotrix.dev/action?t=1"
    verify = email_templates.verify_email("ada@example.com", link)
    reset = email_templates.reset_password("ada@example.com", link, 30)
    signup = email_templates.finish_signup("grace@example.com", link, 15)
    welc = email_templates.welcome("grace@example.com", name="Grace", app_url="https://app.dotrix.dev")
    inv = email_templates.invite("bob@example.com", inviter="Ada", workspace="Kunemi", role="admin", link=link, ttl_days=7)
    appr = email_templates.approval_waiting(
        "ada@example.com", subject="1 change waits", lines=["DOT · 1 change waits for your decision: Update API"], link=link, count=1,
    )
    dig = email_templates.daily_digest(
        "ada@example.com", subject="Your day in dotrix: 2 notifications",
        lines=["DOT · Issue assigned", "DOT · PR ready"], link=link, total=2, waiting=1,
    )
    upd = email_templates.notification_update(
        "ada@example.com", subject="New comment", lines=["DOT · Ada commented"], link=link,
    )

    assert "Email verification" in verify.html and "#1d4ed8" in verify.html
    assert "Security" in reset.html and "#b45309" in reset.html
    assert "Welcome" in signup.html and "#166534" in signup.html
    assert "Hi Grace," in welc.body and "Welcome" in welc.html
    assert "Workspace invite" in inv.html and "#6d28d9" in inv.html and "Invited by" in inv.html
    assert "Approval needed" in appr.html and "#c2410c" in appr.html
    assert "Daily digest" in dig.html and "#0f766e" in dig.html and "including 1 waiting for your decision" in dig.body
    assert "Update" in upd.html and "DOT · Ada commented" in upd.html
