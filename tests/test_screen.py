import pytest

from gyrus.screen import Screen


def test_plain_text_and_newlines():
    s = Screen(20, 5)
    s.feed("hello\r\nworld")
    assert s.lines()[:2] == ["hello", "world"]


def test_cursor_moves_and_columns():
    s = Screen(60, 10)
    # home, then relative moves and absolute columns, like Claude Code's renderer
    s.feed("\x1b[H\r\x1b[2C\x1b[3B1.  \x1b[39mOpus\x1b[15G5.5\x1b[33G\x1b[38;2;1;2;3mFor complex")
    assert s.lines()[3] == "  1.  Opus    5.5" + " " * 15 + "For complex"


def test_diff_frame_overwrites_cells():
    s = Screen(30, 6)
    s.feed("\x1b[H\r\x1b[3C\x1b[2B\x1b[38;2;1;1;1m❯\x1b[6G4.  Sonnet\r\x1b[5C\x1b[1B5.  Haiku")
    assert s.lines()[2:4] == ["   ❯ 4.  Sonnet", "     5.  Haiku"]
    s.feed("\x1b[H\r\x1b[3C\x1b[2B \r\x1b[3C\x1b[1B\x1b[1m❯\x1b[10GHaiku")
    assert s.lines()[2:4] == ["     4.  Sonnet", "   ❯ 5.  Haiku"]


def test_cup_erase_line_and_screen():
    s = Screen(20, 4)
    s.feed("abcdef\x1b[1;3H\x1b[K")
    assert s.lines()[0] == "ab"
    s.feed("\x1b[3;1Hxyz\x1b[2J")
    assert s.lines() == ["", "", "", ""]


def test_scrolls_at_bottom_and_clamps():
    s = Screen(10, 2)
    s.feed("one\r\ntwo\r\nthree")
    assert s.lines() == ["two", "three"]
    s.feed("\x1b[99;99H!")
    assert s.lines()[1].endswith("!")


def test_ignores_osc_private_modes_and_charset():
    s = Screen(20, 2)
    s.feed("\x1b]0;title\x07\x1b(B\x0f\x1b[?2004h\x1b[?25lok")
    assert s.lines()[0] == "ok"


def test_split_escape_across_feeds():
    s = Screen(20, 2)
    s.feed("ab\x1b[")
    s.feed("1;1Hz")
    assert s.lines()[0] == "zb"



def test_dim_text_can_be_left_out():
    # Claude Code draws the empty prompt's placeholder dim (SGR 2) and typed text normal
    s = Screen(40, 2)
    s.feed("\x1b[2mTry \"fix lint\"\x1b[22m ok\r\n\x1b[38;2;2;2;2mgrey\x1b[39m")
    assert s.lines()[0] == "Try \"fix lint\" ok"
    assert s.lines(dim=False)[0] == " " * 15 + "ok"
    assert s.lines(dim=False)[1] == "grey"  # an rgb colour whose parameters include a 2 is not dim


def test_dim_resets_and_overwrites():
    s = Screen(20, 3)
    s.feed("\x1b[2mabc\x1b[0mdef")
    assert s.lines(dim=False)[0] == "   def"
    s.feed("\r\x1b[1;2;3mX\x1b[mY")  # bold+dim+italic, then reset
    assert s.lines(dim=False)[0] == " Y def"
    s.feed("\x1b[2m\x1b[2;1Hzz\x1b[2K")
    s.feed("\x1b[22mq")
    assert s.lines(dim=False)[1] == "  q"


# ---- LazyScreen: fed only when read, same result as feeding eagerly ----

import random

from gyrus.screen import LazyScreen

CLAUDE_FRAME = ("\x1b[H\x1b[2J\x1b[1mWelcome\x1b[0m\r\n\x1b[2mplaceholder\x1b[0m\r\n"
                "\x1b[10;1H─" * 1 + "\x1b[11;3H\x1b[38;2;1;2;3m❯ hello\x1b[39m\x1b[K\r\n\x1b]0;title\x07tail")


def _streams():
    rnd = random.Random(7)
    text = "".join(f"line {i} \x1b[31mred\x1b[0m\r\n" for i in range(200))
    yield "plain scroll", [text]
    yield "claude frame", [CLAUDE_FRAME, "\x1b[11;3H\x1b[2mdim\x1b[0m"]
    yield "alt screen and clear", ["abc\x1b[?1049h\x1b[2Jalt\x1b[?1049l", "\x1b[3;1Hmore\x1b[2J", "x\r\ny"]
    yield "erase variants", ["abcdef\x1b[1;3H\x1b[1K\x1b[2;1Hxyz\x1b[0J\x1b[1J"]
    yield "unicode and tabs", ["a\tb\xa0cé中\r\n\bz"]
    blob = CLAUDE_FRAME * 3 + text
    for step in (1, 2, 3, 7, 50):  # every split point of escape sequences
        yield f"split every {step}", [blob[i:i + step] for i in range(0, len(blob), step)]
    chunks, i = [], 0
    while i < len(blob):
        n = rnd.randint(1, 400)
        chunks.append(blob[i:i + n])
        i += n
    yield "random chunks", chunks


