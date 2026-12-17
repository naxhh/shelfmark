import io
import json
import tarfile
from pathlib import Path

import pytest
import requests

from shelfmark.providers import ProviderState, fetch, get_statuses, load_providers
from shelfmark.providers.declared import DeclaredProvider
from shelfmark.providers.fetch import FetchError, archive_url, fetch_missing, fetch_provider
from tests.providers.conftest import source_code

SHA = "0123456789abcdef0123456789abcdef01234567"
MANIFEST = {"id": "demo", "name": "Demo", "version": "2.1.0", "provides": ["release_source"]}


def _declared(**changes) -> DeclaredProvider:
    values = {"id": "demo", "host": "github.com", "owner": "o", "repo": "r"}
    return DeclaredProvider(**{**values, **changes})


def make_archive(
    files: dict[str, str | bytes],
    *,
    top: str = "r-HEAD",
    commit: str | None = SHA,
    extra=(),
) -> bytes:
    buffer = io.BytesIO()
    pax = {"comment": commit} if commit else {}
    with tarfile.open(
        fileobj=buffer, mode="w:gz", format=tarfile.PAX_FORMAT, pax_headers=pax
    ) as tar:
        folder = tarfile.TarInfo(top)
        folder.type = tarfile.DIRTYPE
        folder.mode = 0o755
        tar.addfile(folder)
        for name, content in files.items():
            data = content.encode() if isinstance(content, str) else content
            info = tarfile.TarInfo(f"{top}/{name}")
            info.size = len(data)
            info.mode = 0o755
            tar.addfile(info, io.BytesIO(data))
        for info in extra:
            tar.addfile(info)
    return buffer.getvalue()


def provider_files(manifest: dict | None = None) -> dict[str, str]:
    return {"provider.json": json.dumps(manifest or MANIFEST), "__init__.py": "VALUE = 1\n"}


class FakeResponse:
    def __init__(self, body: bytes, status: int = 200, url: str = "", headers: dict | None = None):
        self.body = body
        self.status_code = status
        self.url = url
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def iter_content(self, chunk_size: int):
        for start in range(0, len(self.body), chunk_size):
            yield self.body[start : start + chunk_size]


class FakeSession:
    def __init__(self, response=None, error: Exception | None = None):
        self.response = response
        self.error = error
        self.calls: list[tuple[str, dict]] = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if self.error:
            raise self.error
        response = self.response
        if not response.url:
            response.url = url
        return response


@pytest.fixture
def session(monkeypatch: pytest.MonkeyPatch):
    holder = FakeSession(FakeResponse(make_archive(provider_files())))
    monkeypatch.setattr("shelfmark.download.network.get_public_session", lambda: holder)
    return holder


def serve(session: FakeSession, body: bytes, **kwargs) -> None:
    session.response = FakeResponse(body, **kwargs)


def test_archive_urls():
    assert archive_url(_declared(ref="v1.2")) == "https://codeload.github.com/o/r/tar.gz/v1.2"
    assert archive_url(_declared(ref="HEAD")) == "https://codeload.github.com/o/r/tar.gz/HEAD"
    assert archive_url(_declared(ref="feat/x")) == "https://codeload.github.com/o/r/tar.gz/feat/x"
    assert (
        archive_url(_declared(host="gitlab.com", ref="main"))
        == "https://gitlab.com/o/r/-/archive/main/r.tar.gz"
    )


def test_a_provider_is_fetched_into_its_folder(providers_dir, session):
    fetch_provider(_declared(ref="v1"), providers_dir)

    folder = providers_dir / "demo"
    assert (folder / "__init__.py").read_text() == "VALUE = 1\n"
    assert json.loads((folder / "provider.json").read_text())["version"] == "2.1.0"
    origin = json.loads((folder / ".origin.json").read_text())
    assert origin["repo"] == "https://github.com/o/r"
    assert (origin["path"], origin["ref"], origin["commit"], origin["version"]) == (
        "",
        "v1",
        SHA,
        "2.1.0",
    )
    assert origin["fetched_at"]
    assert [p.name for p in providers_dir.iterdir()] == ["demo"]
    assert session.calls[0][0] == "https://codeload.github.com/o/r/tar.gz/v1"
    assert session.calls[0][1]["stream"] is True


def test_files_are_not_made_executable(providers_dir, session):
    fetch_provider(_declared(), providers_dir)

    assert (providers_dir / "demo" / "__init__.py").stat().st_mode & 0o777 == 0o644


