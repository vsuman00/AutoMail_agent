"""Test-suite hermeticity (Settings/Integrations phase).

`Settings` reads `.env` from the repo root, and a live `.env` is legitimately a
staging/prod posture (real Gmail, real API token, real allowlist). Tests must
never inherit that posture: they always run as *dev* with fake providers and no
token. Env vars take priority over `.env` values in pydantic-settings, so pinning
them here is enough — no `.env` change can leak into a Settings instance.
"""

import json
import os
from pathlib import Path

_SAFE_PINS = {
    "AUTOMAIL_ENV": "dev",
    "AUTOMAIL_AUTO_DRAIN_JOBS": "false",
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

# Ensure secrets directory and mock OAuth client secrets file exist for tests
_secrets_dir = Path("secrets")
_secrets_dir.mkdir(exist_ok=True)
_client_secret_file = _secrets_dir / "google_oauth_client.json"
if not _client_secret_file.exists():
    _client_secret_file.write_text(
        json.dumps(
            {
                "installed": {
                    "client_id": "test-client-id.apps.googleusercontent.com",
                    "project_id": "test-project",
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                    "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
                    "client_secret": "test-client-secret",
                    "redirect_uris": ["http://localhost"],
                }
            }
        )
    )
