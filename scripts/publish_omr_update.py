"""Build and publish a Windows OMR software release from a reviewed Git tree."""
from __future__ import annotations

import argparse
import base64
from contextlib import closing
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

from github_updater import software_version

ROOT = Path(__file__).resolve().parents[1]
BRANCH = "cursor/import-omr-json-79f5"
REPOSITORY = "pSeUdO90/omr-software-releases"
CHANNEL = "main"
CATALOG = "omr-components.json"
MANIFEST = "omr-update.json"
PRODUCT = "OMR Software"
PACKAGING = Path(r"E:\Codex\2026-12-10")
CACHE = ROOT / ".omr-releases"
PUBLISHER_FILES = ("Publish OMR Update.bat", "scripts/publish_omr_update.py",
                   "backend/tests/test_publish_omr_update.py")


def run(*command, cwd=ROOT, capture=False, input_bytes=None, timeout=None, env=None):
    result = subprocess.run(
        [str(arg) for arg in command], cwd=cwd, input=input_bytes, env=env,
        timeout=timeout, stdout=subprocess.PIPE if capture else None,
    )
    if result.returncode and capture and result.stdout:
        print(result.stdout.decode("utf-8", errors="replace").strip(), file=sys.stderr)
    result.check_returncode()
    return result.stdout.decode("utf-8").strip() if capture else None


def git(*args):
    return run("git", *args, capture=True)


def github(method, route, payload=None):
    argv = ["gh", "api", "--method", method, f"repos/{REPOSITORY}/{route}"]
    body = None
    if payload is not None:
        argv += ["--input", "-"]
        body = json.dumps(payload).encode("utf-8")
    return json.loads(run(*argv, capture=True, input_bytes=body))


def json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def release_version(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}\.[0-9]{3}", value) or value.endswith(".000"):
        raise ValueError("Set release.json to a version like 2026.004 (YYYY.NNN).")
    return value


def changed_files(*args):
    return [path for path in git("diff", *args, "--name-only", "-z").split("\0") if path]


def reject_local_files(paths):
    for path in paths:
        if not path:
            continue
        parts = PurePosixPath(path.casefold()).parts
        name = parts[-1]
        if (any(part in {"logs", "uploads", "processed", "node_modules", ".omr-releases"} for part in parts)
                or name in {"mac.md", "omr port.txt", "omr data path.txt", "omr updates.json",
                            "omr activation.json", "omr running.json", ".launcher.lock", "first login.txt"}
                or name.startswith(".env")
                or PurePosixPath(name).suffix in {".db", ".sqlite", ".sqlite3", ".log", ".pem", ".omrapproval", ".exe"}):
            raise ValueError(f"Local settings, data, and binaries cannot be published: {path}")


def plan():
    if git("branch", "--show-current") != BRANCH:
        raise ValueError(f"Switch to {BRANCH} before publishing.")
    if git("diff", "--name-only", "--diff-filter=U"):
        raise ValueError("Resolve the outstanding Git conflicts before publishing.")
    staged = changed_files("--cached")
    unstaged = changed_files()
    current = read_json(ROOT / "release.json")
    version = release_version(current.get("version"))
    notes = current.get("features")
    if not isinstance(notes, str) or not notes.strip() or len(notes) > 2000:
        raise ValueError("Set the release notes in release.json's features field (1 to 2000 characters).")
    using_tracked = not staged and bool(unstaged)
    selected = staged
    if using_tracked:
        # Include the publisher itself on its first release. No other untracked
        # files are picked up unless they have been explicitly staged.
        untracked_tools = git("ls-files", "--others", "--exclude-standard", "-z", "--", *PUBLISHER_FILES)
        selected = sorted(set(unstaged) | {path for path in untracked_tools.split("\0") if path})
    if not using_tracked and "release.json" in unstaged:
        raise ValueError("Stage release.json along with the feature files, then run this again.")
    if selected:
        committed = json.loads(git("show", "HEAD:release.json").lstrip("\ufeff"))
        if software_version(version) <= software_version(committed["version"]):
            raise ValueError("Bump release.json before publishing new changes.")
    reject_local_files(selected)
    return version, notes.strip(), selected, using_tracked


