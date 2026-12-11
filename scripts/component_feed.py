"""Discover and prepare independently selectable Windows updates from GitHub Git."""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
from urllib.parse import quote, urlencode

import github_updater as updater

CATALOG = "omr-components.json"
COMPONENTS = ("software", "database", "layouts")
PAYLOAD_LIMIT = 512 * 1024
MANIFEST_LIMIT = 32 * 1024


def _contents(repo, path, commit, token, limit):
    endpoint = f"https://api.github.com/repos/{repo}/contents/{quote(path, safe='/')}?{urlencode({'ref': commit})}"
    value = updater._json_document(endpoint, token, limit=limit * 2 + 4096)
    if value.get("type") != "file" or value.get("encoding") != "base64":
        raise updater.UpdateError("The Git update file was not returned as a regular file.")
    if type(value.get("size")) is not int or not 0 < value["size"] <= limit:
        raise updater.UpdateError("The Git update file is missing or too large.")
    try:
        data = base64.b64decode("".join(value["content"].split()), validate=True)
    except (AttributeError, KeyError, TypeError, ValueError, binascii.Error):
        raise updater.UpdateError("GitHub returned an unreadable Git update file.") from None
    if len(data) != value["size"]:
        raise updater.UpdateError("The Git update file has the wrong size.")
    return data


def _document(data):
    try:
        value = json.loads(data)
    except (ValueError, UnicodeError, RecursionError):
        raise updater.UpdateError("Git update metadata is not valid JSON.") from None
    if not isinstance(value, dict) or type(value.get("schema")) is not int or value["schema"] != 1:
        raise updater.UpdateError("This Git update format is not supported.")
    return value


def _entry(key, value):
    if not isinstance(value, dict):
        raise updater.UpdateError(f"Invalid Git catalog entry for {key}.")
    updater.version(value.get("version"))
    digest = value.get("sha256")
    if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise updater.UpdateError(f"Invalid checksum for the {key} update.")
    notes = value.get("notes", "")
    if not isinstance(notes, str) or len(notes) > 2000:
        raise updater.UpdateError(f"Invalid release notes for the {key} update.")
    entry = {"version": value["version"], "notes": notes, "sha256": digest}
    if key != "software":
        path = value.get("path")
        # Restrict fetches to versioned, non-executable update payloads.
        if (not isinstance(path, str) or len(path) > 160
                or not re.fullmatch(r"updates/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_.-]+\.json", path)
                or ".." in path):
            raise updater.UpdateError(f"Invalid repository path for the {key} update.")
        entry["path"] = path
        minimum = value.get("minimum_software")
        if minimum is not None:
            updater.version(minimum)
            entry["minimum_software"] = minimum
    return entry


def check_components(root, data):
    """Return Git catalog entries newer than the running software or the local DB receipts."""
    config = updater.settings(root)
    repo, branch = config["repository"], config["branch"]
    token = updater.read_token(repo)
    # Public Git catalogs can be read anonymously; private ones need saved read access.
    commit_info = updater._json_document(
        f"https://api.github.com/repos/{repo}/commits/{quote(branch, safe='')}", token
    )
    commit = commit_info.get("sha")
    if not isinstance(commit, str) or not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise updater.UpdateError("GitHub did not return a valid commit for the configured branch.")
    channel = f"{repo.lower()}#{branch}"
    result = {"channel": channel, "repo": repo, "commit": commit, "components": {}, "legacy": False}
    try:
        raw = _contents(repo, CATALOG, commit, token, MANIFEST_LIMIT)
    except updater.GitHubNotFound:
        # A previously configured release-only channel remains usable.
        result["legacy"] = True
        old = updater.check_update(root)
        if old is not None:
            result["components"]["software"] = {
                "version": old["version"], "notes": old["notes"], "release_update": old,
            }
        return result
    manifest = _document(raw)
    entries = manifest.get("components")
    if manifest.get("product") != "OMR Software" or not isinstance(entries, dict) or set(entries) - set(COMPONENTS):
        raise updater.UpdateError("The Git catalog does not describe supported OMR components.")
    installed = {"software": updater.current_version(root)}
    if any(key in entries for key in ("database", "layouts")):
        from component_data import installed_components
        installed.update(installed_components(Path(data) / "database" / "omr.db", channel))
    for key in COMPONENTS:
        if key in entries:
            entry = _entry(key, entries[key])
            order = updater.software_version if key == "software" else updater.version
            if order(entry["version"]) > order(installed.get(key, "0.0")):
                result["components"][key] = entry
    return result


def prepare_components(root, catalog, selected, progress=lambda message: None):
    """Fetch only selected entries, all pinned to the snapshot the user reviewed."""
    choices = set(selected)
    items = catalog["components"]
    if not choices or choices - set(items) or choices - set(COMPONENTS):
        raise updater.UpdateError("Select one or more updates from the current Git catalog.")
    current = updater.current_version(root)
    repo = catalog["repo"]
    config = updater.settings(root)
    if catalog["channel"] != f"{config['repository'].lower()}#{config['branch']}":
        raise updater.UpdateError("The update channel changed. Check for updates again.")
    data = {}
    if choices & {"database", "layouts"}:
        token = updater.read_token(repo)
        for key in ("database", "layouts"):
            if key not in choices:
                continue
            entry = items[key]
            minimum = entry.get("minimum_software")
            if minimum and updater.software_version(current) < updater.software_version(minimum):
                raise updater.UpdateError(
                    f"The {key} update needs software {minimum} or newer. Update Software first, then check again."
                )
            progress(f"Downloading the {key} update from GitHub…")
            raw = _contents(repo, entry["path"], catalog["commit"], token, PAYLOAD_LIMIT)
            if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
                raise updater.UpdateError(f"The {key} update checksum does not match the Git catalog.")
            data[key] = {"version": entry["version"], "payload": _document(raw)}
    software = None
    if "software" in choices:
        entry = items["software"]
        update = entry.get("release_update") if catalog["legacy"] else updater.check_update(root, tag="v" + entry["version"])
        if (update is None or update["version"] != entry["version"]
                or not catalog["legacy"] and update["package"]["sha256"] != entry["sha256"]):
            raise updater.UpdateError("The Windows package does not match the selected update. Check for updates again.")
        folder = Path(tempfile.mkdtemp(prefix="OMR-Update-Download-"))
        try:
            software = (updater.download_update(update, folder, progress), update)
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise
    return {"software": software, "data": data}
