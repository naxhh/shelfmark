"""Shared fixtures for the external source tests."""

import sys

import pytest

from shelfmark import release_sources
from shelfmark.core import settings_registry
from shelfmark.release_sources import external

_REGISTRIES = (
    release_sources._SOURCES,
    release_sources._HANDLERS,
    settings_registry._SETTINGS_REGISTRY,
    settings_registry._GROUPS_REGISTRY,
    settings_registry._ON_SAVE_HANDLERS,
)


@pytest.fixture(autouse=True)
def _isolated_registries():
    """Each test sees the built-in registries as they were, whatever it loads."""
    release_sources._ensure_builtin_sources_registered()
    snapshots = [dict(registry) for registry in _REGISTRIES]
    yield
    for registry, snapshot in zip(_REGISTRIES, snapshots, strict=True):
        registry.clear()
        registry.update(snapshot)
    for name in [n for n in sys.modules if n.startswith(external._NAMESPACE)]:
        del sys.modules[name]
    external._status.clear()
    external._external_source_names.clear()