def ensure_git_author():
    result = subprocess.run(["git", "var", "GIT_AUTHOR_IDENT"], cwd=ROOT, capture_output=True)
    if result.returncode == 0:
        return
    print("Git needs a name and email for release commits. These are stored only for this repository.")
    name = input("Git commit name: ").strip()
    email = input("Git commit email (a GitHub noreply address is OK): ").strip()
    if not name or not re.fullmatch(r"[^@<>\s]+@[^@<>\s]+", email):
        raise ValueError("A Git commit name and valid email are required.")
    run("git", "config", "--local", "--", "user.name", name)
    run("git", "config", "--local", "--", "user.email", email)
    git("var", "GIT_AUTHOR_IDENT")


def catalog_snapshot():
    """Read the exact catalog bytes from one Git tree, including its CAS SHA."""
    tree = github("GET", f"git/trees/{CHANNEL}")
    entry = next((entry for entry in tree["tree"] if entry["path"] == CATALOG), None)
    if entry is None:
        return {"schema": 1, "product": PRODUCT, "components": {}}, None
    if entry["type"] != "blob" or entry.get("mode") != "100644":
        raise ValueError(f"{CATALOG} is not a regular Git file.")
    blob = github("GET", f"git/blobs/{entry['sha']}")
    if blob.get("encoding") != "base64":
        raise ValueError(f"Cannot decode {CATALOG}.")
    document = json.loads(base64.b64decode(blob["content"]))
    components = document.get("components") if isinstance(document, dict) else None
    if (not isinstance(document, dict) or type(document.get("schema")) is not int
            or document["schema"] != 1 or document.get("product") != PRODUCT
            or not isinstance(components, dict) or set(components) - {"software", "database", "layouts"}):
        raise ValueError(f"{CATALOG} is not a supported OMR catalog. It was not overwritten.")
    return document, entry["sha"]


def catalog_change(document, software):
    existing = document["components"].get("software")
    if existing is not None:
        order = software_version(existing["version"])
        new_order = software_version(software["version"])
        if order > new_order or (order == new_order and existing["sha256"] != software["sha256"]):
            raise ValueError("The live catalog has a newer version or a different package for this version.")
        if order == new_order:
            return None
    return {**document, "components": {**document["components"], "software": software}}


def update_catalog(software):
    document, sha = catalog_snapshot()
    updated = catalog_change(document, software)
    if updated is not None:
        fields = {"message": f"Offer OMR {software['version']} to Windows installations", "branch": CHANNEL,
                  "content": base64.b64encode(json_bytes(updated)).decode("ascii")}
        if sha is not None:
            fields["sha"] = sha  # GitHub rejects the write if the existing catalog changed.
        github("PUT", f"contents/{CATALOG}", fields)
    live, _ = catalog_snapshot()
    if catalog_change(live, software) is not None:
        raise ValueError("The catalog did not retain the published software entry. Check the release channel.")


def stable_releases():
    # Paginate so a retry never treats an existing version as unpublished.
    pages = json.loads(run("gh", "api", "--paginate", "--slurp",
                           f"repos/{REPOSITORY}/releases?per_page=100", capture=True))
    return [release for page in pages for release in page]


def check_release_order(version, releases, document):
    versions = []
    entry = document["components"].get("software")
    if entry is not None:
        versions.append(entry["version"])
    for release in releases:
        tag = release["tag_name"]
        if not release["draft"] and not release["prerelease"] and re.fullmatch(r"v[0-9]+(?:\.[0-9]+){1,3}", tag):
            versions.append(tag[1:])
    if any(software_version(value) > software_version(version) for value in versions):
        raise ValueError(f"Version {version} is older than a published update. Bump release.json.")


