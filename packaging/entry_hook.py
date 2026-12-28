"""gyrus-hook.exe (console): what Claude Code runs for hooks and the status line. Same as python -m gyrus.bridge.

Console subsystem on purpose: it runs inside the session's hidden ConPTY console, so neither it nor what it starts
(the user's status line, via CREATE_NO_WINDOW) opens a window. Importing the module runs the bridge and exits.
"""

import gyrus.bridge.__main__  # noqa: F401
