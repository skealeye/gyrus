import { forwardDrop, hasFiles, registerInsert, startDrop } from "./fileDrop";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import { WebglAddon } from "@xterm/addon-webgl";
import type { SearchAddon } from "@xterm/addon-search";
import "@xterm/xterm/css/xterm.css";
import type { HubClient, ResumeSpec } from "./net/hubClient";
import { settle } from "./util/settle";
import { ptyResizeToSend, shouldFit } from "./tiles/sizes";
import { spawnWithin } from "./persist/restore";
import { useSettings } from "./theme/SettingsContext";
import { minimumContrastFor } from "./theme/derive";
import { webglBudget } from "./webglBudget";
import { glyphRepaint, watchGlyphCanvas } from "./glyphRepaint";
import { sliceQueue } from "./util/slices";
import { isCtrlEnter, NEWLINE_SEQUENCE } from "./ui/terminalKeys";
import { findCellLinks, linkMenuItems, runLinkAction, terminalLinkInfo, type Cell, type LinkInfo } from "./ui/terminalLinks";
import { showToast } from "./ui/toastStore";
import { HeadMenu, type HeadMenuItem } from "./tiles/HeadMenu";
import { monoStack, resetZoom, remeasureTerminal, tileFontSize, whenFontLoaded, fontUsable, zoomTile, type ZoomMap } from "./theme/fonts";

/** The scrollback search is only needed once someone searches, so its code loads on its own (and starts loading with the first terminal). */
const loadSearchAddon = () => import("@xterm/addon-search").then((m) => m.SearchAddon);

export const RESIZE_SETTLE_MS = 120;

// FitAddon sizes the terminal from the computed height and width of the element xterm opens in, and with
// box-sizing: border-box those include that element's padding. The padding used to sit on that element, so the
// terminal got 12px more height than it had: whenever the leftover below the last whole row was under 6px, the
// bottom row was drawn partly under the controls panel. The gap now sits on a wrapper; the host has none.
export const PAD_STYLE = { width: "100%", height: "100%", padding: 6, boxSizing: "border-box" } as const;
export const HOST_STYLE = { width: "100%", height: "100%" } as const;

/** Scrolls to the last match of `text` in the scrollback and selects it (the highlight) briefly; false when there is none. Empty text just clears and scrolls to the bottom. */
export type Finder = (text: string) => boolean;
/** The rows of the terminal's live screen as text (trailing blanks trimmed), top to bottom. */
export type ScreenReader = () => string[];
const HIGHLIGHT_MS = 1800;

/**
 * `resume`: "continue" or a conversation to resume by id. `autoFocus` false: a restored tile that isn't the focused one.
 * `deadlineMs`: a spawn not answered by then fails as a start failure (a restored tile must not wait forever).
 */
