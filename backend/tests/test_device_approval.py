import base64
import importlib.util
import json
import os
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
import pytest

from app import device_approval as approval, machine_license as license
from app.machine_license import require_licensed_machine  # Capture the real guard before the suite's test stub.
from app.main import app, check_machine_license


_REPO = Path(__file__).resolve().parents[2]
_MAC = "00:11:22:33:44:55"
_OTHER_MAC = "02:22:33:44:55:66"
_DEVICE = "1" * 64
_OWNER = "office+omr@example.test"


def _config_bytes(key, email=_OWNER):
    return approval.config_bytes(email, key.public_key().public_bytes_raw())


def _script(name):
    spec = importlib.util.spec_from_file_location(name, _REPO / "scripts" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def install(tmp_path, monkeypatch):
    program = tmp_path / "Program Files" / "OMR"
    program.mkdir(parents=True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "profile"))
    monkeypatch.setattr(license, "PROGRAM_ROOT", program)
    monkeypatch.setattr(license, "windows_device_id", lambda: _DEVICE)
    monkeypatch.setattr(license, "physical_macs", lambda force=False: frozenset({_MAC}))
    signer = Ed25519PrivateKey.generate()
    raw_config = _config_bytes(signer)
    (program / approval.CONFIG_NAME).write_bytes(raw_config)
    return program, signer, approval.parse_config(raw_config)


def _reply(tmp_path, signer, config, device=_DEVICE, mac=_MAC):
    path = tmp_path / "owner.omrapproval"
    request = approval.make_request(config, device, frozenset({mac}))
    path.write_bytes(approval.sign_request(signer, request))
    return path


def test_email_request_and_offline_reply_round_trip(install, tmp_path, monkeypatch):
    program, signer, config = install
    with pytest.raises(license.LicenseError, match="needs owner approval"):
        require_licensed_machine()

    loaded, request = license.approval_request()
    assert loaded == config
    url = urlsplit(approval.request_mailto(config, request))
    assert url.scheme == "mailto"
    assert unquote(url.path) == _OWNER
    fields = parse_qs(url.query)
    assert set(fields) == {"subject", "body"}
    assert _MAC in fields["body"][0]
    request_line = fields["body"][0].splitlines()[-1]
    reply = tmp_path / "returned.omrapproval"
    reply.write_bytes(approval.sign_request(signer, approval.parse_request(request_line.encode())))

    license.import_approval(reply)
    require_licensed_machine(force=True)
    assert set(program.iterdir()) == {program / approval.CONFIG_NAME}
    installed = approval.approval_path(config)
    assert installed.is_relative_to(tmp_path / "profile")
    assert installed.read_bytes() == reply.read_bytes()

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "different-user"))
    with pytest.raises(license.LicenseError, match="needs owner approval"):
        require_licensed_machine(force=True)


def test_configured_signed_mode_never_uses_legacy_allowlist(install):
    program, _, _ = install
    (program / "MAC.md").write_text(f"- {_MAC}\n", encoding="utf-8")
    with pytest.raises(license.LicenseError, match="needs owner approval"):
        require_licensed_machine()

    (program / approval.CONFIG_NAME).unlink()
    require_licensed_machine()


@pytest.mark.parametrize("config", [
    b"not-json",
    b'{"version":1,"version":1,"owner_email":"office@example.test","public_key":"unused"}',
    b'{"version":2,"owner_email":"office@example.test","public_key":"unused"}',
    b'{"version":1,"owner_email":"office@example.test","public_key":"not-an-ed25519-key"}',
    b'x' * (approval.MAX_FILE_BYTES + 1),
])
def test_malformed_config_does_not_fall_back(install, config):
    program, _, _ = install
    (program / "MAC.md").write_text(f"- {_MAC}\n", encoding="utf-8")
    (program / approval.CONFIG_NAME).write_bytes(config)
    with pytest.raises(license.LicenseError, match="OMR Activation.json is invalid"):
        require_licensed_machine()


def test_config_must_be_a_regular_file(install):
    program, _, _ = install
    path = program / approval.CONFIG_NAME
    path.unlink()
    path.mkdir()
    (program / "MAC.md").write_text(f"- {_MAC}\n", encoding="utf-8")
    with pytest.raises(license.LicenseError, match="must be a regular file"):
        require_licensed_machine()


@pytest.mark.parametrize("email", ["", "office@example.test?bcc=other@example.test",
                                  "office@example.test\r\nBcc: other@example.test", "a@b.test,c@d.test"])
def test_owner_email_cannot_add_mailto_recipients_or_headers(email):
    with pytest.raises(approval.ApprovalError, match="config"):
        _config_bytes(Ed25519PrivateKey.generate(), email)


