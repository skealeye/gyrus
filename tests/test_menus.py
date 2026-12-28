from gyrus import menus
from gyrus.menus import (MODEL_LABELS, model_confirmed, panel_cursor_on_disconnect, panel_moves, picker_cursor_on,
                             picker_moves, prompt_text, read_picker, remote_marker, interrupted, picker_effort,
                             set_line, switch_dialog)

# Screens as replayed from a real Claude Code v2.1.312 session (blank rows dropped).
PICKER = """\
   Select model
   Switch between Claude models. Your pick becomes the default for new sessions. For other/previous model names,
   specify with --model.

     1.  Default (recommended)  Fable 5.1
     2.  Opus 5.5               For complex work and everyday tasks
     3.  Fable 5.1              For your toughest challenges
   ❯ 4.  Sonnet 5.5 ✔           Most efficient for simpler tasks
     5.  Haiku 5.5              Fastest for quick answers
     6.  Haiku 4.5              Fastest for quick answers
     7.  Sonnet 5               Efficient for routine tasks
     8.  Opus 5                 Best for everyday, complex tasks
     9.  Fable 5                Most capable for your hardest and longest-running tasks
   ↓ 10. Opus 4.8               Best for everyday, complex tasks
      … +3 models

   ◐ Medium effort (default) ←/→ to adjust

   Enter to set as default · s to use this session only · Esc to cancel""".split("\n")

PANEL = """\
❯ /remote-control
  /remote-control is active · Continue here, on your phone, or at
  https://claude.ai/code/session_0183DBHba8yv2HEVP3Wixi4p
▔▔▔▔▔▔▔▔▔▔▔▔▔▔▔▔▔▔▔▔
   Remote Control

   This session is available in the Claude mobile app and at https://claude.ai/code/session_x.

     Disconnect this session
     Show QR code   Scan with your phone to open this session
   ❯ Continue

   Enter to select · Esc to continue""".split("\n")


def test_model_top():
    assert menus.MODEL_TOP == 5


def test_read_picker_rows_cursor_and_current():
    p = read_picker(PICKER)
    assert p.rows[1] == "Default (recommended)" and p.rows[4] == "Sonnet 5.5" and p.rows[10] == "Opus 4.8"
    assert p.cursor == 4 and p.current == 4
    assert p.default_model == "Fable 5.1"
    assert read_picker(["❯ /model", "  ⎿  Kept model as Sonnet 5.5"]) is None


def test_picker_moves_from_screen_and_fallback():
    p = read_picker(PICKER)
    assert picker_moves(p, "Fable 5.1") == -1
    assert picker_moves(p, "Sonnet 5.5") == 0
    assert picker_moves(p, "Opus 4.8") == 6
    # not on screen: the known order is v2.1.326's (Fable 5.2 third), which these v2.1.312 rows contradict
    assert picker_moves(p, "Sonnet 4.6") is None
    assert picker_moves(p, "GPT 9") is None


def test_picker_fallback_refused_when_visible_rows_disagree():
    shuffled = [l.replace("2.  Opus 5.5", "2.  Opus 9.9") for l in PICKER]
    assert picker_moves(read_picker(shuffled), "Sonnet 4.6") is None
    assert picker_moves(read_picker(shuffled), "Fable 5.1") == -1  # on screen: still fine


def test_picker_cursor_on_target():
    moved = [l.replace("   ❯ 4.  Sonnet 5.5 ✔", "     4.  Sonnet 5.5 ✔").replace("     3.  Fable 5.1", "   ❯ 3.  Fable 5.1")
             for l in PICKER]
    assert picker_cursor_on(moved, "Fable 5.1")
    assert not picker_cursor_on(PICKER, "Fable 5.1")
    assert picker_cursor_on(PICKER, "Sonnet 5.5")
    fable5 = [l.replace("     9.  Fable 5 ", "   ❯ 9.  Fable 5 ").replace("   ❯ 4.", "     4.") for l in PICKER]
    assert picker_cursor_on(fable5, "Fable 5") and not picker_cursor_on(fable5, "Fable 5.1")