def test_a_subfolder_of_the_repository_can_be_the_provider(providers_dir, session):
    files = {f"sub/dir/{name}": body for name, body in provider_files().items()}
    files["README.md"] = "not part of it"
    files["other/file.py"] = "nor this"
    serve(session, make_archive(files))

    fetch_provider(_declared(path="sub/dir"), providers_dir)

    assert sorted(p.name for p in (providers_dir / "demo").iterdir()) == [
        ".origin.json",
        "__init__.py",
        "provider.json",
    ]


def test_the_commit_is_null_when_the_archive_does_not_say(providers_dir, session):
    serve(session, make_archive(provider_files(), commit=None))

    fetch_provider(_declared(), providers_dir)

    assert json.loads((providers_dir / "demo" / ".origin.json").read_text())["commit"] is None


def test_a_fetched_provider_loads_once_enabled(providers_dir, session):
    files = provider_files({**MANIFEST, "id": "fetched"})
    files["__init__.py"] = source_code("fetched")
    serve(session, make_archive(files))
    fetch_provider(_declared(id="fetched"), providers_dir)
    (providers_dir / ".state.json").write_text('{"enabled": ["fetched"]}')

    load_providers(providers_dir)

    assert [s.state for s in get_statuses()] == [ProviderState.LOADED]


def failing(message: str):
    return pytest.raises(FetchError, match=message)


@pytest.mark.parametrize(
    ("status", "message"),
    [(404, "not found"), (500, "HTTP 500"), (403, "HTTP 403")],
)
def test_http_errors(providers_dir, session, status, message):
    serve(session, b"", status=status)

    with failing(message):
        fetch_provider(_declared(), providers_dir)

    assert list(providers_dir.iterdir()) == []


def test_network_errors_do_not_leak_the_url(providers_dir, session):
    session.error = requests.ConnectionError("https://secret.example/x")

    with failing(r"\(ConnectionError\)") as caught:
        fetch_provider(_declared(), providers_dir)

    assert "secret.example" not in str(caught.value)
    assert list(providers_dir.iterdir()) == []


def test_a_redirect_to_another_host_is_refused(providers_dir, session):
    serve(session, make_archive(provider_files()), url="https://evil.example/o/r.tar.gz")

    with failing("not allowed"):
        fetch_provider(_declared(), providers_dir)

    assert list(providers_dir.iterdir()) == []


def test_an_archive_over_the_limit_is_refused_by_its_announced_size(
    providers_dir, session, monkeypatch
):
    monkeypatch.setattr(fetch, "MAX_ARCHIVE_BYTES", 100)
    serve(session, make_archive(provider_files()), headers={"Content-Length": "5000"})

    with failing("larger than the limit"):
        fetch_provider(_declared(), providers_dir)


def test_an_archive_over_the_limit_is_refused_by_what_arrives(providers_dir, session, monkeypatch):
    monkeypatch.setattr(fetch, "MAX_ARCHIVE_BYTES", 100)
    serve(session, make_archive(provider_files()))

    with failing("larger than the limit"):
        fetch_provider(_declared(), providers_dir)

    assert list(providers_dir.iterdir()) == []


def test_an_unpacked_provider_over_the_limit_is_refused(providers_dir, session, monkeypatch):
    monkeypatch.setattr(fetch, "MAX_EXTRACTED_BYTES", 50)
    serve(session, make_archive({**provider_files(), "big.bin": "x" * 500}))

    with failing("unpacked provider is larger"):
        fetch_provider(_declared(), providers_dir)

    assert list(providers_dir.iterdir()) == []


def test_too_many_entries_are_refused(providers_dir, session, monkeypatch):
    monkeypatch.setattr(fetch, "MAX_ENTRIES", 3)
    serve(session, make_archive({**provider_files(), "a": "1", "b": "2"}))

    with failing("too many entries"):
        fetch_provider(_declared(), providers_dir)


def link(name: str, kind: bytes, target: str = "/etc/passwd") -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.linkname = target
    return info


@pytest.mark.parametrize("kind", [tarfile.SYMTYPE, tarfile.LNKTYPE])
def test_links_inside_the_provider_are_refused(providers_dir, session, kind):
    serve(session, make_archive(provider_files(), extra=[link("r-HEAD/evil", kind)]))

    with failing("link or special file"):
        fetch_provider(_declared(), providers_dir)

    assert list(providers_dir.iterdir()) == []


def test_special_files_inside_the_provider_are_refused(providers_dir, session):
    device = tarfile.TarInfo("r-HEAD/dev")
    device.type = tarfile.CHRTYPE
    serve(session, make_archive(provider_files(), extra=[device]))

    with failing("link or special file"):
        fetch_provider(_declared(), providers_dir)


