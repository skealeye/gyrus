import { describe, expect, it } from "vitest";
import appSrc from "./App.tsx?raw";
import overlaysSrc from "./overlays.ts?raw";
import mainSrc from "./main.tsx?raw";
import paneSrc from "./TerminalPane.tsx?raw";

const OVERLAYS = ["./settings/SettingsPage", "./catchup/CatchUp", "./layout/Gallery", "./layout/Editor", "./picker/FolderPicker"];

describe("on-demand overlays", () => {
  it("the app imports no overlay component statically (that would put it back in the first chunk)", () => {
    for (const mod of OVERLAYS) {
      // type-only imports are erased by the build and fine
      const staticValueImport = new RegExp(String.raw`^import\s+(?!type\b)[^;]*from\s+"${mod}"`, "m");
      expect(appSrc, mod).not.toMatch(staticValueImport);
    }
    expect(appSrc).toContain('from "./overlays"');
  });
  it("overlays.ts loads each one with a dynamic import and warms them up after startup", () => {
    for (const mod of OVERLAYS) expect(overlaysSrc).toContain(`import("${mod}")`);
    expect(mainSrc).toContain("preloadWhenIdle()");
  });
  it("the search addon is loaded dynamically too", () => {
    expect(paneSrc).toContain('import("@xterm/addon-search")');
    expect(paneSrc).not.toMatch(/^import\s+\{[^}]*\}\s+from\s+"@xterm\/addon-search"/m);
  });
});
