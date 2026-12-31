"""The update check. No test touches the network (http_get is injected) or the real settings, temp folder or installer."""

import hashlib
import json

import pytest

from gyrus import updates
from gyrus.settings import SettingsStore

NOW = 1_800_000_000.0
NAME = "Gyrus-Setup-1.2.0.exe"
BODY = b"installer bytes"
SHA = hashlib.sha256(BODY).hexdigest()


BASE = "https://github.com/skealeye/gyrus/releases/download/v1.2.0"


def release(tag="v1.2.0", prerelease=False, draft=False, size=len(BODY), base=BASE):
    return {"tag_name": tag, "prerelease": prerelease, "draft": draft, "assets": [
        {"name": NAME, "browser_download_url": f"{base}/{NAME}", "size": size},
        {"name": "SHA256SUMS", "browser_download_url": f"{base}/SHA256SUMS", "size": 90},
    ]}


class Http:
    """Fake http_get: url -> (status, bytes) or an exception; records every call."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, url, timeout):
        self.calls.append(url)
        r = self.routes[url]
        if isinstance(r, Exception):
            raise r
        return r


API = updates.RELEASES_URL


APP_EXE = r"C:\Apps\Gyrus\Gyrus.exe"
PID = 4321


def make(tmp_path, routes, frozen=True, version="1.0.0", launched=None, settings=None):
    store = SettingsStore(tmp_path / "settings.json")
    if settings:
        store.update(settings)
    http = Http(routes)
    up = updates.Updater(store, version, frozen, http, now=lambda: NOW, temp_dir=tmp_path / "tmp",
                         launch=(launched.append if launched is not None else (lambda p: None)),
                         pid=PID, app_exe=APP_EXE, log_dir=tmp_path / "data")
    return up, store, http


def json_resp(rel, status=200):
    return (status, json.dumps(rel).encode())


def test_is_newer_cases():
    assert updates.is_newer("v1.2.0", "1.1.9")
    assert updates.is_newer("1.10.0", "1.9.0")
    assert not updates.is_newer("1.0.0", "1.1.0")
    assert not updates.is_newer("v1.0.0", "1.0.0")
    for bad in ("", "latest", "1.x", "1.2.0-beta", None, "v"):
        assert not updates.is_newer(bad, "1.0.0")
    assert not updates.is_newer("2.0.0", "garbage")


def test_pick_assets():
    assert updates.pick_assets(release()) == (f"{BASE}/{NAME}", f"{BASE}/SHA256SUMS")
    assert updates.pick_assets(release(prerelease=True)) is None
    assert updates.pick_assets(release(draft=True)) is None
    r = release()
    r["assets"] = r["assets"][:1]
    assert updates.pick_assets(r) is None


def test_once_a_day():
    assert updates.due(None, NOW)
    assert updates.due("junk", NOW)
    assert not updates.due(NOW - 3600, NOW)
    assert updates.due(NOW - 86400, NOW)


def test_check_once_a_day_and_force_bypasses(tmp_path):
    up, store, http = make(tmp_path, {API: json_resp(release())})
    assert up.check(False)["status"] == "available"
    assert store.load()["updateLastChecked"] == NOW
    assert len(http.calls) == 1
    again = up.check(False)  # same day: no request, the note still shows from what was found
    assert len(http.calls) == 1 and again["status"] == "available" and again["version"] == "1.2.0"
    up.check(True)
    assert len(http.calls) == 2


def test_switch_off_skips_unless_forced(tmp_path):
    up, store, http = make(tmp_path, {API: json_resp(release("v1.0.0"))}, settings={"updateCheck": False})
    assert up.check(False)["status"] == "skipped" and http.calls == []
    assert "updateLastChecked" not in store.load()  # a skipped run does not count
    assert up.check(True)["status"] == "current"


def test_404_is_silent(tmp_path):
    up, store, _ = make(tmp_path, {API: (404, b"{}")})
    assert up.check(False)["status"] == "silent"
    assert store.load()["updateLastChecked"] == NOW  # an attempt, so not retried until tomorrow
    up2, _, _ = make(tmp_path, {API: (404, b"{}")})
    assert up2.check(True)["status"] == "error"  # Check now says so


def test_network_error_is_silent(tmp_path):
    up, store, _ = make(tmp_path, {API: OSError("offline")})
    assert up.check(False)["status"] == "silent"
    assert store.load()["updateLastChecked"] == NOW
    assert up.check(True)["status"] == "error"


def test_prerelease_and_older_are_not_offered(tmp_path):
    up, _, _ = make(tmp_path, {API: json_resp(release("v9.0.0", prerelease=True))})
    assert up.check(True)["status"] == "current"
    up2, _, _ = make(tmp_path, {API: json_resp(release("v0.5.0"))})
    assert up2.check(True)["status"] == "current"


def test_later_hides_until_a_newer_version(tmp_path):
    up, store, _ = make(tmp_path, {API: json_resp(release("v1.2.0"))})
    assert up.check(True) == {"status": "available", "version": "1.2.0", "dismissed": False}
    up.dismiss("1.2.0")
    assert store.load()["updateDismissed"] == "1.2.0"
    assert up.check(True)["dismissed"] is True
    up2, _, _ = make(tmp_path, {API: json_resp(release("v1.3.0"))}, settings={"updateDismissed": "1.2.0"})
    assert up2.check(True)["dismissed"] is False


def test_off_when_source(tmp_path):
    up, store, http = make(tmp_path, {}, frozen=False)
    assert up.check(False)["status"] == "off"
    assert up.check(True)["status"] == "off"
    assert up.install()["ok"] is False
    assert http.calls == [] and store.load() == {}
    assert up.supported() is False


def _found(tmp_path, routes, launched):
    routes = {API: json_resp(release()), **routes}
    up, store, http = make(tmp_path, routes, launched=launched)
    assert up.check(True)["status"] == "available"
    return up, http


SUMS_URL = f"{BASE}/SHA256SUMS"
EXE_URL = f"{BASE}/{NAME}"


GOOD = {EXE_URL: (200, BODY), SUMS_URL: (200, f"{SHA}  {NAME}\n".encode())}


def test_verified_download_starts_the_silent_helper_only_once_the_close_is_confirmed(tmp_path):
    launched = []
    up, _ = _found(tmp_path, GOOD, launched)
    assert up.install() == {"ok": True}
    path = tmp_path / "tmp" / NAME
    assert path.read_bytes() == BODY
    assert launched == []  # nothing runs while Gyrus may still be asked to stay open
    assert up.start_pending() is True
    expected = updates.helper_command(updates.helper_script(
        path, SHA, PID, APP_EXE, tmp_path / "data" / "update.log", tmp_path / "data" / "update-setup.log"))
    assert launched == [expected]  # exactly one launch, of exactly this command: never the installer itself
    assert up.start_pending() is False and len(launched) == 1


def _decoded(argv):
    import base64
    return base64.b64decode(argv[argv.index("-EncodedCommand") + 1]).decode("utf-16-le")


def test_helper_command_is_hidden_powershell_from_system32(tmp_path):
    argv = updates.helper_command("Write-Output 1", system_root=r"C:\Windows")
    assert argv[:-1] == [r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe", "-NoProfile", "-NonInteractive",
                         "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-EncodedCommand"]
    assert _decoded(argv) == "Write-Output 1"


def test_helper_script_waits_verifies_installs_silently_and_relaunches(tmp_path):
    inst = tmp_path / "it's here" / NAME
    s = updates.helper_script(inst, SHA, PID, APP_EXE, tmp_path / "update.log", tmp_path / "setup.log")
    assert "Get-Process -Id 4321" in s and ".WaitForExit(600000)" in s  # waits for this Gyrus, up to 10 minutes
    assert "not installing" in s and "exit 2" in s  # gives up without installing
    assert "'" + str(inst).replace("'", "''") + "'" in s  # a single-quoted literal: no expansion, quote doubled
    assert f"-ne '{SHA}'" in s and "SHA256" in s  # re-checks the hash of the open file before running it
    assert "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /LOG=" in s
    assert "/TASKS" not in s.upper() and "/MERGETASKS" not in s.upper()  # Setup keeps the choices as they are
    assert updates.UNINSTALL_KEY in s and "InstallLocation" in s  # relaunch where Setup installed
    assert "Start-Process -FilePath $target" in s
    # The order: wait, verify, install, relaunch.
    assert s.index("WaitForExit") < s.index("ComputeHash") < s.index("/VERYSILENT") < s.index("Start-Process -FilePath $target")


@pytest.mark.parametrize("bad", [dict(sha256="x" * 64), dict(sha256=SHA[:-1]), dict(pid="1; calc"), dict(pid=True)])
def test_helper_script_refuses_malformed_values(tmp_path, bad):
    args = dict(installer=tmp_path / NAME, sha256=SHA, pid=PID, app_exe=APP_EXE, log_file=tmp_path / "l", setup_log=tmp_path / "s")
    with pytest.raises(ValueError):
        updates.helper_script(**{**args, **bad})


def test_ps_literal_doubles_every_powershell_quote():
    assert updates.ps_literal("a'b\u2019c") == "'a''b\u2019\u2019c'"


def test_start_detached_breaks_away_and_scrubs_the_bundle_environment():
    calls = []

    def popen(argv, **kw):
        calls.append(kw)
        if len(calls) == 1:
            raise OSError("access denied: the job doesn't allow breakaway")
        return "proc"

    env = {"PATH": "p", "_PYI_APPLICATION_HOME_DIR": "x", "_MEIPASS2": "y", "TEMP": "t"}
    logged = []
    assert updates.start_detached(["ps"], popen=popen, env=env, log=logged.append) == "proc"
    assert len(logged) == 1
    first, second = calls
    assert first["creationflags"] & updates.CREATE_BREAKAWAY_FROM_JOB
    assert not second["creationflags"] & updates.CREATE_BREAKAWAY_FROM_JOB
    for kw in calls:
        assert kw["creationflags"] & updates.DETACHED_PROCESS and kw["creationflags"] & updates.CREATE_NEW_PROCESS_GROUP
        assert kw["env"] == {"PATH": "p", "TEMP": "t", "PYINSTALLER_RESET_ENVIRONMENT": "1"}
        assert kw["close_fds"] is True


def test_cancel_drops_the_pending_update_and_logs_it(tmp_path):
    launched = []
    up, _ = _found(tmp_path, GOOD, launched)
    assert up.install() == {"ok": True}
    assert up.cancel() is True
    assert up.start_pending() is False and launched == []  # a cancelled close never starts the helper
    assert not (tmp_path / "tmp" / NAME).exists()
    assert "cancelled" in (tmp_path / "data" / "update.log").read_text(encoding="utf-8")
    assert up.cancel() is False  # nothing left to cancel


def test_a_failed_second_download_drops_the_first(tmp_path):
    launched = []
    up, _ = _found(tmp_path, GOOD, launched)
    assert up.install() == {"ok": True}
    up._http.routes[SUMS_URL] = (200, b"")
    assert up.install()["ok"] is False
    assert up.start_pending() is False and launched == []


def test_one_install_at_a_time(tmp_path):
    up, _ = _found(tmp_path, GOOD, [])
    with up._lock:  # another pywebview thread is mid-install
        assert up.install() == {"ok": False, "message": "An update is already downloading"}


def test_a_failed_helper_start_is_logged_and_cleans_up(tmp_path):
    up, _ = _found(tmp_path, GOOD, None)

    def boom(argv):
        raise OSError("no powershell")
    up._launch = boom
    assert up.install()["ok"] is True
    assert up.start_pending() is False and not (tmp_path / "tmp" / NAME).exists()
    assert "Couldn't start the update helper" in (tmp_path / "data" / "update.log").read_text(encoding="utf-8")


@pytest.mark.parametrize("sums", [
    b"",                                                    # missing line
    ("0" * 64 + f"  {NAME}\n").encode(),                    # wrong checksum
    (f"{SHA}  Gyrus-Setup-9.9.9.exe\n").encode(),      # checksum for another file
])
def test_missing_or_wrong_checksum_never_runs(tmp_path, sums):
    launched = []
    up, _ = _found(tmp_path, {EXE_URL: (200, BODY), SUMS_URL: (200, sums)}, launched)
    r = up.install()
    assert r == {"ok": False, "message": "The download didn't check out"}
    assert up.start_pending() is False
    assert launched == [] and not (tmp_path / "tmp" / NAME).exists()


def test_wrong_size_or_failed_download_never_runs(tmp_path):
    launched = []
    up, _ = _found(tmp_path, {EXE_URL: (200, BODY + b"x"), SUMS_URL: (200, f"{SHA}  {NAME}\n".encode())}, launched)
    assert up.install()["ok"] is False
    up2, _ = _found(tmp_path, {EXE_URL: (500, b""), SUMS_URL: (200, b"")}, launched)
    assert up2.install()["ok"] is False
    up3, _ = _found(tmp_path, {EXE_URL: OSError("reset"), SUMS_URL: (200, b"")}, launched)
    assert up3.install()["ok"] is False
    assert not any(u.start_pending() for u in (up, up2, up3))
    assert launched == []


def test_verify(tmp_path):
    f = tmp_path / NAME
    f.write_bytes(BODY)
    assert updates.verify(f, f"{SHA}  {NAME}\n", NAME)
    assert updates.verify(f, f"{SHA.upper()} *{NAME}\r\n", NAME)
    assert not updates.verify(f, f"{SHA}  other.exe\n", NAME)
    assert not updates.verify(f, "", NAME)
    assert not updates.verify(tmp_path / "gone.exe", f"{SHA}  {NAME}", NAME)


# ---- v1.0.8: what install will download is re-checked, whatever settings.json says ----

def _stored(tmp_path, **found):
    """An Updater whose stored updateFound is as given (as if edited in settings.json)."""
    entry = {"version": "1.2.0", "installer": EXE_URL, "name": NAME, "size": len(BODY), "sums": SUMS_URL, **found}
    launched = []
    routes = {EXE_URL: (200, BODY), SUMS_URL: (200, f"{SHA}  {NAME}\n".encode())}
    for u in ("http://github.com/skealeye/gyrus/releases/download/v1.2.0/" + NAME,
              "https://evil.example/" + NAME, "https://github.com/other/repo/releases/download/v1/" + NAME,
              "https://github.com.evil.test/skealeye/gyrus/releases/download/v1/" + NAME,
              "https://github.com@evil.test/skealeye/gyrus/releases/download/v1/" + NAME,
              "file:///C:/x.exe", "https://github.com:8443/skealeye/gyrus/releases/download/v1/" + NAME,
              "https://github.com/skealeye/gyrus/releases/download/../../../../evil/x/" + NAME,
              "https://objects.githubusercontent.com.evil.test/x/" + NAME):
        routes[u] = (200, BODY)
    up, store, http = make(tmp_path, routes, launched=launched, settings={"updateFound": entry})
    return up, http, launched


@pytest.mark.parametrize("url", [
    "http://github.com/skealeye/gyrus/releases/download/v1.2.0/" + NAME,
    "https://evil.example/" + NAME,
    "https://github.com/other/repo/releases/download/v1/" + NAME,
    "https://github.com.evil.test/skealeye/gyrus/releases/download/v1/" + NAME,
    "https://github.com@evil.test/skealeye/gyrus/releases/download/v1/" + NAME,
    "file:///C:/x.exe",
    "https://github.com:8443/skealeye/gyrus/releases/download/v1/" + NAME,
    "https://github.com/skealeye/gyrus/releases/download/../../../../evil/x/" + NAME,
    "https://objects.githubusercontent.com.evil.test/x/" + NAME,
])
@pytest.mark.parametrize("field", ["installer", "sums"])
def test_install_refuses_untrusted_urls_without_any_request(tmp_path, url, field):
    up, http, launched = _stored(tmp_path, **{field: url})
    assert up.install() == {"ok": False, "message": "The download didn't check out"}
    assert up.start_pending() is False
    assert http.calls == [] and launched == []


def test_install_accepts_github_hosts(tmp_path):
    up, http, launched = _stored(tmp_path)
    assert up.install() == {"ok": True}
    for u in ("https://objects.githubusercontent.com/github-production-release-asset/1/x",
              "https://release-assets.githubusercontent.com/github-production-release-asset/1/x"):
        assert updates.trusted_download_url(u)
    assert not updates.trusted_download_url("https://githubusercontent.com/x")
    assert not updates.trusted_download_url(None)


def test_check_does_not_offer_assets_from_other_hosts(tmp_path):
    routes = {API: json_resp(release(base="https://example.test/dl"))}
    up, store, _ = make(tmp_path, routes)
    assert up.check(True)["status"] == "current"
    assert "updateFound" not in store.load()


def test_redirects_must_stay_on_github(tmp_path):
    import urllib.request
    handler = updates.GithubRedirects()
    req = urllib.request.Request(EXE_URL)
    ok = handler.redirect_request(req, None, 302, "Found", {}, "https://release-assets.githubusercontent.com/a")
    assert ok is not None
    for bad in ("http://objects.githubusercontent.com/a", "https://evil.example/a"):
        with pytest.raises(urllib.error.HTTPError):
            handler.redirect_request(req, None, 302, "Found", {}, bad)
