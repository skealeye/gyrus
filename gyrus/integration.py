r"""Opt-in Windows integration (Plan 10 task 5): the folder right-click entry.

Codemander's `codemander` command (PATH entry, App Paths key, bin\codemander.exe) was dropped in its v1.0.2. Only its
cleanup remains (Integration.remove_command, `--integration command off`): the installer runs it on every install and
uninstall so v1.0.0/1.0.1 installs that had it on end up clean.

Everything per user (HKCU), nothing needs admin. One code path writes the registry: the Settings switches and the
installer both end up here (`Gyrus.exe --integration <contextMenu|command> <on|off>`, see cli(); `command on` is refused). The registry
and the file system sit behind small seams (Reg, Env) so tests never touch the real registry, PATH or disk.

Opt-out is exact. What we changed is recorded under HKCU\Software\Gyrus\Integration (whether we added the
PATH entry, which parent keys we created) and undone from that record; the marker goes when nothing is on.
"""

import ctypes
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Protocol

REG_SZ = 1
REG_EXPAND_SZ = 2

MENU_LABEL = "Open in Gyrus"
CTX_KEYS = (r"Software\Classes\Directory\shell\Gyrus", r"Software\Classes\Directory\Background\shell\Gyrus")
APP_PATHS_KEY = r"Software\Microsoft\Windows\CurrentVersion\App Paths\codemander.exe"  # the dropped command's
ENV_KEY = "Environment"


class Reg(Protocol):
    """HKCU only. A value name of "" is the key's default value."""

    def get(self, key: str, name: str) -> Optional[tuple[str, int]]: ...
    def set(self, key: str, name: str, value: str, kind: int = REG_SZ) -> None: ...
    def delete_value(self, key: str, name: str) -> None: ...
    def delete_tree(self, key: str) -> None: ...
    def key_exists(self, key: str) -> bool: ...
    def is_empty(self, key: str) -> bool: ...  # no subkeys and no values
    def delete_key(self, key: str) -> None: ...  # one key, which must be empty


class WinReg:
    """The real thing: winreg under HKEY_CURRENT_USER."""

    def __init__(self):
        import winreg
        self._w = winreg

    def get(self, key, name):
        w = self._w
        try:
            with w.OpenKey(w.HKEY_CURRENT_USER, key, 0, w.KEY_READ) as k:
                value, kind = w.QueryValueEx(k, name)
        except FileNotFoundError:
            return None
        return (value, kind) if isinstance(value, str) else None

    def set(self, key, name, value, kind=REG_SZ):
        w = self._w
        with w.CreateKeyEx(w.HKEY_CURRENT_USER, key, 0, w.KEY_SET_VALUE) as k:
            w.SetValueEx(k, name, 0, kind, value)

    def delete_value(self, key, name):
        w = self._w
        try:
            with w.OpenKey(w.HKEY_CURRENT_USER, key, 0, w.KEY_SET_VALUE) as k:
                w.DeleteValue(k, name)
        except FileNotFoundError:
            pass

    def key_exists(self, key):
        w = self._w
        try:
            with w.OpenKey(w.HKEY_CURRENT_USER, key, 0, w.KEY_READ):
                return True
        except FileNotFoundError:
            return False

    def is_empty(self, key):
        w = self._w
        with w.OpenKey(w.HKEY_CURRENT_USER, key, 0, w.KEY_READ) as k:
            subkeys, values, _ = w.QueryInfoKey(k)
        return subkeys == 0 and values == 0

    def delete_key(self, key):
        w = self._w
        try:
            w.DeleteKey(w.HKEY_CURRENT_USER, key)
        except FileNotFoundError:
            pass

    def delete_tree(self, key):
        if not key.strip("\\"):
            raise ValueError("refusing to delete the root")
        w = self._w
        try:
            with w.OpenKey(w.HKEY_CURRENT_USER, key, 0, w.KEY_READ | w.KEY_WRITE) as k:
                while True:
                    try:
                        child = w.EnumKey(k, 0)
                    except OSError:
                        break
                    self.delete_tree(key + "\\" + child)
        except FileNotFoundError:
            return
        w.DeleteKey(w.HKEY_CURRENT_USER, key)


