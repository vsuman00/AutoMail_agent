"""Deterministic reply classifier — Tier A (plan Phase 3 §1.3)."""

from app.domain.reply_classifier import classify


def test_unsubscribe_keyword_wins_over_everything() -> None:
    result = classify("Please unsubscribe me, out of office anyway", from_address="jane@acme.com")
    assert result.kind == "unsubscribe" and result.confidence == 1.0


def test_ooo_markers() -> None:
    result = classify("Automatic reply: Re: Exploring", from_address="jane@acme.com")
    assert result.kind == "ooo"
    result2 = classify("I'm out of the office until Monday", from_address="a@b.c")
    assert result2.kind == "ooo"


def test_mailer_daemon_without_dsn_is_bounce_hint() -> None:
    result = classify("delivery failure", from_address="MAILER-DAEMON@googlemail.com")
    assert result.kind == "bounce"
    result2 = classify("postmaster notice", from_address="postmaster@acme.com")
    assert result2.kind == "bounce"


def test_plain_text_is_reply() -> None:
    result = classify("Re: Exploring — sounds interesting", from_address="jane@acme.com")
    assert result.kind == "reply" and result.deterministic
