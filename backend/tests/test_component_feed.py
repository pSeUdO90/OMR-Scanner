import base64
import hashlib
import importlib
import json
from pathlib import Path
import ssl
import sys
from types import SimpleNamespace
import urllib.error
import urllib.request

import pytest


@pytest.fixture
def feed(monkeypatch, tmp_path):
    scripts = Path(__file__).resolve().parents[2] / "scripts"
    monkeypatch.syspath_prepend(str(scripts))
    module = importlib.import_module("component_feed")
    (tmp_path / "release.json").write_text('{"version":"2026.12.11.1"}')
    monkeypatch.setattr(module.updater, "read_token", lambda repo: "fixture")
    return module


def _blob(raw):
    return {"type": "file", "encoding": "base64", "size": len(raw), "content": base64.b64encode(raw).decode()}


def test_current_catalog_and_selection_are_pinned_to_git_commit(feed, tmp_path, monkeypatch):
    commit = "a" * 40
    layouts = b'{"schema":1,"layouts":[]}'
    database = b'{"schema":1,"operations":[]}'
    manifest = json.dumps({
        "schema": 1, "product": "OMR Software", "components": {
            "software": {"version": "2026.002", "sha256": "b" * 64},
            "database": {
                "version": "1.1", "path": "updates/database.json",
                "sha256": hashlib.sha256(database).hexdigest(), "minimum_software": "2026.12.11.1",
            },
            "layouts": {"version": "2026.002", "path": "updates/layouts.json", "sha256": hashlib.sha256(layouts).hexdigest()},
        },
    }).encode()
    monkeypatch.setitem(__import__("sys").modules, "component_data",
                        SimpleNamespace(installed_components=lambda db, channel: {"layouts": "2026.12.11.1"}))
    urls = []

    def request(url, token, **kwargs):
        assert token == "fixture"
        urls.append(url)
        if "/commits/" in url:
            return {"sha": commit}
        assert url.endswith(f"?ref={commit}")
        return _blob(manifest if "/omr-components.json?" in url else database)

    monkeypatch.setattr(feed.updater, "_json_document", request)
    feed.updater.save_settings(tmp_path, "Owner/Channel", "releases/windows")
    catalog = feed.check_components(tmp_path, tmp_path)
    assert catalog["channel"] == "owner/channel#releases/windows"
    assert urls[0].endswith("/commits/releases%2Fwindows")
    assert list(catalog["components"]) == ["software", "database"]
    assert catalog["components"]["software"]["version"] == "2026.002"
    (tmp_path / "release.json").write_text('{"version":"2026.002"}')
    result = feed.prepare_components(tmp_path, catalog, {"database"})
    assert result == {"software": None, "data": {"database": {"version": "1.1", "payload": json.loads(database)}}}
    assert len(urls) == 3 and "/updates/database.json?" in urls[-1]


def test_unversioned_channel_uses_previous_release_protocol(feed, tmp_path, monkeypatch):
    monkeypatch.setattr(feed.updater, "_json_document", lambda *args: {"sha": "a" * 40})

    def missing(*args):
        raise feed.updater.GitHubNotFound("no catalog")

    monkeypatch.setattr(feed, "_contents", missing)
    published = {"version": "2026.12.11.2", "notes": "Software only"}
    monkeypatch.setattr(feed.updater, "check_update", lambda root: published)
    catalog = feed.check_components(tmp_path, tmp_path)
    assert catalog["legacy"] is True
    assert catalog["components"]["software"]["release_update"] is published


def test_checksum_and_minimum_version_block_incompatible_updates(feed, tmp_path, monkeypatch):
    config = feed.updater.settings(tmp_path)
    result = {
        "channel": f"{config['repository'].lower()}#{config['branch']}", "repo": config["repository"],
        "commit": "a" * 40, "legacy": False,
        "components": {"layouts": {
            "version": "1.1", "path": "updates/layouts.json", "sha256": "0" * 64,
            "minimum_software": "2026.002",
        }},
    }
    monkeypatch.setattr(feed, "_contents", lambda *args: b'{"schema":1}')
    with pytest.raises(feed.updater.UpdateError, match="Update Software first"):
        feed.prepare_components(tmp_path, result, {"layouts"})
    result["components"]["layouts"].pop("minimum_software")
    with pytest.raises(feed.updater.UpdateError, match="checksum"):
        feed.prepare_components(tmp_path, result, {"layouts"})


@pytest.mark.parametrize("path", ["../private.json", "updates/../private.json", "https://x/a.json", "updates/script.py"])
def test_data_catalog_rejects_non_payload_paths(feed, path):
    with pytest.raises(feed.updater.UpdateError, match="repository path"):
        feed._entry("database", {"version": "1.0", "path": path, "sha256": "a" * 64})


def test_legacy_repository_setting_defaults_to_main(feed, tmp_path):
    (tmp_path / "OMR Updates.json").write_text('{"repository":"x/y"}')
    assert feed.updater.settings(tmp_path) == {"repository": "x/y", "branch": "main"}


