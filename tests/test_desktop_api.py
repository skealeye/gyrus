import json
import ctypes
import os

from gyrus.wt_builtin import BUILTIN_SCHEMES
from gyrus.desktop_api import DesktopApi
from gyrus.recent import RecentFolders


class FakeWindow:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def create_file_dialog(self, kind):
        self.calls.append(kind)
        return self.result


def test_pick_folder_returns_first_path():
    window = FakeWindow(("C:/a", "C:/b"))
    api = DesktopApi(window, folder_dialog="FOLDER")
    assert api.pick_folder() == "C:/a"
    assert window.calls == ["FOLDER"]


def test_pick_folder_cancel_returns_none():
    assert DesktopApi(FakeWindow(None), folder_dialog="FOLDER").pick_folder() is None
    assert DesktopApi(FakeWindow(()), folder_dialog="FOLDER").pick_folder() is None


def _hide(path):
    assert ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x2)  # FILE_ATTRIBUTE_HIDDEN


def test_list_dir_none_lists_drives(monkeypatch):
    monkeypatch.setattr(os, "listdrives", lambda: ["C:\\", "D:\\"], raising=False)
    r = DesktopApi().list_dir(None)
    assert r == {"path": None, "parent": None,
                 "dirs": [{"name": "C:\\", "path": "C:\\"}, {"name": "D:\\", "path": "D:\\"}], "error": None}


def test_list_dir_sorted_and_skips_hidden(tmp_path):
    for n in ["beta", "Alpha", "gamma", "$Recycle", "secret"]:
        (tmp_path / n).mkdir()
    (tmp_path / "file.txt").write_text("x")
    _hide(tmp_path / "secret")
    r = DesktopApi().list_dir(str(tmp_path))
    assert [d["name"] for d in r["dirs"]] == ["Alpha", "beta", "gamma"]
    assert r["dirs"][0]["path"] == os.path.join(str(tmp_path), "Alpha")
    assert r["path"] == str(tmp_path)
    assert r["parent"] == os.path.dirname(str(tmp_path))
    assert r["error"] is None


def test_list_dir_drive_root_has_no_parent(tmp_path):
    drive = os.path.splitdrive(str(tmp_path))[0] + "\\"
    r = DesktopApi().list_dir(drive)
    assert r["parent"] is None and r["path"] == drive


def test_list_dir_missing_returns_error(tmp_path):
    r = DesktopApi().list_dir(str(tmp_path / "nope"))
    assert r["dirs"] == [] and r["error"]


def test_list_dir_permission_error(tmp_path, monkeypatch):
    def boom(_p):
        raise PermissionError("denied")

    monkeypatch.setattr(os, "scandir", boom)
    r = DesktopApi().list_dir(str(tmp_path))
    assert r["dirs"] == [] and r["error"]


def test_recent_folders_and_start_folder_rule(tmp_path):
    recent = RecentFolders(tmp_path / "recent.json")
    root = tmp_path / "root"
    root.mkdir()
    home = str(tmp_path / "home")
    api = DesktopApi(recent=recent, default_root=str(root), home=home)
    assert api.recent_folders() == []
    assert api.start_folder() == str(root)  # no recents: the default root exists
    assert DesktopApi(recent=recent, default_root=str(tmp_path / "missing"), home=home).start_folder() == home
    recent.add("C:\\Git\\Proj")
    assert api.recent_folders() == ["C:\\Git\\Proj"]
    assert api.start_folder() == "C:\\Git"


def test_set_project_color_rejects_unknown(tmp_path):
    from gyrus.projects import ProjectStore
    api = DesktopApi(projects=ProjectStore(tmp_path / "projects.json"))
    key = os.path.normcase("C:/a")
    assert api.set_project_color("C:/a", "#123456") == {}
    assert api.projects() == {}
    assert api.set_project_color("C:/a", "#da77f2")[key]["color"] == "#da77f2"
    assert api.set_project_color("C:/a", "#123456")[key]["color"] == "#da77f2"  # unchanged
    assert api.set_project_color("C:/a", None) == {}
    assert api.set_project_name("C:/a", "  Hi  ")[key]["name"] == "Hi"
    assert api.set_project_name("C:/a", "   ") == {}


