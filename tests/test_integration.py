import sys
from pathlib import Path

import pytest

from gyrus import integration
from gyrus.integration import Env, FakeReg, Integration, REG_EXPAND_SZ, REG_SZ

APP = Path(r"C:\Apps\Gyrus")
BIN = APP / "bin"
CTX = r"Software\Classes\Directory\shell\Gyrus"
CTX_BG = r"Software\Classes\Directory\Background\shell\Gyrus"
APP_PATHS = r"Software\Microsoft\Windows\CurrentVersion\App Paths\codemander.exe"
ENV_KEY = "Environment"


class World:
    """Fake registry + fake file system + recorded broadcasts: nothing real is touched."""

    def __init__(self, path=None):
        self.reg = FakeReg()
        if path is not None:
            self.reg.set(ENV_KEY, "Path", path[0], path[1])
        self.files, self.broadcasts = set(), []

        def remove_tree(p):
            self.files = {f for f in self.files if not f.startswith(str(p) + "\\")}

        self.env = Env(app_dir=APP, bin_dir=BIN, broadcast=lambda: self.broadcasts.append(1), remove_tree=remove_tree)
        self.integ = Integration(self.reg, self.env)


def old_command_on(w):
    """The state v1.0.0/1.0.1 left behind with the command on (their code, replayed): PATH entry, App Paths, marker, bin exe."""
    integ, reg = w.integ, w.reg
    w.files.add(str(BIN / "gyrus.exe"))
    integ._record_new_parents([APP_PATHS])
    current = reg.get(ENV_KEY, "Path")
    if current is not None and any(p == str(BIN) for p in current[0].split(";")):
        reg.set(integration.MARKER_KEY, "PathAdded", "0")
    else:
        prior = "absent" if current is None else ("empty" if current[0] == "" else "value")
        reg.set(integration.MARKER_KEY, "PathAdded", "1")
        reg.set(integration.MARKER_KEY, "PathPrior", prior)
        reg.set(ENV_KEY, "Path", str(BIN) if prior in ("absent", "empty") else current[0] + ";" + str(BIN),
                current[1] if current else REG_EXPAND_SZ)
    reg.set(APP_PATHS, "", str(BIN / "gyrus.exe"))


def test_context_menu_on_off():
    w = World()
    before = w.reg.snapshot()
    w.integ.context_menu(True)
    launch = str(APP / "gyrus-launch.exe")
    for key in (CTX, CTX_BG):
        assert w.reg.get(key, "") == ("Open in Gyrus", REG_SZ)
        assert w.reg.get(key, "Icon") == (str(APP / "Gyrus.exe") + ",0", REG_SZ)
        assert w.reg.get(key + r"\command", "") == (f'"{launch}" "%V"', REG_SZ)
    assert w.integ.state()["contextMenu"] is True
    w.integ.context_menu(True)  # idempotent
    w.integ.context_menu(False)
    assert w.reg.snapshot() == before and w.integ.state()["contextMenu"] is False


def test_remove_command_cleans_an_old_install():
    w = World((r"C:\Tools;%USERPROFILE%\bin", REG_EXPAND_SZ))
    old_command_on(w)
    assert w.reg.get(ENV_KEY, "Path")[0].endswith(str(BIN))
    w.integ.remove_command()
    assert not w.files  # bin\gyrus.exe gone
    assert w.reg.get(APP_PATHS, "") is None and w.reg.get(ENV_KEY, "Path")[0] == r"C:\Tools;%USERPROFILE%\bin"
    assert w.reg.get(integration.MARKER_KEY, "PathAdded") is None
    assert len(w.broadcasts) == 1


def test_remove_command_deletes_the_whole_bin_folder():
    w = World(None)
    w.files |= {str(BIN / "gyrus.exe"), str(BIN / "other.txt")}
    w.integ.remove_command()
    assert w.files == set()


def test_remove_command_is_a_no_op_when_it_was_never_on():
    w = World((r"C:\a", REG_EXPAND_SZ))
    w.integ.context_menu(True)
    before = w.reg.snapshot()
    w.integ.remove_command()
    w.integ.remove_command()
    assert w.reg.snapshot() == before and w.integ.state() == {"contextMenu": True} and w.broadcasts == []


@pytest.mark.parametrize("original", [
    (r"C:\a;C:\b;%SystemRoot%\system32", REG_EXPAND_SZ),
    (r"C:\a;C:\b;", REG_EXPAND_SZ),  # trailing separator survives
    (r"C:\a;;C:\b", REG_SZ),  # the type and odd spacing survive
    (r"C:\Apps\Gyrus\bin2;C:\z", REG_EXPAND_SZ),  # a similar entry of someone else stays
    None,
])
def test_toggle_off_restores_path_exactly(original):
    w = World(original)
    old_command_on(w)
    w.integ.remove_command()
    after = w.reg.get(ENV_KEY, "Path")
    assert after == original  # None: the value is gone again


def test_off_removes_only_our_entry_if_the_path_changed_since():
    w = World((r"C:\a", REG_EXPAND_SZ))
    old_command_on(w)
    w.reg.set(ENV_KEY, "Path", rf"C:\a;{BIN};C:\later", REG_EXPAND_SZ)  # another installer appended after us
    w.integ.remove_command()
    assert w.reg.get(ENV_KEY, "Path") == (r"C:\a;C:\later", REG_EXPAND_SZ)


