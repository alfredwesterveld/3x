# 3X explained

An unofficial, plain-language explainer of Kent Beck's 3X (Explore, Expand, Extract), with a 1-minute video and guidance on how big experiments should be.

Static site served with GitHub Pages: https://alfredwesterveld.github.io/3x/

3X is Kent Beck's idea; this site is not affiliated with or endorsed by him.

## Present it

Click **Present** in the header (it appears once JavaScript has loaded). One slide fills the screen; a control bar at the bottom shows previous, next, the slide counter, fullscreen and exit.

| Key | Action |
|---|---|
| `→` / `←` | Next / previous slide |
| `↓` `Space` `PageDown` | Scroll the slide; next slide once at the bottom |
| `↑` `Shift+Space` `PageUp` | Scroll up; previous slide once at the top |
| `Home` / `End` | First / last slide |
| `F` | Toggle fullscreen (hidden where the browser has no fullscreen API, e.g. iPhone) |
| `Esc` | Exit presentation (in fullscreen the browser takes the first Esc; press again) |

On touch screens swipe left/right. Open `?present#coin-flip` to start presenting at a given slide.

## Develop

```sh
bun install              # dev dependencies (7-day minimumReleaseAge, see bunfig.toml)
bun test                 # deck.js behaviour and page structure (happy-dom)
bash tools/checks.sh     # html-validate, links, JSON-LD, video, sizes, stats, contrast
bash tools/video/build.sh  # rebuild the 1-minute video (ElevenLabs narration + Manim), VTT, poster and og-image
```

Plain HTML, CSS and JS: no build step. `index.html` holds the CSS; `assets/deck.js` is the only script.