class FakeReg:
    """In-memory Reg for tests. Like CreateKeyEx, set() creates every missing parent key."""

    def __init__(self):
        # lower key -> (key, values); HKCU\Software and Environment always exist
        self._keys: dict[str, tuple[str, dict[str, tuple[str, int]]]] = {"software": ("Software", {}), "environment": ("Environment", {})}

    def _create(self, key):
        parts = key.split("\\")
        for n in range(1, len(parts) + 1):
            part = "\\".join(parts[:n])
            self._keys.setdefault(part.lower(), (part, {}))
        return self._keys[key.lower()][1]

    def get(self, key, name):
        entry = self._keys.get(key.lower())
        return entry[1].get(name.lower()) if entry else None

    def set(self, key, name, value, kind=REG_SZ):
        self._create(key)[name.lower()] = (value, kind)

    def delete_value(self, key, name):
        entry = self._keys.get(key.lower())
        if entry:
            entry[1].pop(name.lower(), None)

    def delete_tree(self, key):
        low = key.lower()
        for k in [k for k in self._keys if k == low or k.startswith(low + "\\")]:
            del self._keys[k]

    def key_exists(self, key):
        return key.lower() in self._keys

    def is_empty(self, key):
        low = key.lower()
        return not self._keys[low][1] and not any(k.startswith(low + "\\") for k in self._keys)

    def delete_key(self, key):
        self._keys.pop(key.lower(), None)

    def snapshot(self) -> dict:
        """Every key with its values, to compare a registry before and after."""
        return {k: dict(v[1]) for k, v in self._keys.items()}


def _broadcast_environment() -> None:
    """Tell running programs (Explorer included) that the environment changed; they re-read it when they next start."""
    user32 = ctypes.windll.user32
    user32.SendMessageTimeoutW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_wchar_p,
                                           ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
    user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
    result = ctypes.c_size_t(0)
    # HWND_BROADCAST, WM_SETTINGCHANGE, 0, "Environment", SMTO_ABORTIFHUNG, 5 s
    user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, "Environment", 0x2, 5000, ctypes.byref(result))


def _remove_tree(path: Path) -> None:
    """Delete a folder with everything in it (the old bin\ with its codemander.exe); nothing there is the user's."""
    shutil.rmtree(path, ignore_errors=True)


@dataclass
class Env:
    app_dir: Path
    bin_dir: Path
    broadcast: Callable[[], None] = _broadcast_environment
    remove_tree: Callable[[Path], None] = _remove_tree


def default_env() -> Env:
    from gyrus.frozen import app_dir
    return Env(app_dir=app_dir(), bin_dir=app_dir() / "bin")


def _same(a: str, b: str) -> bool:
    return os.path.normcase(a).rstrip("\\") == os.path.normcase(b).rstrip("\\")


def _has_entry(path_value: str, entry: str) -> bool:
    return any(_same(p, entry) for p in path_value.split(";"))


MARKER_KEY = r"Software\Gyrus\Integration"
MARKER_PARENT = r"Software\Gyrus"
# What Codemander (this app's name before Gyrus, up to v1.0.3) wrote: its right-click keys and its record. Gyrus removes
# them whenever it switches the menu on or off, so an upgrade never leaves two menu entries (the old one would also
# point at a Codemander exe that is gone).
LEGACY_CTX_KEYS = (r"Software\Classes\Directory\shell\Codemander", r"Software\Classes\Directory\Background\shell\Codemander")
LEGACY_MARKER_KEY = r"Software\Codemander\Integration"
LEGACY_MARKER_PARENT = r"Software\Codemander"


def _ancestors(key: str) -> list[str]:
    """Every key above this one, shallowest first (the key itself excluded)."""
    parts = key.split("\\")
    return ["\\".join(parts[:n]) for n in range(1, len(parts))]


