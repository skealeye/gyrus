/**
 * Does the terminal's visible screen show one of Claude Code's interactive choices (a permission prompt, an
 * AskUserQuestion menu, the folder-trust dialog, a picker)? Typed text there would pick an option and Enter would
 * accept the highlighted one, so a snippet must not be written. The status model reports these late (hooks take
 * about a second) or not at all (AskUserQuestion, the trust dialog), so this reads the screen itself.
 *
 * Two rules, either one is enough:
 * 1. A selection cursor row, "❯ 2. No" (also "›" or ">"), with another option row numbered one before or after it
 *    within a few rows. A numbered list in Claude's answer has no cursor, so it doesn't count.
 * 2. A phrase only Claude Code's prompts use, in the bottom rows of the screen (where the prompt is drawn):
 *    "Do you want to proceed?", "Yes, and don't ask again", "Do you trust the files in this folder?",
 *    "Enter to select", "Esc to cancel", ...
 */

/** Box borders (older look: "│ ❯ 1. Yes │") and surrounding blanks. */
const trimRow = (l: string): string => l.replace(/^[\s│┃║|]+/, "").replace(/[\s│┃║|]+$/, "");

const CURSOR = /^[❯›>]\s*(\d{1,2})\.\s+\S/;
const OPTION = /^(?:[❯›>]\s*)?(\d{1,2})\.\s+\S/;
const NEAR = 8; // rows between the cursor row and a neighbor option (option descriptions sit in between)
const BOTTOM = 12; // non-blank rows at the bottom searched for prompt phrases

export const PROMPT_PHRASES: RegExp[] = [
  /\bDo you want to proceed\?/i,
  /\bDo you want to (make this edit|create|overwrite|delete)\b/i,
  /\bYes, and don't ask again\b/i,
  /\bYes, allow all edits\b/i,
  /\bNo, and tell Claude what to do differently\b/i,
  /\bDo you trust the files in this folder\b/i,
  /\bYes, (proceed|I trust this folder)\b/i,
  /\bEnter to (select|confirm)\b/i,
  /\bEsc to cancel\b/i,
];

export function screenShowsChoice(lines: string[]): boolean {
  const rows = lines.map(trimRow);

  for (let i = 0; i < rows.length; i++) {
    const c = CURSOR.exec(rows[i]);
    if (!c) continue;
    const n = Number(c[1]);
    for (let j = Math.max(0, i - NEAR); j <= Math.min(rows.length - 1, i + NEAR); j++) {
      if (j === i) continue;
      const o = OPTION.exec(rows[j]);
      if (o && Math.abs(Number(o[1]) - n) === 1) return true;
    }
  }

  const bottom = rows.filter((r) => r).slice(-BOTTOM);
  return bottom.some((r) => PROMPT_PHRASES.some((p) => p.test(r)));
}