def test_model_confirmed_reads_the_lowest_set_line():
    old = ["❯ /model", "  ⎿  Set model to Fable 5.1 for this session only"]
    assert model_confirmed(old, "Fable 5.1", None)
    both = old + ["❯ /model", "  ⎿  Set model to Sonnet 5.5 for this session only"]
    assert model_confirmed(both, "Sonnet 5.5", None) and not model_confirmed(both, "Fable 5.1", None)
    assert not model_confirmed(PICKER, "Sonnet 5.5", None)  # picker still open
    assert not model_confirmed(["  ⎿  Kept model as Sonnet 5.5"], "Sonnet 5.5", None)
    assert model_confirmed(["  ⎿  Set model to Fable 5.1 for this session only"], "Default (recommended)", "Fable 5.1")
    assert not model_confirmed(["  ⎿  Set model to Fable 5 for this session only"], "Fable 5.1", None)


def test_remote_marker_lowest_wins():
    assert remote_marker(["❯ /remote-control", "  /remote-control is active · Continue here"]) == "on"
    assert remote_marker(["  /remote-control is active · x", "❯ /remote-control", "  ⎿  Remote Control disconnected."]) == "off"
    assert remote_marker(PANEL) == "panel"
    assert remote_marker(["   Enable Remote Control?", "   ❯ Enable Remote Control", "     Never mind"]) == "consent"
    assert remote_marker(["❯ hello"]) is None


def test_panel_moves_and_cursor():
    assert panel_moves(PANEL) == -2
    assert not panel_cursor_on_disconnect(PANEL)
    on = [l.replace("     Disconnect", "   ❯ Disconnect").replace("   ❯ Continue", "     Continue") for l in PANEL]
    assert panel_moves(on) == 0 and panel_cursor_on_disconnect(on)
    assert panel_moves(["❯ hello"]) is None


RULE = "─" * 120
# The bottom of a v2.1.312 session, dim text already left out (Screen.lines(dim=False)).
def box(*body, below=("  ⏵⏵ bypass permissions on (shift+tab to cycle)",)):
    return ["● done", "", RULE, *body, RULE, *below]


def test_prompt_text_reads_the_box():
    assert prompt_text(box("❯")) == ""  # empty, or only a dim placeholder
    assert prompt_text(box("❯ hello")) == "hello"
    assert prompt_text(box("❯ first line", "  second")) == "first line\nsecond"
    assert prompt_text(box("❯ /effort high")) == "/effort high"  # recalled from history with Up
    labelled = ["● ok", "─── History 27/27 " + "─" * 100, "❯ Say only: ok", RULE]  # the box while browsing history
    assert prompt_text(labelled) == "Say only: ok"
    assert prompt_text(["───" + " " * 15 + "─" * 100, "❯ Say only: ok", RULE]) == "Say only: ok"  # its label is dim


def test_prompt_text_takes_the_lowest_box_and_ignores_old_prompts():
    lines = ["❯ an old prompt", "● reply", *box("❯ draft")]
    assert prompt_text(lines) == "draft"
    lines = box("❯ older") + ["● reply"] + box("❯")
    assert prompt_text(lines) == ""


def test_prompt_text_none_without_a_whole_box():
    assert prompt_text(["❯ hello", "  ⏵⏵ bypass permissions on"]) is None  # no rules
    assert prompt_text([RULE, "❯ hello"]) is None  # not closed (still drawing)
    assert prompt_text([RULE, "  Showing detailed transcript · ctrl+o to toggle", ""]) is None  # transcript view
    assert prompt_text(PICKER) is None and prompt_text(PANEL) is None
    assert prompt_text([]) is None


def test_interrupted_marker():
    assert interrupted(["● The History of Tea", "  ⎿  Interrupted · What should Claude do instead?", RULE, "❯"])
    assert not interrupted(["● done", RULE, "❯ Interrupted is just a word here", RULE])


def test_set_line_reads_name_and_effort():
    assert set_line(["  ⎿  Set model to Haiku 5.5 for this session only"]) == ("Haiku 5.5", None)
    assert set_line(["  ⎿  Set model to Sonnet 5.5 for this session only with high effort"]) == ("Sonnet 5.5", "high")
    assert set_line(["  ⎿  Set model to Fable 5.1 (default) for this session only"]) == ("Fable 5.1", None)
    assert set_line(["  ⎿  Set model to Opus 4.8 for this session only with xHigh effort"]) == ("Opus 4.8", "xhigh")
    assert set_line(["❯ hello"]) is None


def test_model_confirmed_accepts_the_default_marker():
    # picking the row of the model that is the default prints "Set model to Fable 5.1 (default) ..."
    assert model_confirmed(["  ⎿  Set model to Fable 5.1 (default) for this session only"], "Fable 5.1", "Fable 5.1")
    assert model_confirmed(["  ⎿  Set model to Sonnet 5.5 for this session only with high effort"], "Sonnet 5.5", None)