def test_open_folder_missing_returns_false(tmp_path):
    opened = []
    api = DesktopApi(startfile=opened.append)
    assert api.open_folder(str(tmp_path / "nope")) is False
    assert opened == []
    assert api.open_folder(str(tmp_path)) is True
    assert opened == [str(tmp_path)]

    def boom(_):
        raise OSError("no")
    assert DesktopApi(startfile=boom).open_folder(str(tmp_path)) is False


def _link_api(chrome="C:/Chrome/chrome.exe"):
    launched, started, urls = [], [], []
    api = DesktopApi(launch=launched.append, startfile=started.append, open_url=urls.append, chrome_finder=lambda: chrome)
    return api, launched, started, urls


def test_open_link_web_opens_chrome():
    api, launched, started, urls = _link_api()
    assert api.open_link("https://example.com/a?b=1") is True
    assert api.open_link("HTTP://example.com") is True
    assert launched == [["C:/Chrome/chrome.exe", "https://example.com/a?b=1"], ["C:/Chrome/chrome.exe", "HTTP://example.com"]]
    assert started == [] and urls == []


def test_open_link_web_falls_back_to_default_browser():
    api, launched, _, urls = _link_api(chrome=None)
    assert api.open_link("https://example.com") is True
    assert urls == ["https://example.com"] and launched == []


def test_open_link_refuses_other_schemes():
    api, launched, started, urls = _link_api()
    for bad in ("javascript:alert(1)", "mailto:a@b.c", "ftp://x/y", "", "   ", None, 5):
        assert api.open_link(bad) is False
    assert launched == [] and started == [] and urls == []


def test_open_link_folder_opens_explorer(tmp_path):
    api, launched, started, _ = _link_api()
    assert api.open_link(str(tmp_path) + "\\") is True
    assert api.open_link(str(tmp_path).replace("\\", "/")) is True
    assert started == [os.path.normpath(str(tmp_path))] * 2 and launched == []


def test_open_link_file_selects_it_in_explorer(tmp_path):
    f = tmp_path / "my file.py"
    f.write_text("x")
    api, launched, started, _ = _link_api()
    assert api.open_link(str(f)) is True
    assert api.open_link(str(f) + ":12") is True
    assert api.open_link(str(f) + ":12:5") is True
    assert launched == [f'explorer /select,"{f}"'] * 3 and started == []


def test_open_link_file_url_and_relative(tmp_path):
    f = tmp_path / "a b.txt"
    f.write_text("x")
    api, launched, _, _ = _link_api()
    url = "file:///" + str(f).replace("\\", "/").replace(" ", "%20")
    assert api.open_link(url) is True
    assert api.open_link("a b.txt", str(tmp_path)) is True
    assert api.open_link("./a b.txt:3", str(tmp_path)) is True
    assert launched == [f'explorer /select,"{f}"'] * 3
    assert api.open_link("a b.txt") is False  # relative with no cwd


def test_open_link_missing_path_returns_false(tmp_path):
    api, launched, started, _ = _link_api()
    assert api.open_link(str(tmp_path / "nope")) is False
    assert api.open_link(str(tmp_path / "nope.py") + ":4") is False
    assert launched == [] and started == []

    def boom(_):
        raise OSError("no")
    assert DesktopApi(startfile=boom, launch=boom).open_link(str(tmp_path)) is False


def test_open_link_actions_on_a_file(tmp_path):
    f = tmp_path / "my file.py"
    f.write_text("x")
    api, launched, started, _ = _link_api()
    assert api.open_link(str(f) + ":3", None, "open") is True  # its default app
    assert api.open_link(str(f), None, "reveal") is True
    assert started == [str(f)] and launched == [f'explorer /select,"{f}"']


def test_open_link_actions_on_a_folder(tmp_path):
    sub = tmp_path / "sub dir"
    sub.mkdir()
    api, launched, started, _ = _link_api()
    assert api.open_link(str(sub) + "\\", None, "open") is True
    assert api.open_link(str(sub) + "\\", None, "reveal") is True  # the parent, with this folder selected
    assert api.open_link("sub dir", str(tmp_path), "reveal") is True
    assert started == [str(sub)] and launched == [f'explorer /select,"{sub}"'] * 2


def test_open_link_reveal_a_drive_root_opens_it():
    api, launched, started, _ = _link_api()
    root = os.path.splitdrive(os.getcwd())[0] + "\\"
    assert api.open_link(root, None, "reveal") is True
    assert started == [root] and launched == []