def package_files(folder, version, tree):
    manifest_path = folder / MANIFEST
    manifest = read_json(manifest_path)
    build = read_json(folder / "release-build.json")
    name = f"OMR-Software-Update-{version}-Windows-x64.exe"
    package = folder / name
    info = manifest["package"]
    if (manifest.get("schema") != 1 or manifest.get("product") != PRODUCT or
            manifest.get("kind") != "software-update" or manifest.get("architecture") != "windows-x64" or
            manifest.get("version") != version or info["name"] != name or build["tree"] != tree or
            info["size"] != package.stat().st_size or info["sha256"] != digest(package) or
            build["manifest_sha256"] != digest(manifest_path)):
        raise ValueError(f"The saved build does not match this Git tree or its checksums: {folder}")
    return package, manifest_path, {"version": version, "sha256": info["sha256"], "notes": manifest["notes"]}


def verify_assets(release, paths, *, allow_missing=False):
    missing = []
    for path in paths:
        matching = [asset for asset in release["assets"] if asset["name"] == path.name]
        if not matching and allow_missing:
            missing.append(path)
            continue
        if (len(matching) != 1 or matching[0]["state"] != "uploaded"
                or matching[0]["size"] != path.stat().st_size
                or matching[0].get("digest") != "sha256:" + digest(path)):
            raise ValueError(f"The published {path.name} does not match the verified build. No catalog changes made.")
    return missing


def verify_release(tag, paths):
    release = github("GET", f"releases/tags/{tag}")
    if release["tag_name"] != tag or release["draft"] or release["prerelease"]:
        raise ValueError(f"{tag} exists but is not a stable release.")
    verify_assets(release, paths)
    return release["html_url"]


def finish_draft(tag, draft, paths, source_note):
    # Only resume a draft created for this exact source commit. Never clobber
    # a release asset, even if a different binary was only partially uploaded.
    if draft["prerelease"] or not (draft.get("body") or "").rstrip().endswith(source_note):
        raise ValueError(f"{tag} is an unrelated draft. It was not changed.")
    missing = verify_assets(draft, paths, allow_missing=True)
    if missing:
        run("gh", "release", "upload", tag, *missing, "--repo", REPOSITORY)
    current = github("GET", f"releases/{draft['id']}")
    if current["tag_name"] != tag or current["prerelease"] or not (current.get("body") or "").rstrip().endswith(source_note):
        raise ValueError(f"{tag} changed while the assets were being verified.")
    verify_assets(current, paths)
    if current["draft"]:
        run("gh", "release", "edit", tag, "--draft=false", "--latest", "--repo", REPOSITORY)


