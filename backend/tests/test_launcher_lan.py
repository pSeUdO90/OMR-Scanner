import http.client
import importlib
from pathlib import Path
import shutil
import socket
import subprocess
import sys

import pytest


pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop launcher")
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def launcher(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("desktop_launcher")


def test_local_and_lan_startup_use_the_same_configured_port(launcher, tmp_path):
    root = tmp_path
    env = {}
    interpreter = root / "runtime" / "python.exe"
    (root / "OMR Port.txt").write_text("5176\n", encoding="utf-8-sig")
    assert launcher.startup_port(root) == 5176
    assert "127.0.0.1" in launcher.server_command(root, interpreter, 5176, env)
    assert env == {}

    (root / "Start OMR LAN.bat").touch()
    assert launcher.startup_port(root) == 5176
    command = launcher.server_command(root, interpreter, 5176, env)
    assert command[1:] == ["/d", "/c", "call", "Start OMR LAN.bat", "--managed"]
    assert env == {"OMR_LAN_PYTHON": str(interpreter), "OMR_LAN_PORT": "5176"}


def test_missing_port_uses_the_existing_default(launcher, tmp_path):
    (tmp_path / "Start OMR LAN.bat").touch()
    assert launcher.startup_port(tmp_path) == 5175


@pytest.mark.parametrize("value", ["", "0", "65536", "5_175", "5175\n5176"])
def test_invalid_port_is_not_silently_replaced(launcher, tmp_path, value):
    (tmp_path / "OMR Port.txt").write_text(value, encoding="utf-8")
    with pytest.raises(ValueError, match="OMR Port.txt"):
        launcher.startup_port(tmp_path)


def test_lan_addresses_ignore_unusable_and_duplicate_entries(launcher, monkeypatch):
    def network_query(args, **kwargs):
        assert "NetworkCategory -eq Private" in args[-1]
        assert "-AddressState Preferred" in args[-1]
        assert kwargs["timeout"] == 5
        return subprocess.CompletedProcess(args, 0, stdout=(
            "192.168.10.5\r\n127.0.0.1\r\n192.168.2.18\r\n169.254.1.2\r\n"
            "192.168.10.5\r\n::1\r\n0.0.0.0\r\n224.0.0.1\r\nnot an address\r\n"
        ))

    monkeypatch.setattr(launcher.subprocess, "run", network_query)
    assert launcher.lan_ipv4_addresses() == ("192.168.2.18", "192.168.10.5")


def test_failed_address_lookup_keeps_the_local_launcher_available(launcher, monkeypatch, tmp_path):
    def timed_out(args, **kwargs):
        raise subprocess.TimeoutExpired(args, kwargs["timeout"])

    monkeypatch.setattr(launcher.subprocess, "run", timed_out)
    assert launcher.lan_ipv4_addresses() == ()
    detail = launcher.server_details("http://127.0.0.1:5175/", tmp_path, True, ())
    assert "No LAN IPv4 address detected" in detail
    assert detail.startswith("http://127.0.0.1:5175/")


def test_local_only_server_does_not_query_or_show_lan_addresses(launcher, monkeypatch, tmp_path):
    url = "http://127.0.0.1:5175/"
    monkeypatch.setattr(launcher, "start", lambda port: (url, tmp_path))
    monkeypatch.setattr(launcher, "state", lambda: {"lan": False})
    monkeypatch.setattr(launcher, "lan_ipv4_addresses", lambda: pytest.fail("No network lookup in local-only mode"))
    assert launcher.start_for_window(5175) == (url, tmp_path, False, ())
    assert "Other PCs" not in launcher.server_details(url, tmp_path, False)


def test_lan_links_use_the_running_server_port(launcher, monkeypatch, tmp_path):
    url = "http://127.0.0.1:5176/"
    addresses = ("192.168.2.18", "192.168.10.5")
    monkeypatch.setattr(launcher, "start", lambda port: (url, tmp_path))
    monkeypatch.setattr(launcher, "state", lambda: {"lan": True})
    monkeypatch.setattr(launcher, "lan_ipv4_addresses", lambda: addresses)
    result = launcher.start_for_window(5175)
    assert result == (url, tmp_path, True, addresses)
    assert launcher.server_details(*result).splitlines()[-1] == (
        "Other PCs: http://192.168.2.18:5176/, http://192.168.10.5:5176/"
    )


def test_launcher_starts_and_stops_the_batch_and_its_server(launcher, monkeypatch, tmp_path):
    from app import machine_license

    addresses = launcher.lan_ipv4_addresses()
    if not addresses:
        pytest.skip("No active Private network to test LAN startup")
    try:
        subprocess.run([sys.executable, "-I", "-B", "-c", "import uvicorn"],
                       check=True, capture_output=True, timeout=10)
    except subprocess.CalledProcessError:
        pytest.skip("Test interpreter needs Uvicorn available in isolated mode")

    program = tmp_path / "OMR program"
    backend = program / "backend" / "app"
    backend.mkdir(parents=True)
    (backend / "main.py").write_text(
        "async def app(scope, receive, send):\n"
        "    if scope['type'] == 'lifespan':\n"
        "        return\n"
        "    await send({'type':'http.response.start', 'status':200, 'headers':[]})\n"
        "    await send({'type':'http.response.body', 'body':b'{\"service\":\"omr-reader\"}'})\n",
        encoding="utf-8",
    )
    shutil.copyfile(ROOT / "Start OMR LAN.bat", program / "Start OMR LAN.bat")
    data = tmp_path / "existing data"
    (data / "database").mkdir(parents=True)
    (data / "database" / "omr.db").touch()
    (program / "OMR Data Path.txt").write_text(str(data), encoding="utf-8")
    monkeypatch.setattr(launcher, "ROOT", program)
    monkeypatch.setattr(launcher, "STATE", program / "OMR Running.json")
    monkeypatch.setattr(machine_license, "require_licensed_machine", lambda *_args, **_kwargs: None)
    with socket.socket() as available:
        available.bind(("0.0.0.0", 0))
        port = available.getsockname()[1]
    (program / "OMR Port.txt").write_text(f"{port}\n", encoding="utf-8")
    assert launcher.startup_port(program) == port
    try:
        result = launcher.start_for_window(launcher.startup_port(program))
        assert result[:3] == (f"http://127.0.0.1:{port}/", data, True)
        address = addresses[0]
        assert f"http://{address}:{port}/" in launcher.server_details(*result)
        conn = http.client.HTTPConnection(address, port, timeout=5)
        try:
            conn.request("GET", "/api/health")
            assert conn.getresponse().status == 200
        finally:
            conn.close()
    finally:
        launcher.stop()
    assert not launcher.STATE.exists()
    with pytest.raises(OSError), socket.create_connection(("127.0.0.1", port), timeout=0.5):
        pass


def test_configured_lan_without_private_address_starts_local_only(launcher, monkeypatch, tmp_path):
    (tmp_path / "Start OMR LAN.bat").touch()
    monkeypatch.setattr(launcher, "lan_ipv4_addresses", lambda: ())
    shared = launcher.startup_lan_mode(tmp_path)
    assert shared is False
    env = {}
    command = launcher.server_command(tmp_path, tmp_path / "python.exe", 5180, env, shared=shared)
    assert "127.0.0.1" in command and "0.0.0.0" not in command
    assert env == {} and (tmp_path / "Start OMR LAN.bat").exists()


def test_configured_lan_still_uses_available_private_network(launcher, monkeypatch, tmp_path):
    (tmp_path / "Start OMR LAN.bat").touch()
    monkeypatch.setattr(launcher, "lan_ipv4_addresses", lambda: ("192.168.1.2",))
    assert launcher.startup_lan_mode(tmp_path) is True


def test_local_startup_never_queries_private_network(launcher, monkeypatch, tmp_path):
    monkeypatch.setattr(launcher, "lan_ipv4_addresses", lambda: pytest.fail("Unexpected network query"))
    assert launcher.startup_lan_mode(tmp_path) is False
