r"""Finds the Claude Code executable: on PATH first, then in the places the installers use.

Standard locations (a candidate that doesn't exist is simply skipped):
  %USERPROFILE%\.local\bin\claude.exe          the native installer
  %APPDATA%\npm\claude.cmd                      npm install -g @anthropic-ai/claude-code
  %LOCALAPPDATA%\Programs\claude\claude.exe     a per-user program install
An app started from the Start menu can have an older PATH than the shell the user installed from, hence the list.
"""

import os
import subprocess
from pathlib import Path

DEFAULT_PATHEXT = ".EXE;.CMD;.BAT"
SCRIPT_SUFFIXES = (".cmd", ".bat")


class ClaudeMissing(FileNotFoundError):
    """Claude Code isn't installed (or can't be found); the UI shows its "Claude Code is needed" screen."""


def standard_candidates(env: dict) -> list[Path]:
    out = []
    for var, parts in (("USERPROFILE", (".local", "bin", "claude.exe")), ("APPDATA", ("npm", "claude.cmd")),
                       ("LOCALAPPDATA", ("Programs", "claude", "claude.exe"))):
        base = env.get(var)
        if base:
            out.append(Path(base, *parts))
    return out


def find_claude(env_path: str, candidates: list[Path], pathext: str = DEFAULT_PATHEXT, is_file=os.path.isfile) -> Path | None:
    """The first claude on env_path (trying each PATHEXT extension in order), else the first existing candidate."""
    exts = [e if e.startswith(".") else "." + e for e in pathext.split(";") if e] or DEFAULT_PATHEXT.split(";")
    for folder in env_path.split(os.pathsep):
        folder = folder.strip().strip('"')
        if not folder:
            continue
        for ext in exts:
            p = Path(folder, "claude" + ext.lower())
            if is_file(p):
                return p
    for p in candidates:
        if is_file(p):
            return p
    return None


def locate_claude(env: dict | None = None) -> Path | None:
    """find_claude against the real environment, resolved fresh on each call (installing Claude Code needs no restart)."""
    env = os.environ if env is None else env
    return find_claude(env.get("PATH", ""), standard_candidates(env), env.get("PATHEXT", DEFAULT_PATHEXT))


CMD_UNSAFE = frozenset('"%' + chr(13) + chr(10) + chr(0))  # cannot be passed through cmd.exe safely (see wrap_command)
CMD_SPECIAL = frozenset(' ' + chr(9) + '&|<>^()')  # cmd metacharacters (and blanks): harmless inside a quoted token
_CMD_HEAD = ["cmd.exe", "/d", "/s", "/c"]


def _cmd_quote(arg: str) -> str:
    """One argument for a line cmd.exe parses and then CommandLineToArgvW splits (always quoted when it needs it)."""
    if any(c in CMD_UNSAFE for c in arg):
        raise ValueError(f"argument can't be passed through cmd.exe safely: {arg!r}")
    if arg and not any(c in CMD_SPECIAL for c in arg):
        return arg
    trailing = len(arg) - len(arg.rstrip("\\"))
    return '"' + arg + "\\" * trailing + '"'  # backslashes before the closing quote are doubled


def wrap_command(claude: str, args: list[str]) -> list[str]:
    """argv that starts claude with args. A .cmd/.bat npm shim can't be started directly in a pseudo-console, so it
    runs as `cmd.exe /d /s /c "<inner command line>"`: /s makes cmd strip exactly the outer quote pair, so the inner
    line keeps its own quotes (paths with spaces). Metacharacters (& | < > ^ parentheses, blanks) are protected by
    quoting each argument. Arguments containing a double quote, a percent sign (cmd expands %VAR% even inside
    quotes) or a line break can't be made safe, so they are rejected with ValueError. A .exe is spawned directly
    and its arguments are not restricted. Use to_cmdline() to turn the result into the real command line."""
    if not str(claude).lower().endswith(SCRIPT_SUFFIXES):
        return [str(claude), *args]
    inner = " ".join(_cmd_quote(a) for a in [str(claude), *args])
    return [*_CMD_HEAD, '"' + inner + '"']


def is_cmd_wrapped(argv: list[str]) -> bool:
    return len(argv) == 5 and argv[:4] == _CMD_HEAD


def to_cmdline(argv: list[str]) -> str:
    """The command line (without the program name, leading blank included) for argv; a cmd-wrapped argv is used
    verbatim, since quoting its outer quote pair again would break /s."""
    if is_cmd_wrapped(argv):
        return " " + " ".join(argv[1:])
    return " " + subprocess.list2cmdline(argv[1:])
