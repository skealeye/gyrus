import { useEffect, useState, useSyncExternalStore } from "react";
import { ffmpegAvailable, recordingSid, subscribeRecording } from "./capture";

/** The session being recorded, or null; every tile re-renders when it changes. */
export const useRecordingSid = (): string | null => useSyncExternalStore(subscribeRecording, recordingSid);

/** Whether ffmpeg is there (null until known). Asks once the desktop API is injected (pywebviewready). */
export function useFfmpeg(): boolean | null {
  const [ok, setOk] = useState<boolean | null>(null);
  useEffect(() => {
    let stop = false;
    const ask = () => { void ffmpegAvailable().then((v) => { if (!stop) setOk(v); }); };
    if (window.pywebview?.api) { ask(); return () => { stop = true; }; }
    window.addEventListener("pywebviewready", ask, { once: true });
    return () => { stop = true; window.removeEventListener("pywebviewready", ask); };
  }, []);
  return ok;
}