SWITCH = """\
▔▔▔▔▔▔▔▔
   Switch model?
   Your next response will be slower and use more tokens

   This conversation is cached for the current model. Switching to Haiku 5.5 means the full history gets re-read.

   ❯ 1. Yes, switch to Haiku 5.5
     2. No, go back""".split("\n")


def test_switch_dialog_names_its_target():
    assert switch_dialog(SWITCH) == "Haiku 5.5"
    assert switch_dialog(PICKER) is None
    assert switch_dialog(["❯ /model", "  ⎿  Set model to Haiku 5.5 for this session only"]) is None


def test_picker_effort_reads_the_effort_line():
    assert picker_effort(PICKER) == "medium"  # "◐ Medium effort (default) ←/→ to adjust"
    swap = lambda text: [l if "effort" not in l else f"   ● {text} ←/→ to adjust" for l in PICKER]
    assert picker_effort(swap("High effort")) == "high"
    assert picker_effort(swap("xHigh effort")) == "xhigh"
    assert picker_effort(swap("Max effort")) == "max"
    assert picker_effort(swap("Low effort")) == "low"
    assert picker_effort([l for l in PICKER if "effort" not in l]) is None


def test_prompt_text_ignores_a_placeholder_the_screen_did_not_see_as_dim():
    assert prompt_text(box('❯ Try "write a test for <filepath>"')) == ""
    assert prompt_text(box('❯ ry "fix lint errors"')) == ""  # the cursor cell ate the T
    assert prompt_text(box('❯ Try something else')) == "Try something else"
    assert prompt_text(box('❯ Try "x" and then more')) == 'Try "x" and then more'


# Claude Code v2.1.326 as Gyrus runs it (no WT_SESSION in its environment): plain glyphs, ">" for the cursor and
# "√" for the current model, and the older models folded under a "More models" row that Enter expands.
PICKER_326 = """\
   Select model
   Switch between Claude models. Your pick becomes the default for new sessions. For other or older models, use
   --model.
   > 1.  Default (recommended) √  Opus 5.5 · Best for everyday, complex tasks
     2.  Opus 5.5                 For complex work and everyday tasks
     3.  Fable 5.2                For your toughest challenges
     4.  Sonnet 5.5               Most efficient for simpler tasks
     5.  Haiku 5.5                Fastest for quick answers
     ▸   More models
   ◐ Medium effort (default) ←/→ to adjust
   Enter to set as default · s to use this session only · Esc to cancel""".split("\n")

ON_MORE_326 = [l.replace("   > 1.", "     1.").replace("     ▸   More", "   > ▸   More")
               .replace("Enter to set as default · s to use this session only · Esc to cancel",
                        "Enter to expand · Esc to cancel") for l in PICKER_326 if "effort" not in l]

EXPANDED_326 = """\
   Select model
   Switch between Claude models. Your pick becomes the default for new sessions. For other or older models, use
   --model.
     1.  Default (recommended) √  Opus 5.5 · Best for everyday, complex tasks
     2.  Opus 5.5                 For complex work and everyday tasks
     3.  Fable 5.2                For your toughest challenges
     4.  Sonnet 5.5               Most efficient for simpler tasks
     5.  Haiku 5.5                Fastest for quick answers
   > ▾   More models
     6.  Fable 5.1                Most capable for your hardest and longest-running tasks
     7.  Haiku 4.5                Fastest for quick answers
     8.  Sonnet 5                 Efficient for routine tasks
     9.  Opus 5                   Best for everyday, complex tasks
     10. Fable 5                  Most capable for your hardest and longest-running tasks
     ↓ 4 more
   Enter to collapse · Esc to cancel""".split("\n")


def test_v2_1_326_model_labels():
    assert MODEL_LABELS == ("Default (recommended)", "Opus 5.5", "Fable 5.2", "Sonnet 5.5", "Haiku 5.5",
                            "Fable 5.1", "Haiku 4.5", "Sonnet 5", "Opus 5", "Fable 5", "Opus 4.8", "Opus 4.7",
                            "Opus 4.6", "Sonnet 4.6")


