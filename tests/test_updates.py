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


def make(tmp_path, routes, frozen=True, version="1.0.0", launched=None, settings=None):
    store = SettingsStore(tmp_path / "settings.json")
    if settings:
        store.update(settings)
    http = Http(routes)
    up = updates.Updater(store, version, frozen, http, now=lambda: NOW, temp_dir=tmp_path / "tmp",
                         launch=(launched.append if launched is not None else (lambda p: None)))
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


def test_verified_download_runs_installer(tmp_path):
    launched = []
    up, _ = _found(tmp_path, {EXE_URL: (200, BODY), SUMS_URL: (200, f"{SHA}  {NAME}\n".encode())}, launched)
    assert up.install() == {"ok": True}
    assert len(launched) == 1 and launched[0].read_bytes() == BODY and launched[0].name == NAME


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
    assert launched == [] and not (tmp_path / "tmp" / NAME).exists()


def test_wrong_size_or_failed_download_never_runs(tmp_path):
    launched = []
    up, _ = _found(tmp_path, {EXE_URL: (200, BODY + b"x"), SUMS_URL: (200, f"{SHA}  {NAME}\n".encode())}, launched)
    assert up.install()["ok"] is False
    up2, _ = _found(tmp_path, {EXE_URL: (500, b""), SUMS_URL: (200, b"")}, launched)
    assert up2.install()["ok"] is False
    up3, _ = _found(tmp_path, {EXE_URL: OSError("reset"), SUMS_URL: (200, b"")}, launched)
    assert up3.install()["ok"] is False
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
