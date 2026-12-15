"""ElevenLabs character alignment -> word timings with line index.
usage: python3 align2words.py <alignment.json> <script.txt> <out.json>"""
import json, re, sys
a = json.load(open(sys.argv[1]))
lines = [l.strip() for l in open(sys.argv[2]) if l.strip()]
ch, st, en = a["characters"], a["character_start_times_seconds"], a["character_end_times_seconds"]
words, cur = [], None
for c, s, e in zip(ch, st, en):
    if re.match(r"[\w']", c):
        if cur is None: cur = {"text": "", "start": s}
        cur["text"] += c; cur["end"] = e
    elif cur is not None:
        words.append(cur); cur = None
if cur: words.append(cur)
# assign line index
out, i = [], 0
for li, line in enumerate(lines):
    for w in re.findall(r"[\w']+", line):
        assert words[i]["text"].lower() == w.lower(), (i, words[i], w)
        out.append({"line": li, "w": w.lower(), "start": round(words[i]["start"], 3), "end": round(words[i]["end"], 3)}); i += 1
json.dump({"duration": round(en[-1], 3), "lines": lines, "words": out}, open(sys.argv[3], "w"), indent=0)
print(len(out), "words; end", en[-1])
