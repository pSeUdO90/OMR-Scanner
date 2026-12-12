"""Private GitHub release updates; only verified software-update installers are accepted."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_REPOSITORY = "pSeUdO90/omr-software-releases"
DEFAULT_BRANCH = "main"
APP_NAME = "GV OMR App - Designed by SID"
SETTINGS = "OMR Updates.json"
MANIFEST_NAME = "omr-update.json"
MAX_PACKAGE = 1024 * 1024 * 1024


class UpdateError(ValueError):
    pass


class GitHubNotFound(UpdateError):
    pass


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6}){1,3}", value):
        raise UpdateError("Invalid OMR version in the release.")
    parts = tuple(map(int, value.split(".")))
    return parts + (0,) * (4 - len(parts))


def software_version(value):
    """Within a year, sequential releases supersede the old date-based format."""
    year, revision, day, build = version(value)
    sequential = re.fullmatch(r"[0-9]{4}\.[0-9]{3}", value) is not None
    return year, int(sequential), revision, day, build


def current_version(root):
    value = json.loads((Path(root) / "release.json").read_text(encoding="utf-8-sig"))["version"]
    version(value)
    return value


def repository(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", value):
        raise UpdateError("Enter a GitHub repository as owner/repository.")
    return value


def branch(value):
    # Accept git-style branch segments, but not revision syntax or path traversal.
    if (not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9._/-]{1,120}", value)
            or value.startswith("-") or ".." in value
            or any(not part or part.startswith(".") or part.endswith((".", ".lock"))
                   for part in value.split("/"))):
        raise UpdateError("Enter a Git branch name, such as main or releases/windows.")
    return value


def settings(root):
    path = Path(root) / SETTINGS
    saved = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    return {"repository": repository(saved.get("repository", DEFAULT_REPOSITORY)),
            "branch": branch(saved.get("branch", DEFAULT_BRANCH))}


def save_settings(root, repo, branch_name=DEFAULT_BRANCH):
    value = {"repository": repository(repo), "branch": branch(branch_name)}
    path = Path(root) / SETTINGS
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


class Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _crypt(raw, repo, encrypt):
    """Windows DPAPI binds the saved token to the current Windows user."""
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    raw_buffer = ctypes.create_string_buffer(raw)
    entropy_buffer = ctypes.create_string_buffer(repo.casefold().encode())
    source = Blob(len(raw), ctypes.cast(raw_buffer, ctypes.POINTER(ctypes.c_ubyte)))
    entropy = Blob(len(repo.encode()), ctypes.cast(entropy_buffer, ctypes.POINTER(ctypes.c_ubyte)))
    result = Blob()
    if encrypt:
        method = crypt.CryptProtectData
        method.argtypes = [ctypes.POINTER(Blob), wintypes.LPCWSTR, ctypes.POINTER(Blob), ctypes.c_void_p,
                           ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
        ok = method(ctypes.byref(source), "OMR GitHub updates", ctypes.byref(entropy), None, None, 1, ctypes.byref(result))
    else:
        method = crypt.CryptUnprotectData
        method.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.POINTER(Blob), ctypes.c_void_p,
                           ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
        ok = method(ctypes.byref(source), None, ctypes.byref(entropy), None, None, 1, ctypes.byref(result))
    if not ok:
        raise UpdateError("Windows could not open the saved update token. Enter it again in Update Settings.")
    try:
        return ctypes.string_at(result.pbData, result.cbData)
    finally:
        kernel.LocalFree(result.pbData)


def credential_path(repo):
    folder = Path(os.environ["LOCALAPPDATA"]) / "OMR Software" / "Update credentials"
    return folder / (hashlib.sha256(repository(repo).casefold().encode()).hexdigest() + ".bin")


def save_token(repo, token):
    token = token.strip()
    if not token or any(c.isspace() for c in token):
        raise UpdateError("Enter a valid GitHub read-access token.")
    path = credential_path(repo)
    encrypted = _crypt(token.encode(), repo, True)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(encrypted)
    os.replace(temporary, path)


def read_token(repo):
    path = credential_path(repo)
    return _crypt(path.read_bytes(), repo, False).decode() if path.exists() else ""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def allowed_download(url):
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").lower()
    return (parsed.scheme == "https" and not parsed.username and not parsed.password
            and parsed.port in (None, 443)
            and (host == "github.com" or host.endswith(".githubusercontent.com")))


def github_tls_context():
    if sys.platform == "win32":
        # Windows can build the issuer chain (including missing intermediates)
        # using its native trust policy, as it does for curl with Schannel.
        import truststore

        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    return ssl.create_default_context()


def open_github(url, token, binary=False):
    """Never forward the Authorization header to a release-asset redirect."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc != "api.github.com":
        raise UpdateError("The update API must be api.github.com over HTTPS.")
    opener = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=github_tls_context()))
    headers = {"Accept": "application/octet-stream" if binary else "application/vnd.github+json",
               "User-Agent": "OMR-Software-Updater", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = "Bearer " + token
    for redirect in range(6):
        try:
            return opener.open(urllib.request.Request(url, headers=headers), timeout=30)
        except urllib.error.HTTPError as error:
            if error.code in (301, 302, 303, 307, 308):
                target = urllib.parse.urljoin(url, error.headers.get("Location", ""))
                error.close()
                if not binary or not allowed_download(target):
                    raise UpdateError("GitHub returned an unexpected download address.") from None
                url = target
                headers = {"Accept": "application/octet-stream", "User-Agent": "OMR-Software-Updater"}
                continue
            code = error.code
            error.close()
            if code in (401, 403):
                raise UpdateError("GitHub refused access. Check the token, its expiry and repository Contents: Read permission in Update Settings.") from None
            if code == 404:
                raise GitHubNotFound("No published update is accessible. Check the repository and read access, or ask the owner to publish the first update.") from None
            raise UpdateError(f"GitHub update check failed (HTTP {code}). Please try again later.") from None
        except OSError as error:
            reason = error.reason if isinstance(error, urllib.error.URLError) else error
            if isinstance(reason, ssl.SSLCertVerificationError):
                raise UpdateError(
                    "GitHub's HTTPS certificate could not be verified. "
                    "Check the system date and have your IT administrator check Windows certificate trust."
                ) from None
            raise UpdateError("Could not reach GitHub. Check the internet connection and try again.") from None
    raise UpdateError("Too many GitHub download redirects.")


def _json_document(url, token, binary=False, *, limit=65536):
    with open_github(url, token, binary) as response:
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise UpdateError("The update document is too large.")
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeError):
        raise UpdateError("The update manifest is not valid JSON.") from None
    if not isinstance(value, dict):
        raise UpdateError("Invalid GitHub update metadata.")
    return value


