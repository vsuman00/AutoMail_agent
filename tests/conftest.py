"""Test-suite hermeticity (Settings/Integrations phase).

`Settings` reads `.env` from the repo root, and a live `.env` is legitimately a
staging/prod posture (real Gmail, real API token, real allowlist). Tests must
never inherit that posture: they always run as *dev* with fake providers and no
token. Env vars take priority over `.env` values in pydantic-settings, so pinning
them here is enough — no `.env` change can leak into a Settings instance.
"""

import os

_SAFE_PINS = {
    "AUTOMAIL_ENV": "dev",
    "AUTOMAIL_GMAIL_CONFIGURED": "false",
    "AUTOMAIL_PROVIDER_KIND": "fake",
    "AUTOMAIL_SHEETS_KIND": "fake",
    "AUTOMAIL_API_TOKEN": "",
    "AUTOMAIL_SENDING_ENABLED": "false",
    "AUTOMAIL_STAGING_ALLOWLIST": "[]",
    "AUTOMAIL_GEMINI_API_KEY": "",
    "AUTOMAIL_OPENAI_API_KEY": "",
    "AUTOMAIL_ANTHROPIC_API_KEY": "",
}
for _name, _value in _SAFE_PINS.items():
    os.environ[_name] = _value