def test_open_link_actions_on_urls_and_bad_actions(tmp_path):
    api, launched, started, urls = _link_api()
    assert api.open_link("https://example.com", None, "open") is True
    assert api.open_link("https://example.com", None, "reveal") is False
    assert api.open_link(str(tmp_path), None, "delete") is False
    assert api.open_link("javascript:alert(1)", None, "open") is False
    assert launched == [["C:/Chrome/chrome.exe", "https://example.com"]] and started == [] and urls == []


def test_link_info_kinds(tmp_path):
    f = tmp_path / "a b.txt"
    f.write_text("x")
    api, launched, started, urls = _link_api()
    assert api.link_info("https://x.io/a") == {"kind": "url", "path": None}
    assert api.link_info(str(tmp_path) + "\\") == {"kind": "folder", "path": str(tmp_path)}
    assert api.link_info("./a b.txt:4:2", str(tmp_path)) == {"kind": "file", "path": str(f)}
    assert api.link_info("file:///" + str(f).replace("\\", "/").replace(" ", "%20")) == {"kind": "file", "path": str(f)}
    for bad in (str(tmp_path / "nope"), "a b.txt", "mailto:a@b.c", "", None, 5):
        assert api.link_info(bad) == {"kind": "missing", "path": None}
    assert launched == [] and started == [] and urls == []


def test_find_chrome_paths_and_registry():
    from gyrus.desktop_api import find_chrome
    rel = os.path.join("Google", "Chrome", "Application", "chrome.exe")
    pf = os.path.join("C:\\PF", rel)
    local = os.path.join("C:\\Local", rel)
    env = {"ProgramFiles": "C:\\PF", "LOCALAPPDATA": "C:\\Local"}
    assert find_chrome(env, exists=lambda p: p in (pf, local), registry=lambda: []) == pf
    assert find_chrome(env, exists=lambda p: p == local, registry=lambda: []) == local
    assert find_chrome({}, exists=lambda p: p == "D:\\c.exe", registry=lambda: ["D:\\c.exe"]) == "D:\\c.exe"
    assert find_chrome({}, exists=lambda p: False, registry=lambda: ["D:\\c.exe"]) is None


def test_projects_exposes_remote(tmp_path):
    from gyrus.projects import ProjectStore
    store = ProjectStore(tmp_path / "projects.json")
    store.set_remote("D:/Git/X", True)
    api = DesktopApi(projects=store)
    assert api.projects()[os.path.normcase("D:/Git/X")]["remote"] is True


def test_layouts_api_round_trip(tmp_path):
    from gyrus.layouts import LayoutStore
    api = DesktopApi(layouts=LayoutStore(tmp_path / "layouts.json"))
    assert api.layouts()["active"] == "auto"
    assert api.save_layouts({"active": "quad", "swapOut": "manual"})["active"] == "quad"
    assert api.layouts()["swapOut"] == "manual"


def test_layouts_api_without_store_returns_defaults():
    api = DesktopApi()
    assert api.layouts()["active"] == "auto"
    assert api.save_layouts({"active": "quad"})["active"] == "auto"


def test_save_layouts_survives_write_failure(tmp_path, monkeypatch):
    from gyrus.layouts import LayoutStore
    api = DesktopApi(layouts=LayoutStore(tmp_path / "layouts.json"))
    api.save_layouts({"active": "quad"})
    monkeypatch.setattr(os, "replace", lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    assert api.save_layouts({"active": "priority"})["active"] == "quad"


def test_layouts_api_reports_an_unreadable_file_and_never_overwrites_it(tmp_path, monkeypatch):
    from pathlib import Path
    from gyrus.layouts import LayoutStore
    path = tmp_path / "layouts.json"
    api = DesktopApi(layouts=LayoutStore(path))
    api.save_layouts({"active": "quad"})
    before = path.read_bytes()
    real = Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: (_ for _ in ()).throw(PermissionError("locked")) if self == path else real(self, *a, **k))
    assert api.layouts() == {"unreadable": True}
    assert api.save_layouts({"active": "priority"}) == {"unreadable": True}
    assert path.read_bytes() == before