def test_read_picker_plain_glyphs():
    p = read_picker(PICKER_326)
    assert p.rows == {1: "Default (recommended)", 2: "Opus 5.5", 3: "Fable 5.2", 4: "Sonnet 5.5", 5: "Haiku 5.5"}
    assert p.cursor == 1 and p.current == 1
    assert p.default_model == "Opus 5.5 · Best for everyday, complex tasks"
    assert p.more == "collapsed" and not p.on_more
    assert picker_cursor_on(PICKER_326, "Default (recommended)")
    assert picker_effort(PICKER_326) == "medium"


def test_picker_moves_count_the_more_models_row():
    p = read_picker(PICKER_326)
    assert picker_moves(p, "Sonnet 5.5") == 3
    assert menus.picker_more_moves(p, "Sonnet 5.5") is None  # on screen: nothing to expand
    assert menus.picker_more_moves(p, "Opus 4.8") == 5  # down to "More models", then Enter
    assert picker_moves(p, "Opus 4.8") is None  # folded away until then
    on = read_picker(ON_MORE_326)
    assert on.on_more and on.cursor is None and menus.picker_more_moves(on, "Opus 4.8") == 0
    e = read_picker(EXPANDED_326)
    assert e.more == "expanded" and e.on_more
    assert picker_moves(e, "Fable 5.1") == 1  # the "More models" row sits between 5 and 6
    assert picker_moves(e, "Fable 5") == 5
    # scrolled out of view below the fold: one row past the last one shown, then the hub looks again
    assert picker_moves(e, "Sonnet 4.6") == 6
    assert picker_moves(e, "Haiku 5.5") == -1


def test_plain_glyph_prompt_box_and_panel():
    assert prompt_text(box("> hello")) == "hello"
    assert prompt_text(box(">")) == ""
    assert prompt_text(box('> Try "how do I log an error?"')) == ""
    plain = [l.replace("❯", ">") for l in PANEL]
    assert panel_moves(plain) == -2


# ---- Screens replayed (as the hub's Watch replays them) from real Claude Code sessions spawned the way Gyrus spawns
# them (pywinpty, no WT_SESSION), blank rows and the ▔ rule dropped. ----

# v2.1.327: the effort line no longer carries "←/→ to adjust"; that moved into the footer.
PICKER_327 = """\
  Select model
  Your pick is the default for new sessions. For other models, use --model.
  > 1.  Default (recommended) √  Opus 5.5 · Best for everyday, complex tasks
    2.  Opus 5.5                 For complex work and everyday tasks
    3.  Fable 5.2                For your toughest challenges
    4.  Sonnet 5.5               Most efficient for simpler tasks
    5.  Haiku 5.5                Fastest for quick answers
    ▸   More models
  ● High effort
  ←/→ to adjust · s to use this session only · Enter to save · Esc to cancel""".split("\n")

# v2.1.327 (v2.1.326 alike) when the current model is an older one: it is listed as row 6, above "More models",
# and the older models under it are numbered on from 7 without it.
OLDER_CURRENT_327 = """\
  Select model
  Your pick is the default for new sessions. For other models, use --model.
    1.  Default (recommended)  Opus 5.5 · Best for everyday, complex tasks
    2.  Opus 5.5               For complex work and everyday tasks
    3.  Fable 5.2              For your toughest challenges
    4.  Sonnet 5.5             Most efficient for simpler tasks
    5.  Haiku 5.5              Fastest for quick answers
  > 6.  Haiku 4.5 √            Fastest for quick answers
    ▸   More models
  ○ Effort not supported for Haiku 4.5
  s to use this session only · Enter to save · Esc to cancel""".split("\n")

# ... the same after Down and Enter on "More models" in a 32-row terminal: the list scrolls.
OLDER_EXPANDED_327 = """\
  Select model
  Your pick is the default for new sessions. For other models, use --model.
    ↑ 3 more
    4.  Sonnet 5.5             Most efficient for simpler tasks
    5.  Haiku 5.5              Fastest for quick answers
    6.  Haiku 4.5 √            Fastest for quick answers
  > ▾   More models
    7.  Fable 5.1              Most capable for your hardest and longest-running tasks
    8.  Sonnet 5               Efficient for routine tasks
    9.  Opus 5                 Best for everyday, complex tasks
    ↓ 5 more
  Enter to collapse · Esc to cancel""".split("\n")