@pytest.mark.skipif(sys.platform != "win32", reason="Windows certificate trust")
def test_windows_updater_uses_native_trust_and_requires_certificate_and_hostname(feed):
    import truststore

    context = feed.updater.github_tls_context()
    assert isinstance(context, truststore.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname


@pytest.mark.parametrize(("reason", "message"), [
    (ssl.SSLCertVerificationError("unable to get issuer certificate"), "HTTPS certificate could not be verified"),
    (TimeoutError("timeout"), "Could not reach GitHub"),
])
def test_update_connection_reports_certificate_failures_separately(feed, monkeypatch, reason, message):
    def open_request(*args, **kwargs):
        raise urllib.error.URLError(reason)

    monkeypatch.setattr(urllib.request, "build_opener", lambda *handlers: SimpleNamespace(open=open_request))
    with pytest.raises(feed.updater.UpdateError, match=message):
        feed.updater.open_github("https://api.github.com/", "fixture")


def test_update_tls_context_is_used_for_api_and_download_without_forwarding_credentials(feed, monkeypatch):
    context = object()
    monkeypatch.setattr(feed.updater, "github_tls_context", lambda: context)
    initial = "https://api.github.com/repos/a/b/releases/assets/1"
    redirected = "https://release-assets.githubusercontent.com/file"
    requests = []
    response = object()

    def open_request(request, **_):
        requests.append(request)
        if request.full_url == initial:
            raise urllib.error.HTTPError(initial, 302, "Found", {"Location": redirected}, None)
        return response

    def build_opener(redirect_handler, https_handler):
        assert isinstance(redirect_handler, feed.updater.NoRedirect)
        assert isinstance(https_handler, urllib.request.HTTPSHandler)
        assert https_handler._context is context
        return SimpleNamespace(open=open_request)

    monkeypatch.setattr(urllib.request, "build_opener", build_opener)
    assert feed.updater.open_github(initial, "fixture", binary=True) is response
    assert [request.full_url for request in requests] == [initial, redirected]
    assert [request.get_header("Authorization") for request in requests] == ["Bearer fixture", None]


def test_software_component_requires_catalog_checksum_before_download(feed, tmp_path, monkeypatch):
    repo = feed.updater.DEFAULT_REPOSITORY
    revision = "2026.002"
    expected = "a" * 64
    catalog = {"repo": repo, "channel": f"{repo.lower()}#main", "legacy": False,
               "components": {"software": {"version": revision, "sha256": expected}}}
    published = {"version": revision, "package": {"sha256": "b" * 64}}
    downloads = []

    def release(root, *, tag):
        assert tag == "v" + revision
        return published

    def download(update, folder, progress):
        downloads.append(update)
        return folder / "update.exe"

    monkeypatch.setattr(feed.updater, "check_update", release)
    monkeypatch.setattr(feed.updater, "download_update", download)
    monkeypatch.setattr(feed.tempfile, "mkdtemp", lambda **kwargs: str(tmp_path))
    with pytest.raises(feed.updater.UpdateError, match="package does not match"):
        feed.prepare_components(tmp_path, catalog, {"software"})
    assert downloads == []
    published["package"]["sha256"] = expected
    assert feed.prepare_components(tmp_path, catalog, {"software"})["software"] == (tmp_path / "update.exe", published)


@pytest.mark.parametrize(("installed", "target", "available"), [
    ("2026.12.11.3", "2026.12.11.4", True),
    ("2026.12.11.3", "2026.002", True),
    ("2026.002", "2026.12.11.3", False),
    ("2026.002", "2026.002", False),
    ("2026.002", "2026.003", True),
    ("2026.999", "2027.001", True),
])
def test_release_updater_orders_legacy_and_sequential_versions(feed, tmp_path, monkeypatch, installed, target, available):
    updater = feed.updater
    (tmp_path / "release.json").write_text(json.dumps({"version": installed}))
    package = {"name": f"OMR-Software-Update-{target}-Windows-x64.exe", "size": 20, "sha256": "a" * 64}
    tag = "v" + target
    release = {"tag_name": tag, "assets": [
        {"name": updater.MANIFEST_NAME, "id": 1, "size": 10},
        {**package, "id": 2, "state": "uploaded"},
    ]}
    manifest = {"schema": 1, "product": "OMR Software", "kind": "software-update",
                "architecture": "windows-x64", "version": target, "package": package}

    def request(url, token, *args):
        if url.endswith("/releases/latest") or url.endswith("/releases/tags/" + tag):
            return release
        assert available and url.endswith("/releases/assets/1")
        return manifest

    monkeypatch.setattr(updater, "_json_document", request)
    for selected_tag in (None, tag):
        result = updater.check_update(tmp_path, tag=selected_tag)
        if available:
            assert result["version"] == target
        else:
            assert result is None
