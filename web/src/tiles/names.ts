export const MAX_NAME = 40;

/** Trim and cap a user-typed tile name; blank means "cancel" (null). */
export function cleanName(raw: string): string | null {
  const t = raw.trim().slice(0, MAX_NAME).trim();
  return t ? t : null;
}

/** The key the backend saves a folder under: Python's os.path.normcase on Windows (lowercase, / -> \). */
export function projectKey(folder: string): string {
  return folder.toLowerCase().replace(/\//g, "\\");
}
