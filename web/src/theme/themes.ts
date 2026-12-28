// The ten Comfy themes (values from Comfy scripts/theme.py `_ROWS`): the 12 tokens Gyrus keeps plus `light`.
// Faint text, accent hover and text-on-fill colors are derived from these (see derive.ts).
export const TOKEN_NAMES = ["page", "well", "card", "hover", "border", "text", "bright", "muted", "accent", "ok", "warn", "err"] as const;
export type TokenName = (typeof TOKEN_NAMES)[number];
/** `from`: for a custom theme, the built-in it was copied from (deleting it while applied goes back there). */
export type Theme = { name: string; light: boolean; from?: string } & Record<TokenName, string>;

export const DEFAULT_THEME_NAME = "Comfy Dark";

export const BUILTIN_THEMES: Theme[] = [
  { name: "Comfy Dark", light: false, page: "#1a1b1e", well: "#141517", card: "#25262b", hover: "#2c2e33", border: "#373a40", text: "#c1c2c5", bright: "#e9ecef", muted: "#909296", accent: "#228be6", ok: "#69db7c", warn: "#ffc078", err: "#ff8787", },
  { name: "GitHub Light", light: true, page: "#f6f8fa", well: "#eaeef2", card: "#ffffff", hover: "#f3f4f6", border: "#d0d7de", text: "#24292f", bright: "#1f2328", muted: "#57606a", accent: "#0969da", ok: "#197c36", warn: "#916100", err: "#cf222e", },
  { name: "GitHub Dark", light: false, page: "#0d1117", well: "#010409", card: "#161b22", hover: "#1f2630", border: "#30363d", text: "#c9d1d9", bright: "#f0f6fc", muted: "#8b949e", accent: "#2f81f7", ok: "#3fb950", warn: "#d29922", err: "#f85149", },
  { name: "One Dark", light: false, page: "#282c34", well: "#21252b", card: "#2c313a", hover: "#333842", border: "#3e4451", text: "#abb2bf", bright: "#d7dae0", muted: "#9399a5", accent: "#61afef", ok: "#98c379", warn: "#e5c07b", err: "#e37a83", },
  { name: "Dracula", light: false, page: "#282a36", well: "#21222c", card: "#303341", hover: "#3a3d4e", border: "#44475a", text: "#e2e2dc", bright: "#f8f8f2", muted: "#a3a7c0", accent: "#bd93f9", ok: "#50fa7b", warn: "#ffb86c", err: "#ff6d6d", },
  { name: "Tokyo Night", light: false, page: "#1a1b26", well: "#16161e", card: "#1f2335", hover: "#292e42", border: "#3b4261", text: "#a9b1d6", bright: "#c0caf5", muted: "#838aad", accent: "#7aa2f7", ok: "#9ece6a", warn: "#e0af68", err: "#f7768e", },
  { name: "Nord", light: false, page: "#2e3440", well: "#272c36", card: "#3b4252", hover: "#434c5e", border: "#4c566a", text: "#d8dee9", bright: "#eceff4", muted: "#a7afbc", accent: "#88c0d0", ok: "#a3be8c", warn: "#ebcb8b", err: "#d8a1a6", },
  { name: "Catppuccin Mocha", light: false, page: "#1e1e2e", well: "#181825", card: "#313244", hover: "#3a3b52", border: "#45475a", text: "#bac2de", bright: "#cdd6f4", muted: "#a6adc8", accent: "#cba6f7", ok: "#a6e3a1", warn: "#fab387", err: "#f38ba8", },
  { name: "Gruvbox Dark", light: false, page: "#282828", well: "#1d2021", card: "#32302f", hover: "#3c3836", border: "#504945", text: "#ebdbb2", bright: "#fbf1c7", muted: "#bdae93", accent: "#fabd2f", ok: "#b8bb26", warn: "#fe8019", err: "#fb6957", },
  { name: "Solarized Light", light: true, page: "#fdf6e3", well: "#eee8d5", card: "#fffcf4", hover: "#f5efdc", border: "#d9d2bd", text: "#4f636a", bright: "#073642", muted: "#556266", accent: "#268bd2", ok: "#606f00", warn: "#846300", err: "#c22c29", },
];
