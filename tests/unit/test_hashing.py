from app.domain.hashing import content_hash

BASE = {
    "subject": "Hello",
    "body": "Body text",
    "attachment_ids": ["r1"],
    "sender": "me@x.com",
    "recipient": "you@y.com",
}


def test_stable() -> None:
    assert content_hash(**BASE) == content_hash(**BASE)


def test_changes_with_body_edit() -> None:
    assert content_hash(**BASE) != content_hash(**{**BASE, "body": "edited"})


def test_changes_with_recipient() -> None:
    assert content_hash(**BASE) != content_hash(**{**BASE, "recipient": "other@y.com"})


def test_changes_with_attachments() -> None:
    assert content_hash(**BASE) != content_hash(**{**BASE, "attachment_ids": []})
