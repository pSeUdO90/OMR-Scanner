import json

import pytest
from fastapi.testclient import TestClient

from app import machine_license, main


def test_branding_version_reads_the_running_installation_on_every_request(monkeypatch, tmp_path):
    root = tmp_path / "installed"
    root.mkdir()
    manifest = root / "release.json"
    monkeypatch.setattr(main, "ROOT", root)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "release.json").write_text('{"version":"1999.1.1.1"}', encoding="utf-8")
    client = TestClient(main.app)

    for version in ("2026.12.11.3", "2026.002", "25"):
        manifest.write_text(json.dumps({"version": version, "files": {"private": "hash"}}), encoding="utf-8-sig")
        response = client.get("/api/branding/version")
        assert response.status_code == 200
        assert response.json() == {"version": version}
        assert response.headers["cache-control"] == "no-store"

    assert client.get("/api/health").json() == {"ok": True, "service": "omr-reader"}


@pytest.mark.parametrize("manifest", [None, "{", "[]", "{}", '{"version":42}', '{"version":"dev"}'])
def test_unavailable_version_is_omitted_without_faking_a_release(monkeypatch, tmp_path, manifest):
    monkeypatch.setattr(main, "ROOT", tmp_path)
    if manifest is not None:
        (tmp_path / "release.json").write_text(manifest, encoding="utf-8")

    response = TestClient(main.app).get("/api/branding/version")
    assert response.status_code == 200
    assert response.json() == {"version": None}
    assert response.headers["cache-control"] == "no-store"


def test_branding_version_honors_machine_license(monkeypatch):
    def deny(*args, **kwargs):
        raise machine_license.LicenseError("Unlicensed test machine")

    monkeypatch.setattr(machine_license, "require_licensed_machine", deny)
    assert TestClient(main.app).get("/api/branding/version").status_code == 403
