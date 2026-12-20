"""Download a provider from GitHub or GitLab as a tarball and unpack it safely.

Nothing from the archive is executed or imported here. The provider is unpacked into a hidden
folder beside its destination, checked, and only then renamed into place, so a failure leaves
nothing behind.
"""

import json
import re
import shutil
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING
from urllib.parse import quote, urlsplit

import requests

from shelfmark.core.logger import setup_logger
from shelfmark.providers.declared import read_declared
from shelfmark.providers.manifest import ManifestError, read_manifest

if TYPE_CHECKING:
    from shelfmark.providers.declared import DeclaredProvider

logger = setup_logger(__name__)

ORIGIN_FILE = ".origin.json"
MAX_ARCHIVE_BYTES = 20 * 1024 * 1024
MAX_EXTRACTED_BYTES = 50 * 1024 * 1024
MAX_ENTRIES = 2000
TIMEOUT = (10, 30)
ARCHIVE_HOSTS = ("codeload.github.com", "gitlab.com")

_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_CHUNK = 64 * 1024


class FetchError(Exception):
    """A provider that could not be fetched. The message is shown to the admin."""


def archive_url(declared: DeclaredProvider) -> str:
    """The tarball of ``declared``'s repository at its ref."""
    ref = quote(declared.ref, safe="/")
    if declared.host == "github.com":
        return f"https://codeload.github.com/{declared.owner}/{declared.repo}/tar.gz/{ref}"
    return f"https://gitlab.com/{declared.owner}/{declared.repo}/-/archive/{ref}/{declared.repo}.tar.gz"


def _download(url: str, destination: Path) -> None:
    from shelfmark.download.network import get_public_session

    try:
        with get_public_session().get(
            url, stream=True, timeout=TIMEOUT, allow_redirects=True
        ) as response:
            if urlsplit(response.url).hostname not in ARCHIVE_HOSTS:
                msg = "the download was redirected to an address that is not allowed"
                raise FetchError(msg)
            if response.status_code == requests.codes.not_found:
                msg = "the repository, branch, tag or commit was not found"
                raise FetchError(msg)
            if response.status_code != requests.codes.ok:
                msg = f"the host answered HTTP {response.status_code}"
                raise FetchError(msg)
            length = response.headers.get("Content-Length", "")
            if length.isdigit() and int(length) > MAX_ARCHIVE_BYTES:
                msg = "the archive is larger than the limit"
                raise FetchError(msg)
            received = 0
            with destination.open("wb") as handle:
                for chunk in response.iter_content(chunk_size=_CHUNK):
                    received += len(chunk)
                    if received > MAX_ARCHIVE_BYTES:
                        msg = "the archive is larger than the limit"
                        raise FetchError(msg)
                    handle.write(chunk)
    except requests.RequestException as exc:
        msg = f"the download failed ({type(exc).__name__})"
        raise FetchError(msg) from exc


def _write_file(tar: tarfile.TarFile, member: tarfile.TarInfo, target: Path, budget: int) -> int:
    source = tar.extractfile(member)
    if source is None:
        msg = f"cannot read {member.name!r} from the archive"
        raise FetchError(msg)
    written = 0
    with source, target.open("wb") as handle:
        while chunk := source.read(_CHUNK):
            written += len(chunk)
            if written > budget:
                msg = "the unpacked provider is larger than the limit"
                raise FetchError(msg)
            handle.write(chunk)
    target.chmod(0o644)
    return written


def _extract(archive: Path, subpath: str, destination: Path) -> str | None:
    """Unpack ``subpath`` of the repository in ``archive`` into ``destination``.

    Returns the commit the archive was made from, when it says.
    """
    wanted = PurePosixPath(subpath).parts
    root = destination.resolve()
    top: str | None = None
    entries = extracted_bytes = unpacked = 0

    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            entries += 1
            if entries > MAX_ENTRIES:
                msg = "the archive has too many entries"
                raise FetchError(msg)
            parts = PurePosixPath(member.name).parts
            if member.name.startswith("/") or ".." in parts:
                msg = "the archive contains an unsafe path"
                raise FetchError(msg)
            if not parts:
                continue
            top = top or parts[0]
            if parts[0] != top:
                msg = "the archive does not have a single top folder"
                raise FetchError(msg)

            inner = parts[1:]
            if inner[: len(wanted)] != wanted:
                continue
            relative = inner[len(wanted) :]
            if not relative:
                continue

            if member.issym() or member.islnk() or member.isdev() or member.isfifo():
                msg = f"the provider contains a link or special file ({member.name!r})"
                raise FetchError(msg)
            target = destination.joinpath(*relative)
            if not target.resolve().is_relative_to(root):
                msg = "the archive contains an unsafe path"
                raise FetchError(msg)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                target.chmod(0o755)
            elif member.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                extracted_bytes += _write_file(
                    tar, member, target, MAX_EXTRACTED_BYTES - extracted_bytes
                )
            unpacked += 1
        commit = tar.pax_headers.get("comment", "")

    if not unpacked:
        msg = "the path was not found in the repository"
        raise FetchError(msg)
    return commit if _COMMIT.match(commit) else None


def fetch_provider(declared: DeclaredProvider, directory: Path) -> None:
    """Download ``declared`` into ``<directory>/<id>/``. Raises ``FetchError``; leaves nothing on failure."""
    directory.mkdir(parents=True, exist_ok=True)
    final = directory / declared.id
    workdir = Path(tempfile.mkdtemp(prefix=f".{declared.id}.fetch-", dir=directory))
    try:
        archive = workdir / "archive.tar.gz"
        unpacked = workdir / "provider"
        unpacked.mkdir()
        _download(archive_url(declared), archive)
        commit = _extract(archive, declared.path, unpacked)
        manifest = read_manifest(unpacked, expected_id=declared.id)
        (unpacked / ORIGIN_FILE).write_text(
            json.dumps(
                {
                    "repo": declared.url,
                    "path": declared.path,
                    "ref": declared.ref,
                    "commit": commit,
                    "version": manifest.version,
                    "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        unpacked.rename(final)
    except ManifestError as exc:
        msg = f"the provider is not valid: {exc}"
        raise FetchError(msg) from exc
    except (OSError, tarfile.TarError, EOFError) as exc:
        msg = f"the archive could not be unpacked ({type(exc).__name__})"
        raise FetchError(msg) from exc
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def fetch_missing(directory: Path) -> dict[str, str]:
    """Fetch every provider of ``providers.json`` whose folder is missing.

    Returns ``{id: why}`` for the entries that could not be used. An existing folder is never
    touched, and a failure for one provider does not stop the others.
    """
    declared, failures = read_declared(directory)
    for entry in declared:
        if (directory / entry.id).exists():
            continue
        logger.info("Fetching provider %s from %s", entry.id, entry.url)
        try:
            fetch_provider(entry, directory)
        except FetchError as exc:
            logger.warning("Could not fetch provider %s: %s", entry.id, exc)
            failures[entry.id] = str(exc)
        else:
            logger.info("Fetched provider %s", entry.id)
    return failures
