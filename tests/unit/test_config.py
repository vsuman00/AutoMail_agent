import pytest

from app.core.config import Settings


def test_defaults_are_safe() -> None:
    s = Settings(env="dev")
    assert s.sending_enabled is False
    assert s.llm_mode == "off"
    s.assert_environment_rules()  # must not raise


def test_dev_refuses_real_gmail() -> None:
    s = Settings(env="dev", gmail_configured=True)
    with pytest.raises(ValueError, match="dev"):
        s.assert_environment_rules()


def test_dev_must_use_fake_provider() -> None:
    with pytest.raises(ValueError, match="fake"):
        Settings(env="dev", provider_kind="gmail").assert_environment_rules()


def test_non_dev_requires_api_token() -> None:
    with pytest.raises(ValueError, match="API_TOKEN"):
        Settings(env="staging", staging_allowlist=["me@gmail.com"]).assert_environment_rules()
    with pytest.raises(ValueError, match="API_TOKEN"):
        Settings(env="prod", sending_enabled=True, gmail_configured=True).assert_environment_rules()


def test_staging_requires_allowlist() -> None:
    with pytest.raises(ValueError, match="STAGING_ALLOWLIST"):
        Settings(env="staging", api_token="t").assert_environment_rules()
    Settings(
        env="staging", api_token="t", staging_allowlist=["me@gmail.com"]
    ).assert_environment_rules()


def test_allowlist_parses_comma_string() -> None:
    s = Settings(env="staging", staging_allowlist="a@x.com, b@y.com")  # type: ignore[arg-type]
    assert s.staging_allowlist == ["a@x.com", "b@y.com"]


def test_prod_sending_requires_gmail() -> None:
    with pytest.raises(ValueError, match="Gmail"):
        Settings(env="prod", sending_enabled=True, api_token="t").assert_environment_rules()
    Settings(env="prod", sending_enabled=False, api_token="t").assert_environment_rules()
