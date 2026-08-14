"""DSN parser contract tests (ARCH §24: real mailer-daemon sample shapes)."""

from email import message_from_string

from app.providers.dsn import looks_like_dsn, parse_dsn

HARD_BOUNCE = """From: Mail Delivery Subsystem <mailer-daemon@googlemail.com>
Subject: Delivery Status Notification (Failure)
Content-Type: multipart/report; report-type=delivery-status; boundary="b1"
MIME-Version: 1.0

--b1
Content-Type: text/plain; charset="utf-8"

Delivery to the following recipient failed permanently.
--b1
Content-Type: message/delivery-status

Reporting-MTA: dns; gmail-smtp-in.l.google.com

Final-Recipient: rfc822; nope@acme.com
Action: failed
Status: 5.1.1
Diagnostic-Code: smtp; 550 5.1.1 The email account that you tried to reach does not exist.
--b1
Content-Type: text/rfc822-headers

Message-ID: <orig-777@automail.local>
Subject: Exploring roles
--b1--
"""

SOFT_BOUNCE = HARD_BOUNCE.replace("Status: 5.1.1", "Status: 4.2.2").replace(
    "Action: failed", "Action: delayed"
)

NO_REPORT = """From: Mail Delivery Subsystem <mailer-daemon@googlemail.com>
Subject: Delivery Status Notification (Failure)
Content-Type: text/plain; charset="utf-8"

Something unparseable happened.
"""

PLAIN_REPLY = """From: Jane <jane@acme.com>
Subject: Re: Exploring roles
Content-Type: text/plain

Sounds interesting!
"""


def test_hard_bounce_parsed() -> None:
    report = parse_dsn(message_from_string(HARD_BOUNCE))
    assert report is not None
    assert report.status == "5.1.1"
    assert report.action == "failed"
    assert report.is_hard and not report.is_soft
    assert report.original_message_id == "<orig-777@automail.local>"
    assert report.recipient == "nope@acme.com"
    assert "does not exist" in (report.diagnostic or "")


def test_soft_bounce_parsed() -> None:
    report = parse_dsn(message_from_string(SOFT_BOUNCE))
    assert report is not None and report.is_soft


def test_unparseable_dsn_returns_partial_none_id() -> None:
    report = parse_dsn(message_from_string(NO_REPORT))
    # no delivery-status part and no headers → not confidently a DSN
    assert report is None


def test_plain_reply_is_not_dsn() -> None:
    assert parse_dsn(message_from_string(PLAIN_REPLY)) is None


def test_dsn_detection_hints() -> None:
    assert looks_like_dsn("Mailer Daemon <x@y>", "", "")
    assert looks_like_dsn("", "Undelivered Mail Returned", "")
    assert looks_like_dsn("", "", "multipart/report; report-type=delivery-status")
    assert not looks_like_dsn("jane@acme.com", "Re: hello", "text/plain")
