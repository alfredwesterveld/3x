#!/usr/bin/env bash
# Rebuild 3X video + images. Run from anywhere. Intermediates -> work/video-build/, outputs -> assets/.
# Pipeline: ElevenLabs takes -> assemble.py (narration.wav + words.json) -> Manim scene (silent) -> mix.py (audio + loudnorm) -> VTT -> poster.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SRC="$ROOT/tools/video"; B="$ROOT/work/video-build"; A="$ROOT/assets"
mkdir -p "$B" "$A"; cd "$ROOT"

# 1. narration + word timings
python3 tools/video/assemble.py

# 2. animation (silent), timed by words.json
WORDS_JSON=work/video-build/words.json uv run --python 3.12 --with manim manim -qh --fps 30 -r 1280,720 --disable_caching --media_dir work/video-build/manim -o threex_silent tools/video/scene.py ThreeX

# 3. mix narration into the video (one encode)
uv run --python 3.12 --with numpy python tools/video/mix.py work/video-build/manim/videos/scene/720p30/threex_silent.mp4 assets/3x-explained.mp4

# 4. captions
python3 tools/video/vtt.py assets/3x-explained.en.vtt

# 5. poster
ffmpeg -v error -y -ss 13.5 -i assets/3x-explained.mp4 -frames:v 1 work/video-build/poster.png && magick work/video-build/poster.png -sampling-factor 4:2:0 -interlace Plane -strip -quality 80 assets/3x-explained-poster.jpg

cd "$B"
# og-image, favicon, apple-touch-icon
rsvg-convert -w 1200 -h 630 "$SRC/og.svg" -o og.png
magick og.png -colors 128 -dither None PNG8:"$A/og-image.png"
cat > "$A/favicon.svg" <<'SVG'
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><style>.b{fill:#fbfaf7}.a{stroke:#2f7d6d}.e{stroke:#c0692b}.x{stroke:#3d5a99}@media (prefers-color-scheme:dark){.b{fill:#161614}.a{stroke:#5cc0aa}.e{stroke:#ec9a5c}.x{stroke:#8aa6e6}}path{fill:none;stroke-width:4;stroke-linecap:round}</style><rect class="b" width="32" height="32" rx="7"/><path class="a" d="M5 24 C8 24 10 24 12 22"/><path class="e" d="M12 22 C14.5 19.5 14.5 12 18 10"/><path class="x" d="M18 10 C21 8 24 8 27 8"/></svg>
SVG
sed 's/rx="7"/rx="0"/' "$A/favicon.svg" > fav-sq.svg
rsvg-convert -w 180 -h 180 fav-sq.svg -o apple.png
magick apple.png -background '#fbfaf7' -alpha remove -alpha off "$A/apple-touch-icon.png"
echo built