def test_state_reads_registry():
    w = World((rf"C:\a;{BIN}", REG_EXPAND_SZ))
    assert w.integ.state() == {"contextMenu": False}
    w.integ.context_menu(True)
    w.reg.delete_tree(CTX_BG)  # half-removed
    assert w.integ.state()["contextMenu"] is False


@pytest.mark.parametrize("args, call", [
    (["contextMenu", "on"], ("context_menu", True)),
    (["contextMenu", "off"], ("context_menu", False)),
    (["command", "off"], ("remove_command", None)),
])
def test_cli_maps_to_calls(args, call):
    calls = []

    class Fake:
        def context_menu(self, on): calls.append(("context_menu", on))
        def remove_command(self): calls.append(("remove_command", None))

    assert integration.cli(args, factory=lambda: Fake(), frozen=True) == 0
    assert calls == [call]


def test_cli_rejects_bad_input_and_source_runs():
    class Boom:
        def context_menu(self, on): raise OSError("denied")
        def remove_command(self): raise OSError("denied")

    for args in ([], ["command"], ["nope", "on"], ["command", "maybe"], ["command", "off", "x"]):
        assert integration.cli(args, factory=lambda: Boom(), frozen=True) == 1
    assert integration.cli(["command", "off"], factory=lambda: Boom(), frozen=True) == 1  # the call failed
    ran = []
    assert integration.cli(["command", "off"], factory=lambda: ran.append(1), frozen=False) == 1  # from source
    assert integration.cli(["command", "on"], factory=lambda: ran.append(1), frozen=True) == 1  # dropped: refused
    assert ran == []


def _seed(w):
    """A registry that already has some of the parent keys, and a value in one of them."""
    w.reg.set(r"Software\Classes\Directory\shell\Other", "", "keep")
    w.reg.set(r"Software\Microsoft\Windows\CurrentVersion", "x", "1")


@pytest.mark.parametrize("seeded", [False, True])
@pytest.mark.parametrize("path", [None, (r"C:;C:", REG_EXPAND_SZ), ("", REG_EXPAND_SZ)])
def test_old_command_plus_menu_cleans_back_to_exactly_as_before(seeded, path):
    w = World(path)
    if seeded:
        _seed(w)
    before = w.reg.snapshot()
    w.integ.context_menu(True)
    old_command_on(w)
    w.integ.remove_command()
    w.integ.remove_command()  # idempotent
    w.integ.context_menu(False)
    assert w.reg.snapshot() == before and not w.files


def test_empty_path_value_is_restored_empty_not_deleted():
    w = World(("", REG_EXPAND_SZ))
    old_command_on(w)
    assert w.reg.get(ENV_KEY, "Path") == (str(BIN), REG_EXPAND_SZ)
    w.integ.remove_command()
    assert w.reg.get(ENV_KEY, "Path") == ("", REG_EXPAND_SZ)


@pytest.mark.parametrize("existing", [rf"C:\a;{BIN};C:\b", rf"C:\a;{str(BIN).lower()}\;C:\b"])
def test_entry_the_user_already_had_is_never_removed(existing):
    w = World((existing, REG_EXPAND_SZ))
    old_command_on(w)
    w.integ.remove_command()
    assert w.reg.get(ENV_KEY, "Path") == (existing, REG_EXPAND_SZ)


def test_off_removes_every_copy_of_an_entry_we_added():
    w = World((r"C:\a", REG_EXPAND_SZ))
    old_command_on(w)
    w.reg.set(ENV_KEY, "Path", rf"C:\a;{BIN};C:\b;{BIN}", REG_EXPAND_SZ)  # another tool duplicated it
    w.integ.remove_command()
    assert w.reg.get(ENV_KEY, "Path") == (r"C:\a;C:\b", REG_EXPAND_SZ)


# --- Gyrus replaces Codemander's right-click entry (same folders, old name) ---

def _codemander_menu(reg, created=()):
    keys = (r"Software\Classes\Directory\shell\Codemander", r"Software\Classes\Directory\Background\shell\Codemander")
    for k in keys:
        reg.set(k, "", "Open in Codemander")
        reg.set(k + r"\command", "", r'"C:\Old\codemander-launch.exe" "%V"')
    reg.set(integration.LEGACY_MARKER_KEY, "CreatedKeys", "|".join(created))
    return keys


def test_turning_the_menu_on_replaces_codemanders_entry():
    w = World()
    old = _codemander_menu(w.reg)
    w.integ.context_menu(True)
    for k in old:
        assert not w.reg.key_exists(k)
    assert not w.reg.key_exists(integration.LEGACY_MARKER_KEY) and not w.reg.key_exists(integration.LEGACY_MARKER_PARENT)
    assert w.integ.state() == {"contextMenu": True}


def test_turning_the_menu_off_also_clears_codemanders_entry_and_parents_it_made():
    w = World()
    before = w.reg.snapshot()
    parents = [r"Software\Classes", r"Software\Classes\Directory", r"Software\Classes\Directory\shell",
               r"Software\Classes\Directory\Background", r"Software\Classes\Directory\Background\shell"]
    _codemander_menu(w.reg, created=parents)
    w.integ.context_menu(False)
    assert w.reg.snapshot() == before