def asset_url(repo, asset):
    ident = asset.get("id")
    if type(ident) is not int or ident < 1:
        raise UpdateError("Invalid GitHub asset identifier.")
    return f"https://api.github.com/repos/{repository(repo)}/releases/assets/{ident}"


def select_update(release, manifest, installed, repo):
    """Validate every downloaded value before it may become an executable command."""
    if release.get("draft") or release.get("prerelease"):
        raise UpdateError("Only published stable OMR releases can be installed.")
    target = manifest.get("version")
    if (manifest.get("schema") != 1 or manifest.get("product") != "OMR Software"
            or manifest.get("kind") != "software-update" or manifest.get("architecture") != "windows-x64"
            or release.get("tag_name") != "v" + str(target)):
        raise UpdateError("This release is not a compatible OMR software-only update.")
    if software_version(target) <= software_version(installed):
        return None
    package = manifest.get("package", {})
    expected_name = f"OMR-Software-Update-{target}-Windows-x64.exe"
    if (package.get("name") != expected_name or type(package.get("size")) is not int
            or not 0 < package["size"] <= MAX_PACKAGE
            or not re.fullmatch(r"[0-9a-f]{64}", package.get("sha256", ""))):
        raise UpdateError("The software update package details are invalid.")
    matches = [a for a in release.get("assets", []) if a.get("name") == expected_name]
    if len(matches) != 1 or matches[0].get("size") != package["size"] or matches[0].get("state") != "uploaded":
        raise UpdateError("The published update package is missing or incomplete.")
    asset = matches[0]
    if asset.get("digest") and asset["digest"] != "sha256:" + package["sha256"]:
        raise UpdateError("The package checksum does not match GitHub's release record.")
    return {"version": target, "package": package, "url": asset_url(repo, asset),
            "repository": repo, "notes": str(manifest.get("notes", ""))[:2000]}