export function TerminalPane({ client, cwd, resume, autoResume, autoFocus = true, deadlineMs, onSpawned, onFailed, onFinder, onScreen }: {
  client: HubClient; cwd: string; resume?: "continue" | ResumeSpec; autoResume?: boolean; autoFocus?: boolean; deadlineMs?: number; onSpawned?: (sid: string) => void; onFailed?: (err: Error) => void;
  onFinder?: (find: Finder | null) => void;
  onScreen?: (read: ScreenReader | null) => void; // the live screen's rows, for the snippet guard (screen.ts)
}) {
  const host = useRef<HTMLDivElement>(null);
  const { terminalTheme, settings } = useSettings();
  const themeRef = useRef(terminalTheme);
  themeRef.current = terminalTheme;
  const family = monoStack(settings.monoFont);
  const fontRef = useRef({ family, size: settings.monoSize });
  fontRef.current = { family, size: settings.monoSize };
  const tileId = useId();
  const zoomRef = useRef<ZoomMap>({}); // this tile's zoom, an offset on the saved size; never saved
  const refitRef = useRef<() => void>(() => {});
  const loadRef = useRef<() => void>(() => {});
  const measuredRef = useRef(true); // the terminal's cells were measured with the real font (false: a bundled face was still loading)
  const measuredFamily = useRef(family); // the family the terminal was last measured for
  const termRef = useRef<Terminal | null>(null);
  const onSpawnedRef = useRef(onSpawned);
  onSpawnedRef.current = onSpawned;
  const onFinderRef = useRef(onFinder);
  onFinderRef.current = onFinder;
  const onScreenRef = useRef(onScreen);
  onScreenRef.current = onScreen;
  const onFailedRef = useRef(onFailed);
  onFailedRef.current = onFailed;
  const autoFocusRef = useRef(autoFocus);
  const deadlineRef = useRef(deadlineMs);
  const resumeRef = useRef(resume); // fixed for the life of this pane; a restart mounts a new one
  const autoResumeRef = useRef(autoResume); // v1.0.43: false starts the session with Auto-resume off
  // A clicked link's menu (Open / Go to folder / Copy), at the click.
  const [linkMenu, setLinkMenu] = useState<{ at: { x: number; y: number }; target: string; cwd: string | null; info: LinkInfo } | null>(null);

  useEffect(() => {
    if (!host.current) return;
    // Creating, opening and fitting a terminal (with its WebGL context) costs ~19 ms. With many tiles mounting at once
    // that is one task of 300 ms at 16, so each tile sets itself up in its own slice (util/slices.ts): the focused one
    // first, then the rest in order, with the browser free to paint and take input between them.
    let teardown: (() => void) | null = null;
    const job = sliceQueue.add(() => { teardown = setup(host.current!); }, autoFocusRef.current ? 0 : 1);
    return () => {
      job.cancel();
      teardown?.();
    };

    function setup(el: HTMLDivElement): () => void {
      let cancelled = false;

      measuredRef.current = fontUsable(document.fonts, fontRef.current.size, fontRef.current.family);
      // Links: OSC 8 hyperlinks (linkHandler) and plain-text URLs and drive paths (the provider) open a menu on click:
      // Open (a URL in Chrome, a file in its app, a folder in Explorer) and Go to folder or Copy link
      // (desktop_api.link_info says which kind it is; open_link refuses other schemes and missing paths).
      const linkCwd = cwd || null;
      const onLinkClick = (e: MouseEvent, text: string) => {
        const at = { x: e.clientX, y: e.clientY };
        void terminalLinkInfo(text, linkCwd).then((info) => {
          if (cancelled) return;
          if (!info) return showToast("Opening links needs the desktop app");
          if (info.kind === "missing") return showToast("Couldn't open that link");
          setLinkMenu({ at, target: text, cwd: linkCwd, info });
        });
      };
      const term = new Terminal({ fontFamily: fontRef.current.family, fontSize: tileFontSize(fontRef.current.size, zoomRef.current, tileId), scrollback: 10_000, cursorBlink: true,
        theme: themeRef.current, minimumContrastRatio: minimumContrastFor(themeRef.current),
        linkHandler: { activate: onLinkClick, allowNonHttpProtocols: true } });
      termRef.current = term;
      const linkProvider = term.registerLinkProvider({
        provideLinks(y, callback) {
          const line = term.buffer.active.getLine(y - 1);
          if (!line) return callback(undefined);
          const cells: Cell[] = [];
          for (let x = 0; x < line.length; x++) {
            const c = line.getCell(x);
            cells.push({ chars: c?.getChars() ?? "", width: c?.getWidth() ?? 1 });
          }
          const links = findCellLinks(cells).map((l) => ({
            text: l.text,
            range: { start: { x: l.startX, y }, end: { x: l.endX, y } },
            activate: onLinkClick,
          }));
          callback(links.length ? links : undefined);
        },
      });
      const fit = new FitAddon();
      term.loadAddon(fit);
      let search: SearchAddon | null = null;
      void loadSearchAddon().then((Search) => {
        if (cancelled) return;
        search = new Search();
        term.loadAddon(search);
      }, () => {});
      term.open(el);
      const typeText = (text: string) => { term.paste(text); term.focus(); };
      let unregisterInsert: (() => void) | null = null; // captured paths (capture.ts) are typed through the same function
      // Dropped files type their paths (src/fileDrop.ts). Tile rearranging uses DRAG_MIME, never Files.
      const onFileDragOver = (e: DragEvent) => { if (hasFiles(e)) e.preventDefault(); };
      const onFileDrop = (e: DragEvent) => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        const save = (window as { pywebview?: { api?: { save_dropped?: (n: string, b: string) => Promise<string | null> } } }).pywebview?.api?.save_dropped;
        const files = Array.from(e.dataTransfer?.files ?? []);
        startDrop(files, typeText, save);
        forwardDrop(files); // Python answers with the real paths (desktop_api.watch_drops)
      };
      el.addEventListener("dragover", onFileDragOver);
      el.addEventListener("drop", onFileDrop);
      const visible = () => shouldFit(el.clientWidth, el.clientHeight);

      // WebGL only while the terminal is shown, and only for a limited number of tiles at once (webglBudget.ts):
      // Chromium/WebView2 keeps ~16 live WebGL contexts and drops the oldest past that, and re-creating a dropped
      // one drops another. Tiles without one use the DOM renderer; a lost context stays lost for a cooldown.
      let webgl: WebglAddon | null = null;
      let glCanvas: HTMLCanvasElement | null = null;
      const dropWebgl = () => {
        const w = webgl;
        const canvas = glCanvas;
        webgl = null;
        glCanvas = null;
        webglBudget.release(tileId);
        try {
          w?.dispose();
        } catch {
          // already torn down with its context
        }
        // dispose() leaves the context to the garbage collector, and until then Chromium counts it: give it back now.
        try {
          (canvas?.getContext("webgl2") as WebGL2RenderingContext | null)?.getExtension("WEBGL_lose_context")?.loseContext();
        } catch {
          // already lost
        }
      };
      const setWebgl = (on: boolean) => {
        if (!on) return dropWebgl();
        if (webgl) return webglBudget.touch(tileId);
        const evicted = () => {
          dropWebgl(); // another (focused) tile needs the slot: back to the DOM renderer
          term.refresh(0, term.rows - 1);
        };
        if (!webglBudget.acquire(tileId, evicted)) return; // none free (or cooling down): the DOM renderer it is
        const w = new WebglAddon();
        webgl = w;
        try {
          w.onContextLoss(() => {
            if (webgl !== w) return;
            webglBudget.markLost(tileId); // no new context for this tile for a while
            dropWebgl(); // xterm goes back to the DOM renderer
            term.refresh(0, term.rows - 1);
          });
          const before = new Set(el.querySelectorAll("canvas"));
          term.loadAddon(w);
          glCanvas = [...el.querySelectorAll("canvas")].find((c) => !before.has(c)) ?? null;
          // The addon rebuilds its GL state on webglcontextrestored but redraws from the shared glyph atlas, whose
          // pixels may be gone too: repaint every terminal's glyphs then (glyphRepaint.ts).
          watchGlyphCanvas(glCanvas, "webglcontextrestored");
          watchGlyphCanvas(w.textureAtlas ?? null, "contextrestored"); // the atlas's own 2D canvas came back blank
        } catch {
          webglBudget.markLost(tileId);
          dropWebgl(); // DOM renderer is the fallback when WebGL is unavailable.
        }
      };
      // The focused tile always gets a context (taking the least recently used one if all are in use).
      const onTextFocus = () => {
        webglBudget.focus(tileId);
        setWebgl(visible());
      };
      term.textarea?.addEventListener("focus", onTextFocus);
      setWebgl(visible());
      if (visible()) fit.fit();
      // Back from minimized (or after a GPU reset): draw the glyphs again from a fresh atlas (glyphRepaint.ts).
      const offRepaint = glyphRepaint.subscribe(() => {
        if (cancelled) return;
        term.clearTextureAtlas(); // empties the WebGL glyph atlas (nothing on the DOM renderer) and redraws
        term.refresh(0, term.rows - 1);
      });

      let sid: string | null = null;
      let sent: { cols: number; rows: number } | null = null; // the pty's current size, as last told to the hub
      let buffered = ""; // keystrokes typed before the hub has answered `spawned`
      const dataSub = term.onData((data) => {
        if (sid) client.send(sid, data);
        else buffered += data;
      });
      const offDisconnect = client.onDisconnect(() => term.write(`\r\n\x1b[31m[Disconnected from Gyrus]\x1b[0m\r\n`));

      // Spawn on a timer so React StrictMode's mount/cleanup/mount probe cancels the first run before it
      // reaches the hub (otherwise dev builds would start two sessions).
      const spawnTimer = setTimeout(() => {
        const first = { cols: Math.max(term.cols, 80), rows: Math.max(term.rows, 24) };
        const spawn = client.spawn(cwd, first.cols, first.rows, resumeRef.current, autoResumeRef.current);
        const stopLate = (id: string) => client.release(id); // started after its tile gave up
        (deadlineRef.current ? spawnWithin(spawn, deadlineRef.current, stopLate) : spawn).then(
          (id) => {
            if (cancelled) {
              client.release(id);
              return;
            }
            sid = id;
            unregisterInsert = registerInsert(id, typeText);
            sent = first;
            // The spawn used a default size; correct it now if the settled resize already ran while sid was null.
            if (visible()) {
              fit.fit();
              const size = ptyResizeToSend(el.clientWidth, el.clientHeight, term.cols, term.rows, sent);
              if (size) {
                client.resize(id, size.cols, size.rows);
                sent = size;
              }
            }
            if (buffered) client.send(id, buffered);
            buffered = "";
            client.onOutput(id, (data) => term.write(data));
            client.onRestarted(id, () => term.reset()); // Verbose relaunched the session in place: start the screen over
            client.onExit(id, (code) => term.write(`\r\n\x1b[2m[session ended, code ${code ?? "?"}]\x1b[0m\r\n`));
            onSpawnedRef.current?.(id);
          },
          (err: Error) => {
            if (cancelled) return;
            term.write(`\x1b[31m${err.message}\x1b[0m\r\n`);
            onFailedRef.current?.(err);
          },
        );
      }, 0);

      // A window drag fires every frame; resizing the pty each time makes Claude redraw dozens of times
      // a second and the redraws pile up. Resize once the size has stopped changing.
      const applySize = settle(() => {
        if (!visible()) { // on the sideline, in the Conversation view, or collapsed: keep the pty size, re-fit when shown again
          setWebgl(false);
          return;
        }
        setWebgl(true);
        fit.fit();
        const size = ptyResizeToSend(el.clientWidth, el.clientHeight, term.cols, term.rows, sent);
        if (sid && size) {
          client.resize(sid, size.cols, size.rows);
          sent = size;
        }
      }, RESIZE_SETTLE_MS);
      refitRef.current = () => { if (visible()) { fit.fit(); applySize(); } };
      // Bundled fonts load lazily. A terminal measured while its face was still missing must measure again once it is
      // there (a forced family change clears xterm's size cache and rebuilds the glyph atlas, ~11 ms a tile); one that
      // found the face ready needs nothing. The re-measures of many tiles are spread over slices, not done in one task.
      let remeasureJob: { cancel(): void } | null = null;
      const remeasure = () => {
        if (measuredRef.current || cancelled || remeasureJob || !fontUsable(document.fonts, fontRef.current.size, fontRef.current.family)) return;
        remeasureJob = sliceQueue.add(() => {
          remeasureJob = null;
          if (cancelled || measuredRef.current) return;
          measuredRef.current = true;
          remeasureTerminal(term, fontRef.current.family, () => refitRef.current());
        }, 2);
      };
      const loadAndRemeasure = () => {
        if (measuredRef.current) return;
        const { family, size } = fontRef.current;
        void whenFontLoaded(document.fonts, size, family).then((ok) => { if (ok && fontRef.current.family === family) remeasure(); });
      };
      loadRef.current = loadAndRemeasure;
      loadAndRemeasure();
      document.fonts?.addEventListener?.("loadingdone", remeasure);
      const ro = new ResizeObserver(applySize);
      ro.observe(el);
      if (autoFocusRef.current) term.focus();

      // Jump to a question: xterm's search walks backwards from the end, so the first hit is the last match.
      let clearTimer: ReturnType<typeof setTimeout> | undefined;
      const find: Finder = (text) => {
        clearTimeout(clearTimer);
        if (!text) { term.scrollToBottom(); return false; }
        const found = search?.findPrevious(text, { caseSensitive: false }) ?? false; // not loaded yet (the first moments): no match
        if (found) {
          // Clear the highlight only while the selection is still the match: not one the user made since.
          const matched = term.getSelection();
          clearTimer = setTimeout(() => { if (term.getSelection() === matched) term.clearSelection(); }, HIGHLIGHT_MS);
        }
        return found;
      };
      onFinderRef.current?.(find);
      // The live screen (baseY), not the scrolled viewport: a prompt is drawn at the bottom even while the user reads
      // the scrollback, and that is what typed text would land in.
      const readScreen: ScreenReader = () => {
        const b = term.buffer.active;
        const out: string[] = [];
        for (let y = 0; y < term.rows; y++) out.push(b.getLine(b.baseY + y)?.translateToString(true) ?? "");
        return out;
      };
      onScreenRef.current?.(readScreen);

      // Ctrl+wheel zooms this tile only: it must not scroll the page or any other tile (non-passive so it can cancel).
      const applyZoom = () => { term.options.fontSize = tileFontSize(fontRef.current.size, zoomRef.current, tileId); refitRef.current(); };
      const onWheel = (e: WheelEvent) => {
        if (!e.ctrlKey) return;
        e.preventDefault();
        e.stopPropagation();
        zoomRef.current = zoomTile(zoomRef.current, tileId, e.deltaY, fontRef.current.size);
        applyZoom();
      };
      el.addEventListener("wheel", onWheel, { passive: false, capture: true }); // capture: runs before xterm scrolls its buffer
      // Ctrl+0 resets the zoom only while this terminal has focus; every other key still goes to Claude.
      term.attachCustomKeyEventHandler((e) => {
        // Ctrl+Enter inserts a newline: xterm would send a plain "\r" (submit), so send ESC+CR instead.
        if (isCtrlEnter(e)) {
          e.preventDefault();
          if (sid) client.send(sid, NEWLINE_SEQUENCE);
          return false;
        }
        // Copy / paste. Ctrl+C copies only while text is selected (otherwise it stays the interrupt); Ctrl+V and
        // Ctrl+Shift+V paste (bracketed, via term.paste). xterm does none of this on its own.
        if (e.type === "keydown" && e.ctrlKey && !e.altKey && !e.metaKey) {
          const k = e.key.toLowerCase();
          if (k === "c" && term.hasSelection()) {
            e.preventDefault();
            void navigator.clipboard?.writeText(term.getSelection()).then(() => term.clearSelection()).catch(() => {});
            return false;
          }
          if (k === "v") {
            e.preventDefault();
            void navigator.clipboard?.readText().then((text) => { if (text) term.paste(text); }).catch(() => {});
            return false;
          }
        }
        if (e.type === "keydown" && e.ctrlKey && !e.altKey && !e.shiftKey && !e.metaKey && (e.key === "0" || e.code === "Digit0") && (tileId in zoomRef.current)) {
          zoomRef.current = resetZoom(zoomRef.current, tileId);
          applyZoom();
          return false;
        }
        return true;
      });

      return () => {
        el.removeEventListener("wheel", onWheel, { capture: true });
        el.removeEventListener("dragover", onFileDragOver);
        el.removeEventListener("drop", onFileDrop);
        document.fonts?.removeEventListener?.("loadingdone", remeasure);
        loadRef.current = () => {};
        cancelled = true;
        unregisterInsert?.();
        remeasureJob?.cancel();
        clearTimeout(clearTimer);
        onFinderRef.current?.(null);
        onScreenRef.current?.(null);
        clearTimeout(spawnTimer);
        ro.disconnect();
        applySize.cancel();
        offDisconnect();
        dataSub.dispose();
        linkProvider.dispose();
        setLinkMenu(null);
        term.textarea?.removeEventListener("focus", onTextFocus);
        offRepaint();
        dropWebgl();
        webglBudget.forget(tileId);
        termRef.current = null;
        term.dispose();
      };
    }
  }, [client, cwd]);

  // A new theme applies to open terminals at once; nothing restarts.
  // On a light background xterm also lifts too-faint cells, including Claude's own 24-bit colors.
  useEffect(() => {
    const term = termRef.current;
    if (!term) return;
    term.options.theme = terminalTheme;
    term.options.minimumContrastRatio = minimumContrastFor(terminalTheme);
  }, [terminalTheme]);

  // New font settings apply to open terminals at once (keeping this tile's zoom); nothing restarts.
  useEffect(() => {
    const term = termRef.current;
    if (!term) return;
    if (measuredFamily.current !== family) { // xterm measures a new family itself, which is right only if its face is ready
      measuredFamily.current = family;
      measuredRef.current = fontUsable(document.fonts, settings.monoSize, family);
    }
    term.options.fontFamily = family;
    term.options.fontSize = tileFontSize(settings.monoSize, zoomRef.current, tileId);
    refitRef.current();
    loadRef.current();
  }, [family, settings.monoSize, tileId]);

  const dismissLinkMenu = useCallback((reason: "escape" | "outside" | "tab") => {
    setLinkMenu(null);
    if (reason !== "outside") termRef.current?.focus();
  }, []);
  const linkItems: HeadMenuItem[] = linkMenu
    ? linkMenuItems(linkMenu.info.kind).map((it) => ({
      ...it,
      onSelect: () => {
        setLinkMenu(null);
        termRef.current?.focus();
        runLinkAction(it.id, linkMenu.target, linkMenu.cwd, linkMenu.info);
      },
    }))
    : [];

  return (
    <div style={PAD_STYLE}>
      <div ref={host} style={HOST_STYLE} />
      {linkMenu && <HeadMenu anchor={linkMenu.at} label="Link" items={linkItems} onDismiss={dismissLinkMenu} />}
    </div>
  );
}