# v2.1.327 in a 60x24 tile: three rows fit, the rest (with "More models") are below the fold.
NARROW_327 = """\
  Select model
  Your pick is the default for new sessions. For other
  models, use --model.
  > 1.  Default (recommended) √  Opus 5.5
    2.  Opus 5.5                 For complex work and
                                 everyday tasks
    3.  Fable 5.2                For your toughest
                                 challenges
    ↓ 3 more
  Best for everyday, complex tasks
  ● High effort
  ←/→ to adjust · s to use this session only · Enter to
  save · Esc to cancel""".split("\n")

NARROW_SET_327 = """\
> /model
  ⎿  Set model to Opus 5.5 (default) for this session only
     with high effort
                                          ● high · /effort""".split("\n")

# v2.1.326 with a conversation whose prompt cache is warm: "s" asks first. Answering is the hub's job.
EFFORT_DIALOG_326 = """\
   Change effort level?
   Your next response will be slower and use more tokens
   This conversation is cached for the current effort level. Switching to medium means the full history gets re-read.
   > 1. Yes, switch to medium
     2. No, go back
   Enter to confirm · Esc to cancel""".split("\n")

MODEL_DIALOG_326 = """\
   Switch model?
   Your next response will be slower and use more tokens
   This conversation is cached for the current model. Switching to Sonnet 5.5 means the full history gets re-read.
   > 1. Yes, switch to Sonnet 5.5
     2. No, go back
   Enter to confirm · Esc to cancel""".split("\n")

# v2.1.326 against a custom API endpoint: family rows ("Opus") whose description names the model, and no
# "More models"; an older current model again sits at row 6.
FAMILY_326 = """\
   Select model
   Switch between Claude models. Your pick becomes the default for new sessions. For other or older models, use
   --model.
     1. Default (recommended)  Opus 5.5 · Best for everyday, complex tasks
     2. Opus                   Opus 5.5 · Best for everyday, complex tasks
     3. Fable                  Fable 5.2 · Most capable for your hardest and longest-running tasks
     4. Sonnet                 Sonnet 5.5 · Efficient for routine tasks
     5. Haiku                  Haiku 5.5 · Fastest for quick answers
   > 6. Opus 4.8 √             Newer version available · select Opus for Opus 5.5
   ● High effort (default) ←/→ to adjust
   Enter to set as default · s to use  his session only · Esc to cancel""".split("\n")


def test_v2_1_327_effort_line_without_the_adjust_hint():
    assert picker_effort(PICKER_327) == "high"
    assert picker_effort(NARROW_327) == "high"
    assert picker_effort(OLDER_CURRENT_327) is None  # "○ Effort not supported for Haiku 4.5"


def test_an_older_current_model_sits_above_more_models():
    p = read_picker(OLDER_CURRENT_327)
    assert p.cursor == 6 and p.current == 6 and p.rows[6] == "Haiku 4.5" and p.more == "collapsed"
    assert picker_moves(p, "Haiku 5.5") == -1
    assert picker_moves(p, "Default (recommended)") == -5
    assert menus.picker_more_moves(p, "Opus 4.8") == 1  # "More models" is right under row 6
    assert menus.picker_more_moves(p, "Haiku 4.5") is None  # on screen already


def test_moves_in_a_scrolled_expanded_list():
    p = read_picker(OLDER_EXPANDED_327)
    assert p.on_more and p.more == "expanded"
    assert picker_moves(p, "Fable 5.1") == 1
    assert picker_moves(p, "Opus 5") == 3
    assert picker_moves(p, "Haiku 4.5") == -1
    assert picker_moves(p, "Default (recommended)") == -6  # scrolled away above: the top rows are numbered 1-5
    assert picker_moves(p, "Opus 4.8") == 4  # below the fold: one past the last row shown, then look again


def test_moves_in_a_short_tile():
    p = read_picker(NARROW_327)
    assert p.rows == {1: "Default (recommended)", 2: "Opus 5.5", 3: "Fable 5.2"} and p.cursor == 1
    assert picker_moves(p, "Haiku 5.5") == 4  # below the fold, but the top rows' order is known
    assert menus.picker_more_moves(p, "Opus 4.8") == 5  # "More models" is below the fold, after row 5
    assert picker_moves(p, "Opus 4.8") is None  # folded away until then


# v2.1.327 in a 100x14 tile: one row fits. The cursor on "More models", before and after Enter.
ONE_ROW_ON_MORE_327 = """\
  Select model
  Your pick is the default for new sessions. For other models, use --model.
    ↑ 5 more
  > ▸   More models
  Enter to expand · Esc to cancel""".split("\n")

