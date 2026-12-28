"""Session controls (model, thinking, remote, verbose, cancel) and the queue that holds slash commands
until the session can take them without corrupting the user's half-typed draft."""

from gyrus.menus import MODEL_LABELS

EFFORTS = ("low", "medium", "high", "xhigh", "max")
TOGGLE_VALUES = ("on", "off")
CONTROL_KINDS = ("model", "effort", "remote", "verbose", "cancel")
IMMEDIATE = ("cancel",)  # a single keystroke, safe at any time
SLASH_STATES = ("idle", "your_turn")

REMOTE_COMMAND = "/remote-control"
REMOTE_KEYS = REMOTE_COMMAND + "\r"
# Opens the picker; the hub then picks the row (model) or moves the effort with ←/→ (effort) and presses "s":
# this session only. (/model <arg> and /effort <level> both save a default for new sessions.)
MODEL_KEYS = "/model\r"
RESTART = ""  # verbose has no keys: the hub restarts the session with or without --verbose


def is_remote_command(line: str) -> bool:
    """A submitted prompt line that runs /remote-control: the whole command, its /rc alias, or a prefix
    of at least "/rem" (Enter then runs the highlighted suggestion)."""
    word = line.strip()
    return word == "/rc" or (len(word) >= 4 and REMOTE_COMMAND.startswith(word))


def keys_for(kind: str, value: str | None) -> str:
    """Keystrokes for a control. remote is a toggle, so its keys ignore on/off."""
    if kind == "model" and value in MODEL_LABELS:
        return MODEL_KEYS
    if kind == "effort" and value in EFFORTS:
        return MODEL_KEYS
    if kind == "remote" and value in TOGGLE_VALUES:
        return REMOTE_KEYS
    if kind == "verbose" and value in TOGGLE_VALUES:
        return RESTART
    if kind == "cancel" and value is None:
        return "\x1b"
    raise ValueError(f"bad control: {kind!r} {value!r}")


class Draft:
    """Whether the user may have text typed at Claude's prompt. Backspace isn't counted, so a
    typed-then-erased draft stays non-empty until Enter or Ctrl+C: the safe direction."""

    def __init__(self):
        self.empty = True
        self.submitted = False  # Enter just sent a non-empty draft; the turn hasn't started yet
        self._last = ""  # last printable character, to spot backslash+Enter (line continuation)
        self.line = ""  # what was typed on the prompt line since the last Enter, as far as the hub can tell
        self.last_line = ""  # the line the last Enter submitted

    def clear(self) -> None:
        """The prompt box is seen empty on screen (erased with Backspace or Esc Esc, which the keys can't show)."""
        self.empty = True
        self._last = ""
        self.line = ""

    def feed(self, data: str) -> None:
        if data.startswith("\x1b"):
            # A lone Esc doesn't clear Claude Code's prompt (it takes two), so it leaves the draft as is.
            if "\x1b[200~" in data:  # bracketed paste: real text
                self.empty = False
                self._last = ""
                self.line += data.replace("\x1b[200~", "").replace("\x1b[201~", "")
            return  # arrows, focus reports and other escape sequences
        for c in data:
            if c == "\r" and self._last == "\\":
                self._last = ""  # backslash+Enter continues the line: the draft is still there
            elif c in "\r\x03":
                if c == "\r" and not self.empty:
                    self.submitted = True
                if c == "\r":
                    self.last_line = self.line
                self.empty = True
                self._last = ""
                self.line = ""
            elif c in "\x7f\b":
                self.line = self.line[:-1]
            elif c.isprintable():
                self.empty = False
                self._last = c
                self.line += c


class ControlQueue:
    def __init__(self):
        self._pending: dict[str, str | None] = {}

    def request(self, kind: str, value: str | None) -> None:
        keys_for(kind, value)  # validates
        self._pending.pop(kind, None)  # latest value wins, and moves to the back
        self._pending[kind] = value

    def ready(self, state: str, draft_empty: bool) -> list[str]:
        """Keystrokes that can go out now; they leave the queue. All immediate ones, but at most
        one slash command: the next must wait until Claude has handled it."""
        return [keys for _, _, keys in self.ready_items(state, draft_empty)]

    def ready_items(self, state: str, draft_empty: bool) -> list[tuple[str, str | None, str]]:
        """Like ready(), as (kind, value, keys)."""
        slash_ok = state in SLASH_STATES and draft_empty
        out = []
        slash_sent = False
        for kind in list(self._pending):
            if kind in IMMEDIATE:
                value = self._pending.pop(kind)
                out.append((kind, value, keys_for(kind, value)))
            elif slash_ok and not slash_sent:
                value = self._pending.pop(kind)
                out.append((kind, value, keys_for(kind, value)))
                slash_sent = True
        return out

    def pending_value(self, kind: str) -> str | None:
        return self._pending.get(kind)

    def drop(self, kind: str) -> None:
        self._pending.pop(kind, None)

    def pending(self) -> dict[str, str | None]:
        return {k: v for k, v in self._pending.items() if k not in IMMEDIATE}

    def clear(self) -> None:
        self._pending.clear()