def build_update(tree, version, notes, previous, options, *, full_setup=False):
    target = (ROOT / f"OMR-Setup-{version}-Windows-x64.exe") if full_setup else CACHE / f"v{version}"
    if target.exists():
        if full_setup:
            raise ValueError(f"{target} already exists. Move it before building again.")
        package_files(target, version, tree)
        print(f"Reusing the verified package for this Git tree: {target}", flush=True)
        return target

    spec = importlib.util.spec_from_file_location("windows_release_builder", options.toolkit / "build.py")
    if spec is None or spec.loader is None:
        raise ValueError(f"Windows builder not found in {options.toolkit}.")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    CACHE.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="build-", dir=CACHE) as temporary:
        scratch = Path(temporary)
        source = scratch / "source"
        source.mkdir()
        archive = scratch / "source.zip"
        run("git", "archive", "--format=zip", f"--output={archive}", tree)
        shutil.unpack_archive(archive, source)
        archive.unlink()
        frontend = source / "frontend"
        for npm_args in (("ci", "--no-audit", "--no-fund"), ("run", "build"), ("test",)):
            run("cmd.exe", "/d", "/c", "npm.cmd", *npm_args, cwd=frontend)
        builder.PACKAGES = Path(importlib.metadata.distribution("pytest").locate_file("")).resolve()
        if options.runtime is not None:
            builder.BASE = options.runtime
        for requirement in (source / "backend/requirements.txt").read_text(encoding="utf-8").splitlines():
            pinned = re.fullmatch(r"([a-zA-Z0-9_-]+)(?:\[[^\]]+\])?==(\S+)", requirement)
            if pinned and importlib.metadata.version(pinned[1]) != pinned[2]:
                raise ValueError(f"Install the pinned dependencies in the publisher's Python environment: {requirement}")
        run(sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q", cwd=source / "backend")

        builder.ROOT = scratch
        builder.MAIN = source
        builder.VERSION = version
        builder.PAYLOAD = scratch / "build/program"
        builder.OUT = scratch / "artifacts"
        src = scratch / "src"
        src.mkdir()
        for name in ("Launcher.cs", "UpdateHandoff.cs"):
            shutil.copy2(options.toolkit / name, src / name)
        setup_source = options.setup_source or (
            source / "scripts/windows/Setup.cs" if full_setup else PACKAGING / "omr-mac-installer/src/Setup.cs"
        )
        shutil.copy2(setup_source, src / "Setup.cs")
        for name in ("installer_engine.py", "desktop_launcher.py", "github_updater.py", "component_feed.py", "component_data.py"):
            shutil.copy2(source / "scripts" / name, src / name)
        builder.build(update_only=True)
        validate_payload(builder.PAYLOAD)
        if full_setup:
            package = build_full_setup(builder, source, src, version, notes)
            print("Verifying fresh installation and LAN-host upgrade with disposable data...", flush=True)
            verify_full_setup(scratch, package, previous, version, source)
            package.rename(target)
            return target

        manifest_path = builder.OUT / MANIFEST
        manifest = read_json(manifest_path)
        manifest["notes"] = notes
        manifest_path.write_bytes(json_bytes(manifest))
        (builder.OUT / "release-build.json").write_bytes(json_bytes({
            "tree": tree, "manifest_sha256": digest(manifest_path),
        }))
        package, _, software = package_files(builder.OUT, version, tree)
        (builder.OUT / CATALOG).write_bytes(json_bytes({
            "schema": 1, "product": PRODUCT, "components": {"software": software},
        }))
        print("Verifying a software-only upgrade with disposable data...", flush=True)
        verify_upgrade(scratch, builder.PAYLOAD, package, previous, version, source)
        builder.OUT.rename(target)
    return target


def build_full_setup(builder, source, src, version, notes):
    """Compile the full setup without ever building or embedding a data archive."""
    payload = builder.PAYLOAD
    starter = "scripts/lan-host/Start OMR LAN.bat"
    (payload / starter).parent.mkdir()
    shutil.copy2(source / "Start OMR LAN.bat", payload / starter)
    manifest_path = payload / "release.json"
    manifest = read_json(manifest_path)
    manifest["features"] = notes
    manifest["files"][starter] = digest(payload / starter)
    manifest_path.write_bytes(json_bytes(manifest))
    archive = builder.ROOT / "build/program.zip"
    builder.archive(payload, archive)
    package = builder.OUT / f"OMR-Setup-{version}-Windows-x64.exe"
    references = ("System.Windows.Forms", "System.Drawing", "System.IO.Compression",
                  "System.IO.Compression.FileSystem", "System.Web.Extensions", "Microsoft.CSharp")
    run(builder.CSC, "/nologo", "/target:winexe", "/platform:x64", "/optimize+",
        *(f"/reference:{reference}.dll" for reference in references),
        f"/win32icon:{payload / 'assets/app-icon.ico'}", f"/resource:{archive},program.zip",
        f"/out:{package}", src / "Setup.cs")
    return package


def validate_payload(payload):
    if any((payload / name).exists() for name in (
        "OMR Data Path.txt", "OMR Activation.json", "OMR Running.json", "Start OMR LAN.bat",
    )):
        raise ValueError("The package contains per-PC settings. It was not published.")
    if any(p.suffix.casefold() in {".db", ".sqlite", ".sqlite3", ".log", ".omrapproval"}
           for p in payload.rglob("*")):
        raise ValueError("The package contains local data. It was not published.")
    if any(line.lstrip().startswith(b"-") for line in (payload / "MAC.md").read_bytes().splitlines()):
        raise ValueError("The package contains an activation allowlist. It was not published.")


def verify_upgrade(scratch, payload, package, previous, version, source):
    program, data = scratch / "Test OMR", scratch / "Test data"
    result = scratch / "install-result.json"
    database = data / "database/omr.db"
    database.parent.mkdir(parents=True)
    (program / "backend/app").mkdir(parents=True)
    (program / "backend/app/main.py").touch()
    (program / "release.json").write_bytes(json_bytes({"version": previous}))
    config = {"OMR Data Path.txt": (str(data) + "\n").encode("utf-8"),
              "MAC.md": b"# Test only\n- 20-30-40-50-60-70\n",
              "OMR Port.txt": b"5176\r\n",
              "Start OMR LAN.bat": (source / "Start OMR LAN.bat").read_bytes()}
    for name, value in config.items():
        (program / name).write_bytes(value)
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("CREATE TABLE release_test (value TEXT)")
        db.execute("INSERT INTO release_test VALUES ('preserved')")
    env = os.environ.copy()
    for key in ("OMR_DATA_DIR", "OMR_UPLOAD_DIR", "OMR_ADMIN_PASSWORD", "PYTHONHOME", "PYTHONPATH"):
        env.pop(key, None)
    env["OMR_STORAGE_ROOT"] = str(data)
    run(payload / "runtime/python.exe", "-I", "-B", "-c",
        "import sys; sys.path.insert(0, 'backend'); from app.main import app",
        cwd=payload, env=env, timeout=90)
    try:
        run(package, "--silent", "--program", program, "--data", data, "--mode", "keep",
            "--result", result, cwd=scratch, env=env, timeout=240)
    except subprocess.CalledProcessError as error:
        if result.exists():
            raise ValueError(f"Disposable upgrade failed: {read_json(result).get('error')}") from error
        raise
    report = read_json(result)
    if (not report.get("ok") or report["version"] != version
            or any(scratch.glob(".omr-rollback-*"))
            or any((program / name).read_bytes() != value for name, value in config.items())):
        raise ValueError("Disposable upgrade did not preserve the expected configuration.")
    run(program / "runtime/python.exe", "-I", "-B", "-c",
        "import ssl,sys; sys.path.insert(0, 'scripts'); from github_updater import github_tls_context; "
        "context = github_tls_context(); assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED",
        cwd=program, env=env, timeout=60)
    with closing(sqlite3.connect(database)) as db:
        if (db.execute("PRAGMA integrity_check").fetchone() != ("ok",)
                or db.execute("SELECT value FROM release_test").fetchone() != ("preserved",)):
            raise ValueError("Disposable upgrade did not preserve the database.")


def verify_full_setup(scratch, package, previous, version, source):
    program, data = scratch / "Test OMR", scratch / "Test data"
    result = scratch / "install-result.json"
    database = data / "database/omr.db"
    batch = program / "Start OMR LAN.bat"
    env = os.environ.copy()
    for key in ("OMR_DATA_DIR", "OMR_UPLOAD_DIR", "OMR_ADMIN_PASSWORD", "PYTHONHOME", "PYTHONPATH"):
        env.pop(key, None)
    env["OMR_STORAGE_ROOT"] = str(data)

    def install(mode, *flags):
        result.unlink(missing_ok=True)
        try:
            run(package, "--silent", "--program", program, "--data", data, "--mode", mode,
                "--result", result, *flags, cwd=scratch, env=env, timeout=300)
        except subprocess.CalledProcessError as error:
            if result.exists():
                raise ValueError(f"Disposable full setup failed: {read_json(result).get('error')}") from error
            raise
        report = read_json(result)
        if (not report.get("ok") or report["version"] != version or report["package"] != "full"
                or report["mode"] != mode or any(scratch.glob(".omr-*"))):
            raise ValueError("Disposable full setup did not leave the expected installation.")
        return report

    report = install("new", "--confirm-new")
    if (report.get("lan_host") is not False or batch.exists() or not database.is_file()
            or not (data / "First login.txt").is_file() or not (program / "frontend/dist/index.html").is_file()):
        raise ValueError("Fresh setup must provide a local-only installation and a first login.")

    config = {"OMR Port.txt": b"5176\r\n", "MAC.md": b"# Test only\n- 20-30-40-50-60-70\n"}
    for name, value in config.items():
        (program / name).write_bytes(value)
    write_version = read_json(program / "release.json")
    write_version["version"] = previous
    (program / "release.json").write_bytes(json_bytes(write_version))
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("CREATE TABLE release_test (value TEXT)")
        db.execute("INSERT INTO release_test VALUES ('preserved')")

    report = install("keep", "--lan-host")
    if (report.get("lan_host") is not True
            or batch.read_bytes() != (source / batch.name).read_bytes()
            or any((program / name).read_bytes() != value for name, value in config.items())):
        raise ValueError("Full upgrade did not enable LAN or preserve the previous settings.")
    with closing(sqlite3.connect(database)) as db:
        if (db.execute("PRAGMA integrity_check").fetchone() != ("ok",)
                or db.execute("SELECT value FROM release_test").fetchone() != ("preserved",)):
            raise ValueError("Full upgrade did not preserve the database.")
    run(program / "runtime/python.exe", "-I", "-B", "-c",
        "import json,ssl,sys; from pathlib import Path; sys.path[:0] = ['scripts', 'backend']; "
        "from desktop_launcher import lan_enabled, startup_port; from app.main import branding_version; "
        "from github_updater import github_tls_context; "
        "assert lan_enabled(Path.cwd()) and startup_port(Path.cwd()) == 5176; "
        "assert json.loads(branding_version().body)['version'] == sys.argv[1]; "
        "context = github_tls_context(); assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED",
        version, cwd=program, env=env, timeout=90)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="show the source selection without building or publishing")
    mode.add_argument("--build-only", action="store_true", help="build from the staged/committed Git tree without publishing")
    mode.add_argument("--full-setup", action="store_true", help="build the offline Windows installer locally without publishing")
    parser.add_argument("--toolkit", type=Path, default=PACKAGING / "app-logo/src")
    parser.add_argument("--setup-source", type=Path, help="override the Windows installer source")
    parser.add_argument("--runtime", type=Path, help="override the builder's relocatable Python 3.12 runtime")
    args = parser.parse_args()
    args.toolkit = args.toolkit.resolve()
    if args.setup_source is not None:
        args.setup_source = args.setup_source.resolve()
    if args.runtime is not None:
        args.runtime = args.runtime.resolve()
    version, notes, selected, using_tracked = plan()
    tag = f"v{version}"
    destination = "local Windows full setup" if args.full_setup else f"{REPOSITORY}:{CHANNEL}"
    print(f"Prepare {tag} from {BRANCH} -> {destination}", flush=True)
    if selected:
        scope = "Modified tracked files and any new publisher files" if using_tracked else "Staged files"
        print(scope + ":\n  " + "\n  ".join(selected), flush=True)
    else:
        print("Using the current committed source; no new files will be staged.", flush=True)
    if args.check:
        return
    local_build = args.build_only or args.full_setup
    if local_build and using_tracked:
        raise ValueError("Stage the intended files first. Local builds never stage files automatically.")

    base = git("rev-parse", "HEAD")
    existing_tag = None
    if not local_build:
        if input(f"Type {tag} to publish this selection, or press Enter to cancel: ").strip() != tag:
            print("Cancelled. Nothing was published.")
            return
        document, _ = catalog_snapshot()
        releases = stable_releases()
        check_release_order(version, releases, document)
        existing_tag = next((item for item in releases if item["tag_name"] == tag), None)
        if selected:
            ensure_git_author()
        if using_tracked:
            run("git", "--literal-pathspecs", "add", "--", *selected)

    if set(changed_files("--cached")) != set(selected):
        raise ValueError("The staged selection changed. Review it and rerun.")
    git("diff", "--cached", "--check")
    tree = git("write-tree")
    reject_local_files(git("ls-tree", "-r", "--name-only", "-z", tree).split("\0"))
    manifest = json.loads(git("show", f"{tree}:release.json").lstrip("\ufeff"))
    if manifest.get("version") != version or manifest.get("features", "").strip() != notes:
        raise ValueError("The version or notes changed after review. Stage release.json and rerun.")
    earlier = [t[1:] for t in git("tag", "--list", "v*").splitlines()
               if re.fullmatch(r"v[0-9]+(?:\.[0-9]+){1,3}", t) and software_version(t[1:]) < software_version(version)]
    previous = max(earlier, key=software_version, default="2026.12.11.3")
    if args.full_setup:
        package = build_update(tree, version, notes, previous, args, full_setup=True)
        print(f"Verified installer: {package}\nSHA-256: {digest(package)}", flush=True)
        return
    folder = build_update(tree, version, notes, previous, args)
    package, manifest_path, software = package_files(folder, version, tree)
    print(f"Verified package: {package}", flush=True)
    if args.build_only:
        return

    if git("branch", "--show-current") != BRANCH or git("rev-parse", "HEAD") != base or git("write-tree") != tree:
        raise ValueError("The branch, commit or staged tree changed during the build. Review it and rerun.")
    if existing_tag is not None and not existing_tag["draft"]:
        verify_release(tag, (package, manifest_path))
    if git("rev-parse", "HEAD^{tree}") != tree:
        run("git", "commit", "-m", f"Release OMR {version}")
    if git("rev-parse", "HEAD^{tree}") != tree:
        raise ValueError("The commit does not match the verified Git tree.")
    commit = git("rev-parse", "HEAD")
    if git("tag", "--list", tag):
        if git("rev-parse", f"{tag}^{{commit}}") != commit:
            raise ValueError(f"The local {tag} already points to a different commit. It was not moved.")
    else:
        run("git", "tag", tag, commit)
    source_note = f"Source commit: https://github.com/pseudo90/omr-scanner/commit/{commit}"
    run("git", "push", "--atomic", "origin", f"HEAD:refs/heads/{BRANCH}", f"refs/tags/{tag}")
    if existing_tag is None:
        run("gh", "release", "create", tag, package, manifest_path, "--repo", REPOSITORY, "--target", CHANNEL,
            "--title", f"OMR {version}", "--notes", f"{notes}\n\n{source_note}", "--latest")
    elif existing_tag["draft"]:
        finish_draft(tag, existing_tag, (package, manifest_path), source_note)
    url = verify_release(tag, (package, manifest_path))
    update_catalog(software)
    print(f"Published {tag} and confirmed the update catalog points to it.\n{url}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except importlib.metadata.PackageNotFoundError as error:
        print(f"\nRelease stopped: missing {error.name}. Install backend/requirements.txt in the publisher's Python environment.",
              file=sys.stderr)
        raise SystemExit(1)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"\nRelease stopped: {error}", file=sys.stderr)
        print("If GitHub reported that sign-in is required, run gh auth login in your PowerShell window first.",
              file=sys.stderr)
        raise SystemExit(1)
