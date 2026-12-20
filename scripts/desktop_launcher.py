"""Small Windows controller for the bundled local OMR server."""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import queue
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "OMR Running.json"
LAN_STARTER = "Start OMR LAN.bat"
COMPONENT_LABELS = {
    "software": "Software",
    "database": "Database schema",
    "layouts": "Layout templates",
}
kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel.OpenProcess.restype = wintypes.HANDLE
kernel.CloseHandle.argtypes = [wintypes.HANDLE]
kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]


def control_directory(root):
    """Signed installs may keep their trusted program folder read-only."""
    from app.device_approval import CONFIG_NAME, local_app_data

    try:
        (root / CONFIG_NAME).lstat()
    except FileNotFoundError:
        return root
    except OSError:
        # A configured file that cannot be read is reported by the license check.
        pass
    identity = hashlib.sha256(str(root.resolve()).casefold().encode("utf-8")).hexdigest()
    directory = local_app_data() / "launcher" / identity
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def creation(pid):
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return None
    try:
        exit_code = wintypes.DWORD()
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(exit_code)) or exit_code.value != 259:
            return None
        fields = [wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(handle, *(ctypes.byref(f) for f in fields)):
            return None
        return (fields[0].dwHighDateTime << 32) | fields[0].dwLowDateTime
    finally:
        kernel.CloseHandle(handle)


def state():
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
        return data if creation(data["pid"]) == data["created"] else None
    except (OSError, ValueError, KeyError):
        return None


def stop():
    saved = state()
    if saved:
        handle = kernel.OpenProcess(0x1001, False, saved["pid"])
        if handle:
            try:
                fields = [wintypes.FILETIME() for _ in range(4)]
                kernel.GetProcessTimes(handle, *(ctypes.byref(f) for f in fields))
                token = (fields[0].dwHighDateTime << 32) | fields[0].dwLowDateTime
                if token == saved["created"]:
                    # A Windows virtualenv executable may redirect to another Python
                    # process. Stop that verified server's descendants as well.
                    result = subprocess.run(["taskkill.exe", "/PID", str(saved["pid"]), "/T", "/F"],
                                            capture_output=True, creationflags=0x08000000)
                    if result.returncode and creation(saved["pid"]) == saved["created"]:
                        raise RuntimeError("OMR could not stop its server. Finish current work and close OMR before updating.")
            finally:
                kernel.CloseHandle(handle)
        for _ in range(40):
            if creation(saved["pid"]) != saved["created"]:
                break
            time.sleep(.1)
        else:
            raise RuntimeError("OMR's server is still running. Try stopping it again before closing.")
    STATE.unlink(missing_ok=True)


def configured_data_root(root):
    pointer = root / "OMR Data Path.txt"
    if not pointer.is_file():
        raise ValueError("Set the OMR data folder in OMR Data Path.txt or run Setup OMR first.")
    lines = [s.strip().strip('"') for s in pointer.read_text(encoding="utf-8-sig").splitlines() if s.strip()]
    if len(lines) != 1 or not lines[0]:
        raise ValueError("OMR Data Path.txt must contain exactly one data folder path")
    data = Path(lines[0])
    data = (root / data).resolve() if not data.is_absolute() else data.resolve()
    if not (data / "database/omr.db").is_file():
        raise ValueError("Database not found at " + str(data) + ". Check OMR Data Path.txt. No replacement database was created.")
    return data


def lan_enabled(root):
    return (root / LAN_STARTER).is_file()


def lan_ipv4_addresses():
    """List usable addresses on the same Windows Private networks as the LAN batch."""
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    command = (
        "Get-NetConnectionProfile | Where-Object NetworkCategory -eq Private | "
        "ForEach-Object { Get-NetIPAddress -InterfaceIndex $_.InterfaceIndex -AddressFamily IPv4 "
        "-AddressState Preferred -ErrorAction SilentlyContinue } | Select-Object -ExpandProperty IPAddress"
    )
    try:
        result = subprocess.run(
            [str(powershell), "-NoProfile", "-NonInteractive", "-Command", command],
            check=True, capture_output=True, encoding="ascii", errors="replace", timeout=5,
            creationflags=0x08000000,
        )
    except (OSError, subprocess.SubprocessError):
        return ()
    addresses = set()
    for line in result.stdout.splitlines():
        try:
            address = ipaddress.IPv4Address(line.strip())
        except ValueError:
            continue
        if not (address.is_loopback or address.is_link_local or address.is_unspecified
                or address.is_multicast or address.is_reserved):
            addresses.add(address)
    return tuple(str(address) for address in sorted(addresses))


def server_details(url, data, shared, addresses=()):
    detail = f"{url}\nData folder: {data}"
    if shared:
        port = urllib.parse.urlsplit(url).port
        if addresses and port is not None:
            urls = ", ".join(f"http://{address}:{port}/" for address in addresses)
            detail += "\nOther PCs: " + urls
        else:
            detail += "\nOther PCs: No LAN IPv4 address detected on a Windows Private network."
    return detail


def startup_port(root):
    port_file = root / "OMR Port.txt"
    try:
        value = port_file.read_text(encoding="utf-8-sig").strip()
    except FileNotFoundError:
        return 5175
    digits = value.lstrip("0")
    if not 1 <= len(digits) <= 5 or not digits.isascii() or not digits.isdecimal():
        raise ValueError("OMR Port.txt must contain a port from 1 to 65535.")
    port = int(digits)
    if port > 65535:
        raise ValueError("OMR Port.txt must contain a port from 1 to 65535.")
    return port


def server_command(root, interpreter, port, env, *, shared=None):
    if shared is None:
        shared = lan_enabled(root)
    if shared:
        env.update(OMR_LAN_PYTHON=str(interpreter), OMR_LAN_PORT=str(port))
        cmd = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "cmd.exe"
        # CALL lets cmd accept the quoted, fixed batch name after /c.
        return [str(cmd), "/d", "/c", "call", LAN_STARTER, "--managed"]
    return [str(interpreter), "-I", "-B", "-m", "uvicorn", "app.main:app",
            "--app-dir", str(root / "backend"), "--host", "127.0.0.1",
            "--port", str(port), "--no-access-log"]


def startup_lan_mode(root):
    """Keep OMR usable locally when a configured LAN has no Private address.

    Never change the Windows profile or expose the app on a Public interface.
    A later restart can use LAN hosting when a Private connection is available.
    """
    return lan_enabled(root) and bool(lan_ipv4_addresses())


def start(port):
    from app.machine_license import require_licensed_machine
    require_licensed_machine(ROOT, force=True)
    saved = state()
    if saved:
        return saved["url"], Path(saved["data"])
    data = configured_data_root(ROOT)
    shared = startup_lan_mode(ROOT)
    with socket.socket() as test:
        try:
            test.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            test.bind(("0.0.0.0" if shared else "127.0.0.1", port))
        except OSError:
            raise ValueError(f"Port {port} is in use. Close the other OMR server before starting this copy.") from None
    sys.path.insert(0, str(ROOT / "scripts"))
    from configure_data import relocate_on_start
    relocate_on_start(data)
    env = os.environ.copy()
    for key in ("OMR_DATA_DIR", "OMR_UPLOAD_DIR", "PYTHONHOME", "PYTHONPATH", "OMR_ADMIN_PASSWORD"):
        env.pop(key, None)
    env.update(ACADEMIC_SUITE="1", ACADEMIC_DESKTOP="1", OMR_STORAGE_ROOT=str(data), PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    log = data / "logs/main-omr.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    # Explicit app-dir makes this independent of cwd and machine Python settings.
    with log.open("ab") as output:
        interpreter = ROOT / "runtime/python.exe"
        if not interpreter.exists():
            interpreter = Path(sys.executable).with_name("python.exe")
        child = subprocess.Popen(server_command(ROOT, interpreter, port, env, shared=shared), cwd=ROOT, env=env,
                                 stdout=output, stderr=output, creationflags=0x08000000)
    url = f"http://127.0.0.1:{port}/"
    STATE.write_text(json.dumps({"pid": child.pid, "created": creation(child.pid), "url": url,
                                 "data": str(data), "lan": shared}), encoding="utf-8")
    for _ in range(300):
        if child.poll() is not None:
            STATE.unlink(missing_ok=True)
            raise RuntimeError("OMR could not start. Read " + str(log))
        try:
            with urllib.request.urlopen(url + "api/health", timeout=.5) as response:
                if json.load(response).get("service") == "omr-reader":
                    return url, data
        except (OSError, ValueError):
            time.sleep(.1)
    stop()
    raise RuntimeError("OMR startup timed out. Read " + str(log))


def start_for_window(port):
    url, data = start(port)
    # Older saved states have no LAN flag. New states report how the process
    # was started, even if the LAN batch is added or removed while it runs.
    shared = (state() or {}).get("lan", lan_enabled(ROOT))
    return url, data, shared, lan_ipv4_addresses() if shared else ()


def apply_app_icon(window):
    """Use the same app identity for the launcher and its child dialogs."""
    import tkinter as tk
    assets = ROOT / "assets"
    try:
        window.iconbitmap(default=str(assets / "app-icon.ico"))
    except (tk.TclError, OSError):
        # Older copied installations can still start before icons are installed.
        pass
    try:
        window._omr_icon = tk.PhotoImage(master=window, file=str(assets / "app-icon.png"))
        window.iconphoto(True, window._omr_icon)
    except (tk.TclError, OSError):
        pass


def catalog_summary(catalog):
    """CLI output includes only public-facing metadata, never download descriptors."""
    catalog = catalog or {}
    available = catalog.get("components") or {}
    return {
        "channel": catalog.get("channel"),
        "legacy": bool(catalog.get("legacy")),
        "components": {
            key: {"version": available[key]["version"], "notes": available[key].get("notes", "")}
            for key in COMPONENT_LABELS if key in available
        },
    }


def install_components(root, data, catalog, selected, progress):
    """Prepare every selection before making changes; stage the handoff before stopping OMR."""
    from component_data import apply_components
    from component_feed import prepare_components
    from github_updater import begin_handoff, discard_download

    prepared = prepare_components(root, catalog, selected, progress)
    software = prepared["software"]
    documents = prepared["data"]
    handed_off = False
    try:
        if (software is not None) != ("software" in selected) or set(documents) != selected - {"software"}:
            raise ValueError("The prepared updates did not match your selection. Nothing was installed.")
        applied = ", ".join(label for key, label in COMPONENT_LABELS.items() if key in documents)
        if documents:
            progress("Backing up OMR data and applying the selected data updates…")
            apply_components(root, data, catalog["channel"], documents)
        if software is not None:
            progress("Preparing the software installer and restart…")
            try:
                installer, update = software
                begin_handoff(root, data, installer, update)
            except Exception as error:
                return applied, False, str(error) or type(error).__name__
            handed_off = True
        return applied, handed_off, None
    finally:
        if software is not None and not handed_off:
            discard_download(software[0])


def main():
    global STATE
    p = argparse.ArgumentParser()
    p.add_argument("--stop", action="store_true")
    p.add_argument("--headless", action="store_true")
    p.add_argument("--port", type=int)
    p.add_argument("--check-updates", action="store_true")
    p.add_argument("--no-browser", action="store_true")
    args = p.parse_args()
    sys.path.insert(0, str(ROOT / "scripts"))
    sys.path.insert(0, str(ROOT / "backend"))
    if args.check_updates:
        from github_updater import current_version
        from component_feed import check_components

        try:
            installed = current_version(ROOT)
            catalog = check_components(ROOT, configured_data_root(ROOT))
            print(json.dumps({"installed": installed, "catalog": catalog_summary(catalog)}))
        except (OSError, ValueError, RuntimeError) as error:
            raise SystemExit(str(error)) from None
        return
    try:
        runtime = control_directory(ROOT)
    except (OSError, ValueError) as error:
        if args.headless or args.stop:
            raise SystemExit(str(error)) from None
        ctypes.windll.user32.MessageBoxW(None, str(error), "OMR", 0x10)
        return
    STATE = runtime / STATE.name
    if args.stop:
        stop()
        return
    try:
        args.port = startup_port(ROOT) if args.port is None else args.port
        if not 1 <= args.port <= 65535:
            raise ValueError("The OMR port must be from 1 to 65535.")
    except (OSError, ValueError) as error:
        if args.headless:
            raise SystemExit(str(error)) from None
        ctypes.windll.user32.MessageBoxW(None, str(error), "OMR", 0x10)
        return
    import msvcrt
    lock = (runtime / ".launcher.lock").open("a+b")
    lock.seek(0)
    if lock.read(1) == b"":
        lock.write(b"0")
        lock.flush()
    lock.seek(0)
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        saved = state()
        if saved and not args.headless:
            webbrowser.open(saved["url"])
        return
    if args.headless:
        url, data = start(args.port)
        print(json.dumps({"url": url, "data": str(data)}))
        return  # Child remains available; --stop validates its PID and creation time.
    run_window(args.port, args.no_browser)


def launcher_theme(window, ttk):
    background, panel, ink, muted = "#eef3fa", "#ffffff", "#172b45", "#43566f"
    accent, accent_hover, focus = "#1752b4", "#123e89", "#102f65"
    window.configure(background=background)
    style = ttk.Style(window)
    # Clam lets the launcher keep a readable light palette on Windows.
    style.theme_use("clam")
    style.configure(".", font=("Segoe UI", 10), background=background, foreground=ink)
    style.configure("Panel.TFrame", background=panel)
    style.configure("TLabel", background=background, foreground=ink)
    style.configure("Title.TLabel", font=("Segoe UI Semibold", 23))
    style.configure("Badge.TLabel", background="#dce8fb", foreground=focus, padding=(9, 4))
    style.configure("Panel.TLabel", background=panel)
    style.configure("Heading.TLabel", background=panel, font=("Segoe UI Semibold", 13))
    style.configure("Detail.TLabel", background=panel, foreground=muted)
    style.configure("Hint.TLabel", foreground=muted)
    style.configure("TButton", padding=(11, 8), background=panel, bordercolor="#9dafc8",
                    lightcolor=panel, darkcolor=panel, focuscolor=focus)
    style.map("TButton", background=[("disabled", "#e7edf5"), ("pressed", "#dce8fb"), ("active", "#eaf1fc")],
              foreground=[("disabled", "#576980")])
    style.configure("Primary.TButton", font=("Segoe UI Semibold", 10), background=accent, foreground=panel,
                    bordercolor=accent, lightcolor=accent, darkcolor=accent, focuscolor=panel)
    style.map("Primary.TButton", background=[("disabled", "#e7edf5"), ("pressed", focus), ("active", accent_hover)],
              foreground=[("disabled", "#576980")], focuscolor=[("disabled", focus)])
    style.configure("TCheckbutton", background=panel, focuscolor=focus, padding=(5, 6))
    style.map("TCheckbutton", background=[("active", "#eaf1fc")])
    style.configure("TEntry", padding=(6, 5))
    style.configure("Horizontal.TProgressbar", background=accent, troughcolor="#dce8fb",
                    bordercolor="#dce8fb", lightcolor=accent, darkcolor=accent)


def run_window(port, no_browser):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from app.device_approval import request_body, request_mailto
    from app.machine_license import LicenseError, activation_config, approval_request, import_approval, local_help
    from component_feed import check_components
    from github_updater import (APP_NAME, DEFAULT_BRANCH, DEFAULT_REPOSITORY, branch, current_version,
                                read_token, repository, save_settings, save_token, settings)

    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GyanaVikash.OMRApp")
    except (AttributeError, OSError):
        pass
    window = tk.Tk()
    apply_app_icon(window)
    window.title(APP_NAME)
    launcher_theme(window, ttk)

    def button(parent, text, command, primary=False):
        widget = ttk.Button(parent, text=text, command=command, takefocus=True,
                            style="Primary.TButton" if primary else "TButton")

        def invoke(_):
            widget.invoke()
            return "break"

        widget.bind("<Return>", invoke)
        return widget

    def modal(title):
        dialog = tk.Toplevel(window)
        dialog.withdraw()
        dialog.title(f"{title} - {APP_NAME}")
        dialog.transient(window)
        previous_focus = window.focus_get()

        def close():
            dialog.destroy()
            if previous_focus is not None:
                previous_focus.focus_set()

        dialog.protocol("WM_DELETE_WINDOW", close)
        dialog.bind("<Escape>", lambda _: close())
        dialog.configure(background=window.cget("background"))
        return dialog, close

    def present(dialog, first):
        dialog.update_idletasks()
        width, height = dialog.winfo_reqwidth(), dialog.winfo_reqheight()
        x = window.winfo_rootx() + (window.winfo_width() - width) // 2
        y = window.winfo_rooty() + (window.winfo_height() - height) // 2
        x = max(0, min(x, dialog.winfo_screenwidth() - width))
        y = max(0, min(y, dialog.winfo_screenheight() - height - 50))
        dialog.geometry(f"+{x}+{y}")
        dialog.minsize(width, height)
        dialog.deiconify()
        dialog.grab_set()
        first.focus_set()

    body = ttk.Frame(window, padding=(24, 20))
    body.pack(fill="both", expand=True)
    header = ttk.Frame(body)
    header.pack(fill="x", pady=(0, 17))
    try:
        logo = tk.PhotoImage(master=window, file=str(ROOT / "assets/app-icon-192.png")).subsample(4, 4)
        ttk.Label(header, image=logo).pack(side="left", padx=(0, 12))
    except (tk.TclError, OSError):
        ttk.Label(header, text="OMR", style="Badge.TLabel").pack(side="left", padx=(0, 12))
    title = ttk.Frame(header)
    title.pack(side="left")
    ttk.Label(title, text="GV OMR App", style="Title.TLabel").pack(anchor="w")
    ttk.Label(title, text="Desktop launcher  ·  Designed by SID", style="Hint.TLabel").pack(anchor="w")
    ttk.Label(header, text="Version " + current_version(ROOT), style="Badge.TLabel").pack(side="right")

    server_card = ttk.Frame(body, style="Panel.TFrame", padding=(15, 12))
    server_card.pack(fill="x")
    server_title = tk.StringVar(value="Starting OMR…")
    server_detail = tk.StringVar(value="Preparing the local service.")
    ttk.Label(server_card, textvariable=server_title, style="Heading.TLabel").pack(anchor="w")
    ttk.Label(server_card, textvariable=server_detail, style="Detail.TLabel", justify="left",
              wraplength=570).pack(anchor="w", pady=(4, 0))
    approval_controls = ttk.Frame(server_card, style="Panel.TFrame")

    controls = ttk.Frame(body)
    controls.pack(fill="x", pady=12)
    update_card = ttk.Frame(body, style="Panel.TFrame", padding=(15, 12))
    update_card.pack(fill="x")
    ttk.Label(update_card, text="Updates", style="Heading.TLabel").pack(anchor="w")
    update_status = tk.StringVar(value="Check for optional updates once OMR is running.")
    ttk.Label(update_card, textvariable=update_status, style="Detail.TLabel", justify="left",
              wraplength=570).pack(anchor="w", pady=(4, 0))
    progress_bar = ttk.Progressbar(update_card, mode="indeterminate", takefocus=False)
    footer = ttk.Frame(body)
    footer.pack(fill="x", pady=(14, 0))
    ttk.Label(footer, text="Closing this launcher stops the local service.",
              style="Hint.TLabel").pack(side="left")

    url = ""
    data = None
    phase = None
    handoff_pending = False
    applied_labels = ""
    events = queue.Queue()

    def request_approval(copy=False):
        try:
            config, request = approval_request(ROOT)
            if not copy:
                try:
                    os.startfile(request_mailto(config, request))
                    return
                except OSError:
                    pass
            window.clipboard_clear()
            window.clipboard_append("To: " + config.owner_email + "\nSubject: OMR device approval request\n\n"
                                    + request_body(request))
            messagebox.showinfo("OMR Device Approval", "Request copied. Use your email app or webmail to send it to "
                                + config.owner_email + ". OMR did not send any email.", parent=window)
        except LicenseError as error:
            messagebox.showerror("OMR Device Approval", str(error), parent=window)

    def choose_approval():
        path = filedialog.askopenfilename(parent=window, title="Open the owner's signed OMR approval",
                                          filetypes=[("OMR approval files", "*.omrapproval"), ("All files", "*.*")])
        if path:
            try:
                import_approval(path, ROOT)
            except LicenseError as error:
                messagebox.showerror("OMR Device Approval", str(error), parent=window)
            else:
                boot()

    def configure_updates():
        if phase is not None or handoff_pending:
            return
        try:
            saved = settings(ROOT)
        except (OSError, ValueError) as error:
            messagebox.showerror("Update Settings", "Could not read the saved channel. Enter it again.\n\n"
                                 + str(error), parent=window)
            saved = {}

        dialog, close = modal("Update Settings")
        form = ttk.Frame(dialog, padding=20)
        form.pack(fill="both", expand=True)
        ttk.Label(form, text="Update Settings", style="Title.TLabel").pack(anchor="w")
        ttk.Label(form, text="Choose the private GitHub repository and branch for this installation.",
                  style="Hint.TLabel", wraplength=510).pack(anchor="w", pady=(2, 10))

        def field(label, value="", **options):
            ttk.Label(form, text=label).pack(anchor="w", pady=(8, 3))
            entry = ttk.Entry(form, width=57, **options)
            entry.pack(fill="x")
            entry.insert(0, value)
            return entry

        repo_entry = field("Repository (owner/repository)", saved.get("repository", DEFAULT_REPOSITORY))
        branch_entry = field("Branch", saved.get("branch", DEFAULT_BRANCH))
        token_entry = field("GitHub read-access token (required on first setup)", show="•")
        ttk.Label(form, text="On GitHub, select only the repository above and grant Contents: Read-only. "
                  "Generate a token and paste it here. Leave this field blank to keep an existing token "
                  "for this repository. Windows stores it encrypted under your account.",
                  wraplength=510, justify="left", style="Hint.TLabel").pack(anchor="w", pady=(10, 7))
        button(form, "Open GitHub Token Page", lambda: webbrowser.open(
            "https://github.com/settings/personal-access-tokens/new")).pack(anchor="w")

        def save():
            try:
                repo = repository(repo_entry.get().strip())
                ref = branch(branch_entry.get().strip())
                token = token_entry.get().strip()
                if token:
                    save_token(repo, token)
                elif not read_token(repo):
                    raise ValueError("This repository needs a GitHub read-access token. Use Open GitHub Token Page to create one.")
                save_settings(ROOT, repo, ref)
            except (OSError, ValueError) as error:
                messagebox.showerror("Update Settings", str(error), parent=dialog)
                return
            token_entry.delete(0, "end")
            update_status.set("Update settings saved. Select Check for Updates when OMR is running.")
            close()

        actions = ttk.Frame(form)
        actions.pack(fill="x", pady=(16, 0))
        button(actions, "Cancel", close).pack(side="left")
        button(actions, "Save Settings", save, primary=True).pack(side="right")
        present(dialog, repo_entry)

    def update_controls():
        open_button.configure(state="normal" if not handoff_pending and (phase is None or phase == "check") else "disabled")
        update_button.configure(state="normal" if phase is None and data is not None and not handoff_pending else "disabled")
        settings_button.configure(state="normal" if phase is None and not handoff_pending else "disabled")
        stop_button.configure(state="normal" if phase is None else "disabled")

    def work(operation, task):
        nonlocal phase
        phase = operation
        update_controls()
        if operation in {"check", "install"}:
            progress_bar.pack(fill="x", pady=(9, 0))
            progress_bar.start(15)

        def run():
            try:
                events.put(("done", operation, task()))
            except Exception as error:
                events.put(("error", operation, error))

        threading.Thread(target=run, daemon=True).start()

    def boot():
        if phase is not None or handoff_pending:
            return
        approval_controls.pack_forget()
        server_title.set("Starting OMR…")
        server_detail.set("Preparing the local service.")
        work("boot", lambda: start_for_window(port))

    def open_omr():
        if url and state():
            try:
                webbrowser.open(url)
            except (OSError, webbrowser.Error) as error:
                messagebox.showerror("Open OMR", str(error), parent=window)
        else:
            boot()

    def check():
        if phase is not None or data is None or handoff_pending:
            return
        try:
            has_token = bool(read_token(settings(ROOT)["repository"]))
        except (OSError, ValueError) as error:
            messagebox.showerror("Update Settings", str(error), parent=window)
            has_token = False
        if not has_token:
            configure_updates()
            return
        update_status.set("Checking your configured update channel…")
        target = data
        work("check", lambda: check_components(ROOT, target))

    def choose_components(catalog):
        offered = catalog_summary(catalog)
        available = offered["components"]
        if not available:
            update_status.set("No newer legacy Software release was found." if offered["legacy"]
                              else "No newer components are available on this channel.")
            return
        update_status.set("Updates found. Select the components you want to install.")
        dialog, close = modal("Choose Updates")
        form = ttk.Frame(dialog, padding=20)
        form.pack(fill="both", expand=True)
        ttk.Label(form, text="Choose Updates", style="Title.TLabel").pack(anchor="w")
        ttk.Label(form, text="Channel: " + str(offered["channel"]), style="Hint.TLabel",
                  wraplength=530).pack(anchor="w")
        help_text = ("Legacy GitHub release fallback. Only Software is available from this source."
                     if offered["legacy"] else "Choose the published components you want to install.")
        ttk.Label(form, text=help_text, style="Hint.TLabel", wraplength=530).pack(anchor="w", pady=(5, 0))
        ttk.Label(form, text="Use Tab to move, Space to select, and Esc to cancel.",
                  style="Hint.TLabel").pack(anchor="w", pady=(2, 12))
        choices = ttk.Frame(form, style="Panel.TFrame", padding=(10, 4))
        choices.pack(fill="x")
        selected = {}

        def component_title(key):
            return f"{COMPONENT_LABELS[key]}  ·  Version {available[key]['version']}"

        def selection_changed():
            install_button.configure(state="normal" if any(item.get() for item in selected.values()) else "disabled")

        first = None
        for key in available:
            item = selected[key] = tk.BooleanVar(master=dialog, value=False)
            choice = ttk.Checkbutton(choices, text=component_title(key), variable=item, takefocus=True,
                                     command=selection_changed)
            choice.pack(fill="x", anchor="w")
            if first is None:
                first = choice

        ttk.Label(form, text="What’s new in this version", style="Hint.TLabel").pack(anchor="w", pady=(10, 4))
        notes_frame = ttk.Frame(form, style="Panel.TFrame")
        notes_frame.pack(fill="both", expand=True)
        notes = tk.Text(notes_frame, height=8, width=56, wrap="word", borderwidth=0, padx=8, pady=6,
                        font=("Segoe UI", 10), foreground="#172b45", background="#ffffff", takefocus=True,
                        highlightthickness=1, highlightbackground="#9dafc8", highlightcolor="#102f65")
        scroll = ttk.Scrollbar(notes_frame, orient="vertical", command=notes.yview, takefocus=False)
        notes.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        notes.pack(side="left", fill="both", expand=True)
        notes.tag_configure("component", font=("Segoe UI Semibold", 10))
        for index, key in enumerate(available):
            if index:
                notes.insert("end", "\n\n")
            notes.insert("end", component_title(key) + "\n", "component")
            minimum = catalog["components"][key].get("minimum_software")
            if minimum:
                notes.insert("end", f"Requires Software {minimum} or newer.\n")
            notes.insert("end", available[key]["notes"] or "No release notes were provided.")
        notes.configure(state="disabled")

        def scroll_notes(amount, unit):
            notes.yview_scroll(amount, unit)
            return "break"

        def move_focus(widget):
            widget.focus_set()
            return "break"

        notes.bind("<Tab>", lambda _: move_focus(notes.tk_focusNext()))
        notes.bind("<Shift-Tab>", lambda _: move_focus(notes.tk_focusPrev()))
        for key, amount, unit in (("Up", -1, "units"), ("Down", 1, "units"),
                                  ("Prior", -1, "pages"), ("Next", 1, "pages")):
            notes.bind(f"<{key}>", lambda _, count=amount, kind=unit: scroll_notes(count, kind))

        def cancel():
            update_status.set("No components installed. You can check again at any time.")
            close()

        def confirm():
            selection = {key for key, item in selected.items() if item.get()}
            if not selection:
                return
            details = "\n".join(f"• {component_title(key)}" for key in available if key in selection)
            instructions = []
            if selection - {"software"}:
                instructions.append("OMR will back up its data before applying the data updates.")
            if "software" in selection:
                instructions.append("OMR will close and restart for the Software update. "
                                    "Finish current evaluations and exports before continuing.")
            else:
                instructions.append("OMR stays open. Refresh the browser after the updates finish.")
            if not messagebox.askyesno("Confirm OMR Updates", "Install these components?\n\n" + details
                                       + "\n\n" + "\n".join(instructions), parent=dialog, default="no"):
                return
            close()
            target = data
            update_status.set("Downloading and validating all selected updates before making changes…")
            work("install", lambda: install_components(
                ROOT, target, catalog, selection, lambda text: events.put(("progress", "install", text))))

        actions = ttk.Frame(form)
        actions.pack(fill="x", pady=(14, 0))
        button(actions, "Cancel", cancel).pack(side="left")
        install_button = button(actions, "Review and Install", confirm, primary=True)
        install_button.pack(side="right")
        selection_changed()
        dialog.protocol("WM_DELETE_WINDOW", cancel)
        dialog.bind("<Escape>", lambda _: cancel())
        present(dialog, first)

    def startup_error(error):
        server_title.set("OMR could not start")
        server_detail.set(str(error))
        if isinstance(error, LicenseError):
            try:
                config = activation_config(ROOT)
                if config is not None:
                    server_title.set("Device approval required")
                    server_detail.set(str(error) + "\n\nSend your request to " + config.owner_email
                                      + ", then import the signed file the owner replies with.")
                    approval_controls.pack(anchor="w", pady=(8, 0))
                    return
                message = str(error) + "\n\n" + local_help(ROOT)
            except LicenseError as configuration_error:
                message = str(configuration_error)
            messagebox.showerror("OMR Device Approval", message, parent=window)
        else:
            messagebox.showerror("OMR", str(error), parent=window)

    def shutdown():
        if phase is not None:
            messagebox.showinfo(APP_NAME, "Wait for the current operation to finish before closing OMR.", parent=window)
            return
        if not handoff_pending and state() and not messagebox.askyesno(
                "Stop OMR", "Stop OMR now? Finish any current evaluation or export first.",
                parent=window, default="no"):
            return
        server_title.set("Stopping OMR…")
        server_detail.set("Closing the local service.")
        work("stop", stop)

    def finish_install(result):
        nonlocal handoff_pending, applied_labels
        applied_labels, ready, error = result
        applied_message = f"Data updates applied: {applied_labels}. " if applied_labels else ""
        if error is not None:
            headline = applied_message + "Software update did not start. OMR was not stopped."
            update_status.set(headline)
            messagebox.showerror("OMR Software Update", headline + "\n\n" + error, parent=window)
        elif ready:
            handoff_pending = True
            update_status.set(applied_message + "Software installer is ready. Closing OMR for the update…")
            shutdown()
        else:
            update_status.set(applied_message + "Refresh OMR in the browser to see the changes.")
            messagebox.showinfo("OMR Data Updates", update_status.get(), parent=window)

    def poll():
        nonlocal phase, url, data
        while True:
            try:
                kind, operation, value = events.get_nowait()
            except queue.Empty:
                break
            if kind == "progress":
                update_status.set(value)
                continue
            if operation in {"check", "install"}:
                progress_bar.stop()
                progress_bar.pack_forget()
            phase = None
            if kind == "error":
                if operation == "boot":
                    url, data = "", None
                    startup_error(value)
                elif operation == "stop":
                    server_title.set("OMR could not stop")
                    server_detail.set(str(value))
                    if handoff_pending:
                        prefix = f"Data updates applied: {applied_labels}. " if applied_labels else ""
                        update_status.set(prefix + "Software installer staged. Retry Stop OMR and Close to continue.")
                    messagebox.showerror("Stop OMR", str(value), parent=window)
                else:
                    update_status.set("Could not check for updates." if operation == "check"
                                      else "The selected updates were not installed.")
                    messagebox.showerror("OMR Update", str(value), parent=window)
            elif operation == "boot":
                url, data, shared, addresses = value
                server_title.set("OMR is running · Local network enabled" if shared else "OMR is running")
                server_detail.set(server_details(url, data, shared, addresses))
                if not no_browser:
                    try:
                        webbrowser.open(url)
                    except (OSError, webbrowser.Error) as error:
                        messagebox.showerror("Open OMR", str(error), parent=window)
            elif operation == "check":
                choose_components(value)
            elif operation == "install":
                finish_install(value)
            elif operation == "stop":
                window.destroy()
                return
            update_controls()
        window.after(100, poll)

    button(approval_controls, "Request Approval", request_approval).pack(side="left", padx=(0, 7))
    button(approval_controls, "Copy Request", lambda: request_approval(copy=True)).pack(side="left", padx=(0, 7))
    button(approval_controls, "Import Approval", choose_approval).pack(side="left")
    open_button = button(controls, "Open OMR", open_omr, primary=True)
    open_button.pack(side="left", padx=(0, 8))
    update_button = button(controls, "Check for Updates", check)
    update_button.pack(side="left", padx=(0, 8))
    settings_button = button(controls, "Update Settings", configure_updates)
    settings_button.pack(side="left")
    stop_button = button(footer, "Stop OMR and Close", shutdown)
    stop_button.pack(side="right", padx=(10, 0))
    update_controls()
    window.update_idletasks()
    window.minsize(max(665, window.winfo_reqwidth()), window.winfo_reqheight())
    window.protocol("WM_DELETE_WINDOW", shutdown)
    window.after_idle(boot)
    window.after(100, poll)
    window.mainloop()


if __name__ == "__main__":
    main()
