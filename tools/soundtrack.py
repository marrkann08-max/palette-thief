"""An original backing track for the promo video, synthesised from scratch (no samples, no licences to clear).

120 BPM, A minor, chords Am-F-C-G. The arrangement and the sound effects (whooshes on cuts, an impact,
pops and ticks) are read from video/src/timeline.json, the same file the Remotion video cuts on, so
picture and sound stay in sync. tools/video_data.py writes the result to video/public/music.wav.

    python tools/soundtrack.py out.wav [video/src/timeline.json]
"""
from __future__ import annotations

import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, lfilter, sosfilt

SR = 44100
BPM = 120
BEAT = 60 / BPM
BAR = 4 * BEAT
BARS = 26
LENGTH = BARS * BAR + 3.0          # a short tail after the last bar

CHORDS = [  # root (MIDI), chord tones, one per bar, repeating
    (57, [57, 60, 64]),   # Am
    (53, [53, 57, 60]),   # F
    (48, [52, 55, 60]),   # C
    (55, [55, 59, 62]),   # G
]


def hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def t_axis(seconds: float) -> np.ndarray:
    return np.arange(int(seconds * SR)) / SR


def place(track: np.ndarray, sound: np.ndarray, at: float, gain: float = 1.0) -> None:
    i = int(at * SR)
    if i >= len(track):
        return
    n = min(len(sound), len(track) - i)
    track[i:i + n] += sound[:n] * gain


def env(n: int, attack: float, release: float, sustain_to: float | None = None) -> np.ndarray:
    t = np.arange(n) / SR
    e = np.minimum(1.0, t / max(attack, 1e-4))
    total = n / SR
    e *= np.clip((total - t) / max(release, 1e-4), 0, 1)
    return e


def saw(freq: float, seconds: float, harmonics: int = 14, bright: float = 1.0, detune: float = 0.0) -> np.ndarray:
    t = t_axis(seconds)
    out = np.zeros_like(t)
    for k in range(1, harmonics + 1):
        amp = (1 / k) * np.exp(-(k - 1) / (3 + 9 * bright))
        out += amp * np.sin(2 * np.pi * freq * (1 + detune) * k * t)
    return out


def pad_chord(notes: list[int], seconds: float, bright: float) -> np.ndarray:
    out = np.zeros(int(seconds * SR))
    for n in notes:
        for d in (-0.004, 0.0, 0.004):
            out += saw(hz(n), seconds, 10, bright, d) / 3
    return out * env(len(out), 0.35, 0.6) / len(notes)


def pluck(freq: float, seconds: float = 0.6, seed: int = 0) -> np.ndarray:
    """Karplus-Strong string: a noise burst through a damped delay line."""
    n = int(seconds * SR)
    period = int(SR / freq)
    rng = np.random.default_rng(seed)
    buf = rng.uniform(-1, 1, period)
    out = np.empty(n)
    for i in range(n):
        out[i] = buf[i % period]
        buf[i % period] = 0.497 * (buf[i % period] + buf[(i + 1) % period])
    return out * np.exp(-np.arange(n) / SR * 3.0)


def kick() -> np.ndarray:
    t = t_axis(0.45)
    f = 45 + 95 * np.exp(-t * 28)
    phase = 2 * np.pi * np.cumsum(f) / SR
    click = np.exp(-t * 300) * 0.3
    return (np.sin(phase) * np.exp(-t * 7.5) + click) * 0.95


_HP = butter(2, 7000, "highpass", fs=SR, output="sos")
_BP = butter(2, [900, 2600], "bandpass", fs=SR, output="sos")


def hat(seed: int, length: float = 0.06) -> np.ndarray:
    noise = np.random.default_rng(seed).standard_normal(int(0.12 * SR))
    return sosfilt(_HP, noise) * np.exp(-t_axis(0.12) / length * 2.5) * 0.35


def clap(seed: int) -> np.ndarray:
    noise = np.random.default_rng(seed).standard_normal(int(0.3 * SR))
    t = t_axis(0.3)
    e = np.exp(-t * 18)
    for d in (0.0, 0.011, 0.022):
        e += np.where(t >= d, np.exp(-(t - d) * 120), 0) * 0.6
    return sosfilt(_BP, noise) * e * 0.5


