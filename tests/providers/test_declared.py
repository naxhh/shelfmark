import json

import pytest

from shelfmark.providers.declared import DeclaredError, parse_entry, read_declared

SHA = "a" * 40


def _entry(**changes):
    return {"id": "czech_books", "repo": "https://github.com/someone/providers", **changes}


def test_minimal_entry_gets_defaults():
    entry = parse_entry(_entry())

    assert (entry.id, entry.host, entry.owner, entry.repo) == (
        "czech_books",
        "github.com",
        "someone",
        "providers",
    )
    assert entry.path == ""
    assert entry.ref == "HEAD"
    assert entry.url == "https://github.com/someone/providers"


def test_entry_with_everything():
    entry = parse_entry(
        _entry(repo="https://gitlab.com/o/r.git/", path="/sub/dir/", ref="feat/x-1.2")
    )

    assert (entry.host, entry.owner, entry.repo) == ("gitlab.com", "o", "r")
    assert entry.path == "sub/dir"
    assert entry.ref == "feat/x-1.2"


@pytest.mark.parametrize(
    "repo",
    [
        "http://github.com/o/r",
        "https://example.com/o/r",
        "https://github.com/o",
        "https://github.com/o/r/tree/main",
        "https://user@github.com/o/r",
        "https://github.com:444/o/r",
        "https://github.com/o/r?x=1",
        "https://github.com/o/r#frag",
        "https://github.com/../r",
        "git@github.com:o/r.git",
        "github.com/o/r",
        "",
        None,
        3,
    ],
)
def test_repo_must_be_a_plain_github_or_gitlab_repository(repo):
    with pytest.raises(DeclaredError, match="'repo'"):
        parse_entry(_entry(repo=repo))


@pytest.mark.parametrize("path", ["../x", "a/../b", "a b", 3, ["a"]])
def test_path_must_stay_inside_the_repository(path):
    with pytest.raises(DeclaredError, match="'path'"):
        parse_entry(_entry(path=path))


@pytest.mark.parametrize("ref", ["-x", "a..b", "a//b", "a b", "x" * 201, 3, ["main"], "../x"])
def test_ref_must_be_a_plain_name(ref):
    with pytest.raises(DeclaredError, match="'ref'"):
        parse_entry(_entry(ref=ref))


def test_a_commit_is_a_valid_ref():
    assert parse_entry(_entry(ref=SHA)).ref == SHA


def test_read_declared_returns_valid_entries_and_reasons_for_the_rest(tmp_path):
    (tmp_path / "providers.json").write_text(
        json.dumps(
            {
                "providers": [
                    _entry(),
                    {"id": "bad_repo", "repo": "https://example.com/o/r"},
                    _entry(id="czech_books", ref="other"),
                    {"repo": "https://github.com/o/r"},
                    {"id": "Not Valid", "repo": "https://github.com/o/r"},
                    "nonsense",
                ]
            }
        )
    )

    declared, failures = read_declared(tmp_path)

    assert [d.id for d in declared] == ["czech_books"]
    assert declared[0].ref == "HEAD"
    assert list(failures) == ["bad_repo"]
    assert "'repo'" in failures["bad_repo"]


@pytest.mark.parametrize("content", [None, "{not json", "[]", json.dumps({"providers": "x"})])
def test_a_missing_or_malformed_file_fetches_nothing(tmp_path, content):
    if content is not None:
        (tmp_path / "providers.json").write_text(content)

    assert read_declared(tmp_path) == ([], {})


def test_a_number_too_long_for_json_fetches_nothing(tmp_path):
    (tmp_path / "providers.json").write_text('{"providers": [], "n": ' + "1" * 5000 + "}")

    assert read_declared(tmp_path) == ([], {})
