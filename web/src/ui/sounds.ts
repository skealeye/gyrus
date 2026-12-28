/** The three alert sounds, synthesized with Web Audio (no sound files): short, soft, under 0.6 s. */
import type { Settings } from "../theme/settings";

export type SoundName = NonNullable<Settings["sound"]>;
type Note = { freq: number; at: number; dur: number; type: OscillatorType; gain: number; endFreq?: number };

export const SOUND_CHOICES: { value: SoundName; label: string }[] = [
  { value: "chime", label: "Soft chime" }, { value: "ping", label: "Ping" }, { value: "knock", label: "Knock" },
];

/** Each sound as a few notes; the tests keep them short and quiet. */
export const SOUND_NOTES: Record<SoundName, Note[]> = {
  chime: [
    { freq: 784, at: 0, dur: 0.35, type: "sine", gain: 0.12 },
    { freq: 1175, at: 0.12, dur: 0.4, type: "sine", gain: 0.09 },
  ],
  ping: [{ freq: 1568, at: 0, dur: 0.3, type: "sine", gain: 0.12 }],
  knock: [
    { freq: 180, endFreq: 90, at: 0, dur: 0.12, type: "triangle", gain: 0.3 },
    { freq: 180, endFreq: 90, at: 0.16, dur: 0.12, type: "triangle", gain: 0.3 },
  ],
};

export const soundLength = (name: SoundName) => Math.max(...SOUND_NOTES[name].map((n) => n.at + n.dur));

let ctx: AudioContext | null = null;

/** Plays a sound once. Never throws (no audio device, or the browser blocks audio). */
export function playSound(name: SoundName | null): void {
  if (!name) return;
  try {
    const Ctor = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctor) return;
    ctx ??= new Ctor();
    const c = ctx;
    void c.resume?.();
    const t0 = c.currentTime + 0.01;
    for (const n of SOUND_NOTES[name]) {
      const osc = c.createOscillator();
      const g = c.createGain();
      osc.type = n.type;
      osc.frequency.setValueAtTime(n.freq, t0 + n.at);
      if (n.endFreq) osc.frequency.exponentialRampToValueAtTime(n.endFreq, t0 + n.at + n.dur);
      g.gain.setValueAtTime(0.0001, t0 + n.at);
      g.gain.exponentialRampToValueAtTime(n.gain, t0 + n.at + 0.01);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + n.at + n.dur);
      osc.connect(g).connect(c.destination);
      osc.start(t0 + n.at);
      osc.stop(t0 + n.at + n.dur + 0.02);
    }
  } catch {
    /* no sound is better than an error */
  }
}