ONE_ROW_EXPANDED_327 = """\
  Select model
  Your pick is the default for new sessions. For other models, use --model.
    ↑ 5 more
  > ▾   More models
    ↓ 9 more
  Enter to collapse · Esc to cancel""".split("\n")


def test_moves_with_only_more_models_on_screen():
    p = read_picker(ONE_ROW_ON_MORE_327)
    assert p is not None and p.on_more and p.more == "collapsed" and p.rows == {}
    assert menus.picker_pos(ONE_ROW_ON_MORE_327) == 5
    assert menus.picker_more_moves(p, "Haiku 4.5") == 0  # here: Enter expands it
    e = read_picker(ONE_ROW_EXPANDED_327)
    assert picker_moves(e, "Haiku 4.5") == 1  # below the fold
    assert picker_moves(e, "Opus 5.5") == -4


# v2.1.327 in a 60x24 tile on Haiku 4.5: the footer wraps inside "Esc to cancel".
NARROW_FOOTER_327 = """\
  Select model
  Your pick is the default for new sessions. For other
  models, use --model.
    ↑ 5 more
    ▾   More models
    6.  Fable 5.1                Most capable for your
                                 hardest and
                                 longest-running tasks
  > 7.  Haiku 4.5                Fastest for quick answers
    ↓ 7 more
  ○ Effort not supported for Haiku 4.5
  s to use this session only · Enter to save · Esc to
  cancel""".split("\n")


def test_a_footer_wrapped_inside_esc_to_cancel():
    p = read_picker(NARROW_FOOTER_327)
    assert p is not None and p.cursor == 7 and p.rows[7] == "Haiku 4.5" and p.more == "expanded"
    assert menus.picker_pos(NARROW_FOOTER_327) == 7
    assert picker_cursor_on(NARROW_FOOTER_327, "Haiku 4.5")


def test_set_line_wrapped_in_a_narrow_tile():
    assert set_line(NARROW_SET_327) == ("Opus 5.5", "high")
    assert model_confirmed(NARROW_SET_327, "Opus 5.5", None)


def test_confirm_dialogs_for_effort_and_model():
    assert menus.confirm_dialog(EFFORT_DIALOG_326) == ("effort", "medium")
    assert menus.confirm_dialog(MODEL_DIALOG_326) == ("model", "Sonnet 5.5")
    assert switch_dialog(MODEL_DIALOG_326) == "Sonnet 5.5" and switch_dialog(EFFORT_DIALOG_326) is None
    assert menus.confirm_dialog(PICKER_327) is None
    assert read_picker(EFFORT_DIALOG_326) is None


def test_family_rows_read_as_the_model_they_name():
    p = read_picker(FAMILY_326)
    assert p.rows == {1: "Default (recommended)", 2: "Opus 5.5", 3: "Fable 5.2", 4: "Sonnet 5.5", 5: "Haiku 5.5",
                      6: "Opus 4.8"}
    assert p.cursor == 6 and p.current == 6
    assert picker_moves(p, "Sonnet 5.5") == -2
    assert picker_effort(FAMILY_326) == "high"


# v2.1.353: the footer is lower-case ("↑/↓ to navigate · s to use this session only · enter to save · esc to cancel"),
# "←/→ to adjust" is back on the effort line, and the older models no longer include Sonnet 4.6.
PICKER_353 = """\
  Select model
  Your pick is the default for new sessions. For other models, use --model.
    1.  Default (recommended)  Opus 5.5 · For complex work and everyday tasks
    2.  Opus 5.5               For complex work and everyday tasks
  > 3.  Fable 5.2 √            For your toughest challenges
    4.  Sonnet 5.5             Most efficient for simpler tasks
    5.  Haiku 5.5              Fastest for quick answers
    ▸   More models
  ◉ xHigh effort ←/→ to adjust
  ↑/↓ to navigate · s to use this session only · enter to save · esc to cancel""".split("\n")

ON_MORE_353 = """\
  Select model
  Your pick is the default for new sessions. For other models, use --model.
    1.  Default (recommended)  Opus 5.5 · For complex work and everyday tasks
    2.  Opus 5.5               For complex work and everyday tasks
    3.  Fable 5.2 √            For your toughest challenges
    4.  Sonnet 5.5             Most efficient for simpler tasks
    5.  Haiku 5.5              Fastest for quick answers
  > ▸   More models
  ↑/↓ to navigate · enter to expand · esc to cancel""".split("\n")

