"""Assemble the narration from the chosen ElevenLabs takes, insert designed beats,
and write word timings for the animation.

Inputs (tools/video/): script.txt, voice/main.{mp3,json} (lines 0-10), voice/end.{mp3,json} (line 11).
Outputs (work/video-build/): narration.wav (48 kHz mono, unnormalised), words.json.
usage: python3 tools/video/assemble.py
"""
import json, re, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "tools/video"
OUT = ROOT / "work/video-build"
OUT.mkdir(parents=True, exist_ok=True)

lines = [l.strip() for l in (SRC / "script.txt").read_text().splitlines() if l.strip()]
# Extra silence (s) inserted AFTER line i, on top of the take's own pause.
BEATS = {0: 0.15, 1: 0.25, 2: 0.10, 4: 0.30, 8: 0.25, 9: 0.15, 10: 0.70}
LEAD_IN = 0.25  # silence before the first word


def words_of(alignment_path):
    a = json.loads(Path(alignment_path).read_text())
    words, cur, in_tag = [], None, False
    for c, s, e in zip(a["characters"], a["character_start_times_seconds"], a["character_end_times_seconds"]):
        if c == "[": in_tag = True
        if in_tag:
            if c == "]": in_tag = False
            if cur: words.append(cur); cur = None
            continue
        if re.match(r"[\w']", c):
            if cur is None: cur = {"text": "", "start": s}
            cur["text"] += c; cur["end"] = e
        elif cur is not None:
            words.append(cur); cur = None
    if cur: words.append(cur)
    return words, a["character_end_times_seconds"][-1]


def tag_lines(words, line_ids):
    out, i = [], 0
    for li in line_ids:
        for w in re.findall(r"[\w']+", lines[li]):
            assert words[i]["text"].lower() == w.lower(), (li, words[i], w)
            out.append(dict(line=li, w=w.lower(), start=words[i]["start"], end=words[i]["end"])); i += 1
    assert i == len(words), "extra words in take"
    return out


main_w, main_dur = words_of(SRC / "voice/main.json")
end_w, end_dur = words_of(SRC / "voice/end.json")
main_t = tag_lines(main_w[: sum(len(re.findall(r"[\w']+", lines[i])) for i in range(11))], range(11))
end_t = tag_lines(end_w, [11])

# Segments: one per line, cut halfway into the pause on each side.
segs = []  # (file, t0, t1, words, line)
for li in range(11):
    ws = [w for w in main_t if w["line"] == li]
    prev_end = max([w["end"] for w in main_t if w["line"] == li - 1], default=0.0)
    nxt = [w["start"] for w in main_t if w["line"] == li + 1]
    t0 = 0.0 if li == 0 else (prev_end + ws[0]["start"]) / 2
    t1 = (ws[-1]["end"] + nxt[0]) / 2 if nxt else min(main_dur, ws[-1]["end"] + 0.15)
    segs.append(("voice/main.mp3", t0, t1, ws, li))
segs.append(("voice/end.mp3", max(0.0, end_t[0]["start"] - 0.08), min(end_dur, end_t[-1]["end"] + 0.35), end_t, 11))

timeline, words, t = [], [], LEAD_IN
timeline.append(("silence", LEAD_IN))
for f, t0, t1, ws, li in segs:
    for w in ws:
        words.append(dict(line=li, w=w["w"], start=round(t + w["start"] - t0, 3), end=round(t + w["end"] - t0, 3)))
    timeline.append((f, t0, t1)); t += t1 - t0
    if li in BEATS:
        timeline.append(("silence", BEATS[li])); t += BEATS[li]

# Build ffmpeg graph.
inputs = ["-i", str(SRC / "voice/main.mp3"), "-i", str(SRC / "voice/end.mp3")]
idx = {"voice/main.mp3": 0, "voice/end.mp3": 1}
parts, labels = [], []
for k, item in enumerate(timeline):
    if item[0] == "silence":
        parts.append(f"anullsrc=r=48000:cl=mono,atrim=0:{item[1]:.3f}[s{k}]")
    else:
        f, t0, t1 = item
        fade = 0.012
        parts.append(f"[{idx[f]}:a]aresample=48000,aformat=channel_layouts=mono,atrim={t0:.3f}:{t1:.3f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d={fade},afade=t=out:st={t1 - t0 - fade:.3f}:d={fade}[s{k}]")
    labels.append(f"[s{k}]")
graph = ";".join(parts) + ";" + "".join(labels) + f"concat=n={len(labels)}:v=0:a=1[out]"
subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-map", "[out]",
                "-ar", "48000", "-ac", "1", str(OUT / "narration.wav")], check=True)

json.dump({"duration": round(t, 3), "lines": lines, "words": words}, open(OUT / "words.json", "w"), indent=0)
print(f"narration {t:.2f}s, {len(words)} words -> {OUT / 'narration.wav'}, {OUT / 'words.json'}")