class CloseWindow:
    def __init__(self):
        self.js = []
        self.destroyed = 0

    def evaluate_js(self, code):
        self.js.append(code)

    def destroy(self):
        self.destroyed += 1


class FakeTimer:
    made = []

    def __init__(self, seconds, fn):
        self.seconds, self.fn, self.started, self.cancelled = seconds, fn, False, False
        self.daemon = False
        FakeTimer.made.append(self)

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True


def _closing_api(tmp_path=None, **kw):
    FakeTimer.made = []
    w = CloseWindow()
    spawned = []
    api = DesktopApi(w, timer_factory=FakeTimer, spawn=spawned.append, **kw)
    api.spawned = spawned
    return api, w


def test_closing_asks_page_and_cancels():
    api, w = _closing_api()
    assert api.on_closing() is False
    assert w.js == []  # never inline: the closing handler runs on the UI thread
    api.spawned[0]()
    assert w.js == ["window.__gyrusClose && window.__gyrusClose()"]
    assert [(t.seconds, t.started) for t in FakeTimer.made] == [(3, True)]
    assert w.destroyed == 0


def test_close_ack_cancels_fallback():
    api, w = _closing_api()
    api.on_closing()
    api.close_ack()
    assert FakeTimer.made[0].cancelled
    assert w.destroyed == 0


def test_close_falls_back_when_ui_silent():
    api, w = _closing_api()
    api.on_closing()
    FakeTimer.made[0].fn()  # the timer fires
    assert w.destroyed == 1
    assert api.on_closing() is True


def test_quit_allows_close():
    api, w = _closing_api()
    api.on_closing()
    api.quit()
    assert w.destroyed == 1
    assert FakeTimer.made[0].cancelled
    assert api.on_closing() is True


def test_restore_state_unreadable(tmp_path):
    from gyrus.sessions import SessionStore
    f = tmp_path / "sessions.json"
    f.write_text("{}")
    store = SessionStore(f)

    def boom():
        raise OSError("locked")
    store.load = boom
    assert DesktopApi(sessions=store).restore_state() == {"unreadable": True}
    assert DesktopApi().restore_state() == {"sessions": []}


def test_restore_state_loads_sessions(tmp_path):
    from gyrus.sessions import SessionStore
    store = SessionStore(tmp_path / "sessions.json")
    assert DesktopApi(sessions=store).restore_state() == {"sessions": []}


def test_close_prefs_use_settings(tmp_path):
    from gyrus.settings import SettingsStore
    store = SettingsStore(tmp_path / "settings.json")
    api = DesktopApi(settings=store)
    assert api.close_prefs() == "ask"
    assert api.set_close_prefs("close") == "close"
    assert api.close_prefs() == "close"
    assert store.load() == {"onClose": "close"}
    assert api.set_close_prefs("bogus") == "close"
    assert DesktopApi().close_prefs() == "ask"


def test_settings_api_and_unreadable(tmp_path):
    from gyrus.settings import SettingsStore
    p = tmp_path / "settings.json"
    api = DesktopApi(settings=SettingsStore(p))
    assert api.settings() == {}
    assert api.update_settings({"a": 1}) == {"a": 1}
    p.write_text("{nope", encoding="utf-8")
    assert api.settings() == {"unreadable": True}
    assert api.update_settings({"a": 2}) == {"unreadable": True}
    assert p.read_text(encoding="utf-8") == "{nope"
    assert DesktopApi(wt_paths=lambda: []).wt_schemes() == BUILTIN_SCHEMES


def test_the_page_cannot_write_the_updater_s_found_release(tmp_path):
    from gyrus.settings import SettingsStore
    store = SettingsStore(tmp_path / "settings.json")
    store.update({"updateFound": {"version": "9.0.0"}})
    api = DesktopApi(settings=store)
    out = api.update_settings({"updateFound": {"installer": "https://evil.example/x.exe"}, "updateFoundX": 1, "a": 1})
    assert out["a"] == 1 and out["updateFound"] == {"version": "9.0.0"} and "updateFoundX" not in out
    api.update_settings({"updateFound": None})  # deleting it is refused too
    assert store.load()["updateFound"] == {"version": "9.0.0"}


