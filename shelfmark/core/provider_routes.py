"""Providers: ``GET /api/admin/providers`` and the routes that turn one on or off."""

from __future__ import annotations

from functools import wraps
from typing import TYPE_CHECKING, Any, ParamSpec

from flask import g, jsonify, session

from shelfmark.core.auth_modes import load_active_auth_mode
from shelfmark.core.logger import setup_logger
from shelfmark.providers import ProviderState, get_statuses
from shelfmark.providers.state import read_enabled, write_enabled

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from flask import Flask
    from flask.typing import ResponseReturnValue
    from werkzeug.wrappers import Response

    from shelfmark.providers import ProviderStatus

P = ParamSpec("P")

logger = setup_logger(__name__)

_RUNNING_AT_STARTUP = (ProviderState.LOADED, ProviderState.FAILED)


def _payload(status: ProviderStatus, enabled: set[str]) -> dict[str, Any]:
    manifest = status.manifest
    is_enabled = status.id in enabled
    return {
        "id": status.id,
        "name": manifest.name if manifest else status.id,
        "version": manifest.version if manifest else "",
        "description": manifest.description if manifest else "",
        "author": manifest.author if manifest else "",
        "homepage": manifest.homepage if manifest else "",
        "languages": list(manifest.languages) if manifest else [],
        "provides": list(manifest.provides) if manifest else [],
        "state": status.state.value,
        "error": status.error,
        "enabled": is_enabled,
        "restart_required": is_enabled != (status.state in _RUNNING_AT_STARTUP),
        "release_sources": status.release_sources,
        "metadata_providers": status.metadata_providers,
    }


def register_provider_routes(app: Flask, *, get_providers_dir: Callable[[], Path]) -> None:
    """Register the provider admin routes.

    ``get_providers_dir`` is called per request, so a runtime patch of the folder takes effect.
    """

    def _require_admin(
        f: Callable[P, ResponseReturnValue],
    ) -> Callable[P, ResponseReturnValue]:
        @wraps(f)
        def decorated(*args: P.args, **kwargs: P.kwargs) -> ResponseReturnValue:
            auth_mode = load_active_auth_mode()
            g.auth_mode = auth_mode
            if auth_mode != "none":
                if "user_id" not in session:
                    return jsonify({"error": "Authentication required"}), 401
                if not session.get("is_admin", False):
                    return jsonify({"error": "Admin access required"}), 403
            return f(*args, **kwargs)

        return decorated

    def _listing(enabled: set[str]) -> list[dict[str, Any]]:
        return [_payload(status, enabled) for status in get_statuses()]

    @app.route("/api/admin/providers", methods=["GET"])
    @_require_admin
    def admin_list_providers() -> Response | tuple[Response, int]:
        return jsonify({"providers": _listing(read_enabled(get_providers_dir()))})

    def _set_enabled(provider_id: str, *, turn_on: bool) -> Response | tuple[Response, int]:
        status = next((s for s in get_statuses() if s.id == provider_id), None)
        if status is None:
            return jsonify({"error": "Unknown provider"}), 404
        if turn_on and status.state in (ProviderState.INVALID, ProviderState.FETCH_FAILED):
            return jsonify({"error": f"This provider cannot be turned on: {status.error}"}), 409

        directory = get_providers_dir()
        enabled = read_enabled(directory)
        enabled = enabled | {provider_id} if turn_on else enabled - {provider_id}
        try:
            write_enabled(directory, enabled)
        except OSError:
            logger.exception("Could not save the providers state in %s", directory)
            return jsonify({"error": "Could not save the provider state; see the log."}), 500

        providers = _listing(enabled)
        return jsonify(
            {
                "providers": providers,
                "restart_required": any(p["restart_required"] for p in providers),
            }
        )

    @app.route("/api/admin/providers/<provider_id>/enable", methods=["POST"])
    @_require_admin
    def admin_enable_provider(provider_id: str) -> Response | tuple[Response, int]:
        return _set_enabled(provider_id, turn_on=True)

    @app.route("/api/admin/providers/<provider_id>/disable", methods=["POST"])
    @_require_admin
    def admin_disable_provider(provider_id: str) -> Response | tuple[Response, int]:
        return _set_enabled(provider_id, turn_on=False)
