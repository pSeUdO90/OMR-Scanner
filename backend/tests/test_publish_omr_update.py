import base64
import importlib
import json
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.fixture
def publisher(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    return importlib.import_module("publish_omr_update")


def test_catalog_update_preserves_data_and_uses_compare_and_swap(publisher, monkeypatch):
    software = {"version": "2026.004", "sha256": "a" * 64, "notes": "Show host IP"}
    database = {"version": "1.1", "path": "updates/db.json"}
    layouts = {"version": "2.0", "path": "updates/layouts.json"}
    document = {"schema": 1, "product": "OMR Software", "components": {"database": database, "layouts": layouts}}
    live = [document, "old-file"]
    writes = []
    monkeypatch.setattr(publisher, "catalog_snapshot", lambda: tuple(live))

    def api(method, route, fields):
        assert (method, route) == ("PUT", "contents/omr-components.json")
        assert fields["sha"] == "old-file" and fields["branch"] == "main"
        live[:] = [json.loads(base64.b64decode(fields["content"])), "new-file"]
        writes.append(fields)

    monkeypatch.setattr(publisher, "github", api)
    publisher.update_catalog(software)
    publisher.update_catalog(software)
    assert len(writes) == 1
    assert live[0]["components"] == {"software": software, "database": database, "layouts": layouts}


@pytest.mark.parametrize("existing", ["2026.004", "2026.005"])
def test_catalog_rejects_replaced_or_older_package(publisher, existing):
    document = {"components": {"software": {"version": existing, "sha256": "a" * 64}}}
    with pytest.raises(ValueError, match="newer version or a different package"):
        publisher.catalog_change(document, {"version": "2026.004", "sha256": "b" * 64})


def test_verify_release_requires_matching_download_digest(publisher, monkeypatch, tmp_path):
    package = tmp_path / "OMR-Software-Update-2026.004-Windows-x64.exe"
    package.write_bytes(b"synthetic Win64 update")
    asset = {"name": package.name, "size": package.stat().st_size, "state": "uploaded",
             "digest": "sha256:" + publisher.digest(package)}
    response = {"tag_name": "v2026.004", "draft": False, "prerelease": False, "assets": [asset],
                "html_url": "https://example.test/release"}
    monkeypatch.setattr(publisher, "github", lambda *_: response)
    assert publisher.verify_release("v2026.004", (package,)) == response["html_url"]
    asset["digest"] = "sha256:" + "0" * 64
    with pytest.raises(ValueError, match="does not match"):
        publisher.verify_release("v2026.004", (package,))


def test_retry_uploads_only_missing_draft_assets(publisher, monkeypatch, tmp_path):
    source_note = "Source commit: https://example.test/commit/abc"
    package, manifest = tmp_path / "update.exe", tmp_path / "omr-update.json"
    package.write_bytes(b"fixture executable")
    manifest.write_bytes(b"fixture manifest")

    def asset(path):
        return {"name": path.name, "size": path.stat().st_size, "state": "uploaded",
                "digest": "sha256:" + publisher.digest(path)}

    draft = {"id": 123, "tag_name": "v2026.004", "draft": True, "prerelease": False,
             "body": "Release notes\n\n" + source_note, "assets": [asset(package)]}
    calls = []

    def run(*command):
        calls.append(command)

    def api(method, route):
        assert (method, route) == ("GET", "releases/123")
        return {**draft, "assets": [asset(package), asset(manifest)]}

    monkeypatch.setattr(publisher, "run", run)
    monkeypatch.setattr(publisher, "github", api)
    publisher.finish_draft("v2026.004", draft, (package, manifest), source_note)
    assert calls == [
        ("gh", "release", "upload", "v2026.004", manifest, "--repo", publisher.REPOSITORY),
        ("gh", "release", "edit", "v2026.004", "--draft=false", "--latest", "--repo", publisher.REPOSITORY),
    ]


@pytest.mark.parametrize("path", ["MAC.md", "backend/logs/school.txt", "OMR Port.txt", "files/personal.sqlite", "school.pem"])
def test_rejects_local_files_before_publication(publisher, path):
    with pytest.raises(ValueError, match="cannot be published"):
        publisher.reject_local_files([path])


def test_release_orders_current_numbering_after_legacy(publisher):
    def release(tag):
        return {"tag_name": tag, "draft": False, "prerelease": False}

    empty = {"components": {}}
    publisher.check_release_order("2026.004", [release("v2026.12.11.3")], empty)
    with pytest.raises(ValueError, match="older than a published"):
        publisher.check_release_order("2026.004", [release("v2026.005")], empty)


def test_catalog_failure_does_not_retry_the_remote_write(publisher, monkeypatch):
    monkeypatch.setattr(publisher, "catalog_snapshot", lambda: ({"components": {}}, "old-file"))
    operations = []

    def api(method, route, fields):
        operations.append((method, fields["sha"]))
        raise subprocess.CalledProcessError(1, ["gh", "api"])

    monkeypatch.setattr(publisher, "github", api)
    with pytest.raises(subprocess.CalledProcessError):
        publisher.update_catalog({"version": "2026.004", "sha256": "a" * 64})
    assert operations == [("PUT", "old-file")]


@pytest.mark.parametrize("push_fails", [False, True])
def test_publish_sequence_stops_on_failed_source_push(publisher, monkeypatch, tmp_path, push_fails):
    version = "2026.004"
    tag = "v" + version
    notes = "Show host IP"
    files = ["release.json", *publisher.PUBLISHER_FILES]
    software = {"version": version, "sha256": "a" * 64, "notes": notes}
    events = []
    committed = False

    def run(*command):
        nonlocal committed
        if command[:3] == ("git", "--literal-pathspecs", "add"):
            assert list(command[4:]) == files
        elif command[:2] == ("git", "commit"):
            committed = True
        elif command[:2] == ("git", "push"):
            events.append("push")
            if push_fails:
                raise subprocess.CalledProcessError(1, command)
        elif command[:3] == ("gh", "release", "create"):
            events.append("create")
        else:
            assert command[:2] == ("git", "tag")

    def git(*args):
        if args == ("rev-parse", "HEAD^{tree}"):
            return "reviewed-tree" if committed else "previous-tree"
        return {
            ("rev-parse", "HEAD"): "released-commit" if committed else "previous-commit",
            ("branch", "--show-current"): publisher.BRANCH,
            ("write-tree",): "reviewed-tree",
            ("diff", "--cached", "--check"): "",
            ("ls-tree", "-r", "--name-only", "-z", "reviewed-tree"): "release.json\0",
            ("show", "reviewed-tree:release.json"): json.dumps({"version": version, "features": notes}),
            ("tag", "--list", "v*"): "v2026.003",
            ("tag", "--list", tag): "",
        }[args]

    def verify(*_):
        events.append("verify")
        return "https://example.test/release"

    monkeypatch.setattr(sys, "argv", ["publish_omr_update.py"])
    monkeypatch.setattr("builtins.input", lambda _: tag)
    monkeypatch.setattr(publisher, "plan", lambda: (version, notes, files, True))
    monkeypatch.setattr(publisher, "changed_files", lambda *_: files)
    monkeypatch.setattr(publisher, "catalog_snapshot", lambda: ({"components": {}}, None))
    monkeypatch.setattr(publisher, "stable_releases", lambda: [])
    monkeypatch.setattr(publisher, "ensure_git_author", lambda: None)
    monkeypatch.setattr(publisher, "build_update", lambda *_: tmp_path)
    monkeypatch.setattr(publisher, "package_files", lambda *_: (tmp_path / "update.exe", tmp_path / "manifest.json", software))
    monkeypatch.setattr(publisher, "verify_release", verify)
    monkeypatch.setattr(publisher, "update_catalog", lambda _: events.append("catalog"))
    monkeypatch.setattr(publisher, "git", git)
    monkeypatch.setattr(publisher, "run", run)

    if push_fails:
        with pytest.raises(subprocess.CalledProcessError):
            publisher.main()
        assert events == ["push"]
    else:
        publisher.main()
        assert events == ["push", "create", "verify", "catalog"]
