// Pure helpers for the folder picker: Windows path crumbs, filtering and keyboard selection.
export interface Dir { name: string; path: string; }
export interface Crumb { label: string; path: string | null; }

const BS = "\\";

/** "This PC" (path null = the drives list) followed by one crumb per path segment. */
export function breadcrumbs(path: string | null): Crumb[] {
  const crumbs: Crumb[] = [{ label: "This PC", path: null }];
  if (!path) return crumbs;
  const parts = path.split(/[\\/]+/).filter(Boolean);
  let acc = "";
  parts.forEach((part, i) => {
    acc = i === 0 ? part : `${acc}${BS}${part}`;
    // The drive root keeps its backslash ("D:\\"); deeper crumbs have none ("D:\Git").
    crumbs.push({ label: part, path: i === 0 ? part + BS : acc });
  });
  return crumbs;
}

export function folderName(path: string): string {
  const parts = path.split(/[\\/]+/).filter(Boolean);
  return parts.at(-1) ?? path;
}

/**
 * The folder a typed path names, or null when the text is a plain filter. Takes a drive path, a UNC path, or
 * anything with a slash; strips Explorer's "Copy as path" quotes; "/" becomes "\\"; a bare "C:" is "C:\\" (scandir
 * on "C:" means the drive's current directory).
 */
export function pathFromInput(text: string): string | null {
  const t = text.trim().replace(/^"(.*)"$/, "$1").trim();
  if (!/^[A-Za-z]:([\\/]|$)/.test(t) && !/[\\/]/.test(t)) return null;
  const p = t.replace(/\//g, BS);
  return /^[A-Za-z]:$/.test(p) ? p + BS : p;
}

export function filterDirs(dirs: Dir[], query: string): Dir[] {
  const q = query.trim().toLowerCase();
  return q ? dirs.filter((d) => d.name.toLowerCase().includes(q)) : dirs;
}

export function moveSelection(index: number, count: number, dir: "up" | "down"): number {
  if (count === 0) return -1;
  if (index < 0) return dir === "down" ? 0 : count - 1;
  return Math.min(count - 1, Math.max(0, index + (dir === "down" ? 1 : -1)));
}

export type KeyTarget = "input" | "button" | "row" | "other";

/** Stray typing while focus is outside the filter box moves to the filter; buttons keep Space/Enter activation. */
export function redirectToFilter(key: string, ctrl: boolean, meta: boolean, target: KeyTarget): boolean {
  return key.length === 1 && !ctrl && !meta && target !== "input" && target !== "button";
}
