# OMR device approval by email

When an installation includes `OMR Activation.json`, OMR checks a signed device
approval instead of the `MAC.md` allowlist. Installations without this public
configuration continue to use their existing allowlist.

## Set up the owner key once

Run this using the development Python environment with `backend/requirements.txt`
installed. Choose the school’s approval inbox and a private key location outside
the OMR application and any release folder:

```powershell
python scripts/owner_device_approval.py init --owner-email "approval@example.org" --private-key "D:\Owner Keys\omr-owner.pem" --config "D:\Deployment\OMR Activation.json"
```

The tool asks you to encrypt the private key with a passphrase. Keep the PEM and
its passphrase with the software owner only. Put only the public `OMR Activation.json`
in the program folder or configured Windows installation package. Protect the
installed program folder against changes by ordinary users.

For a Windows release, build the full setup with the packaging tool’s
`--activation-config` option and a Python 3.12 runtime populated from the current
`backend/requirements.txt`. The configured full setup bundles the public config
and omits the blank `MAC.md`. The software-only updater keeps the installed
activation policy and does not switch existing installations to email approval.

## Approve a computer

1. On the new computer, open the OMR launcher and select **Request approval**.
   OMR opens a prefilled email in the default mail app; the requester sends it.
   If no mail app is configured, select **Copy request** and paste it into webmail.
2. The owner checks that the requester should be granted access, then saves the
   single JSON line from the message into a file such as `request.json`.
3. Generate an approval and reply with the resulting file attached:

   ```powershell
   python scripts/owner_device_approval.py issue --private-key "D:\Owner Keys\omr-owner.pem" --request request.json --out device.omrapproval
   ```

4. On the new computer, choose **Import approval** in the launcher and select
   the signed `.omrapproval` file. No edit to `MAC.md` is needed.

The request includes the physical adapter MAC IDs and a hash of the Windows
installation ID. The approval is scoped to the owner's deployment, that Windows
installation, and at least one approved adapter. Windows reinstalls or replacement
of all approved adapters may need a new request. An approval is saved for the
current Windows account; another Windows account can import the same signed file
on the same device.
