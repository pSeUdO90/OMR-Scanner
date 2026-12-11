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


def test_launcher_starts_and_stops_the_batch_and_its_server(launcher, monkeypatch, tmp_path):
    from app import machine_license

    address = subprocess.check_output([
        "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
        "$ips = @(Get-NetConnectionProfile | Where-Object NetworkCategory -eq Private | "
        "ForEach-Object { Get-NetIPAddress -InterfaceIndex $_.InterfaceIndex -AddressFamily IPv4 "
        "-AddressState Preferred -ErrorAction SilentlyContinue } | "
        "Where-Object { $_.IPAddress -notmatch '^(169\\.254\\.|127\\.)' }); "
        "if ($ips.Count) { $ips[0].IPAddress }",
    ], text=True, timeout=20).strip()
    if not address:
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
        assert launcher.start(launcher.startup_port(program)) == (f"http://127.0.0.1:{port}/", data)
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
