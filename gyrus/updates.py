"""The update check: once a day, ask GitHub for the latest release; offer it; download, verify and run its installer.

Nothing here touches the network on its own: the HTTP client is injected (`http_get(url, timeout) -> (status, bytes)`).
Only the installed app checks; from source there is no network call at all (users pull from git). While the repository
is private, GitHub answers 404 to everyone: that is treated like being offline (silent, tried again tomorrow).
"""

import hashlib
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

RELEASES_URL = "https://api.github.com/repos/skealeye/gyrus/releases/latest"
CHECK_TIMEOUT = 10
DOWNLOAD_TIMEOUT = 120
DAY = 86400
BAD_DOWNLOAD = "The download didn't check out"
_VERSION = re.compile(r"^[vV]?(\d+(?:\.\d+){0,3})$")
_INSTALLER = re.compile(r"^Gyrus-Setup-[0-9A-Za-z.\-]+\.exe$")
_SUMS = "SHA256SUMS"
# Where a release download may come from: the repo's own release path on github.com (what the API's
# browser_download_url is) and GitHub's asset hosts (where github.com redirects it).
_REPO_PREFIX = urlparse(RELEASES_URL).path.removesuffix("/releases/latest").removeprefix("/repos") + "/releases/download/"
_ASSET_HOSTS = ("objects.githubusercontent.com", "release-assets.githubusercontent.com")


def parse_version(text) -> tuple[int, ...] | None:
    """"v1.2.0" or "1.2.0" -> (1, 2, 0); anything else (prerelease suffixes included) -> None."""
    m = _VERSION.match(text.strip()) if isinstance(text, str) else None
    return tuple(int(p) for p in m.group(1).split(".")) if m else None


def _padded(v: tuple[int, ...]) -> tuple[int, ...]:
    return v + (0,) * (4 - len(v))


def is_newer(remote, local) -> bool:
    """True only when both parse and remote is greater; malformed is never newer."""
    r, l = parse_version(remote), parse_version(local)
    return r is not None and l is not None and _padded(r) > _padded(l)


def due(last_checked, now: float) -> bool:
    """A check is due when none has completed in the last day (a missing or unreadable stamp counts as never)."""
    if isinstance(last_checked, bool) or not isinstance(last_checked, (int, float)):
        return True
    return now - last_checked >= DAY or last_checked > now + DAY  # a stamp from the far future is bogus


def trusted_download_url(url) -> bool:
    """True for an https URL on github.com under this repo's release downloads, or on a GitHub asset host.
    Checked when a release is found and again at install, whatever settings.json holds."""
    if not isinstance(url, str):
        return False
    try:
        u = urlparse(url)
        host, port = u.hostname, u.port
    except ValueError:
        return False
    if u.scheme != "https" or u.username is not None or u.password is not None or port not in (None, 443):
        return False
    if host in _ASSET_HOSTS:
        return True
    return host == "github.com" and u.path.startswith(_REPO_PREFIX) and ".." not in u.path.split("/")


