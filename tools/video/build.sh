#!/usr/bin/env bash
# Rebuild 3X video + images. Run from anywhere. Intermediates -> work/video-build/, outputs -> assets/.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SRC="$ROOT/tools/video"; B="$ROOT/work/video-build"; A="$ROOT/assets"
mkdir -p "$B" "$A"; cd "$B"

TEXT=(
"Three phases: explore, expand, extract."
"Explore: is there anything here? Run many cheap experiments. Most fail, and that's expected."
"Expand: something takes off. Remove the next bottleneck before it stops growth. Speed beats elegance."
"Extract: growth flattens. Now efficiency, reliability and careful process pay off."
"There's no single best way to build software. Ask which phase you're in before arguing about process."
)
RATE=(215 205 205 205 205)
START=(0 3 10 17 24)
LEN=(3 7 7 7 6)
SEG=(3.3 7.3 7.3 7.3 6.0)
TAIL=(0.03 0.12 0.12 0.12 0.12)

# 1. frames
for i in 0 1 2 3 4; do rsvg-convert -w 1280 -h 720 "$SRC/slot$i.svg" -o "slot$i.png"; done

# 2. TTS, trim, pad
: > concat.txt
for i in 0 1 2 3 4; do
  say -v Samantha -r "${RATE[$i]}" -o "slot$i.aiff" "${TEXT[$i]}"
  ffmpeg -y -v error -i "slot$i.aiff" -ar 48000 -ac 1 -af "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.03,areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=${TAIL[$i]},areverse" "slot$i-trim.wav"
  ffmpeg -y -v error -i "slot$i-trim.wav" -af "apad=whole_dur=${LEN[$i]},atrim=0:${LEN[$i]}" "slot$i-pad.wav"
  echo "file 'slot$i-pad.wav'" >> concat.txt
done
ffmpeg -y -v error -f concat -safe 0 -i concat.txt -c copy narr.wav

# 3. two-pass loudnorm
ffmpeg -y -v info -i narr.wav -af "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json" -f null - 2> ln1.txt || true
python3 - <<'PY'
import re,json
t=open('ln1.txt').read(); j=json.loads(t[t.rindex('{'):t.rindex('}')+1]); json.dump(j,open('ln1.json','w'))
PY
read -r MI MTP MLRA MTH MOFF < <(python3 -c "import json;j=json.load(open('ln1.json'));print(j['input_i'],j['input_tp'],j['input_lra'],j['input_thresh'],j['target_offset'])")
ffmpeg -y -v error -i narr.wav -af "loudnorm=I=-16:TP=-1.5:LRA=11:measured_I=$MI:measured_TP=$MTP:measured_LRA=$MLRA:measured_thresh=$MTH:offset=$MOFF:linear=true,aresample=48000" -ar 48000 narr-norm.wav

# 4. video: 5 stills, 0.3 s xfades, one encode with audio
ffmpeg -y -v error \
 -loop 1 -framerate 30 -t 3.3 -i slot0.png -loop 1 -framerate 30 -t 7.3 -i slot1.png \
 -loop 1 -framerate 30 -t 7.3 -i slot2.png -loop 1 -framerate 30 -t 7.3 -i slot3.png \
 -loop 1 -framerate 30 -t 6.0 -i slot4.png -i narr-norm.wav \
 -filter_complex "[0][1]xfade=transition=fade:duration=0.3:offset=3.0[a];[a][2]xfade=transition=fade:duration=0.3:offset=10.0[b];[b][3]xfade=transition=fade:duration=0.3:offset=17.0[c];[c][4]xfade=transition=fade:duration=0.3:offset=24.0,format=yuv420p[v]" \
 -map "[v]" -map 5:a -t 30 -c:v libx264 -profile:v high -pix_fmt yuv420p -tune stillimage -r 30 -crf 23 -movflags +faststart -c:a aac -ar 48000 -b:a 128k "$A/3x-in-30s.mp4"

# 5. VTT from measured speech durations
python3 - "$B" "$A/3x-in-30s.en.vtt" <<'PY'
import sys,subprocess,re
B,out=sys.argv[1],sys.argv[2]
cues=[
 (0,0,["Three phases: explore, expand, extract."]),
 (1,3,["Explore: is there anything here?","Run many cheap experiments.","Most fail, and that's expected."]),
 (2,10,["Expand: something takes off.","Remove the next bottleneck before it stops growth.","Speed beats elegance."]),
 (3,17,["Extract: growth flattens.","Now efficiency, reliability and careful process pay off."]),
 (4,24,["There's no single best way to build software.","Ask which phase you're in before arguing about process."]),
]
def ts(x):
    ms=round(x*1000); return "%02d:%02d:%02d.%03d"%(ms//3600000,ms//60000%60,ms//1000%60,ms%1000)
lines=["WEBVTT",""]
for i,s,ss in cues:
    d=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",f"{B}/slot{i}-trim.wav"]))
    w=[len(x.split()) for x in ss]; tot=sum(w); t=s
    for x,n in zip(ss,w):
        e=t+d*n/tot
        lines+=[f"{ts(t)} --> {ts(min(e,s+d))}",x,""]
        t=e
open(out,"w").write("\n".join(lines))
PY

# 6. images
magick slot0.png -sampling-factor 4:2:0 -interlace Plane -strip -quality 80 "$A/3x-in-30s-poster.jpg"
rsvg-convert -w 1200 -h 630 "$SRC/og.svg" -o og.png
magick og.png -colors 128 -dither None PNG8:"$A/og-image.png"
cat > "$A/favicon.svg" <<'SVG'
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><style>.b{fill:#fbfaf7}.a{stroke:#2f7d6d}.e{stroke:#c0692b}.x{stroke:#3d5a99}@media (prefers-color-scheme:dark){.b{fill:#161614}.a{stroke:#5cc0aa}.e{stroke:#ec9a5c}.x{stroke:#8aa6e6}}path{fill:none;stroke-width:4;stroke-linecap:round}</style><rect class="b" width="32" height="32" rx="7"/><path class="a" d="M5 24 C8 24 10 24 12 22"/><path class="e" d="M12 22 C14.5 19.5 14.5 12 18 10"/><path class="x" d="M18 10 C21 8 24 8 27 8"/></svg>
SVG
sed 's/rx="7"/rx="0"/' "$A/favicon.svg" > fav-sq.svg
rsvg-convert -w 180 -h 180 fav-sq.svg -o apple.png
magick apple.png -background '#fbfaf7' -alpha remove -alpha off "$A/apple-touch-icon.png"
echo built
