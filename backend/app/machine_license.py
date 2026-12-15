"""Authorize Windows devices using offline owner signatures or a legacy MAC allowlist."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid

if __package__:
    from . import device_approval
else:
    # The existing Show MAC IDs.cmd runs this file directly with Python -I.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import device_approval

normalize = device_approval.normalize_mac

FILENAME = 'MAC.md'
PROGRAM_ROOT = Path(__file__).resolve().parents[2]
_lock = threading.RLock()
_hardware_cache = (0.0, frozenset())
_file_cache = None
_entry = re.compile(r'^\s*-\s*`?([0-9a-f]{2}(?:[:-][0-9a-f]{2}){5}|[0-9a-f]{12})`?\s*(?:#.*)?$',re.I)

class LicenseError(RuntimeError):
    pass

def parse_allowlist(text):
    allowed=set()
    for number,line in enumerate(text.splitlines(),1):
        if not line.lstrip().startswith('-'):
            continue
        match=_entry.fullmatch(line)
        if not match:
            raise LicenseError(f'MAC.md line {number} is invalid. Use one entry per line: - MAC-address # Computer name')
        try:allowed.add(normalize(match.group(1)))
        except ValueError:
            raise LicenseError(f'MAC.md line {number} contains an invalid MAC address') from None
    if not allowed:
        raise LicenseError('MAC.md contains no allowed MAC addresses. Ask the software owner to authorise this computer.')
    return frozenset(allowed)

def physical_macs(force=False):
    global _hardware_cache
    with _lock:
        if not force and time.monotonic()-_hardware_cache[0]<60 and _hardware_cache[1]:
            return _hardware_cache[1]
        if os.name!='nt':
            from .hosting_config import hosted
            if not hosted():
                raise LicenseError('This OMR distribution requires Windows hardware identification.')
            found=set()
            for interface in Path('/sys/class/net').glob('*'):
                if interface.name=='lo':continue
                try:found.add(normalize((interface/'address').read_text().strip()))
                except (OSError,ValueError):continue
            if not found:raise LicenseError('Cannot read this server network identity. No access was granted.')
            _hardware_cache=(time.monotonic(),frozenset(found))
            return _hardware_cache[1]
        code=("$ErrorActionPreference='Stop'; @(Get-NetAdapter -Physical -IncludeHidden | "
              "Select-Object PermanentAddress,MacAddress) | ConvertTo-Json -Compress")
        try:
            done=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',code],
                capture_output=True,text=True,timeout=15,creationflags=0x08000000)
            if done.returncode:raise ValueError('adapter query failed')
            rows=json.loads(done.stdout or '[]')
            if isinstance(rows,dict):rows=[rows]
            if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                raise ValueError('invalid adapter response')
            found=set()
            for row in rows:
                # Some drivers return a non-empty placeholder for an unknown permanent MAC.
                for field in ('PermanentAddress', 'MacAddress'):
                    value = row.get(field)
                    if not isinstance(value, str):
                        continue
                    try:
                        found.add(normalize(value))
                    except ValueError:
                        continue
                    break
            if not found:raise ValueError('no physical adapters found')
        except (OSError,ValueError,subprocess.SubprocessError):
            raise LicenseError('Cannot read this computer\'s physical MAC IDs. Check that its network adapter is enabled, then retry. No access was granted.') from None
        _hardware_cache=(time.monotonic(),frozenset(found))
        return _hardware_cache[1]


def windows_device_id():
    """Hash the OS installation identifier; do not email the registry value itself."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            guid, _ = winreg.QueryValueEx(key, "MachineGuid")
        identity = uuid.UUID(guid)
        if not identity.int:
            raise ValueError("Missing Windows installation ID")
    except (ImportError, OSError, TypeError, ValueError, AttributeError):
        raise LicenseError("Cannot read this computer's Windows installation ID. No access was granted.") from None
    return hashlib.sha256(b"GyanaVikash OMR Windows device v1\x00" + identity.bytes).hexdigest()


def activation_config(program_root=None):
    root = Path(program_root) if program_root is not None else PROGRAM_ROOT
    try:
        return device_approval.load_config(root)
    except device_approval.ApprovalError as error:
        raise LicenseError(str(error)) from None


def approval_request(program_root=None):
    config = activation_config(program_root)
    if config is None:
        raise LicenseError("This OMR installation is not configured for email approvals.")
    try:
        return config, device_approval.make_request(config, windows_device_id(), physical_macs(force=True))
    except device_approval.ApprovalError as error:
        raise LicenseError(str(error)) from None


def import_approval(source, program_root=None):
    config = activation_config(program_root)
    if config is None:
        raise LicenseError("This OMR installation is not configured for signed approvals.")
    try:
        raw = device_approval.read_document(Path(source))
    except OSError:
        raise LicenseError("Cannot read the selected OMR approval file.") from None
    try:
        device_approval.verify_approval(config, raw, windows_device_id(), physical_macs(force=True))
        device_approval.save_approval(config, raw)
    except device_approval.ApprovalError as error:
        raise LicenseError(str(error)) from None


def require_licensed_machine(program_root=None,force=False):
    global _file_cache
    root=Path(program_root) if program_root is not None else PROGRAM_ROOT
    config = activation_config(root)
    if config is not None:
        try:
            raw = device_approval.read_document(device_approval.approval_path(config))
            device_approval.verify_approval(config, raw, windows_device_id(), physical_macs(force))
        except FileNotFoundError:
            raise LicenseError("This device needs owner approval. Open the OMR launcher to request approval or import a signed file.") from None
        except OSError:
            raise LicenseError("OMR cannot read the saved device approval. Open the launcher and import the owner's signed file again.") from None
        except device_approval.ApprovalError as error:
            raise LicenseError(str(error)) from None
        return
    path=root/FILENAME
    with _lock:
        try:
            stat=path.stat();signature=(str(path.resolve()),stat.st_mtime_ns,stat.st_size)
            if _file_cache is None or _file_cache[0]!=signature:
                allowed=parse_allowlist(path.read_text(encoding='utf-8-sig'))
                _file_cache=(signature,allowed)
            else:allowed=_file_cache[1]
        except (OSError, UnicodeError):
            raise LicenseError('MAC.md is missing or unreadable. Ask the software owner to restore the authorised MAC list.') from None
        if not allowed.intersection(physical_macs(force)):
            raise LicenseError('This computer is not authorised in MAC.md. Ask the software owner to add its physical MAC ID.')

def local_help(program_root=None):
    root=Path(program_root) if program_root is not None else PROGRAM_ROOT
    config = activation_config(root)
    if config is not None:
        return ("Use Request approval in the OMR launcher to email " + config.owner_email
                + ", then use Import approval to open the signed file they return.")
    try:ids='\n'.join(sorted(physical_macs()))
    except LicenseError:ids='Unable to read MAC IDs.'
    return 'Licence file: '+str(root/FILENAME)+'\n\nThis computer\'s MAC IDs:\n'+ids

if __name__=='__main__':
    if '--show' in sys.argv:
        print(local_help())
    else:
        require_licensed_machine(force=True)
        print('This computer is authorised to use OMR.')
