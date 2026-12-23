"""Write captions (one cue per sentence) from work/video-build/words.json.
usage: python3 tools/video/vtt.py <out.vtt>"""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
d = json.loads((ROOT / "work/video-build/words.json").read_text())
words = d["words"]


def ts(t):
    h, r = divmod(t, 3600); m, s = divmod(r, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"


cues, i = [], 0
for li, line in enumerate(d["lines"]):
    for sent in re.split(r"(?<=[^.][.?!])\s+", line):
        sent = sent.strip()
        if not sent: continue
        n = len(re.findall(r"[\w']+", sent))
        if n == 0: continue
        ws = words[i:i + n]; i += n
        cues.append([ws[0]["start"], ws[-1]["end"] + 0.25, sent.replace("...", "…")])
for k in range(len(cues) - 1):
    cues[k][1] = min(cues[k][1], cues[k + 1][0])
out = ["WEBVTT", ""]
for s, e, txt in cues:
    # Keep the opening captions clear of the seesaw and mobile playback controls.
    position = " line:12%" if s < 7.5 else ""
    out += [f"{ts(s)} --> {ts(e)}{position}", txt, ""]
Path(sys.argv[1]).write_text("\n".join(out))
print(len(cues), "cues")