def test_raising_evaluate_js_leaves_fallback_armed():
    api, w = _closing_api()

    def boom(code):
        raise RuntimeError("page gone")
    w.evaluate_js = boom
    assert api.on_closing() is False
    api.spawned[0]()  # must not raise
    assert FakeTimer.made[0].started and not FakeTimer.made[0].cancelled
    FakeTimer.made[0].fn()
    assert w.destroyed == 1


def test_wt_schemes_uses_injected_paths(tmp_path):
    p = tmp_path / "wt.json"
    names = ["black", "red", "green", "yellow", "blue", "purple", "cyan", "white"]
    s = {"name": "S", "background": "#000000", "foreground": "#ffffff"}
    for n in names:
        s[n] = "#111111"
        s["bright" + n.capitalize()] = "#222222"
    p.write_text(json.dumps({"schemes": [s]}), encoding="utf-8")
    assert [x["name"] for x in DesktopApi(wt_paths=lambda: [p]).wt_schemes()] == [b["name"] for b in BUILTIN_SCHEMES] + ["S"]
    assert DesktopApi(wt_paths=lambda: []).wt_schemes() == BUILTIN_SCHEMES  # Windows Terminal's built-ins even with no user schemes


class FakeUser32:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def FlashWindowEx(self, ptr):
        if self.fail:
            raise OSError("boom")
        i = ptr.contents
        self.calls.append((i.cbSize, i.hwnd, i.dwFlags, i.uCount))
        return 1


def test_flash_taskbar_flashes_the_tray_button_until_foreground():
    u = FakeUser32()
    api = DesktopApi(FakeWindow(None), user32=u, hwnd=lambda w: 4242)
    assert api.flash_taskbar() is True
    (size, hwnd, flags, count), = u.calls
    assert hwnd == 4242 and flags == 0x2 | 0xC and size > 0 and count == 0  # FLASHW_TRAY | FLASHW_TIMERNOFG


def test_flash_taskbar_never_raises_and_needs_a_window():
    u = FakeUser32()
    assert DesktopApi(None, user32=u, hwnd=lambda w: 1).flash_taskbar() is False
    assert DesktopApi(FakeWindow(None), user32=u, hwnd=lambda w: 0).flash_taskbar() is False
    assert DesktopApi(FakeWindow(None), user32=u, hwnd=lambda w: 1 / 0).flash_taskbar() is False
    assert DesktopApi(FakeWindow(None), user32=FakeUser32(fail=True), hwnd=lambda w: 7).flash_taskbar() is False
    assert u.calls == []


def test_flash_taskbar_is_a_no_op_off_windows():
    u = FakeUser32()
    assert DesktopApi(FakeWindow(None), user32=u, hwnd=lambda w: 5, platform="linux").flash_taskbar() is False
    assert u.calls == []


def test_start_folder_uses_the_fixed_folder_when_set(tmp_path):
    from gyrus.settings import SettingsStore
    store = SettingsStore(tmp_path / "settings.json")
    fixed = tmp_path / "work"
    fixed.mkdir()
    recent = RecentFolders(tmp_path / "recent.json")
    recent.add("C:/a/b")
    api = DesktopApi(recent=recent, settings=store)
    api.update_settings({"newSessionFolder": str(fixed)})
    assert api.start_folder() == str(fixed)
    api.update_settings({"newSessionFolder": str(tmp_path / "gone")})  # missing: back to the last folder's parent
    assert api.start_folder() == os.path.dirname("C:/a/b")
    api.update_settings({"newSessionFolder": None})
    assert api.start_folder() == os.path.dirname("C:/a/b")


class FakeIntegration:
    def __init__(self):
        self.calls, self.on = [], {"contextMenu": False}

    def state(self):
        return dict(self.on)

    def context_menu(self, on):
        self.calls.append(("contextMenu", on)); self.on["contextMenu"] = on

    def command(self, on):  # the dropped command: the API must never reach it
        self.calls.append(("command", on))


def test_integration_from_source_is_unavailable_and_refuses():
    fake = FakeIntegration()
    api = DesktopApi(integration=lambda: fake, frozen=False)
    assert api.integration_state() == {"available": False, "contextMenu": False}
    assert api.set_integration("contextMenu", True)["available"] is False
    assert fake.calls == []


