/** Which tile-header buttons move into the ⋯ menu when the header is too narrow for all of them. Pure. */

export type HeadButtonId = "shot" | "rec" | "pin" | "agents" | "mode" | "popout" | "satellite" | "dismiss" | "sleep" | "fullscreen" | "minimize";

/** First into ⋯ first (the capture buttons, then the pin). Close (✕) is never hidden; sleep, then full screen and minimize, stay longest. The agents chip goes early, not first. */
export const HIDE_ORDER: readonly HeadButtonId[] = ["shot", "rec", "pin", "agents", "mode", "popout", "satellite", "dismiss", "sleep", "fullscreen", "minimize"];

/** The room the name and status pill keep before any button is hidden (each shrinks with an ellipsis). */
export const MIN_TEXT_W = 96;

/**
 * The ids to hide, in HIDE_ORDER. `avail` is the header's content width; `fixed` is everything that always shows
 * (swatch, the name and status minimum, close, divider, their gaps); each button and the ⋯ button `moreW` costs its
 * width plus one `gap`. Buttons go one at a time until the rest and ⋯ fit; if nothing fits, all of them go.
 */
export function hiddenButtons(avail: number, fixed: number, buttons: readonly { id: string; w: number }[], gap: number, moreW: number): string[] {
  const order = [...buttons].sort((a, b) => rank(a.id) - rank(b.id));
  const cost = (bs: readonly { w: number }[]) => bs.reduce((s, x) => s + x.w + gap, 0);
  if (fixed + cost(order) <= avail) return [];
  for (let n = 1; n < order.length; n++) {
    if (fixed + cost(order.slice(n)) + moreW + gap <= avail) return order.slice(0, n).map((x) => x.id);
  }
  return order.map((x) => x.id);
}

const rank = (id: string) => {
  const i = HIDE_ORDER.indexOf(id as HeadButtonId);
  return i < 0 ? HIDE_ORDER.length : i;
};