def test_lazy_equals_eager_on_every_stream():
    for name, chunks in _streams():
        eager, lazy = Screen(60, 12), LazyScreen(60, 12)
        for c in chunks:
            eager.feed(c)
            lazy.feed(c)
        assert lazy.lines() == eager.lines(), name
        assert lazy.lines(dim=False) == eager.lines(dim=False), name


def test_lazy_reads_between_feeds_match_eager():
    eager, lazy = Screen(60, 12), LazyScreen(60, 12)
    blob = CLAUDE_FRAME * 2
    for i in range(0, len(blob), 5):
        eager.feed(blob[i:i + 5])
        lazy.feed(blob[i:i + 5])
        if i % 3 == 0:
            assert lazy.lines() == eager.lines()


def test_lazy_does_not_replay_until_read():
    lazy = LazyScreen(20, 4)
    lazy.feed("hello")
    assert lazy._screen.lines()[0] == ""  # not replayed yet
    assert lazy.lines()[0] == "hello"


def test_lazy_buffer_is_bounded_and_the_tail_survives():
    lazy = LazyScreen(40, 5, max_pending=1000)
    eager = Screen(40, 5)
    for i in range(5000):
        line = f"row {i} \x1b[32mgreen\x1b[0m\r\n"
        lazy.feed(line)
        eager.feed(line)
        assert lazy._size <= 2 * 1000 + len(line)
    assert lazy.lines() == eager.lines()  # a scrolling burst ends the same


def test_lazy_trim_never_replays_half_an_escape_sequence():
    lazy = LazyScreen(40, 3, max_pending=10)
    lazy.feed("0123456789" * 3 + "\x1b[31mred\x1b[0m\r\n" + "z" * 5 + "\x1b[1;2" )
    lazy.feed("Hdone\r\n")
    assert "[" not in "".join(lazy.lines())
    # a cut inside a sequence: the digits and bracket of its tail must not print as text
    lazy2 = LazyScreen(40, 3, max_pending=4)
    lazy2.feed("ab\x1b[38;2;10;20;30mXYZ" + "pad" * 5 + "\r\nend")
    assert not any("38;2" in l or "[" in l for l in lazy2.lines())


def test_lazy_trim_forgets_a_partial_sequence_from_before():
    lazy = LazyScreen(20, 3, max_pending=5)
    lazy.feed("hi\x1b[3")
    lazy.lines()  # the screen now holds "[3" as a partial sequence
    lazy.feed("x" * 100 + "\r\nok")  # over the bound: the old partial must not glue onto this
    assert any(l.strip() == "ok" for l in lazy.lines())
    assert not any("[3" in l for l in lazy.lines())


# ---- the empty prompt's placeholder, however Claude Code draws it ----

PLACEHOLDER_DRAWS = {
    "sgr2": '\x1b[2mTry "fix lint"\x1b[22m',
    "bright_black": '\x1b[90mTry "fix lint"\x1b[39m',
    "256_grey": '\x1b[38;5;244mTry "fix lint"\x1b[39m',
    "truecolor_grey": '\x1b[38;2;136;136;136mTry "fix lint"\x1b[39m',
    "cursor_cell": '\x1b[7mT\x1b[27m\x1b[2mry "fix lint"\x1b[22m',
    "cursor_cell_grey": '\x1b[7mT\x1b[0m\x1b[38;5;244mry "fix lint"\x1b[0m',
}


@pytest.mark.parametrize("name", PLACEHOLDER_DRAWS)
def test_placeholder_variants_are_left_out(name):
    s = Screen(40, 2)
    s.feed("\x1b[H" + PLACEHOLDER_DRAWS[name])
    assert s.lines(dim=False)[0] == ""
    assert "Try" in s.lines()[0]


@pytest.mark.parametrize("sgr", ["", "\x1b[97m", "\x1b[38;5;15m", "\x1b[38;2;230;230;230m", "\x1b[38;2;200;60;60m", "\x1b[1m", "\x1b[32m"])
def test_typed_text_is_not_left_out(sgr):
    s = Screen(40, 2)
    s.feed(f"{sgr}hello\x1b[0m")
    assert s.lines(dim=False)[0] == "hello"


def test_lone_cursor_cell_on_typed_text_still_counts():
    s = Screen(40, 2)
    s.feed("\x1b[7ma\x1b[27m")  # a one-letter draft with the cursor over it
    assert s.lines(dim=False)[0] == "a"


def test_grey_resets():
    s = Screen(40, 2)
    s.feed("\x1b[90mgrey\x1b[0m typed\r\n\x1b[90mx\x1b[32my\x1b[39mz")
    assert s.lines(dim=False)[0] == "     typed"
    assert s.lines(dim=False)[1] == " yz"