def check_update(root, *, tag=None):
    repo = settings(root)["repository"]
    token = read_token(repo)
    if not token:
        raise UpdateError("Set the private repository read-access token in Update Settings first.")
    if tag is not None:
        if not isinstance(tag, str) or not tag.startswith("v"):
            raise UpdateError("Invalid software release tag.")
        version(tag[1:])
    route = "latest" if tag is None else "tags/" + urllib.parse.quote(tag, safe="")
    release = _json_document(f"https://api.github.com/repos/{repo}/releases/{route}", token)
    # Latest stable release tag is enough to report already current without downloading its manifest.
    found_tag = release.get("tag_name")
    if not isinstance(found_tag, str):
        raise UpdateError("GitHub did not return a valid Windows release tag.")
    if tag is not None and found_tag != tag:
        raise UpdateError("GitHub returned a different software release than the Git catalog requested.")
    if not release.get("draft") and not release.get("prerelease") and found_tag.startswith("v"):
        if software_version(found_tag[1:]) <= software_version(current_version(root)):
            return None
    assets = [a for a in release.get("assets", []) if a.get("name") == MANIFEST_NAME]
    if len(assets) != 1 or not 0 < assets[0].get("size", 0) <= 65536:
        raise UpdateError("This release does not contain a complete OMR update manifest.")
    manifest = _json_document(asset_url(repo, assets[0]), token, True)
    return select_update(release, manifest, current_version(root), repo)


def download_update(update, folder, progress=lambda message: None):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    package = update["package"]
    if shutil.disk_usage(folder).free < package["size"] * 5 + 100 * 1024 * 1024:
        raise UpdateError("There is not enough free space to download, install and back up this update.")
    target = folder / package["name"]
    if target.name != package["name"] or target.suffix != ".exe":
        raise UpdateError("Invalid update filename.")
    partial = target.with_suffix(".part")
    digest = hashlib.sha256()
    size = 0
    try:
        with open_github(update["url"], read_token(update["repository"]), True) as response, partial.open("wb") as output:
            while block := response.read(1024 * 1024):
                size += len(block)
                if size > package["size"]:
                    raise UpdateError("The downloaded update is larger than the published package.")
                digest.update(block)
                output.write(block)
                progress(f"Downloading update: {size * 100 // package['size']}%")
        if size != package["size"] or digest.hexdigest() != package["sha256"]:
            raise UpdateError("Update verification failed. The incomplete or changed download was not run.")
        os.replace(partial, target)
        return target
    finally:
        partial.unlink(missing_ok=True)


def discard_download(installer):
    """Best-effort cleanup of a verified download never passed to the installer."""
    path = Path(installer).resolve()
    folder = path.parent
    if (folder.parent != Path(tempfile.gettempdir()).resolve()
            or not folder.name.startswith("OMR-Update-Download-")
            or not path.name.startswith("OMR-Software-Update-") or path.suffix.lower() != ".exe"):
        return
    try:
        path.unlink(missing_ok=True)
        folder.rmdir()
    except OSError:
        pass


def begin_handoff(root, data, installer, update, parent_pid=None):
    root, data, installer = Path(root).resolve(), Path(data).resolve(), Path(installer).resolve()
    # The helper must outlive the installed interpreter and must never run inside the folder being replaced.
    helper = root / "scripts/OMR-Update-Handoff.exe"
    if not helper.is_file() or not (data / "database/omr.db").is_file():
        raise UpdateError("The update helper or selected database is missing. Nothing was replaced.")
    with installer.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != update["package"]["sha256"]:
        raise UpdateError("The prepared update changed; check for updates again.")
    outside = Path(tempfile.mkdtemp(prefix="OMR-Update-Handoff-"))
    staged_helper = outside / helper.name
    try:
        shutil.copy2(helper, staged_helper)
        job = {"program": str(root), "data": str(data), "installer": str(installer),
               "sha256": update["package"]["sha256"], "version": update["version"],
               "parent_pid": parent_pid or os.getpid(), "result": str(outside / "install-result.json")}
        job_file = outside / "job.json"
        job_file.write_text(json.dumps(job), encoding="utf-8")
        subprocess.Popen([str(staged_helper), str(job_file)], cwd=outside, creationflags=0x08000000)
    except Exception:
        shutil.rmtree(outside, ignore_errors=True)
        raise
    return outside
