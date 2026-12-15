"""Synthesise quiet sound effects from sfx_cues.json, add room tone, mix under the
narration, loudness-normalise to -16 LUFS and mux with the silent animation.

usage: uv run --python 3.12 --with numpy python tools/video/mix.py <silent.mp4> <out.mp4>
Needs work/video-build/{narration.wav,words.json,sfx_cues.json}. One ffmpeg at a time.
"""
import json, re, subprocess, sys, wave
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
B = ROOT / "work/video-build"
SR = 48000
rng = np.random.default_rng(3)
HOLD = 5.0


def env(n, attack=0.002, decay=0.08):
    t = np.arange(n) / SR
    a = np.minimum(1, t / attack)
    return a * np.exp(-t / decay)


def tone(f0, f1, dur, decay, harm=(1.0,)):
    n = int(dur * SR); t = np.arange(n) / SR
    f = f0 + (f1 - f0) * (t / dur)
    ph = 2 * np.pi * np.cumsum(f) / SR
    y = sum(a * np.sin((k + 1) * ph) for k, a in enumerate(harm))
    return y * env(n, decay=decay)


def noise(dur, decay, lp=0.2):
    n = int(dur * SR); x = rng.standard_normal(n)
    y = np.zeros(n); acc = 0.0
    for i in range(n):  # one-pole low-pass
        acc += lp * (x[i] - acc); y[i] = acc
    return y * env(n, decay=decay)


def mixs(*xs):
    n = max(len(x) for x in xs); out = np.zeros(n)
    for x in xs: out[:len(x)] += x
    return out


PENTA = [523.25, 587.33, 659.25, 783.99, 880.0, 1046.5, 1174.66, 1318.5]


def marimba(f, dur=0.45):
    n = int(dur * SR); t = np.arange(n) / SR
    body = np.sin(2 * np.pi * f * t) * np.exp(-t / 0.14)
    strike = 0.35 * np.sin(2 * np.pi * f * 3.93 * t) * np.exp(-t / 0.02)
    return (body + strike) * np.minimum(1, t / 0.002)


def whoosh(dur=0.55):
    n = int(dur * SR); x = rng.standard_normal(n); y = np.zeros(n); acc = 0.0
    for i in range(n):  # rising low-pass sweep
        lp = 0.02 + 0.25 * (i / n) ** 2; acc += lp * (x[i] - acc); y[i] = acc
    return y * np.sin(np.pi * np.arange(n) / n) ** 2 * 1.2


SOUNDS = {
    "pop": lambda c: marimba(PENTA[int(c.get("pitch", 2)) % 8] / 2, 0.25) * 0.6,
    "tick": lambda c: marimba(PENTA[min(7, int(c.get("pitch", 0)))]) * 0.55,
    "click": lambda c: tone(1500, 1200, 0.05, 0.01, (1, .5)) * 0.5,
    "thud": lambda c: mixs(tone(95, 50, 0.4, 0.1, (1, .35, .15)), noise(0.15, 0.025, 0.06) * 0.5),
    "snap": lambda c: mixs(noise(0.06, 0.012, 0.5) * 0.7, tone(700, 420, 0.07, 0.018) * 0.4),
    "whoosh-soft": lambda c: whoosh(),
    "chime": lambda c: mixs(marimba(PENTA[int(c.get("pitch", 4)) % 8], 1.0) * 0.5, marimba(PENTA[int(c.get("pitch", 4)) % 8] * 1.5, 1.0) * 0.2),
}


def main(silent, out):
    words = json.loads((B / "words.json").read_text())
    total = words["duration"] + HOLD
    n = int(total * SR)
    sfx = np.zeros(n)
    last = {}
    for c in sorted(json.loads((B / "sfx_cues.json").read_text()), key=lambda c: c["t"]):
        if c["kind"] == "pop" and c["t"] - last.get("pop", -9) < 0.16: continue  # thin dense bet pops
        last[c["kind"]] = c["t"]
        kind = c["kind"] if c["kind"] in SOUNDS else "pop"
        s = SOUNDS[kind](c); i = int(c["t"] * SR)
        if i >= n: continue
        s = s[: n - i]; sfx[i:i + len(s)] += s * c.get("gain", 1.0)
    sfx = sfx / max(1e-9, np.abs(sfx).max()) * 10 ** (-20 / 20)  # effects peak -20 dBFS pre-mix
    # Room tone: soft low-passed noise at about -66 dBFS RMS, so pauses are never digital silence.
    w0 = rng.standard_normal(n); pink = np.convolve(w0, np.ones(240) / 240, "same")  # ~200 Hz low-pass
    pink = pink / np.sqrt(np.mean(pink ** 2)) * 10 ** (-66 / 20)
    bed = (sfx + pink).astype(np.float32)
    with wave.open(str(B / "sfx.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(bed, -1, 1) * 32767).astype("<i2").tobytes())

    mixf = (f"[1:a]apad=whole_dur={total:.3f}[v];[2:a]atrim=0:{total:.3f}[s];"
            f"[v][s]amix=inputs=2:normalize=0:duration=first,atrim=0:{total:.3f}")
    meas = subprocess.run(["ffmpeg", "-v", "info", "-y", "-i", silent, "-i", str(B / "narration.wav"), "-i", str(B / "sfx.wav"),
                           "-filter_complex", mixf + ",loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json[a]",
                           "-map", "[a]", "-f", "null", "-"], capture_output=True, text=True, check=True).stderr
    m = json.loads(re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", meas, re.S).group(0))
    ln = (f"loudnorm=I=-16:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
          f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,aresample=48000")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", silent, "-i", str(B / "narration.wav"), "-i", str(B / "sfx.wav"),
                    "-filter_complex", mixf + "," + ln + "[a]", "-map", "0:v", "-map", "[a]",
                    "-c:v", "libx264", "-profile:v", "high", "-pix_fmt", "yuv420p", "-r", "30", "-crf", "24", "-preset", "slow",
                    "-maxrate", "520k", "-bufsize", "1040k", "-movflags", "+faststart",
                    "-c:a", "aac", "-ar", "48000", "-b:a", "96k", "-t", f"{total:.3f}", out], check=True)
    print("wrote", out, f"{total:.2f}s")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