def bass_note(freq: float, seconds: float) -> np.ndarray:
    t = t_axis(seconds)
    tone = np.sin(2 * np.pi * freq * t) + 0.35 * np.sin(2 * np.pi * freq * 2 * t) + 0.12 * np.sin(2 * np.pi * freq * 3 * t)
    return tone * env(len(t), 0.01, 0.08)


def reverb(x: np.ndarray, mix: float = 0.25) -> np.ndarray:
    """A small Schroeder reverb: parallel combs, then allpasses."""
    out = np.zeros_like(x)
    for delay, g in ((1557, 0.82), (1617, 0.81), (1491, 0.80), (1422, 0.79)):
        b = np.zeros(delay + 1)
        b[0] = 1
        a = np.zeros(delay + 1)
        a[0], a[-1] = 1, -g
        out += lfilter(b, a, x)
    for delay, g in ((225, 0.7), (556, 0.7)):
        b = np.zeros(delay + 1)
        b[0], b[-1] = -g, 1
        a = np.zeros(delay + 1)
        a[0], a[-1] = 1, -g
        out = lfilter(b, a, out)
    return x * (1 - mix) + out * mix / 4


DEFAULT_SECTIONS = [("intro", 0, 3), ("full", 3, 16), ("light", 16, 21), ("build", 21, 23), ("outro", 23, 26)]


def whoosh(seconds: float = 0.45, seed: int = 0) -> np.ndarray:
    """Filtered noise rising into a cut."""
    t = t_axis(seconds)
    noise = np.random.default_rng(seed).standard_normal(len(t))
    out = np.zeros_like(t)
    for k, (lo, hi) in enumerate(((400, 1200), (1200, 3500), (3500, 9000))):
        band = sosfilt(butter(2, [lo, hi], "bandpass", fs=SR, output="sos"), noise)
        out += band * (t / seconds) ** (1.5 + k)
    return out * np.sin(np.pi * np.clip(t / seconds, 0, 1)) ** 0.6 * 0.5


def impact() -> np.ndarray:
    t = t_axis(1.6)
    f = 38 + 70 * np.exp(-t * 12)
    boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 2.6)
    noise = sosfilt(butter(2, 1800, "lowpass", fs=SR, output="sos"), np.random.default_rng(7).standard_normal(len(t)))
    return boom + noise * np.exp(-t * 9) * 0.35


def pop(freq: float = 900) -> np.ndarray:
    t = t_axis(0.12)
    f = freq * (1 + 0.6 * np.exp(-t * 60))
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 38) * 0.5


def tick(seed: int) -> np.ndarray:
    t = t_axis(0.05)
    noise = sosfilt(butter(2, [2500, 7000], "bandpass", fs=SR, output="sos"), np.random.default_rng(seed).standard_normal(len(t)))
    return noise * np.exp(-t * 120) * 0.8