def test_links_outside_the_provider_are_ignored(providers_dir, session):
    files = {f"sub/{name}": body for name, body in provider_files().items()}
    serve(session, make_archive(files, extra=[link("r-HEAD/elsewhere", tarfile.SYMTYPE)]))

    fetch_provider(_declared(path="sub"), providers_dir)

    assert (providers_dir / "demo" / "provider.json").is_file()


@pytest.mark.parametrize("name", ["r-HEAD/../escape.py", "/abs/path.py", "r-HEAD/a/../../x"])
def test_unsafe_paths_are_refused(providers_dir, session, name):
    info = tarfile.TarInfo(name)
    info.size = 1
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        tar.addfile(info, io.BytesIO(b"x"))
    serve(session, buffer.getvalue())

    with failing("unsafe path"):
        fetch_provider(_declared(), providers_dir)

    assert list(providers_dir.iterdir()) == []
    assert not (providers_dir.parent / "escape.py").exists()


def test_more_than_one_top_folder_is_refused(providers_dir, session):
    other = tarfile.TarInfo("other/file")
    serve(session, make_archive(provider_files(), extra=[other]))

    with failing("single top folder"):
        fetch_provider(_declared(), providers_dir)


def test_a_path_that_is_not_in_the_repository_is_refused(providers_dir, session):
    with failing("path was not found"):
        fetch_provider(_declared(path="missing"), providers_dir)

    assert list(providers_dir.iterdir()) == []


def test_a_provider_without_a_manifest_is_refused(providers_dir, session):
    serve(session, make_archive({"__init__.py": "x = 1\n"}))

    with failing("not valid: provider.json not found"):
        fetch_provider(_declared(), providers_dir)

    assert list(providers_dir.iterdir()) == []


def test_a_manifest_for_another_id_is_refused(providers_dir, session):
    serve(session, make_archive(provider_files({**MANIFEST, "id": "someone_else"})))

    with failing("must equal the folder name"):
        fetch_provider(_declared(), providers_dir)

    assert list(providers_dir.iterdir()) == []


def test_something_that_is_not_an_archive_is_refused(providers_dir, session):
    serve(session, b"<html>not a tarball</html>")

    with failing("could not be unpacked"):
        fetch_provider(_declared(), providers_dir)

    assert list(providers_dir.iterdir()) == []


def declare(directory: Path, *entries: dict) -> None:
    (directory / "providers.json").write_text(json.dumps({"providers": list(entries)}))


def test_missing_folders_are_fetched_and_existing_ones_are_left_alone(providers_dir, session):
    keep = providers_dir / "kept"
    keep.mkdir()
    (keep / "marker").write_text("mine")
    declare(
        providers_dir,
        {"id": "demo", "repo": "https://github.com/o/r"},
        {"id": "kept", "repo": "https://github.com/o/r"},
    )

    failures = fetch_missing(providers_dir)

    assert failures == {}
    assert (providers_dir / "demo" / "provider.json").is_file()
    assert (keep / "marker").read_text() == "mine"
    assert len(session.calls) == 1


def test_a_failure_for_one_provider_does_not_stop_the_others(providers_dir, session):
    session.response = FakeResponse(make_archive(provider_files({**MANIFEST, "id": "second"})))
    declare(
        providers_dir,
        {"id": "first", "repo": "https://github.com/o/r", "path": "missing"},
        {"id": "second", "repo": "https://github.com/o/r"},
        {"id": "third", "repo": "https://example.com/o/r"},
    )

    failures = fetch_missing(providers_dir)

    assert sorted(failures) == ["first", "third"]
    assert "path was not found" in failures["first"]
    assert "'repo'" in failures["third"]
    assert (providers_dir / "second" / "provider.json").is_file()


def test_nothing_is_fetched_without_a_providers_file(providers_dir, session):
    assert fetch_missing(providers_dir) == {}
    assert session.calls == []


def test_load_providers_fetches_then_lists_everything(providers_dir, session):
    declare(
        providers_dir,
        {"id": "demo", "repo": "https://github.com/o/r"},
        {"id": "broken", "repo": "https://github.com/o/r", "path": "missing"},
    )

    load_providers(providers_dir)

    states = {s.id: s for s in get_statuses()}
    assert states["demo"].state is ProviderState.DISABLED
    assert states["demo"].manifest is not None
    assert states["broken"].state is ProviderState.FETCH_FAILED
    assert "path was not found" in (states["broken"].error or "")


def test_a_fetch_failure_is_listed_even_when_no_folder_exists(providers_dir, session):
    session.error = requests.ConnectionError("down")
    declare(providers_dir, {"id": "demo", "repo": "https://github.com/o/r"})

    load_providers(providers_dir)

    (status,) = get_statuses()
    assert status.state is ProviderState.FETCH_FAILED
    assert not (providers_dir / "demo").exists()