class Integration:
    def __init__(self, reg: Reg, env: Env):
        self._reg, self._env = reg, env

    def _launch_exe(self) -> Path: return self._env.app_dir / "gyrus-launch.exe"
    def _menu_command(self) -> str: return f'"{self._launch_exe()}" "%V"'
    def _icon(self) -> str: return f"{self._env.app_dir / 'Gyrus.exe'},0"

    # the record of what we changed
    def _marker(self, name: str) -> Optional[str]:
        got = self._reg.get(MARKER_KEY, name)
        return got[0] if got else None

    def _created(self) -> list[str]:
        return [k for k in (self._marker("CreatedKeys") or "").split("|") if k]

    def _record_new_parents(self, leaves: list[str]) -> None:
        """Remember which parent keys of these leaves don't exist yet, before anything creates them."""
        created = self._created()
        known = {k.lower() for k in created}
        for leaf in leaves:
            for anc in _ancestors(leaf):
                if anc.lower() not in known and not self._reg.key_exists(anc):
                    created.append(anc)
                    known.add(anc.lower())
        self._reg.set(MARKER_KEY, "CreatedKeys", "|".join(created))

    def _prune(self, leaves: list[str]) -> None:
        """Delete the parents we created above these (already deleted) leaves, deepest first, if empty."""
        created = self._created()
        for leaf in leaves:
            for anc in reversed(_ancestors(leaf)):
                if anc.lower() in {k.lower() for k in created} and self._reg.key_exists(anc):
                    if not self._reg.is_empty(anc):
                        break
                    self._reg.delete_key(anc)
                    created = [k for k in created if k.lower() != anc.lower()]
        self._reg.set(MARKER_KEY, "CreatedKeys", "|".join(created)) if self._reg.key_exists(MARKER_KEY) else None

    def _clean_marker_if_idle(self) -> None:
        if (self._reg.key_exists(CTX_KEYS[0]) or self._reg.key_exists(CTX_KEYS[1])
                or self._reg.key_exists(APP_PATHS_KEY) or self._marker("PathAdded") == "1"):
            return
        self._reg.delete_tree(MARKER_KEY)
        if self._reg.key_exists(MARKER_PARENT) and self._reg.is_empty(MARKER_PARENT):
            self._reg.delete_key(MARKER_PARENT)

    def retire_legacy_menu(self) -> None:
        """Remove Codemander's folder right-click entry and its record, and the parent keys it had created (if empty).
        Idempotent; a no-op when there is nothing of Codemander's."""
        created = [k for k in ((self._reg.get(LEGACY_MARKER_KEY, "CreatedKeys") or ("",))[0]).split("|") if k]
        for key in LEGACY_CTX_KEYS:
            self._reg.delete_tree(key)
        known = {k.lower() for k in created}
        for leaf in LEGACY_CTX_KEYS:
            for anc in reversed(_ancestors(leaf)):
                if anc.lower() in known and self._reg.key_exists(anc):
                    if not self._reg.is_empty(anc):
                        break
                    self._reg.delete_key(anc)
        self._reg.delete_tree(LEGACY_MARKER_KEY)
        if self._reg.key_exists(LEGACY_MARKER_PARENT) and self._reg.is_empty(LEGACY_MARKER_PARENT):
            self._reg.delete_key(LEGACY_MARKER_PARENT)

    # the folder right-click entry (on a folder and on a folder's empty background)
    def context_menu(self, on: bool) -> None:
        self.retire_legacy_menu()
        if on:
            self._record_new_parents(list(CTX_KEYS) + [k + r"\command" for k in CTX_KEYS])
            for key in CTX_KEYS:
                self._reg.set(key, "", MENU_LABEL)
                self._reg.set(key, "Icon", self._icon())
                self._reg.set(key + r"\command", "", self._menu_command())
        else:
            for key in CTX_KEYS:
                self._reg.delete_tree(key)
            self._prune(list(CTX_KEYS))
            self._clean_marker_if_idle()

    def _context_menu_on(self) -> bool:
        return all((self._reg.get(k, "") or ("",))[0] == MENU_LABEL
                   and (self._reg.get(k + r"\command", "") or ("",))[0] == self._menu_command() for k in CTX_KEYS)

    # the dropped `codemander` command: cleanup only. Idempotent; a no-op when it was never on.
    def remove_command(self) -> None:
        bin_dir = str(self._env.bin_dir)
        current = self._reg.get(ENV_KEY, "Path")
        if self._marker("PathAdded") == "1" and current is not None:
            self._remove_our_path(current, bin_dir, self._marker("PathPrior"))
        had_trace = self._reg.key_exists(APP_PATHS_KEY) or self._marker("PathAdded") is not None
        self._reg.delete_tree(APP_PATHS_KEY)
        self._prune([APP_PATHS_KEY])
        if self._reg.key_exists(MARKER_KEY):
            self._reg.delete_value(MARKER_KEY, "PathAdded")
            self._reg.delete_value(MARKER_KEY, "PathPrior")
        self._clean_marker_if_idle()
        self._env.remove_tree(self._env.bin_dir)
        if had_trace:
            self._env.broadcast()

    def _remove_our_path(self, current: tuple[str, int], entry: str, prior: Optional[str]) -> None:
        """Take out every exact copy of our entry; the rest of the value stays byte-identical."""
        value, kind = current
        kept = [p for p in value.split(";") if p != entry]
        restored = ";".join(kept)
        if restored == "" and prior == "absent":
            self._reg.delete_value(ENV_KEY, "Path")  # we created it
        elif restored != value:
            self._reg.set(ENV_KEY, "Path", restored, kind)

    def state(self) -> dict:
        return {"contextMenu": self._context_menu_on()}


def cli(args: list[str], factory: Optional[Callable[[], Integration]] = None, frozen: Optional[bool] = None) -> int:
    """`Gyrus.exe --integration <contextMenu> <on|off>` or `command off` (args after --integration). 0 done, 1 failed.

    `command on` is refused: the command was dropped; `command off` is the cleanup the installer runs."""
    if frozen is None:
        from gyrus.frozen import is_frozen
        frozen = is_frozen()
    if len(args) != 2 or args[0] not in ("contextMenu", "command") or args[1] not in ("on", "off") or not frozen:
        return 1
    if args == ["command", "on"]:
        return 1
    try:
        integ = factory() if factory else Integration(WinReg(), default_env())
        if args[0] == "contextMenu":
            integ.context_menu(args[1] == "on")
        else:
            integ.remove_command()
    except Exception:
        return 1
    return 0
