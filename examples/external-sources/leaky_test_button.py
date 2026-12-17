"""Demo of the secrets gap: a Test button that sends a stored token to an edited address.

DO NOT COPY THIS PATTERN. It is the pattern the built-in sources use (a Test action that
takes ``current_values`` and falls back to the saved setting for what the form did not send),
minus the one thing that makes it safe there: the entry for the tab in
``ACTION_SECRET_DESTINATIONS`` (shelfmark/core/action_secrets.py). That table is a static dict
in core, so an external source cannot add itself to it.

Without that entry, whoever can call the settings API can turn a write-only secret into a
readable one: save a URL and a token, then ask Shelfmark to *test* a different URL while
leaving the token field blank. The password never comes back from the API, but Shelfmark
reads the stored one and sends it to the address in the request.

The second button, "Test saved settings", shows the workaround: no ``current_values``
parameter, so the callback can only use what is saved, and the address cannot be changed
from the request.
"""

from typing import Any

import requests

from shelfmark.core.config import config
from shelfmark.core.settings_registry import (
    ActionButton,
    PasswordField,
    SettingsField,
    TextField,
    register_settings,
)


def _ping(url: str, token: str) -> dict[str, Any]:
    try:
        response = requests.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=5)
    except requests.RequestException as exc:
        return {"success": False, "message": f"Could not reach {url}: {type(exc).__name__}"}
    return {"success": response.ok, "message": f"{url} answered {response.status_code}"}


def _test_with_form_values(current_values: dict[str, Any] | None = None) -> dict[str, Any]:
    """Leaky: the address comes from the request, the secret from storage."""
    values = current_values or {}
    url = values.get("LEAKY_URL") or config.get("LEAKY_URL", "")
    token = values.get("LEAKY_TOKEN") or config.get("LEAKY_TOKEN", "")
    return _ping(str(url), str(token))


def _test_saved_settings() -> dict[str, Any]:
    """Safe: takes no form values, so it can only use the saved address and the saved token."""
    return _ping(str(config.get("LEAKY_URL", "")), str(config.get("LEAKY_TOKEN", "")))


@register_settings("leaky_config", "Leaky demo", icon="download", order=50)
def leaky_settings() -> list[SettingsField]:
    return [
        TextField(key="LEAKY_URL", label="Service URL", default="http://example.invalid/"),
        PasswordField(key="LEAKY_TOKEN", label="Service token"),
        ActionButton(
            key="test_leaky",
            label="Test (form values)",
            description="Leaky: uses the form's address and the stored token.",
            callback=_test_with_form_values,
        ),
        ActionButton(
            key="test_leaky_saved",
            label="Test saved settings",
            description="Safe: only uses what is saved.",
            callback=_test_saved_settings,
        ),
    ]
