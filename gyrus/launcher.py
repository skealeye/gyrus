"""Builds the command line for a Gyrus-owned Claude session."""

import os
import sys
from pathlib import Path

from gyrus.bridge.settings import write_session_settings
from gyrus.claude_detect import ClaudeMissing, wrap_command
from gyrus.frozen import app_dir, hook_command, is_frozen
from gyrus.pty.session import resolve_claude


# Markers a running Claude session puts in its children's environment. Inheriting them makes the new
# session think it is a sub-session (it then stops saving transcripts), so they are removed.
PARENT_SESSION_VARS = frozenset({
    "CLAUDECODE", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_SESSION_ID", "CLAUDE_PID", "CLAUDE_EFFORT",
    "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_EXECPATH", "CLAUDE_CODE_SESSION_ATTENDED",
    "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN",
})


def session_env(parent: dict, extra_path: Path | None = None) -> dict:
    """The environment for a session: the parent's minus the session markers, with extra_path appended to PATH."""
    env = {k: v for k, v in parent.items() if k.upper() not in PARENT_SESSION_VARS}
    if extra_path is not None:
        key = next((k for k in env if k.upper() == "PATH"), "PATH")
        env[key] = f"{env[key]}{os.pathsep}{extra_path}" if env.get(key) else str(extra_path)
    return env


def console_python(exe: str) -> str:
    """python.exe for a pythonw.exe: hooks run inside Claude's hidden console, and pythonw.exe has none, so every
    command it starts (the user's status line, git) would flash a window. Unchanged without a python.exe beside it."""
    path = Path(exe)
    if path.name.lower() == "pythonw.exe":
        console = path.with_name("python.exe")
        if console.is_file():
            return str(console)
    return exe


def claude_argv(sid: str, cwd: str, home: Path, cont: bool = False, remote: bool = False, resume: str | None = None,
                verbose: bool = False, model: str | None = None, effort: str | None = None,
                auto_resume: bool = True) -> list[str]:
    claude = resolve_claude()
    if claude is None:
        raise ClaudeMissing("claude was not found (is Claude Code installed?)")
    # from source: python.exe -m gyrus.bridge; from the bundle: gyrus-hook.exe (both console programs)
    settings = write_session_settings(sid, home, hook_command(is_frozen(), app_dir(), console_python(sys.executable)),
                                      auto_resume=auto_resume)
    argv = ["--settings", str(settings)]
    if resume:
        argv += ["--resume", resume]  # this tile's own conversation (--continue could pick another tile's)
    elif cont:
        argv.append("--continue")  # continue the most recent conversation in this folder
    if remote:
        argv.append("--remote-control")  # folder whose remote default is on
    if verbose:
        argv.append("--verbose")  # tool output in full, inline (Ctrl+O's transcript view would hide the prompt)
    if model:
        argv += ["--model", model]  # a restart keeps the session's model ...
    if effort:
        argv += ["--effort", effort]  # ... and effort, both for this session only
    return wrap_command(claude, argv)
