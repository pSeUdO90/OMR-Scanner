import importlib
from pathlib import Path
import sys

import pytest


pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop launcher")


@pytest.fixture
def launcher_modules(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    return tuple(importlib.import_module(name) for name in (
        "desktop_launcher", "component_feed", "component_data", "github_updater",
    ))


def test_launcher_only_applies_selected_data_without_stopping_or_updating_software(launcher_modules, monkeypatch, tmp_path):
    launcher, feed, data, updater = launcher_modules
    active = tmp_path / "data"
    catalog = {"channel": "owner/repo#main"}
    documents = {"layouts": {"version": "2.0", "payload": {"schema": 1, "layouts": []}}}
    calls = []

    def prepare(root, offered, selected, progress):
        assert (root, offered, selected) == (tmp_path, catalog, {"layouts"})
        calls.append("download")
        return {"software": None, "data": documents}

    def apply(root, location, channel, selected_documents):
        assert (root, location, channel, selected_documents) == (tmp_path, active, catalog["channel"], documents)
        calls.append("apply")

    def forbidden(*args):
        pytest.fail("A layout-only update must not stop OMR or launch a software installer.")

    monkeypatch.setattr(feed, "prepare_components", prepare)
    monkeypatch.setattr(data, "apply_components", apply)
    monkeypatch.setattr(updater, "begin_handoff", forbidden)
    monkeypatch.setattr(launcher, "stop", forbidden)
    assert launcher.install_components(tmp_path, active, catalog, {"layouts"}, lambda _: None) == (
        "Layout templates", False, None,
    )
    assert calls == ["download", "apply"]


def test_launcher_reports_data_applied_after_handoff_error_and_cleans_unlaunched_package(
    launcher_modules, monkeypatch, tmp_path,
):
    launcher, feed, data, updater = launcher_modules
    installer = tmp_path / "update.exe"
    calls = []
    monkeypatch.setattr(feed, "prepare_components", lambda *args: {
        "software": (installer, {"version": "2026.12.11.2"}), "data": {"database": {"version": "1.1"}},
    })
    monkeypatch.setattr(data, "apply_components", lambda *args: calls.append("data"))

    def failed_handoff(root, data_folder, exe, update):
        assert exe == installer
        calls.append("software")
        raise OSError("Temporary Windows error")

    monkeypatch.setattr(updater, "begin_handoff", failed_handoff)
    monkeypatch.setattr(updater, "discard_download", lambda file: calls.append(("discard", file)))
    assert launcher.install_components(tmp_path, tmp_path, {"channel": "owner/repo#main"},
                                       {"software", "database"}, lambda _: None) == (
        "Database schema", False, "Temporary Windows error",
    )
    assert calls == ["data", "software", ("discard", installer)]
