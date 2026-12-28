export const CLAUDE_SETUP_URL = "https://docs.claude.com/en/docs/claude-code/setup";
/** Dispatched on window when a session could not start because Claude Code is missing. */
export const CLAUDE_MISSING_EVENT = "gyrus-claude-missing";

export interface ClaudeApi {
  claude_status?: () => Promise<{ found: boolean; path: string | null }>;
  open_external?: (url: string) => Promise<boolean>;
}

/** True only when the desktop app says Claude Code can't be found. No api (browser dev mode) or a failed query: not blocked. */
export async function claudeMissing(api: ClaudeApi | undefined): Promise<boolean> {
  if (!api?.claude_status) return false;
  try {
    return !(await api.claude_status()).found;
  } catch {
    return false;
  }
}