class GithubRedirects(urllib.request.HTTPRedirectHandler):
    """A download may only be redirected to https on GitHub's hosts."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urlparse(newurl)
        if u.scheme != "https" or u.hostname not in ("github.com", *_ASSET_HOSTS):
            raise urllib.error.HTTPError(newurl, code, f"redirect to {u.hostname} refused", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _asset(release: dict, match) -> dict | None:
    for a in release.get("assets") or []:
        if isinstance(a, dict) and isinstance(a.get("name"), str) and match(a["name"]) \
                and trusted_download_url(a.get("browser_download_url")):
            return a
    return None


def _pick(release) -> tuple[dict, dict] | None:
    if not isinstance(release, dict) or release.get("prerelease") or release.get("draft"):
        return None
    inst, sums = _asset(release, _INSTALLER.match), _asset(release, lambda n: n == _SUMS)
    return (inst, sums) if inst and sums else None


def pick_assets(release) -> tuple[str, str] | None:
    """(installer_url, sums_url) of a final release, or None for a prerelease, a draft or missing assets."""
    p = _pick(release)
    return (p[0]["browser_download_url"], p[1]["browser_download_url"]) if p else None


def verify(file, sums_text: str, name: str) -> bool:
    """True when the SHA-256 of file equals the SHA256SUMS line for exactly this file name."""
    try:
        digest = hashlib.sha256(Path(file).read_bytes()).hexdigest()
    except OSError:
        return False
    for line in sums_text.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and parts[1].lstrip("*") == name:
            return parts[0].lower() == digest
    return False


def make_http_get(version: str):
    """The real client: urllib, GitHub's headers, redirects followed. Returns (status, body); an HTTP error is its code."""
    def http_get(url: str, timeout: float):
        headers = {"User-Agent": f"Gyrus/{version}"}
        if urlparse(url).hostname == "api.github.com":
            headers["Accept"] = "application/vnd.github+json"
        try:
            opener = urllib.request.build_opener(GithubRedirects)
            with opener.open(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, b""
    return http_get


class Updater:
    def __init__(self, store, version: str, frozen: bool, http_get, now=time.time, temp_dir=None, launch=None):
        self._store = store
        self._version = version
        self._frozen = frozen
        self._http = http_get
        self._now = now
        self._temp = Path(temp_dir) if temp_dir else Path(tempfile.gettempdir()) / "Gyrus-Update"
        self._launch = launch or os.startfile  # ShellExecute: SmartScreen applies as for any download

    def supported(self) -> bool:
        return bool(self._frozen)

    def _load(self) -> dict:
        try:
            return self._store.load()
        except OSError:
            return {}

    def _save(self, patch: dict) -> None:
        try:
            self._store.update(patch)
        except OSError:
            pass

    def _result(self, found: dict, data: dict) -> dict:
        v = found["version"]
        d = data.get("updateDismissed")
        return {"status": "available", "version": v, "dismissed": isinstance(d, str) and not is_newer(v, d)}

    def check(self, force: bool = False) -> dict:
        """status: off (source), skipped (switched off or not due), available (+version, dismissed), current, silent
        (a failed background check) or error (a failed Check now)."""
        if not self._frozen:
            return {"status": "off"}
        data = self._load()
        if not force:
            if data.get("updateCheck") is False:
                return {"status": "skipped"}
            if not due(data.get("updateLastChecked"), self._now()):
                found = data.get("updateFound")
                if isinstance(found, dict) and is_newer(found.get("version"), self._version):
                    return self._result(found, data)
                return {"status": "skipped"}
        release = None
        try:
            status, body = self._http(RELEASES_URL, CHECK_TIMEOUT)
            if status == 200:
                release = json.loads(body.decode("utf-8"))
        except Exception:
            release = None
        patch: dict = {"updateLastChecked": self._now()}
        if not isinstance(release, dict):
            self._save(patch)
            return {"status": "error" if force else "silent"}
        picked = _pick(release)
        tag = release.get("tag_name")
        if picked is None or not is_newer(tag, self._version):
            patch["updateFound"] = None
            self._save(patch)
            return {"status": "current"}
        v = ".".join(str(p) for p in parse_version(tag))
        found = {"version": v, "installer": picked[0]["browser_download_url"], "name": picked[0]["name"],
                 "size": picked[0].get("size"), "sums": picked[1]["browser_download_url"]}
        patch["updateFound"] = found
        self._save(patch)
        return self._result(found, {**data, **patch})

    def dismiss(self, version) -> None:
        if isinstance(version, str) and parse_version(version):
            self._save({"updateDismissed": version})

    def _fail(self, path: Path | None) -> dict:
        if path is not None:
            try:
                path.unlink()
            except OSError:
                pass
        return {"ok": False, "message": BAD_DOWNLOAD}

    def install(self) -> dict:
        """Download the found installer, verify size and SHA-256, then start it. Any mismatch deletes the file and never
        runs it. The caller then quits through the normal close flow."""
        if not self._frozen:
            return {"ok": False, "message": "Updates come from git when running from source"}
        found = self._load().get("updateFound")
        if not isinstance(found, dict) or not is_newer(found.get("version"), self._version):
            return {"ok": False, "message": "There is no update to install"}
        name = found.get("name")
        if not isinstance(name, str) or not _INSTALLER.match(name):
            return self._fail(None)
        if not (trusted_download_url(found.get("installer")) and trusted_download_url(found.get("sums"))):
            return self._fail(None)  # settings.json is not trusted: only GitHub's own release URLs are fetched
        path = self._temp / name
        try:
            self._temp.mkdir(parents=True, exist_ok=True)
            status, body = self._http(found["installer"], DOWNLOAD_TIMEOUT)
            if status != 200 or not body or (isinstance(found.get("size"), int) and found["size"] != len(body)):
                return self._fail(None)
            path.write_bytes(body)
            sstatus, sums = self._http(found["sums"], CHECK_TIMEOUT)
            if sstatus != 200 or not verify(path, sums.decode("utf-8", "replace"), name):
                return self._fail(path)
            self._launch(path)
        except Exception:
            return self._fail(path)
        return {"ok": True}
