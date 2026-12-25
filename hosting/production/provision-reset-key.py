#!/usr/bin/env python3
"""Provision the website owner key without printing it or storing it in Compose."""

import hashlib
import os
import re
import secrets
import stat
import tempfile
from pathlib import Path


CONFIG = Path('/etc/omr-production/production.env')
KEY_FILE = Path('/root/omr-factory-reset-key.txt')
KEY_FORMAT = re.compile(r'[A-Za-z0-9_-]{43}', re.ASCII)
ASSIGNMENT = re.compile(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=')


def require_private_stat(path, accept):
    attributes = path.lstat()
    if not accept(attributes.st_mode) or attributes.st_uid != 0 or attributes.st_mode & 0o077:
        raise SystemExit(f'{path} must be owned by root and inaccessible to other users.')


def get_or_create_key():
    try:
        key_descriptor = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        require_private_stat(KEY_FILE, stat.S_ISREG)
        value = KEY_FILE.read_text(encoding='ascii').removesuffix('\n')
        if not KEY_FORMAT.fullmatch(value):
            raise SystemExit('The saved reset key is invalid. Review it privately before replacing it.')
        return value
    value = secrets.token_urlsafe(32)
    with os.fdopen(key_descriptor, 'w', encoding='ascii') as output:
        output.write(value + '\n')
        output.flush()
        os.fsync(output.fileno())
    return value


def update_config(text, digest):
    updates = {
        'ACADEMIC_FACTORY_RESET_ENABLED': '1',
        'ACADEMIC_RESET_KEY_SHA256': digest,
        'ACADEMIC_RESET_OWNER_ID': '1',
    }
    if not re.search(r'''(?m)^\s*OMR_DOMAIN\s*=\s*['"]?academic\.jeeneetprep\.in['"]?\s*(?:#.*)?$''', text):
        raise SystemExit('This script only provisions the academic.jeeneetprep.in deployment.')
    lines = []
    written = set()
    for line in text.splitlines(keepends=True):
        assignment = ASSIGNMENT.match(line)
        name = assignment.group(1) if assignment else None
        if name not in updates:
            lines.append(line)
        elif name not in written:
            lines.append(f'{name}={updates[name]}\n')
            written.add(name)
    output = ''.join(lines)
    if output and not output.endswith('\n'):
        output += '\n'
    return output + ''.join(f'{name}={value}\n' for name, value in updates.items() if name not in written)


def main():
    if os.geteuid() != 0:
        raise SystemExit('Run this script from the VPS root terminal.')
    os.umask(0o077)
    require_private_stat(CONFIG.parent, stat.S_ISDIR)
    require_private_stat(CONFIG, stat.S_ISREG)
    with CONFIG.open(encoding='utf-8', newline='') as current:
        original = current.read()
    # Refuse a mismatched deployment before creating the private key file.
    update_config(original, '')
    digest = hashlib.sha256(get_or_create_key().encode('ascii')).hexdigest()
    updated = update_config(original, digest)
    if updated != original:
        descriptor, temporary = tempfile.mkstemp(prefix='.production.env.', dir=CONFIG.parent)
        try:
            with os.fdopen(descriptor, 'w', encoding='utf-8', newline='') as output:
                output.write(updated)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, CONFIG)
        finally:
            Path(temporary).unlink(missing_ok=True)
    print('Reset key configured for the owner administrator. The app must be recreated to read the updated settings.')
    print('The key is in /root/omr-factory-reset-key.txt. Read it privately on the VPS and keep it separate from backups.')


if __name__ == '__main__':
    main()
