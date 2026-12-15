# GV OMR: single-server Linux hosting

Version stays **2026.015**. This package prepares deployment; it does not buy hosting, modify DNS, publish a release, or upload student data.

## Hosting requirements

Use a Linux VPS supporting Docker Engine and the Docker Compose plugin (2.23.2 or newer). Recommended starting resources: 2 CPU cores, 4 GB RAM, SSD sized for scans, plus separate backup space. This deployment keeps SQLite and supports **one app container, one worker, one persistent local disk**. Do not use network/shared storage for SQLite, multiple app replicas, or ephemeral/serverless hosting. Ordinary PHP/static shared hosting cannot run this stack.

The app image includes the React production build, Python API and image/PDF processing dependencies. Caddy handles HTTPS and forwards to the private app port. Only ports 80 and 443 are published. Configure the VPS firewall to permit those ports and restrict SSH to your administrators. There is no database port to expose.

Official prerequisites: https://docs.docker.com/engine/install/ and https://docs.docker.com/compose/install/ . HTTPS reference: https://caddyserver.com/docs/automatic-https .

## 1. Prepare existing data on Windows

Keep the original installation as your rollback copy. Before exporting, finish in-progress evaluations and stop OMR. Check active accounts have changed any default passwords; hosting refuses active accounts using admin or password. No passwords are reset automatically.

Run using the Python runtime included with your development setup (replace `python` if required):

```powershell
python hosting/export_data.py --source "E:\OMR Data" --destination "E:\OMR Hosting Export" --offline-confirmed
```

The destination must be new. The export uses SQLite backup, collects referenced scans and logos, rewrites paths only in the copied database, and invalidates sessions only in that copy so everyone signs in again online. Wait for EXPORT-COMPLETE.txt; do not upload a partial export. The original data is never edited. The export contains private student records and account hashes: transfer it privately over SFTP and keep it outside any public web directory. Restart the desktop app afterward if desired, but do not continue writing to both copies once the server becomes the main installation.

## 2. Copy the software to the VPS

Upload the software-only hosting package to `/opt/gv-omr` and extract it. It contains no database, scans, desktop activation, or saved credentials. In that folder:

```sh
cp hosting/env.example .env
mkdir -p hosting/data hosting/license
```

Copy the **contents** of the completed export into `hosting/data`. For an intentionally new database instead, leave that folder empty, set OMR_INITIALIZE_NEW=true and supply a new OMR_ADMIN_PASSWORD of at least 16 characters. Missing data with this flag false causes startup to stop, never silently replacing an existing database. Set it false again after first successful initialization.

## 3. Domain and server authorisation

Point the domain/subdomain A record to the VPS IPv4 address. Add AAAA only if IPv6 is configured correctly. Set in `.env`:

```text
OMR_DOMAIN=omr.your-domain.com
ACME_EMAIL=your-email@example.com
OMR_SERVER_MAC=02:47:56:00:00:15
OMR_INITIALIZE_NEW=false
OMR_ADMIN_PASSWORD=
```

OMR_DOMAIN is a bare hostname, without https:// or a path. The MAC is a chosen stable container-network identity; choose a unique value if running more than one deployment. As the software owner, create `hosting/license/MAC.md` with the authorised address:

```text
# Authorised OMR hosting instance
- 02:47:56:00:00:15 # Production OMR server
```

The app checks the container network interface against this mounted allowlist; Linux without explicit hosting mode remains blocked. Windows signed approvals and MAC checks remain unchanged. A container MAC is an operational instance identity, not tamper-proof hardware protection; anyone with server root access can change it and the allowlist. Keep server administration restricted. The Windows installer, updater and activation files are not run on Linux.

Set ownership and permissions on the VPS only:

```sh
sudo chown -R 10001:10001 hosting/data
chmod 600 .env
chmod 644 hosting/license/MAC.md
```

## 4. Build, start and verify

```sh
docker compose config --quiet
docker compose build
docker compose up -d
docker compose ps
docker compose logs --tail=60 app
```

Open `https://omr.your-domain.com`, sign in, and verify the student/exam counts, logos, several stored scan images, report export and one disposable evaluation. `/api/ready` checks the database; container health also passes through licensing. `/api/health` is a lightweight liveness endpoint. Keep a backup before upgrades. The initial build needs internet access to download dependencies; later operation requires connectivity for user access and certificate renewal.

The first migrated start backs up the copied database, rebases the exported file paths to `/data`, verifies referenced assets, and records the new location. Missing assets stop startup. No example admin credentials are accepted in hosted mode. Login is limited to 10 attempts per client per minute; HTTPS cookies, explicit host/origin configuration and no-referrer headers are enabled. Proxy access logs are disabled by default to avoid recording download-token URLs.

## 5. Backups and restore

Schedule backups daily on the VPS and copy them to a separate encrypted/off-server destination. For a consistent database + media snapshot, stop app writes first:

```sh
docker compose stop app
sudo python3 hosting/backup.py hosting/data /srv/omr-backups/backup-YYYYMMDD-HHMM
docker compose start app
```

Each destination must be new. Check backup integrity and test restoration on a separate server. To restore: stop the app, move the current data directory aside, copy the complete backup contents to hosting/data, restore ownership 10001:10001, then restart. Do not restore just the database without its matching scans/assets. Caddy certificate volumes are separate and should also be retained.

## 6. Software updates and rollback

Stop the app and take a backup. Keep the previous software image/source package. Apply the new software-only package without overwriting `.env`, `hosting/data`, `hosting/license` or Caddy volumes, then run `docker compose up -d --build`. Check health and data before reopening to users. For rollback after a schema change, restore the matching old software and pre-update complete data backup while stopped. Never run `docker compose down -v`; it removes named certificate volumes. The desktop Check For Updates button is not the Linux deployment mechanism.

## Feature limits and final deployment check

Uploaded JPEG/PNG/PDF scans, layout editing, evaluation, imports and reports remain server-side features. Direct Windows feeder scanning requires a Windows PC; scan locally and upload files to the website. This package does not yet implement a browser-to-local-scanner bridge.

The preparation machine has no Docker engine. Python hosting/licensing/export tests and the frontend build are verified there; the Linux container build, real domain certificates and restore rehearsal must still be verified on the target VPS before production use. No public deployment has been performed.