EXPANDED_353 = """\
  Select model
  Your pick is the default for new sessions. For other models, use --model.
    1.  Default (recommended)  Opus 5.5 · For complex work and everyday tasks
    2.  Opus 5.5               For complex work and everyday tasks
    3.  Fable 5.2 √            For your toughest challenges
    4.  Sonnet 5.5             Most efficient for simpler tasks
    5.  Haiku 5.5              Fastest for quick answers
    ▾   More models
  > 6.  Fable 5.1              For your toughest challenges
    7.  Haiku 4.5              Fastest for quick answers
    8.  Sonnet 5               Most efficient for simpler tasks
    9.  Opus 5                 For complex work and everyday tasks
    10. Fable 5                For your toughest challenges
    11. Opus 4.8               For complex work and everyday tasks
    12. Opus 4.7               For complex work and everyday tasks
    13. Opus 4.6               For complex work and everyday tasks
  ● High effort (default) ←/→ to adjust
  ↑/↓ to navigate · s to use this session only · enter to save · esc to cancel""".split("\n")

# After "s" on Sonnet 5: an older current model is row 6, above "More models", as before.
OLDER_CURRENT_353 = """\
  Select model
  Your pick is the default for new sessions. For other models, use --model.
    1.  Default (recommended)  Opus 5.5 · For complex work and everyday tasks
    2.  Opus 5.5               For complex work and everyday tasks
    3.  Fable 5.2              For your toughest challenges
    4.  Sonnet 5.5             Most efficient for simpler tasks
    5.  Haiku 5.5              Fastest for quick answers
  > 6.  Sonnet 5 √             Most efficient for simpler tasks
    ▸   More models
  ● High effort (default) ←/→ to adjust
  ↑/↓ to navigate · s to use this session only · enter to save · esc to cancel""".split("\n")

# Max effort adds a warning line between the effort line and the footer.
MAX_353 = """\
  Select model
  Your pick is the default for new sessions. For other models, use --model.
    1.  Default (recommended)  Opus 5.5 · For complex work and everyday tasks
    2.  Opus 5.5               For complex work and everyday tasks
  > 3.  Fable 5.2              For your toughest challenges
    4.  Sonnet 5.5             Most efficient for simpler tasks
    5.  Haiku 5.5              Fastest for quick answers
    6.  Sonnet 5 √             Most efficient for simpler tasks
    ▸   More models
  ◈ Max effort ←/→ to adjust
  May use excessive tokens resulting in long response times or overthinking. Use sparingly for the hardest tasks.
  ↑/↓ to navigate · s to use this session only · enter to save · esc to cancel""".split("\n")

# A 60x24 tile: the footer loses "↑/↓ to navigate" and wraps inside "esc to cancel".
NARROW_353 = """\
  Select model
  Your pick is the default for new sessions. For other
  models, use --model.
    1.  Default (recommended)  Opus 5.5
    2.  Opus 5.5               For complex work and
                               everyday tasks
  > 3.  Fable 5.2 √            For your toughest
                               challenges
    4.  Sonnet 5.5             Most efficient for simpler
                               tasks
    5.  Haiku 5.5              Fastest for quick answers
    ▸   More models
  ◉ xHigh effort ←/→ to adjust
  s to use this session only · enter to save · esc to
  cancel""".split("\n")

NARROW_DEEP_353 = """\
  Select model
  Your pick is the default for new sessions. For other
  models, use --model.
    ↑ 4 more
    5.  Haiku 5.5              Fastest for quick answers
    ▾   More models
    6.  Fable 5.1              For your toughest
                               challenges
    7.  Haiku 4.5              Fastest for quick answers
    8.  Sonnet 5               Most efficient for simpler
                               tasks
  > 9.  Opus 5                 For complex work and
                               everyday tasks
    ↓ 4 more
  ● High effort (default) ←/→ to adjust
  s to use this session only · enter to save · esc to
  cancel""".split("\n")

# A 100x14 tile: three rows fit.
SHORT_353 = """\
  Select model
  Your pick is the default for new sessions. For other models, use --model.
    ↑ 1 more
    2.  Opus 5.5               For complex work and everyday tasks
    3.  Fable 5.2 √            For your toughest challenges
  > 4.  Sonnet 5.5             Most efficient for simpler tasks
    ↓ 2 more
  ◐ Medium effort (default) ←/→ to adjust
  ↑/↓ to navigate · s to use this session only · enter to save · esc to cancel""".split("\n")