@pytest.mark.parametrize("device,mac", [("2" * 64, _MAC), (_DEVICE, _OTHER_MAC)])
def test_wrong_windows_installation_or_adapter_is_denied(install, tmp_path, device, mac):
    _, signer, config = install
    other_device = _reply(tmp_path, signer, config, device, mac)
    with pytest.raises(license.LicenseError, match="different Windows device"):
        license.import_approval(other_device)
    destination = approval.approval_path(config)
    assert not destination.exists()
    destination.parent.mkdir(parents=True)
    destination.write_bytes(other_device.read_bytes())
    with pytest.raises(license.LicenseError, match="different Windows device"):
        require_licensed_machine()


def test_foreign_owner_and_modified_approval_cannot_replace_valid_one(install, tmp_path):
    _, signer, config = install
    valid = _reply(tmp_path, signer, config)
    license.import_approval(valid)
    installed = approval.approval_path(config)
    original = installed.read_bytes()

    foreign_key = Ed25519PrivateKey.generate()
    foreign = _reply(tmp_path, foreign_key, approval.parse_config(_config_bytes(foreign_key)))
    with pytest.raises(license.LicenseError, match="different OMR deployment"):
        license.import_approval(foreign)

    altered = json.loads(original)
    altered["approval"]["macs"].append(_OTHER_MAC)
    foreign.write_text(json.dumps(altered), encoding="utf-8")
    with pytest.raises(license.LicenseError, match="signature is invalid"):
        license.import_approval(foreign)
    assert installed.read_bytes() == original
    require_licensed_machine()


def test_runtime_blocks_forgery_and_keeps_login_requirement(install, tmp_path, monkeypatch):
    _, signer, config = install
    monkeypatch.setattr(license, "require_licensed_machine", require_licensed_machine)
    valid = _reply(tmp_path, signer, config)
    license.import_approval(valid)
    check_machine_license()
    client = TestClient(app)
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/exams").status_code == 401

    stored = approval.approval_path(config)
    forged = json.loads(valid.read_bytes())
    forged["signature"] = base64.b64encode(b"\x01" * 64).decode("ascii")
    stored.write_text(json.dumps(forged), encoding="utf-8")
    with pytest.raises(license.LicenseError, match="signature is invalid"):
        check_machine_license()
    for endpoint in ("/api/health", "/api/auth/login", "/api/exams", "/"):
        assert client.get(endpoint).status_code == 403

    stored.unlink()
    assert client.get("/api/health").status_code == 403


def test_failed_import_does_not_remove_existing_approval(install, tmp_path, monkeypatch):
    _, signer, config = install
    valid = _reply(tmp_path, signer, config)
    license.import_approval(valid)
    stored = approval.approval_path(config)
    original = stored.read_bytes()
    new_request = approval.make_request(config, _DEVICE, frozenset({_MAC, _OTHER_MAC}))
    valid.write_bytes(approval.sign_request(signer, new_request))

    def failed_replace(*_):
        raise PermissionError("test")

    with monkeypatch.context() as patch:
        patch.setattr(approval.os, "replace", failed_replace)
        with pytest.raises(license.LicenseError, match="could not save"):
            license.import_approval(valid)
    assert stored.read_bytes() == original
    assert list(stored.parent.iterdir()) == [stored]
    require_licensed_machine()


def test_owner_helper_creates_encrypted_key_and_can_issue_reply(tmp_path, monkeypatch):
    tool = _script("owner_device_approval")
    monkeypatch.setattr(tool.getpass, "getpass", lambda _: "owner-test-passphrase")
    monkeypatch.setattr("builtins.input", lambda _: "approve")
    key_path = tmp_path / "private.pem"
    config_path = tmp_path / approval.CONFIG_NAME
    key_args = ["--private-key", str(key_path)]
    args = key_args + ["--config", str(config_path), "--owner-email", _OWNER]
    assert tool.main(["init", *args]) == 0
    with pytest.raises(TypeError):
        serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    with pytest.raises(SystemExit) as exc:
        tool.main(["init", *args])
    assert exc.value.code == 1
    with pytest.raises(ValueError, match="outside"):
        tool._key_path(_REPO / "private.pem")

    config = approval.parse_config(config_path.read_bytes())
    request = approval.make_request(config, _DEVICE, frozenset({_MAC}))
    request_path = tmp_path / "request.json"
    request_path.write_text(approval.request_body(request).splitlines()[-1], encoding="utf-8")
    issued = tmp_path / "issued.omrapproval"
    assert tool.main(["issue", *key_args, "--request", str(request_path), "--out", str(issued)]) == 0
    approval.verify_approval(config, issued.read_bytes(), _DEVICE, frozenset({_MAC}))


@pytest.mark.skipif(os.name != "nt", reason="The OMR desktop launcher is Windows-only")
def test_signed_launcher_uses_per_user_control_files(install, tmp_path):
    program, _, _ = install
    launcher = _script("desktop_launcher")
    local = launcher.control_directory(program)
    assert local.is_relative_to(tmp_path / "profile") and local.is_dir()
    assert set(program.iterdir()) == {program / approval.CONFIG_NAME}

    (program / approval.CONFIG_NAME).unlink()
    assert launcher.control_directory(program) == program
