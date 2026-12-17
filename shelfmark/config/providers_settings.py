"""Providers tab: rendered as a custom component on the frontend."""

from shelfmark.core.settings_registry import (
    CustomComponentField,
    HeadingField,
    SettingsField,
    register_settings,
)


@register_settings("providers", "Providers", icon="cog", order=16)
def providers_settings() -> list[SettingsField]:
    return [
        HeadingField(
            key="providers_heading",
            title="Providers",
            description=(
                "Release sources and metadata providers added from outside Shelfmark. "
                "They are off until you turn them on."
            ),
        ),
        CustomComponentField(key="providers_management", component="providers_management"),
    ]
