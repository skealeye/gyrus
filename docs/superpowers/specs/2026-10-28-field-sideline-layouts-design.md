# Field, sideline and layouts — design

**Status:** agreed with the user on 2026-10-28 through the clickable prototype `docs/design/prototypes/stage-dock.html`. The prototype is the reference for look and motion. This document is the reference for behavior.

**Relation to the main spec** (`2026-10-27-mainframe-design.md`): this replaces the tile grid and S/M/L sizes from §5, and the "predefined layout presets" open item in §9. It is the next plan (Plan 5), ahead of navigation, because the user hit its limits in Plan 4 acceptance. "Saved layouts" moves out of the persistence step and into this plan.

## 1. Why

- **The user runs 4–5 sessions, and others may run 10 or more.** A grid of equal tiles stops working past a handful: tiles get tiny, and resizing the window makes them jump between column counts.
- **The user docks Mainframe to part of the screen**, like a strip on one edge, half a monitor, or a whole ultrawide. The arrangement has to suit that space.
- **They want FancyZones-style layouts**, both built-in and drawn by hand, with drag and drop to put a session exactly where they want it.

## 2. Goals, non-goals, anti-goals

**Goals**
- Any number of sessions without the window getting crowded.
- The session that needs you is always one click or Ctrl+J away, even when it's hidden.
- Layouts you pick or draw, and that stay put.
- Moves that look deliberate, with the card shuffle on swaps.

**Non-goals**
- Moving or tiling other Windows apps. komorebi and FancyZones were sources of ideas only. komorebi's license rules out reusing its code.
- Free-form canvas zones that overlap. Layouts are grids with merged cells, FancyZones' grid model.

**Anti-goals**
- Resizing that makes terminals stutter or jump. The v0.4.5–0.4.7 resize complaints must not come back.
- A session that changes shape just because another session opened or closed.

## 3. The model

- **The field** is where you work. The active layout divides it into **slots**. Each slot holds one session or is empty. A session on the field is a full terminal tile with the controls row, the same as today's L tile.
- **The sideline** holds every session that isn't on the field. A session is in exactly one of the two.
  - Each sideline entry is a **chip**: the project color bar, the name and a status dot.
  - Chips waiting on you pulse with today's alert and sort to the top.
  - The list scrolls, so there's no cap on sessions.
- **The sideline's position follows the window's shape:** a column on the left normally, and a row across the top when the window is narrow (under about 640 px).
- **The sideline collapses.** The title-bar toggle slides it out, and the field takes the room. While it's closed, the toggle shows an amber count of sideline sessions waiting on you. Open is the default, and the state is remembered.

## 4. Moving sessions

- **Clicking a chip, or Ctrl+J** (next waiting session), promotes that session.
  - It goes into the first empty slot.
  - If none is empty, it takes the place of the field session used longest ago, which goes to the sideline. Pinned sessions are never picked, and neither is the focused one unless it is the only unpinned session on the field (with one slot, a click must still work).
  - Keyboard focus follows the promoted session.
- **Auto vs manual swap-out** is a setting. Auto, the default, works as above. Manual refuses to promote into a full field and tells you why.
- **Drag and drop:**
  - Grab a field tile by its header, or a chip.
  - Drop on an empty slot to place the session there.
  - Drop on an occupied slot to swap the two. From the sideline, the field session goes back to the sideline.
  - Drop a field tile on the sideline to send it back.
  - A dashed target label says what will happen: "Place here" or "Swap with *name*". Dropping always works, even on pinned slots and in manual mode.
- **On a field tile, ▾ sends it to the sideline** and 📌 pins it.
- **Motion:**
  - Every move animates, about 0.4 s with a slight overshoot.
  - Opening and minimizing (and every other move but a swap) use `cubic-bezier(.34, 1.2, .5, 1)`: overshoot 0.2, 20% less than the first 0.25 (v0.5.3). A swap's two sessions keep `cubic-bezier(.34, 1.25, .5, 1)`; the lift/dip and the landing glow are unchanged.
  - A chip grows into its slot, and a tile shrinks back into a chip.
  - **Swap: card shuffle.** The moved session lifts (scale about 1.07, tilt about −1.6°, deeper shadow) and passes over. The other dips (scale about 0.88, dimmed) underneath. Both glow briefly in their project color on landing.
  - With Mainframe's motion setting off, moves are instant.