def test_integration_installed_toggles_and_reports():
    fake = FakeIntegration()
    api = DesktopApi(integration=lambda: fake, frozen=True)
    assert api.set_integration("contextMenu", True) == {"available": True, "contextMenu": True}
    assert "command" not in api.set_integration("command", True)  # dropped: rejected, state unchanged
    assert api.set_integration("bogus", True)["contextMenu"] is True and fake.calls == [("contextMenu", True)]
    assert api.set_integration("contextMenu", False)["contextMenu"] is False


class FakeUpdater:
    def __init__(self, install_result):
        self.install_result = install_result
        self.dismissed = []

    def supported(self):
        return True

    def check(self, force):
        return {"status": "available", "version": "1.2.0", "dismissed": False, "force": force}

    def dismiss(self, v):
        self.dismissed.append(v)

    def install(self):
        return self.install_result

    def cancel(self):
        self.cancelled = getattr(self, "cancelled", 0) + 1
        return True

    def start_pending(self):
        self.started = getattr(self, "started", 0) + 1
        return True


def test_update_api_without_updater_is_off():
    api = DesktopApi()
    assert api.check_update(True) == {"status": "off"} and api.update_supported() is False
    assert api.install_update()["ok"] is False


def test_install_update_quits_through_the_close_flow_only_when_it_ran():
    asked = []
    for result, expect_close in (({"ok": True}, True), ({"ok": False, "message": "x"}, False)):
        api = DesktopApi(updater=FakeUpdater(result), spawn=lambda fn: asked.append(fn), timer_factory=lambda s, f: __import__("threading").Timer(999, f))
        asked.clear()
        assert api.install_update() == result
        assert bool(asked) is expect_close
        api._cancel_timer()
    api = DesktopApi(updater=FakeUpdater({"ok": True}))
    assert api.check_update(True)["force"] is True
    api.dismiss_update("1.2.0")
    assert api._updater.dismissed == ["1.2.0"]


def test_cancelling_the_close_cancels_a_pending_update():
    api = DesktopApi(updater=FakeUpdater({"ok": True}))
    api.close_cancelled()
    assert api._updater.cancelled == 1
    DesktopApi().close_cancelled()  # no updater: nothing to do


def test_quit_starts_a_pending_update_before_the_window_goes():
    order = []
    up = FakeUpdater({"ok": True})
    up.start_pending = lambda: order.append("helper")
    api = DesktopApi(updater=up, window=type("W", (), {"destroy": lambda self: order.append("destroy")})())
    api.quit()
    assert order == ["helper", "destroy"]


def test_on_drop_sends_the_real_paths_to_the_page():
    sent = []
    api = DesktopApi(window=type("W", (), {"evaluate_js": lambda self, js: sent.append(js)})())
    api._on_drop({"dataTransfer": {"files": [{"name": "a.png", "pywebviewFullPath": "C:/my files/a.png"}, {"name": "b"}]}})
    assert sent == ['window.__gyrusDropped && window.__gyrusDropped(["C:/my files/a.png"])']
    sent.clear()
    api._on_drop({"dataTransfer": {"files": [{"name": "b"}]}})  # no path: an empty answer (the page saves the bytes now)
    assert sent == ['window.__gyrusDropped && window.__gyrusDropped([])']


def test_watch_drops_listens_on_a_sink_element_not_the_document():
    # pywebview serializes the forwarded event; on the document that drags in the whole DOM (slow drops).
    made, listened = [], []

    class Sink:
        def on(self, event, cb):
            listened.append((event, cb))

    class Dom:
        document = property(lambda self: (_ for _ in ()).throw(AssertionError("no document listener")))

        def create_element(self, html):
            made.append(html)
            return Sink()

    api = DesktopApi(window=type("W", (), {"dom": Dom()})())
    api.watch_drops()
    assert made == ['<div id="gyrus-drop-sink" hidden></div>']
    assert listened == [("drop", api._on_drop)]


def test_save_dropped_writes_the_bytes_to_a_temp_file():
    import base64
    from pathlib import Path
    path = DesktopApi().save_dropped("../sneaky name.png", base64.b64encode(b"png!").decode())
    assert Path(path).read_bytes() == b"png!"
    assert Path(path).name.endswith("sneaky name.png") and ".." not in Path(path).name
    assert DesktopApi().save_dropped("x", "not base64!!") is None


class JsWindow:
    def __init__(self):
        self.js = []

    def evaluate_js(self, code):
        self.js.append(code)


