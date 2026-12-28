"""packaging/gyrus.iss: the installer reflects exactly what the user leaves ticked (final review I2)."""

import re
from pathlib import Path

from gyrus import integration

ISS = Path(__file__).resolve().parent.parent / "packaging" / "gyrus.iss"


def _text() -> str:
    return ISS.read_text(encoding="utf-8-sig")


def _section(name: str) -> str:
    m = re.search(rf"^\[{name}\]\s*$(.*?)(?=^\[\w+\]\s*$|\Z)", _text(), re.M | re.S)
    assert m, name
    return m.group(1)


def _entries(name: str) -> list[dict]:
    out = []
    for line in _section(name).splitlines():
        line = line.strip()
        if not line or line.startswith(";"):
            continue
        fields = {}
        for part in re.split(r';\s*(?=\w+:)', line):
            key, _, value = part.partition(":")
            fields[key.strip()] = value.strip().strip('"')
        out.append(fields)
    return out


def test_previous_tasks_are_not_reused():
    assert re.search(r"^UsePreviousTasks=no\s*$", _section("Setup"), re.M)


def test_ticked_integrations_turn_on_and_unticked_ones_that_are_on_turn_off():
    runs = {e.get("Parameters"): e for e in _entries("Run") if e.get("Parameters", "").startswith("--integration")}
    for name, task in (("contextMenu", "contextmenu"),):
        on, off = runs[f"--integration {name} on"], runs[f"--integration {name} off"]
        assert on.get("Tasks") == task and "Check" not in on
        assert "Tasks" not in off and off.get("Check") == f"TurnOff('{name}')"
        for e in (on, off):
            assert "runhidden" in e["Flags"] and "waituntilterminated" in e["Flags"]


def test_boxes_start_from_the_real_registry_state():
    code = _section("Code")
    for key in integration.CTX_KEYS:
        assert f"'{key}'" in code, key  # the same keys the app's state() and markers use
    assert "WizardSelectTasks" in code
    assert "wpSelectTasks" in code  # applied once the task list exists (interactive page and silent run)
    assert "/TASKS=" in code and "/MERGETASKS=" in code  # an explicit task list on the command line wins


def test_upgrade_no_longer_forces_the_command_on():
    code = _section("Code")
    assert "--integration command on" not in code and "--integration contextMenu on" not in code


def test_command_is_dropped_but_cleaned_up_on_install_and_uninstall():
    assert not any(t.get("Name") == "command" for t in _entries("Tasks"))
    assert "--integration command on" not in _text()
    for section in ("Run", "UninstallRun"):
        offs = [e for e in _entries(section) if e.get("Parameters") == "--integration command off"]
        assert len(offs) == 1, section
        assert "Tasks" not in offs[0] and "Check" not in offs[0]  # every time, unconditionally
        assert "runhidden" in offs[0]["Flags"] and "waituntilterminated" in offs[0]["Flags"]
    assert any(e.get("Name") == r"{app}\bin" and e.get("Type") == "filesandordirs" for e in _entries("UninstallDelete"))