## 5. Layouts

- **Built-in:**
  - **Auto:** fits the window. Today's prototype picks 1–6 slots from the field size, about 460×330 px per slot, and stacks them in a tall strip.
  - **Side by side:** one row, about 340 px per slot, up to 4.
  - **Stacked:** one column, about 200 px per slot, up to 4.
  - **Fixed:**
    - **Quad:** 2×2.
    - **Main + 2:** columns 3:2; the big slot spans both rows.
    - **Quad + bar + side:** the user's sketch. Columns 1:1:1, rows 2:2:1.3, a 2×2 grid, a bar across the bottom two columns and a tall slot on the right.
    - **Priority grid:** columns 1:2:1.
- **Custom layouts** are made in the editor.
  - The grid has 1–6 columns and 1–6 rows.
  - Drag across cells to make a slot; a new slot replaces any slot it overlaps. ✕ removes a slot.
  - Drag the lines between columns or rows to resize them.
  - Shortcuts: Fill every cell, Clear, Even sizes.
  - Built-ins are edited as a copy. Custom layouts can be renamed and deleted.
- **Slot order** (row, then column) is the order sessions fill empty slots. The editor numbers the slots.
- **The gallery** shows a card per layout with a mini preview, the active one highlighted.
- **Fixed and custom layouts stay as drawn at any window size** (my call; the user didn't pick either way). Their slots get smaller as the window shrinks. Switching layouts by window shape could come later.
- **When a layout switch leaves fewer slots**, the sessions used longest ago go to the sideline; the focused one, then pinned sessions, then the popped-out / full-screen tile go last, in that order. Sessions that stay but sat in removed slots move into the slots left.
- **Fill empty slots** (setting, saved as `fill` in layouts.json, default on; toggled in the gallery footer next to Swap out). When on, taken slots grow over empty slots beside them so no empty slot shows, e.g. Quad with two sessions in the top row shows two full-height columns. A slot grows into a strip beside it that is made of whole empty slots, so it stays a rectangle; the growth that gains the most area goes first, ties by slot order. Display only: which session sits in which slot doesn't change. While a drag runs, the real slots show, so every empty slot is a drop target; they fill again when it ends. Growing and shrinking animate as part of the move that causes them (v0.5.3).
- **Minimum tile size (v0.6.2):** a tile needs at least 320×220 px (`MIN_TILE_W` / `MIN_TILE_H` in layouts.ts, header and controls row included). Every layout's slot sizes are worked out from the field size (fr tracks less the 10 px gaps). A slot smaller than that is too small: its session is minimized automatically (no toast), remembered with its slot, and goes back to that slot when the window is big enough again, before anything else can use it. Pinned and focused sessions are not exempt; only the popped-out / full-screen tile is. Nothing is put in a too-small slot (new sessions and chip clicks skip it; with none usable they are refused with a toast), and it isn't a drop target. With "Fill empty slots" on, neighbors may grow over it; otherwise it shows as a faint outline. Auto, Side by side and Stacked never make a slot under the minimum unless the whole area is smaller than one tile. The folder's saved slot is kept, as for any bumped session.
- **Tile header on a narrow tile (v0.6.2):** the name and status shrink first (ellipsis); then buttons move into a ⋯ menu, measured with a ResizeObserver (tiles/headerFit.ts): pin first, then Terminal / Conversation, pop out, remote access, dismiss; full screen and minimize stay longest and close ✕ always shows. A divider keeps ✕ apart from the other buttons.
- **Layout data** is `{ id, name, cols: number[] (fr), rows: number[] (fr), zones: [{ c, r, cs, rs }] }`. Auto, Side by side and Stacked are computed and have no stored zones.

## 6. What happens to today's features

- **S/M/L are gone as sizes** (my call; the user agreed with the direction):
  - S is replaced by the sideline chip.
  - L is the field tile.
  - M becomes a per-tile view switch on a field tile, Terminal or Conversation.
- **Pop-out and full screen** stay as they are, for any field tile.
- **Ctrl+J** now promotes, instead of only focusing.
- **Today's drag-to-swap** becomes the drag and drop above.
- **The list view in main spec §5 isn't built separately** (my call). A one-slot layout with the sideline open is that view.
- **Restore on launch** comes back with the layout, which session sat in which slot, and the sideline's open state. Session resume itself stays in the persistence plan.

## 7. Constraints

- **A terminal must never be recreated by a move.** xterm.js keeps the screen and scrollback.
  - Every session keeps one mounted terminal for its whole life.
  - Field placement is done by positioning, not by moving it in the React tree.
  - A session on the sideline keeps its pty at its last size and is just hidden.
- **Each terminal refits once, after a move or resize settles.** Today's 120 ms settle and "don't resend an unchanged size" rules apply. Animations must not drive repeated pty resizes.
- **Shortcuts must not take keys Claude Code uses.** Ctrl+B (background a task) and Ctrl+L (clear screen) are Claude's.
  - My call: **Ctrl+Shift+B** toggles the sideline, **Ctrl+Shift+L** opens the gallery, and **Ctrl+Alt+1–9** pick layouts.
  - The prototype's Ctrl+B, Ctrl+L and Ctrl+1–9 were for the demo only.
- **Layouts and placement are saved in `%APPDATA%\Mainframe`**, beside the project names and colors, and survive restarts.
- **Animations use the View Transitions API**, which WebView2 supports, with names per session so a session morphs between chip and tile.

## 8. Left to the builder

- Component structure, and how terminals stay mounted while their positions change.
- The exact Auto thresholds, as long as the prototype's behavior holds.
- How the editor is built. The prototype's editor is a fair starting point.
- Test strategy: vitest for layout math, slot assignment, eviction and placement; pytest for storage.

## 8a. Calls made after the builder check (mine, for the user to check)

- **New sessions** (Ctrl+N, the picker or Explorer) land like a promotion: first empty slot, else replace the least recently used (auto), else onto the sideline with a toast (manual). They get focus.
- **"Used longest ago"** means the session's tile last had keyboard focus longest ago. Pins are per session and are saved with the placement.
- **Slots too small for a tile** (v0.6.2): see §5, minimum tile size. Fixed and custom layouts keep their slots, but a too-small slot's session is minimized until it fits again.
- **Auto losing slots on a window resize:** the sessions that no longer fit go to the sideline, but Mainframe remembers they were bumped by the resize. When the room comes back, they return to the field before anything else fills it. Fixed and custom layouts never lose slots on a resize.
- **Closing a field session** leaves its slot empty. Nothing is pulled in from the sideline automatically.
- **Pop-out or full screen on a sideline session** (from a menu or shortcut) promotes it first. While something is popped out or full screen, dropping onto the field and sideline is disabled.
- **Restore on launch, this plan's part:** layouts, the active layout, the sideline's open state, pins, and the slot each project folder was in. The persistence plan relaunches the sessions and puts each one back in its folder's slot. Until then, a new session from a folder that had a saved slot goes back to that slot if it's empty.
- **Hidden sessions keep their terminal mounted.** Chrome that isn't visible (controls row, Conversation view) doesn't have to stay mounted.
- **Animation fallback:** if morphing a live WebGL terminal flickers or blanks in WebView2, crossfade or move instantly for that case. The swap's lift and dip are kept wherever they work.

## 9. Open

- Switching layouts automatically by window shape, for example Main + 2 at full screen and Stacked as an edge strip. It's deferred, and the user hasn't asked for it yet.
