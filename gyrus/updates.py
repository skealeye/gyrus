"""The update check: once a day, ask GitHub for the latest release; offer it; download, verify and install it.

Nothing here touches the network on its own: the HTTP client is injected (`http_get(url, timeout) -> (status, bytes)`).
Only the installed app checks; from source there is no network call at all (users pull from git). A failed or 404
answer is treated like being offline (silent, tried again tomorrow).

Installing (v1.0.46) is one click and needs no wizard: the installer is downloaded and verified, then Gyrus closes
through its normal close flow. Only once that close is confirmed (DesktopApi.quit -> start_pending) is a small hidden
PowerShell helper started outside Gyrus's process tree. It waits for this Gyrus to exit, re-checks the installer's
SHA-256 while holding it open, runs it silently, then starts the installed Gyrus again, logging each step to update.log
in the data folder. If Gyrus is still running 10 minutes later it gives up without installing. Cancelling the close
dialog drops the pending update (cancel): no helper is ever started.
"""

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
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
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
GIVE_UP_MS = 600_000  # the helper waits this long for Gyrus to close, then gives up without installing
SILENT = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-"
# packaging/gyrus.iss: the AppId's Uninstall key (per user). Its InstallLocation is where Setup put Gyrus.exe.
UNINSTALL_KEY = r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{AD7AFB3F-7196-4BAE-8249-A9568510FD12}_is1"
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_BREAKAWAY_FROM_JOB = 0x01000000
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


def file_sha256(file) -> str:
    return hashlib.sha256(Path(file).read_bytes()).hexdigest()


def listed_sha256(sums_text: str, name: str) -> str | None:
    """The SHA256SUMS digest listed for exactly this file name (lowercase), or None."""
    for line in sums_text.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and parts[1].lstrip("*") == name:
            return parts[0].lower()
    return None


def verify(file, sums_text: str, name: str) -> bool:
    """True when the SHA-256 of file equals the SHA256SUMS line for exactly this file name."""
    try:
        digest = file_sha256(file)
    except OSError:
        return False
    return listed_sha256(sums_text, name) == digest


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


def ps_literal(value) -> str:
    """A PowerShell single-quoted string: nothing inside expands. PowerShell also takes the typographic single quotes as
    quotes, so every kind is doubled."""
    text = str(value)
    for q in "'\u2018\u2019\u201a\u201b":
        text = text.replace(q, q + q)
    return "'" + text + "'"


def helper_script(installer, sha256: str, pid: int, app_exe, log_file, setup_log) -> str:
    """The helper's PowerShell: wait for Gyrus (pid) to exit, or give up after GIVE_UP_MS without installing; re-check
    the installer's SHA-256 on a handle that keeps it from being changed; run it silently; start Gyrus again from where
    Setup installed it (the Uninstall key's InstallLocation, else app_exe). Every value is checked or quoted."""
    if not isinstance(sha256, str) or not _SHA256.match(sha256):
        raise ValueError("sha256 must be 64 lowercase hex digits")
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        raise ValueError("pid must be a positive int")
    setup_args = f"{SILENT} /LOG=\"{setup_log}\""
    if '"' in str(setup_log):
        raise ValueError("setup_log can't contain a quote")
    return "\n".join([
        "$ErrorActionPreference = 'Stop'",
        f"$log = {ps_literal(log_file)}",
        "function Log([string]$m) { try { Add-Content -LiteralPath $log -Encoding UTF8 -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '  ' + $m) } catch {} }",
        f"$setup = {ps_literal(installer)}",
        f"$exe = {ps_literal(app_exe)}",
        "try {",
        f"  Log ('Update: waiting for Gyrus (process {pid}) to close')",
        f"  $p = Get-Process -Id {pid} -ErrorAction SilentlyContinue",
        f"  if ($p -and -not $p.WaitForExit({GIVE_UP_MS})) {{",
        "    Log 'Gyrus was still open after 10 minutes (the close was cancelled?): not installing'",
        "    exit 2",
        "  }",
        "  Log 'Gyrus has closed'",
        "  Start-Sleep -Seconds 2",
        "  $fs = $null",
        "  try {",
        "    # Opened read-only, sharing read only: nobody can change or replace the file while it is checked and run.",
        "    $fs = [System.IO.File]::Open($setup, 'Open', 'Read', 'Read')",
        "    $sha = [System.Security.Cryptography.SHA256]::Create()",
        "    $hash = -join ($sha.ComputeHash($fs) | ForEach-Object { $_.ToString('x2') })",
        f"    if ($hash -ne '{sha256}') {{",
        "      Log 'The installer no longer matches its checksum: not running it'",
        "    } else {",
        "      Log ('Installing ' + $setup + ' silently')",
        f"      $r = Start-Process -FilePath $setup -ArgumentList {ps_literal(setup_args)} -Wait -PassThru",
        "      Log ('Setup exited with ' + $r.ExitCode)",
        "    }",
        "  } catch {",
        "    Log ('Could not check or run the installer: ' + $_)",
        "  } finally {",
        "    if ($fs) { $fs.Dispose() }",
        "    Remove-Item -LiteralPath $setup -Force -ErrorAction SilentlyContinue",
        "  }",
        "  $target = $exe",
        f"  $k = Get-ItemProperty -LiteralPath {ps_literal(UNINSTALL_KEY)} -ErrorAction SilentlyContinue",
        "  if ($k -and $k.InstallLocation) {",
        "    $c = Join-Path $k.InstallLocation 'Gyrus.exe'",
        "    if (Test-Path -LiteralPath $c) { $target = $c }",
        "  }",
        "  Log ('Starting ' + $target)",
        "  Start-Process -FilePath $target -WorkingDirectory $env:USERPROFILE",
        "  Log 'Update done'",
        "} catch {",
        "  Log ('Update helper failed: ' + $_)",
        "}",
    ])