def render(timeline: dict | None = None) -> np.ndarray:
    bars = timeline["music"]["bars"] if timeline else BARS
    sections = [tuple(x) for x in timeline["music"]["sections"]] if timeline else DEFAULT_SECTIONS
    length = bars * BAR + 3.0
    n = int(length * SR)

    def section_of(bar: int) -> str:
        return next((name for name, a, b in sections if a <= bar < b), "outro")
    drop = next((a for name, a, _ in sections if name == "full"), 3)
    pads, plucks, drums, bass = (np.zeros(n) for _ in range(4))
    duck = np.ones(n)
    for bar in range(bars):
        start = bar * BAR
        root, chord = CHORDS[bar % 4]
        section = section_of(bar)
        bright = 0.25 if section == "intro" else 0.4 if section in ("light", "outro") else 0.7
        hold = BAR + (2.5 if bar == bars - 1 else 0.4)
        place(pads, pad_chord([c + 12 for c in chord] + [root], hold, bright), start, 0.55)
        # Arpeggio: eighth notes over the chord, an octave up, from bar 1.
        if bar >= 1 and (section != "outro" or section_of(bar - 1) != "outro"):
            notes = [chord[0] + 12, chord[1] + 12, chord[2] + 12, chord[1] + 24, chord[2] + 12, chord[1] + 12, chord[0] + 24, chord[2] + 12]
            for i, m in enumerate(notes):
                place(plucks, pluck(hz(m), 0.7, seed=bar * 8 + i), start + i * BEAT / 2, 0.22 if section != "intro" else 0.12)
        if section in ("full", "light", "build"):
            for b in range(4):
                if section != "light" or b % 2 == 0:
                    place(drums, kick(), start + b * BEAT, 0.9)
                    i0 = int((start + b * BEAT) * SR)
                    k = np.linspace(0.45, 1.0, int(0.22 * SR))
                    duck[i0:i0 + len(k)] = np.minimum(duck[i0:i0 + len(k)], k[: max(0, min(len(k), n - i0))])
                if section != "light" and b in (1, 3):
                    place(drums, clap(bar * 4 + b), start + b * BEAT, 0.55)
                steps = 4 if section == "build" else 2
                for h in range(steps):
                    if steps == 2 and h == 0:
                        continue
                    place(drums, hat(bar * 16 + b * 4 + h), start + b * BEAT + h * BEAT / steps, 0.3 if steps == 2 else 0.2)
            for b in range(8):    # bass on eighths, root, octave on the offbeats
                f = hz(root - 24 + (12 if b % 2 else 0))
                place(bass, bass_note(f, BEAT / 2 * 0.9), start + b * BEAT / 2, 0.38)
        if bar == drop - 1:     # a riser into the drop
            t = t_axis(BAR)
            noise = np.random.default_rng(99).standard_normal(len(t))
            sweep = sosfilt(butter(2, 3000, "highpass", fs=SR, output="sos"), noise) * (t / BAR) ** 2.5 * 0.25
            place(drums, sweep, start)
        if bar == drop:     # a soft impact on the drop
            place(drums, kick(), start, 0.6)
    lp = butter(2, 2400, "lowpass", fs=SR, output="sos")
    plucks = sosfilt(lp, plucks)
    pads = sosfilt(butter(2, 3200, "lowpass", fs=SR, output="sos"), pads) * duck
    bass = sosfilt(butter(2, 400, "lowpass", fs=SR, output="sos"), bass) * duck
    music = reverb(pads + plucks, 0.35) + bass + drums
    if timeline:     # sound effects on the cuts
        fx = np.zeros(n)
        cuts = [sc["beat"] for sc in timeline["scenes"] if sc["beat"] > 0]
        cuts += [next(sc["beat"] for sc in timeline["scenes"] if sc["id"] == "product") + b for b in timeline["productShots"][1:]]
        for i, beat in enumerate(sorted(set(cuts))):
            w = whoosh(0.45, seed=i)
            place(fx, w, beat * BEAT - len(w) / SR * 0.6, 0.55)  # peaks as the transition moves
        for beat in timeline["sfx"]["impact"]:
            place(fx, impact(), beat * BEAT, 0.9)
        for i, beat in enumerate(timeline["sfx"]["pop"]):
            place(fx, pop(700 + 90 * i), beat * BEAT, 0.6)
        for i, beat in enumerate(timeline["sfx"]["tick"]):
            place(fx, tick(i), beat * BEAT, 0.5)
        music = music + reverb(fx, 0.2)
    # Stereo: the plucks a little to each side by a short delay.
    left = music + np.roll(plucks, int(0.011 * SR)) * 0.15
    right = music + np.roll(plucks, int(0.017 * SR)) * 0.15
    stereo = np.stack([left, right], 1)
    t = np.arange(n) / SR
    fade_in = np.clip(t / 0.8, 0, 1)
    fade_out = np.clip((length - t) / 3.5, 0, 1)
    stereo *= (fade_in * fade_out)[:, None]
    stereo = np.tanh(stereo / np.abs(stereo).max() * 1.6) / np.tanh(1.6)
    return stereo * 0.89


def write(path: Path, timeline: dict | None = None) -> None:
    data = (render(timeline) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data.tobytes())


if __name__ == "__main__":
    import json
    tl = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")) if len(sys.argv) > 2 else None
    write(Path(sys.argv[1] if len(sys.argv) > 1 else "soundtrack.wav"), tl)