SHORT_ON_MORE_353 = """\
  Select model
  Your pick is the default for new sessions. For other models, use --model.
    ↑ 3 more
    4.  Sonnet 5.5             Most efficient for simpler tasks
    5.  Haiku 5.5              Fastest for quick answers
  > ▸   More models
  ↑/↓ to navigate · enter to expand · esc to cancel""".split("\n")

MODEL_DIALOG_353 = """\
  Switch model?
  Your next response will be slower and use more tokens
  This conversation is cached for the current model. Switching to Sonnet 5.5 means the full history gets re-read.
  > 1. Yes, switch to Sonnet 5.5
    2. No, go back
  enter to confirm · esc to cancel""".split("\n")

SET_353 = """\
> /model
  ⎿  Set model to Fable 5.2 for this session only with max effort
                                                                                                       ◈ max · /effort""".split("\n")


def test_v2_1_353_lower_case_footer_is_a_whole_picker():
    p = read_picker(PICKER_353)
    assert p is not None and p.rows == dict(enumerate(MODEL_LABELS[:5], 1)) and p.cursor == 3 and p.current == 3
    assert p.more == "collapsed" and picker_effort(PICKER_353) == "xhigh"
    assert picker_moves(p, "Haiku 5.5") == 2 and picker_moves(p, "Default (recommended)") == -2
    assert menus.picker_more_moves(p, "Opus 4.8") == 3
    assert picker_cursor_on(PICKER_353, "Fable 5.2")


def test_v2_1_353_more_models_and_older_rows():
    m = read_picker(ON_MORE_353)
    assert m is not None and m.on_more and m.more == "collapsed" and menus.picker_pos(ON_MORE_353) == 5
    assert menus.picker_more_moves(m, "Opus 4.8") == 0 and picker_effort(ON_MORE_353) is None
    e = read_picker(EXPANDED_353)
    assert e.more == "expanded" and e.cursor == 6 and e.rows[13] == "Opus 4.6" and e.current == 3
    assert picker_moves(e, "Opus 4.8") == 5 and picker_moves(e, "Default (recommended)") == -6
    assert picker_effort(EXPANDED_353) == "high"
    o = read_picker(OLDER_CURRENT_353)
    assert o.cursor == 6 and o.current == 6 and o.rows[6] == "Sonnet 5"
    assert picker_moves(o, "Haiku 5.5") == -1 and menus.picker_more_moves(o, "Opus 4.8") == 1


def test_v2_1_353_max_effort_warning_line():
    assert read_picker(MAX_353).cursor == 3 and picker_effort(MAX_353) == "max"


def test_v2_1_353_narrow_and_short_tiles():
    n = read_picker(NARROW_353)
    assert n is not None and n.cursor == 3 and n.rows[5] == "Haiku 5.5" and picker_effort(NARROW_353) == "xhigh"
    d = read_picker(NARROW_DEEP_353)
    assert d is not None and d.above == 4 and d.below == 4 and menus.picker_pos(NARROW_DEEP_353) == 9
    assert picker_moves(d, "Opus 4.8") == 1  # below the fold: one past the last row shown, then look again
    assert picker_moves(d, "Fable 5.2") == -7
    s = read_picker(SHORT_353)
    assert s.rows == {2: "Opus 5.5", 3: "Fable 5.2", 4: "Sonnet 5.5"} and menus.picker_pos(SHORT_353) == 3
    assert picker_moves(s, "Default (recommended)") == -3 and menus.picker_more_moves(s, "Opus 4.8") == 2
    assert picker_effort(SHORT_353) == "medium"
    m = read_picker(SHORT_ON_MORE_353)
    assert m.on_more and menus.picker_pos(SHORT_ON_MORE_353) == 5 and menus.picker_more_moves(m, "Haiku 4.5") == 0


def test_v2_1_353_confirm_dialog_and_set_line():
    assert menus.confirm_dialog(MODEL_DIALOG_353) == ("model", "Sonnet 5.5") and read_picker(MODEL_DIALOG_353) is None
    assert menus.confirm_dialog(PICKER_353) is None
    assert set_line(SET_353) == ("Fable 5.2", "max") and model_confirmed(SET_353, "Fable 5.2", None)