def helper_command(script: str, system_root=None) -> list[str]:
    """Hidden Windows PowerShell from System32 (never looked up on PATH), the script passed encoded: no quoting issues."""
    root = system_root or os.environ.get("SystemRoot") or r"C:\Windows"
    exe = os.path.join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return [exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
            "-EncodedCommand", encoded]


def start_detached(argv, popen=subprocess.Popen, env=None, log=None):
    """Start argv with no console, in its own process group and, when allowed, outside Gyrus's job, so it outlives
    Gyrus. The bundle's own environment variables are dropped so the Gyrus it starts later is a fresh app."""
    env = dict(os.environ if env is None else env)
    for k in [k for k in env if k.upper().startswith(("_PYI", "_MEI"))]:
        del env[k]
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    base = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    kw = dict(close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    try:
        return popen(argv, creationflags=base | CREATE_BREAKAWAY_FROM_JOB, **kw)
    except OSError:  # in a job that doesn't allow breakaway: still detached, which is enough outside such a job
        if log:
            log("Couldn't start the helper outside Gyrus's job; started it detached inside it")
        return popen(argv, creationflags=base, **kw)


class Updater:
    def __init__(self, store, version: str, frozen: bool, http_get, now=time.time, temp_dir=None, launch=None,
                 pid=None, app_exe=None, log_dir=None):
        self._store = store
        self._version = version
        self._frozen = frozen
        self._http = http_get
        self._now = now
        self._temp = Path(temp_dir) if temp_dir else Path(tempfile.gettempdir()) / "Gyrus-Update"
        self._launch = launch or (lambda argv: start_detached(argv, log=self._log))  # tests inject a recorder
        self._pid = pid if pid is not None else os.getpid()
        self._app_exe = app_exe or sys.executable  # Gyrus.exe in the installed app
        self._log_dir = Path(log_dir) if log_dir else None
        self._pending: tuple[list[str], Path] | None = None  # (helper command, installer) until the close is confirmed
        self._lock = threading.Lock()  # pywebview calls each api method on its own thread: one install at a time

    def _logs(self) -> Path:
        if self._log_dir is None:
            from gyrus.app import data_dir
            self._log_dir = data_dir()
        return self._log_dir

    def _log(self, message: str) -> None:
        try:
            with open(self._logs() / "update.log", "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "  " + message + "\n")
        except OSError:
            pass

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
            self._pending = None  # its file is the one being removed
            try:
                path.unlink()
            except OSError:
                pass
        return {"ok": False, "message": BAD_DOWNLOAD}

    def cancel(self) -> bool:
        """The close was cancelled: drop the pending update (no helper was started). True if there was one."""
        with self._lock:
            pending, self._pending = self._pending, None
        if pending is None:
            return False
        self._unlink(pending[1])
        self._log("Update cancelled: Gyrus wasn't closed")
        return True

    def start_pending(self) -> bool:
        """The close is confirmed (Gyrus is quitting): start the helper that installs once this process has exited.
        True if one was started."""
        with self._lock:
            pending, self._pending = self._pending, None
        if pending is None:
            return False
        argv, installer = pending
        try:
            self._launch(argv)
        except Exception as e:
            self._log(f"Couldn't start the update helper: {e}")
            self._unlink(installer)
            return False
        self._log("Started the update helper: it installs once Gyrus has exited")
        return True

    @staticmethod
    def _unlink(path: Path) -> None:
        try:
            path.unlink()
        except OSError:
            pass

    def install(self) -> dict:
        """Download the found installer, verify size and SHA-256, then start the helper that installs it silently once
        Gyrus has closed. Any mismatch deletes the file and never runs it. The caller then quits through the normal
        close flow."""
        if not self._lock.acquire(blocking=False):
            return {"ok": False, "message": "An update is already downloading"}
        try:
            return self._install()
        finally:
            self._lock.release()

    def _install(self) -> dict:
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
            # Hashed once, in memory: this digest is both what SHA256SUMS is checked against and what the helper
            # re-checks on the file before it runs it.
            digest = hashlib.sha256(body).hexdigest()
            sstatus, sums = self._http(found["sums"], CHECK_TIMEOUT)
            if sstatus != 200 or listed_sha256(sums.decode("utf-8", "replace"), name) != digest:
                return self._fail(path)
            self._pending = None  # a second Update replaces the first (same file)
            path.write_bytes(body)
            logs = self._logs()
            logs.mkdir(parents=True, exist_ok=True)
            script = helper_script(path, digest, self._pid, self._app_exe, logs / "update.log",
                                   logs / "update-setup.log")
            self._pending = (helper_command(script), path)
        except Exception:
            self._pending = None
            return self._fail(path)
        self._log(f"Downloaded and verified {name}; it installs once Gyrus is closed")
        return {"ok": True}
