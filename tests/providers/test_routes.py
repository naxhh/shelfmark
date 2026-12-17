import json

import pytest
from flask import Flask

from shelfmark.config.providers_settings import providers_settings
from shelfmark.core import provider_routes
from shelfmark.providers import load_providers
from shelfmark.providers.state import read_enabled, write_enabled
from tests.providers.conftest import source_code, write_provider


@pytest.fixture
def auth_mode(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    mode = {"value": "none"}
    monkeypatch.setattr(provider_routes, "load_active_auth_mode", lambda: mode["value"])
    return mode


@pytest.fixture
def client(providers_dir, auth_mode):
    app = Flask(__name__)
    app.secret_key = "test"
    provider_routes.register_provider_routes(app, get_providers_dir=lambda: providers_dir)
    return app.test_client()


def _by_id(response) -> dict:
    return {p["id"]: p for p in response.get_json()["providers"]}


def _populate(providers_dir) -> None:
    write_provider(providers_dir, "on_one", source_code("on_one"))
    write_provider(providers_dir, "off_one", source_code("off_one"), enabled=False)
    write_provider(providers_dir, "bad_one", "", manifest="{nope", enabled=False)
    load_providers(providers_dir)


def test_list_describes_every_provider(client, providers_dir):
    _populate(providers_dir)

    providers = _by_id(client.get("/api/admin/providers"))

    assert providers["on_one"]["state"] == "loaded"
    assert providers["on_one"]["enabled"] is True
    assert providers["on_one"]["restart_required"] is False
    assert providers["on_one"]["release_sources"] == ["on_one"]
    assert providers["off_one"]["state"] == "disabled"
    assert providers["off_one"]["enabled"] is False
    assert providers["off_one"]["name"] == "Off_One"
    assert providers["bad_one"]["state"] == "invalid"
    assert providers["bad_one"]["name"] == "bad_one"
    assert providers["bad_one"]["error"]


def test_enabling_saves_the_state_and_asks_for_a_restart(client, providers_dir):
    _populate(providers_dir)

    response = client.post("/api/admin/providers/off_one/enable")

    assert response.status_code == 200
    body = response.get_json()
    assert body["restart_required"] is True
    assert _by_id(response)["off_one"]["enabled"] is True
    assert _by_id(response)["off_one"]["restart_required"] is True
    assert read_enabled(providers_dir) == {"on_one", "off_one"}


def test_disabling_a_running_provider_asks_for_a_restart(client, providers_dir):
    _populate(providers_dir)

    response = client.post("/api/admin/providers/on_one/disable")

    assert response.status_code == 200
    assert _by_id(response)["on_one"]["restart_required"] is True
    assert read_enabled(providers_dir) == set()


def test_turning_a_change_back_cancels_the_restart(client, providers_dir):
    _populate(providers_dir)

    client.post("/api/admin/providers/off_one/enable")
    response = client.post("/api/admin/providers/off_one/disable")

    assert response.get_json()["restart_required"] is False


def test_enabling_twice_changes_nothing(client, providers_dir):
    _populate(providers_dir)

    client.post("/api/admin/providers/on_one/enable")

    assert read_enabled(providers_dir) == {"on_one"}


def test_ids_in_the_state_file_that_match_no_folder_are_kept(client, providers_dir):
    _populate(providers_dir)
    write_enabled(providers_dir, {"on_one", "gone"})

    client.post("/api/admin/providers/off_one/enable")

    assert read_enabled(providers_dir) == {"on_one", "off_one", "gone"}


def test_an_invalid_provider_cannot_be_turned_on(client, providers_dir):
    _populate(providers_dir)

    response = client.post("/api/admin/providers/bad_one/enable")

    assert response.status_code == 409
    assert "bad_one" not in read_enabled(providers_dir)


def test_a_provider_that_could_not_be_fetched_cannot_be_turned_on(client, providers_dir):
    (providers_dir / "providers.json").write_text(
        json.dumps({"providers": [{"id": "lost", "repo": "https://example.com/o/r"}]})
    )
    load_providers(providers_dir)

    listed = _by_id(client.get("/api/admin/providers"))
    response = client.post("/api/admin/providers/lost/enable")

    assert listed["lost"]["state"] == "fetch_failed"
    assert listed["lost"]["name"] == "lost"
    assert response.status_code == 409
    assert read_enabled(providers_dir) == set()


def test_an_invalid_provider_can_be_turned_off(client, providers_dir):
    _populate(providers_dir)
    write_enabled(providers_dir, {"bad_one"})

    response = client.post("/api/admin/providers/bad_one/disable")

    assert response.status_code == 200
    assert read_enabled(providers_dir) == set()


def test_unknown_provider_is_a_404(client, providers_dir):
    _populate(providers_dir)

    assert client.post("/api/admin/providers/nope/enable").status_code == 404


def test_a_state_file_that_cannot_be_written_is_a_500(client, providers_dir, monkeypatch):
    _populate(providers_dir)

    def refuse(*_args, **_kwargs):
        raise PermissionError("read-only")

    monkeypatch.setattr(provider_routes, "write_enabled", refuse)

    response = client.post("/api/admin/providers/off_one/enable")

    assert response.status_code == 500
    assert "read-only" not in response.get_data(as_text=True)


@pytest.mark.parametrize(
    ("session", "status"),
    [({}, 401), ({"user_id": 2, "is_admin": False}, 403), ({"user_id": 1, "is_admin": True}, 200)],
)
def test_access_needs_an_admin_when_authentication_is_on(
    client, auth_mode, providers_dir, session, status
):
    _populate(providers_dir)
    auth_mode["value"] = "builtin"
    with client.session_transaction() as saved:
        saved.update(session)

    assert client.get("/api/admin/providers").status_code == status
    assert client.post("/api/admin/providers/off_one/enable").status_code == status
    assert client.post("/api/admin/providers/off_one/disable").status_code == status


def test_state_file_round_trips_and_leaves_no_temp_files(providers_dir):
    write_enabled(providers_dir, {"b", "a"})

    assert json.loads((providers_dir / ".state.json").read_text()) == {"enabled": ["a", "b"]}
    assert [p.name for p in providers_dir.iterdir()] == [".state.json"]


def test_state_file_is_created_with_its_folder(tmp_path):
    folder = tmp_path / "config" / "providers"

    write_enabled(folder, {"a"})

    assert read_enabled(folder) == {"a"}


def test_the_providers_settings_tab_hosts_the_management_component():
    fields = providers_settings()

    custom = [f for f in fields if f.get_field_type() == "CustomComponentField"]
    assert [f.component for f in custom] == ["providers_management"]
