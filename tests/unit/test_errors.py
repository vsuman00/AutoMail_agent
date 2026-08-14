from app.providers.errors import classify_status


def test_auth() -> None:
    c = classify_status(401)
    assert c.error_class == "auth" and not c.retryable


def test_permission_vs_quota_403() -> None:
    assert classify_status(403, "insufficientPermissions").error_class == "permission"
    assert classify_status(403, "rateLimitExceeded").error_class == "rate_limit"


def test_rate_limit_429_retryable() -> None:
    c = classify_status(429, "Too Many Requests")
    assert c.error_class == "rate_limit" and c.retryable and c.kind == "retryable"


def test_5xx_retryable() -> None:
    assert classify_status(503).error_class == "temporary_5xx"
    assert classify_status(503).retryable


def test_invalid_recipient_400() -> None:
    c = classify_status(400, "Invalid recipient address")
    assert c.error_class == "invalid_recipient" and not c.retryable


def test_other_4xx_permanent() -> None:
    assert classify_status(404, "notFound").error_class == "permanent_4xx"


def test_network_unknown_is_timeout_kind() -> None:
    c = classify_status(None, "socket closed")
    assert c.error_class == "unknown" and c.kind == "timeout"
