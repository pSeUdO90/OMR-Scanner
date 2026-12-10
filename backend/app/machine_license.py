"""Basic offline MAC allowlist. This is an editable policy, not cryptographic DRM."""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

FILENAME = 'MAC.md'
PROGRAM_ROOT = Path(__file__).resolve().parents[2]
_lock = threading.RLock()
_hardware_cache = (0.0, frozenset())
_file_cache = None
_entry = re.compile(r'^\s*-\s*`?([0-9a-f]{2}(?:[:-][0-9a-f]{2}){5}|[0-9a-f]{12})`?\s*(?:#.*)?$',re.I)

class LicenseError(RuntimeError):
    pass

def normalize(value):
    value = value.replace(':','').replace('-','').strip().upper()
    if not re.fullmatch(r'[0-9A-F]{12}',value) or value in {'0'*12,'F'*12} or int(value[:2],16)&1:
        raise ValueError('Invalid unicast MAC address')
    return ':'.join(value[i:i+2] for i in range(0,12,2))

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
            raise LicenseError('This OMR distribution requires Windows hardware identification.')
        code=("$ErrorActionPreference='Stop'; @(Get-NetAdapter -Physical -IncludeHidden | "
              "Select-Object PermanentAddress,MacAddress) | ConvertTo-Json -Compress")
        try:
            done=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',code],
                capture_output=True,text=True,timeout=15,creationflags=0x08000000)
            if done.returncode:raise ValueError('adapter query failed')
            rows=json.loads(done.stdout or '[]')
            if isinstance(rows,dict):rows=[rows]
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

def require_licensed_machine(program_root=None,force=False):
    global _file_cache
    root=Path(program_root) if program_root is not None else PROGRAM_ROOT
    path=root/FILENAME
    with _lock:
        try:
            stat=path.stat();signature=(str(path.resolve()),stat.st_mtime_ns,stat.st_size)
            if _file_cache is None or _file_cache[0]!=signature:
                allowed=parse_allowlist(path.read_text(encoding='utf-8-sig'))
                _file_cache=(signature,allowed)
            else:allowed=_file_cache[1]
        except OSError:
            raise LicenseError('MAC.md is missing or unreadable. Ask the software owner to restore the authorised MAC list.') from None
        if not allowed.intersection(physical_macs(force)):
            raise LicenseError('This computer is not authorised in MAC.md. Ask the software owner to add its physical MAC ID.')

def local_help(program_root=None):
    root=Path(program_root) if program_root is not None else PROGRAM_ROOT
    try:ids='\n'.join(sorted(physical_macs()))
    except LicenseError:ids='Unable to read MAC IDs.'
    return 'Licence file: '+str(root/FILENAME)+'\n\nThis computer\'s MAC IDs:\n'+ids

if __name__=='__main__':
    if '--show' in sys.argv:
        print(local_help())
    else:
        require_licensed_machine(force=True)
        print('This computer is authorised in MAC.md.')
