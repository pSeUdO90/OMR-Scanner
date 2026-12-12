"""Owner-only tool. Creates encrypted signing keys and signs OMR device requests offline."""
from __future__ import annotations

import argparse
import getpass
import os
from pathlib import Path
import sys
import warnings

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import device_approval


def _key_path(value):
    path = Path(value).expanduser().resolve()
    if path.is_relative_to(ROOT):
        raise ValueError("Keep the owner private key outside this repository and the installed OMR program folder.")
    return path


def _passphrase(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        value = getpass.getpass(prompt)
    if not value:
        raise ValueError("A passphrase is required.")
    return value.encode("utf-8")


def _write_new(path, raw):
    # Never overwrite an existing owner key, config or issued response.
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags, 0o600), "wb") as stream:
        stream.write(raw)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for action, description in (
        ("init", "Generate a new owner key and its public activation configuration"),
        ("config", "Create public activation configuration from an existing owner key"),
    ):
        command = commands.add_parser(action, help=description)
        command.add_argument("--private-key", required=True, help="Encrypted owner PEM outside OMR")
        command.add_argument("--config", type=Path, required=True, help="Public OMR Activation.json output")
        command.add_argument("--owner-email", required=True, help="Email address that will receive requests")
    issue = commands.add_parser("issue", help="Review and sign a device request")
    issue.add_argument("--private-key", required=True, help="Encrypted owner PEM outside OMR")
    issue.add_argument("--request", type=Path, required=True, help="JSON line copied from the device request email")
    issue.add_argument("--out", type=Path, required=True, help=".omrapproval file to return to the requester")
    args = parser.parse_args(argv)
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        key_path = _key_path(args.private_key)
        if args.command == "init":
            key = Ed25519PrivateKey.generate()
            public = device_approval.config_bytes(args.owner_email, key.public_key().public_bytes_raw())
            if key_path.exists() or args.config.exists():
                raise ValueError("The private key or public config already exists. Choose new paths, or use config to export an existing key.")
            if key_path == args.config.resolve():
                raise ValueError("The private key and public config must use separate files.")
            password = _passphrase("New signing key passphrase: ")
            if password != _passphrase("Confirm passphrase: "):
                raise ValueError("The passphrases did not match.")
            _write_new(key_path, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                   serialization.BestAvailableEncryption(password)))
            print(f"Encrypted owner key saved to {key_path}. Never share it.")
            _write_new(args.config, public)
            print(f"Deploy only the public config: {args.config}")
        else:
            request = None
            if args.command == "issue":
                request = device_approval.parse_request(device_approval.read_document(args.request))
                print("Verify the requester is entitled to use OMR before approving.")
                print("Deployment:", request.deployment)
                print("Windows device ID:", request.device_id)
                print("Physical MAC IDs:", ", ".join(request.macs))
                if input("Type approve to sign this device request: ").strip() != "approve":
                    print("No approval file created.")
                    return 1
            password = _passphrase("Signing key passphrase: ")
            key = serialization.load_pem_private_key(device_approval.read_document(key_path), password)
            if not isinstance(key, Ed25519PrivateKey):
                raise ValueError("The signing key must be an Ed25519 private key.")
            if request is not None:
                _write_new(args.out, device_approval.sign_request(key, request))
                print(f"Approval saved to {args.out}. Send this file to the requester.")
            else:
                _write_new(args.config, device_approval.config_bytes(args.owner_email, key.public_key().public_bytes_raw()))
                print(f"Deploy only the public config: {args.config}")
    except (OSError, ValueError, TypeError, ImportError, EOFError, getpass.GetPassWarning) as error:
        parser.exit(1, f"OMR owner tool: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