class FakeRecorder:
    def __init__(self, result=None):
        self._ffmpeg = "ff"
        self.sid = None
        self.result = result or {"ok": True, "error": None}
        self.done = None
        self.cancelled = []

    def start(self, sid, on_done):
        self.done = on_done
        if self.result["ok"]:
            self.sid = sid
        return self.result

    def stop(self):
        pass

    def cancel(self, sid):
        self.cancelled.append(sid)
        self.sid = None


def _sync(fn):
    fn()


def test_capture_screenshot_reports_path():
    w = JsWindow()
    api = DesktopApi(w, screenshot=lambda: r"C:\t\a b.png", spawn=_sync)
    api.capture_screenshot("s1")
    path = r"C:\t\a b.png"
    assert w.js == ['window.__gyrusCaptured && window.__gyrusCaptured("s1", ' + json.dumps(path) + ')']


def test_capture_screenshot_cancel_sends_nothing():
    w = JsWindow()
    DesktopApi(w, screenshot=lambda: None, spawn=_sync).capture_screenshot("s1")
    assert w.js == []


def test_capture_screenshot_error_reports():
    w = JsWindow()

    def boom():
        raise RuntimeError("x")
    DesktopApi(w, screenshot=boom, spawn=_sync).capture_screenshot("s1")
    assert "__gyrusCaptureError" in w.js[0] and '"s1"' in w.js[0]


def test_start_recording_busy_passthrough():
    w = JsWindow()
    api = DesktopApi(w, recorder=FakeRecorder({"ok": False, "error": "busy"}), spawn=_sync)
    assert api.start_recording("s1") == {"ok": True, "error": None}
    assert w.js == ['window.__gyrusCaptureError && window.__gyrusCaptureError("s1", "Recording in another session")']


def test_start_recording_cancelled_tells_the_page_nothing_is_recording():
    """No toast, but the page is told the pick is over (so it stops ignoring clicks for that session)."""
    w = JsWindow()
    DesktopApi(w, recorder=FakeRecorder({"ok": False, "error": "cancelled"}), spawn=_sync).start_recording("s1")
    assert w.js == ['window.__gyrusRecording && window.__gyrusRecording(null)']


def test_start_recording_ok_then_done():
    w = JsWindow()
    rec = FakeRecorder()
    api = DesktopApi(w, recorder=rec, spawn=_sync)
    api.start_recording("s1")
    assert w.js == ['window.__gyrusRecording && window.__gyrusRecording("s1")']
    assert api.capture_status() == {"ffmpeg": True, "recording": "s1"}
    rec.sid = None
    rec.done("s1", r"C:\r.mp4", None)
    assert w.js[1:] == ['window.__gyrusRecording && window.__gyrusRecording(null)',
                        'window.__gyrusCaptured && window.__gyrusCaptured("s1", ' + json.dumps(r"C:\r.mp4") + ')']


def test_start_recording_finished_before_ok_does_not_stick():
    w = JsWindow()
    rec = FakeRecorder()

    def quick(sid, on_done):  # ffmpeg died at once: the watcher finished before start returned
        on_done(sid, None, "Recording failed")
        return {"ok": True, "error": None}  # recorder.sid stays None: the recording is over
    rec.start = quick
    DesktopApi(w, recorder=rec, spawn=_sync).start_recording("s1")
    assert w.js[0].endswith("__gyrusRecording(null)")
    assert not any(j.endswith('__gyrusRecording("s1")') for j in w.js)


def test_cancel_recording_tells_page():
    w = JsWindow()
    rec = FakeRecorder()
    rec.sid = "s1"
    DesktopApi(w, recorder=rec).cancel_recording("s1")
    assert rec.cancelled == ["s1"]
    assert w.js == ['window.__gyrusRecording && window.__gyrusRecording(null)']


def test_shutdown_capture_cancels_running():
    rec = FakeRecorder()
    rec.sid = "s1"
    DesktopApi(JsWindow(), recorder=rec).shutdown_capture()
    assert rec.cancelled == ["s1"]


def test_on_restored_tells_the_page_to_redraw():
    w = JsWindow()
    DesktopApi(w, spawn=_sync).on_restored()
    assert w.js == ["window.__gyrusRestored && window.__gyrusRestored()"]
