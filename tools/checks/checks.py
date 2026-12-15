#!/usr/bin/env python3
"""Automated checks C1-C9 and C12-C16 for the 3x page (stdlib only).

Run via tools/checks.sh from anywhere. Prints one line per check:
  C<n> PASS|FAIL <detail>
Exit 1 if any check fails. C11 and C17 are not automated here.
"""
import html
import html.parser
import json
import os
import re
import subprocess
import sys
from fractions import Fraction
from math import comb

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
os.chdir(ROOT)

PAGE = "index.html"
MP4 = "assets/3x-explained.mp4"
VTT = "assets/3x-explained.en.vtt"
PREFIX = "https://alfredwesterveld.github.io/3x/"
INF = float("inf")


def run(cmd, timeout=600):
    return subprocess.run(cmd, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=timeout)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def norm_ws(s):
    return " ".join(s.split())


def strip_tags(s):
    return norm_ws(html.unescape(re.sub(r"<[^>]+>", " ", s)))


# ---------------------------------------------------------------- C1
def c1():
    p = run(["bunx", "html-validate", "index.html"])
    lines = [l.strip() for l in (p.stdout + p.stderr).splitlines() if l.strip()]
    summary = next((l for l in reversed(lines) if re.search(r"problems?\s*\(", l)), None)
    if summary is None:
        summary = lines[-1] if lines else "no output"
    return p.returncode == 0, f"exit {p.returncode}: {summary[:200]}"


# ---------------------------------------------------------------- C2
def c2():
    src = read(PAGE)
    ids = re.findall(r"\sid=[\"']([^\"']*)[\"']", src)
    hrefs = re.findall(r"href=[\"']#([^\"']*)[\"']", src)
    dups = sorted({i for i in ids if ids.count(i) > 1})
    missing = sorted({h for h in hrefs if h not in ids})
    ok = not dups and not missing
    return ok, (f"{len(hrefs)} hash links, {len(ids)} ids; "
                f"duplicate ids={dups or 'none'}; unmatched hrefs={missing or 'none'}")


# ---------------------------------------------------------------- C3
URL_KEYS = {"url", "contentUrl", "thumbnailUrl", "embedUrl"}


def as_list(x):
    return x if isinstance(x, list) else [x]


def walk_urls(obj, out, key=None):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("@context", "@type"):
                continue
            walk_urls(v, out, k)
    elif isinstance(obj, list):
        for v in obj:
            walk_urls(v, out, key)
    elif isinstance(obj, str):
        if obj.lower().startswith("http") or key in URL_KEYS:
            out.append((key, obj))


def c3():
    src = read(PAGE)
    blocks = re.findall(
        r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
        src, re.S | re.I)
    if not blocks:
        return False, "no application/ld+json blocks"
    nodes, errs = [], []
    for i, b in enumerate(blocks):
        try:
            obj = json.loads(b)
        except ValueError as e:
            errs.append(f"block {i}: {e}")
            continue
        for item in as_list(obj):
            if isinstance(item, dict):
                nodes.append(item)
                for g in as_list(item.get("@graph", [])):
                    if isinstance(g, dict):
                        nodes.append(g)
    if errs:
        return False, "JSON parse errors: " + "; ".join(errs)
    vos = [n for n in nodes if "VideoObject" in as_list(n.get("@type"))]
    if not vos:
        return False, "no VideoObject node"
    vo = vos[0]
    problems = []
    for f in ("name", "description", "uploadDate", "contentUrl", "thumbnailUrl", "transcript"):
        v = vo.get(f)
        if not isinstance(v, str) or not v.strip():
            problems.append(f"VideoObject.{f} missing/empty")
    if vo.get("duration") != "PT60S":
        problems.append(f"duration is {vo.get('duration')!r}, want PT60S")
    try:
        cues = vtt_cues()
        want_t = norm_ws(" ".join(strip_tags(" ".join(c["text"])) for c in cues))
        if norm_ws(vo.get("transcript") or "") != want_t:
            problems.append("VideoObject.transcript differs from VTT cue text")
    except Exception as e:
        problems.append(f"transcript check: {e}")
    urls = []
    for n in nodes:
        walk_urls(n, urls)
    bad_urls = sorted({v for _, v in urls if not v.startswith(PREFIX)})
    if bad_urls:
        problems.append("non-canonical URLs: " + ", ".join(bad_urls))
    ok = not problems
    return ok, (f"{len(blocks)} ld+json blocks parse; VideoObject fields checked; "
                f"{len(urls)} URL values" + ("; " + "; ".join(problems) if problems else ""))


# ---------------------------------------------------------------- C4
def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return float("nan")


def c4():
    p = run(["ffprobe", "-v", "error", "-show_entries",
             "stream=codec_type,codec_name,profile,pix_fmt,width,height,sample_rate,duration",
             "-of", "json", MP4])
    if p.returncode != 0:
        return False, "ffprobe error: " + p.stderr.strip()[:200]
    streams = json.loads(p.stdout).get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if v is None or a is None:
        return False, "missing video or audio stream"
    problems = []
    if v.get("codec_name") != "h264" or v.get("profile") != "High":
        problems.append(f"video {v.get('codec_name')} {v.get('profile')}, want h264 High")
    if v.get("pix_fmt") != "yuv420p":
        problems.append(f"pix_fmt {v.get('pix_fmt')}")
    if (v.get("width"), v.get("height")) != (1280, 720):
        problems.append(f"size {v.get('width')}x{v.get('height')}")
    if a.get("codec_name") != "aac":
        problems.append(f"audio codec {a.get('codec_name')}")
    if str(a.get("sample_rate")) != "48000":
        problems.append(f"sample_rate {a.get('sample_rate')}")
    vd, ad = _f(v.get("duration")), _f(a.get("duration"))
    if not (59.07 <= vd <= 60.07):
        problems.append(f"video duration {vd}")
    if not (59.07 <= ad <= 60.07):
        problems.append(f"audio duration {ad}")
    if not (abs(vd - ad) <= 0.1):
        problems.append(f"video/audio duration differ by {abs(vd - ad):.3f}")
    detail = (f"h264 {v.get('profile')} {v.get('pix_fmt')} {v.get('width')}x{v.get('height')}; "
              f"aac {a.get('sample_rate')}; video {vd:.3f}s audio {ad:.3f}s")
    return not problems, detail + ("; " + "; ".join(problems) if problems else "")


# ---------------------------------------------------------------- C5
def c5():
    p = run(["ffmpeg", "-hide_banner", "-nostats", "-i", MP4,
             "-af", "ebur128", "-f", "null", "-"])
    m = re.findall(r"I:\s+(-?\d+(?:\.\d+)?)\s+LUFS", p.stderr)
    if not m:
        return False, "no integrated loudness in ebur128 output"
    i = float(m[-1])
    return abs(i + 16) <= 1, f"I = {i} LUFS (want -16 +/- 1)"


# ---------------------------------------------------------------- C6
def c6():
    p = run(["ffprobe", "-v", "trace", "-i", MP4])
    hits = [m.group(1) for line in (p.stdout + p.stderr).splitlines()
            for m in [re.search(r"type:'(moov|mdat)'", line)] if m]
    first = hits[:2]
    return bool(first) and first[0] == "moov", f"top-level atom order: {first}"


# ---------------------------------------------------------------- C7
def c7():
    limits = {
        "assets/3x-explained.mp4": 3145728,
        "assets/3x-explained-poster.jpg": 61440,
        "assets/og-image.png": 307200,
    }
    sizes, problems = {}, []
    for p in list(limits) + ["index.html", "assets/deck.js", "assets/favicon.svg"]:
        if not os.path.exists(p):
            problems.append(f"{p} missing")
            continue
        sizes[p] = os.path.getsize(p)
    for p, lim in limits.items():
        if p in sizes and sizes[p] > lim:
            problems.append(f"{p} {sizes[p]} > {lim}")
    combo_paths = ["index.html", "assets/deck.js", "assets/favicon.svg", "assets/3x-explained-poster.jpg"]
    if all(p in sizes for p in combo_paths[:3]) and os.path.exists(combo_paths[3]):
        total = sum(os.path.getsize(p) for p in combo_paths)
        if total > 122880:
            problems.append(f"html+js+svg+poster {total} > 122880")
        combo = f"html+js+svg+poster {total}"
    else:
        problems.append("html/js/svg/poster missing for combined size")
        combo = "html+js+svg+poster n/a"
    detail = ", ".join(f"{os.path.basename(k)} {v}" for k, v in sizes.items())
    return not problems, f"{detail}; {combo}" + ("; " + "; ".join(problems) if problems else "")


# ---------------------------------------------------------------- C8
def c8():
    want = {
        "assets/og-image.png": (1200, 630),
        "assets/apple-touch-icon.png": (180, 180),
        "assets/3x-explained-poster.jpg": (1280, 720),
    }
    problems = []
    for path, (w, h) in want.items():
        if not os.path.exists(path):
            problems.append(f"{path} missing")
            continue
        p = run(["magick", "identify", "-format", "%w %h\n", path])
        if p.returncode != 0:
            problems.append(f"{path}: identify failed")
            continue
        got = p.stdout.split()[:2]
        if got != [str(w), str(h)]:
            problems.append(f"{path} is {' '.join(got)}, want {w}x{h}")
    return not problems, "all sizes correct" if not problems else "; ".join(problems)


# ---------------------------------------------------------------- C9
TS = re.compile(r"((?:\d+:)?\d{1,2}:\d{2}[.,]\d{3})\s*-->\s*((?:\d+:)?\d{1,2}:\d{2}[.,]\d{3})")
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "source", "track", "wbr"}


def ts_sec(s):
    parts = [float(x) for x in s.replace(",", ".").split(":")]
    sec = 0.0
    for x in parts:
        sec = sec * 60 + x
    return sec


class ElementText(html.parser.HTMLParser):
    """Collects the text content of the first element with the given id."""

    def __init__(self, elem_id):
        super().__init__(convert_charrefs=True)
        self.target = elem_id
        self.depth = 0
        self.found = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if self.depth == 0:
            if not self.found and dict(attrs).get("id") == self.target:
                self.found = True
                self.depth = 1
            return
        if tag not in VOID:
            self.depth += 1

    def handle_endtag(self, tag):
        if self.depth > 0 and tag not in VOID:
            self.depth -= 1

    def handle_data(self, data):
        if self.depth > 0:
            self.parts.append(data)


def vtt_cues():
    raw = read(VTT).lstrip("\ufeff")
    if not raw.startswith("WEBVTT"):
        raise ValueError("VTT does not start with WEBVTT")
    cues, cur = [], None
    for line in raw.replace("\r\n", "\n").split("\n"):
        m = TS.search(line)
        if m and "-->" in line:
            cur = {"start": ts_sec(m.group(1)), "end": ts_sec(m.group(2)), "text": []}
            cues.append(cur)
        elif cur is not None:
            if line.strip() == "":
                cur = None
            else:
                cur["text"].append(line)
    if not cues:
        raise ValueError("no cues in VTT")
    return cues


def video_duration():
    p = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", MP4])
    return _f(p.stdout.strip())


def c9():
    try:
        cues = vtt_cues()
    except ValueError as e:
        return False, str(e)
    problems = []
    last_end = max(c["end"] for c in cues)
    dur = video_duration()
    if last_end > dur:
        problems.append(f"last cue ends {last_end:.3f} > video {dur:.3f}")
    prev_end = 0.0
    for i, c in enumerate(cues):
        if c["end"] <= c["start"]:
            problems.append(f"cue {i} end <= start")
        if c["start"] < prev_end - 1e-6:
            problems.append(f"cue {i} starts {c['start']:.3f} before previous end {prev_end:.3f}")
        prev_end = c["end"]
    vtt_text = norm_ws(" ".join(strip_tags(" ".join(c["text"])) for c in cues))
    et = ElementText("video-transcript")
    et.feed(read(PAGE))
    et.close()
    if not et.found:
        return False, "no element with id=video-transcript in index.html"
    page_text = norm_ws(html.unescape("".join(et.parts)))
    if vtt_text != page_text:
        i = next((k for k, (a, b) in enumerate(zip(vtt_text, page_text)) if a != b),
                 min(len(vtt_text), len(page_text)))
        problems.append(f"transcript differs at char {i}: VTT ...{vtt_text[i:i+40]!r} "
                        f"vs page ...{page_text[i:i+40]!r}")
    detail = (f"{len(cues)} cues, monotonic; last ends {last_end:.3f} (video {dur:.3f}); "
              f"text {'matches' if vtt_text == page_text else 'MISMATCH'}")
    return not problems, detail + ("; " + "; ".join(problems) if problems else "")


# ---------------------------------------------------------------- C12
def k_for(n):
    """Smallest k with P(X >= k) <= 0.05 for X ~ Binomial(n, 0.5)."""
    for k in range(0, n + 2):
        tail = sum(comb(n, j) for j in range(k, n + 1))
        if Fraction(tail, 2 ** n) <= Fraction(1, 20):
            return k
    raise ValueError(n)


def section_table(src, elem_id):
    m = re.search(r"id=[\"']%s[\"']" % re.escape(elem_id), src)
    if not m:
        return None
    t = re.search(r"<table\b.*?</table>", src[m.end():], re.S | re.I)
    return t.group(0) if t else None


def table_rows(table):
    rows = []
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", table, re.S | re.I):
        cells = re.findall(r"<(td|th)\b[^>]*>(.*?)</\1\s*>", row, re.S | re.I)
        rows.append([(tag.lower(), strip_tags(body)) for tag, body in cells])
    return rows


def parse_range(text, n):
    t = text.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    t = t.replace("\u2264", "<=").replace("\u2265", ">=").replace("\U0001F44D", "")
    t = norm_ws(t)
    m = re.match(r"^(\d+)\s*-\s*(\d+)\b", t)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.match(r"^(\d+)\s*\+", t)
    if m:
        return int(m.group(1)), INF
    m = re.match(r"^(\d+)\s+or\s+(?:fewer|less)\b", t)
    if m:
        return 0, int(m.group(1))
    m = re.match(r"^(\d+)\s+or\s+more\b", t)
    if m:
        return int(m.group(1)), INF
    m = re.match(r"^(?:<=|up to)\s*(\d+)", t)
    if m:
        return 0, int(m.group(1))
    m = re.match(r"^>=\s*(\d+)", t)
    if m:
        return int(m.group(1)), INF
    m = re.match(r"^(\d+)$", t)
    if m:
        return int(m.group(1)), int(m.group(1))
    return None


def c12():
    src = read(PAGE)
    problems, notes = [], []

    coin = section_table(src, "coin-flip")
    if coin is None:
        return False, "no table after id=coin-flip"
    coin_rows = 0
    for row in table_rows(coin):
        if len(row) == 3 and all(t == "td" for t, _ in row):
            try:
                n, k = int(row[0][1]), int(row[1][1])
            except ValueError:
                problems.append(f"coin row not numeric: {[c for _, c in row]}")
                continue
            coin_rows += 1
            want = k_for(n)
            if k != want:
                problems.append(f"coin n={n} shows k={k}, want {want}")
    if coin_rows == 0:
        problems.append("no coin-flip body rows")
    notes.append(f"coin rows {coin_rows}")

    plan = section_table(src, "decision-plan")
    if plan is None:
        return False, "no table after id=decision-plan"
    plan_rows = 0
    for row in table_rows(plan):
        if not row or row[0][0] != "th":
            continue
        mv = re.search(r"(\d+)\s*votes", row[0][1])
        cells = [c for t, c in row[1:] if t == "td"]
        if not mv or len(cells) != 3:
            continue
        N = int(mv.group(1))
        plan_rows += 1
        rng = [parse_range(c, N) for c in cells]
        if any(r is None for r in rng):
            problems.append(f"N={N}: unparseable cells {cells}")
            continue
        go, cont, stop = rng
        if go[0] != k_for(N):
            problems.append(f"N={N}: Go starts {go[0]}, want {k_for(N)}")
        named = sorted(zip(["Go", "Continue", "Stop"], rng), key=lambda x: x[1][0])
        if named[0][1][0] != 0:
            problems.append(f"N={N}: columns do not start at 0")
        for (na, ra), (nb, rb) in zip(named, named[1:]):
            if rb[0] != ra[1] + 1:
                problems.append(f"N={N}: gap/overlap between {na} {ra} and {nb} {rb}")
        if named[-1][1][1] < N:
            problems.append(f"N={N}: columns stop before {N}")
    if plan_rows == 0:
        problems.append("no decision-plan body rows")
    notes.append(f"decision rows {plan_rows}")
    return not problems, "; ".join(notes) + ("; " + "; ".join(problems) if problems else "; all k and ranges match")


# ---------------------------------------------------------------- C13
def c13():
    p = run(["bun", "test"])
    lines = [l for l in (p.stdout + p.stderr).splitlines() if l.strip()]
    tail = " | ".join(lines[-2:])[:200] if lines else "no output"
    return p.returncode == 0, f"bun test exit {p.returncode}: {tail}"


# ---------------------------------------------------------------- C14
def c14():
    src = read(PAGE)
    css = "\n".join(re.findall(r"<style\b[^>]*>(.*?)</style>", src, re.S | re.I))
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    checked, bad = 0, []
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        decl = re.sub(r"\s+", "", body).lower()
        if "display:none" not in decl and "visibility:hidden" not in decl:
            continue
        for part in sel.split(","):
            part = part.strip()
            if not part or not re.search(r"\.slide|section", part):
                continue
            checked += 1
            if "presenting" not in part:
                bad.append(part)
    return not bad, (f"{checked} hiding selectors for slides/sections" +
                     ("; offending: " + " | ".join(bad) if bad else ", all under html.presenting"))


# ---------------------------------------------------------------- C15
def parse_decls(block):
    out = {}
    for part in block.split(";"):
        if ":" in part:
            name, val = part.split(":", 1)
            name = name.strip()
            if name.startswith("--"):
                out[name] = val.strip()
    return out


def brace_body(text, start):
    """Return the text between the '{' at or after start and its matching '}'."""
    i = text.index("{", start)
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[i + 1:j]
    raise ValueError("unbalanced braces")


def css_tables(src):
    css = "\n".join(re.findall(r"<style\b[^>]*>(.*?)</style>", src, re.S | re.I))
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    media = []
    for m in re.finditer(r"@media([^{]*)\{", css):
        open_at = css.index("{", m.start())
        close_at = _close_index(css, open_at)
        dark = bool(re.search(r"prefers-color-scheme:\s*dark", m.group(1)))
        media.append((m.start(), close_at, dark))
    light, dark_over = {}, {}
    for m in re.finditer(r"([^{}]*)\{([^{}]*)\}", css):
        parts = [p.strip() for p in m.group(1).split(",")]
        if not any(re.match(r"(:root|html|body)\b", p) for p in parts):
            continue
        decls = parse_decls(m.group(2))
        inside = [dark for s0, e0, dark in media if s0 <= m.start() < e0]
        if not inside:
            light.update(decls)
        elif any(inside):
            dark_over.update(decls)
    dark = dict(light)
    dark.update(dark_over)
    return light, dark


def _close_index(text, open_at):
    depth = 0
    for j in range(open_at, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return j
    raise ValueError("unbalanced braces")


def selftest():
    walk = []
    walk_urls({"@context": "https://schema.org", "@type": "VideoObject",
               "contentUrl": "https://alfredwesterveld.github.io/3x/a.mp4",
               "name": "x"}, walk)
    assert [v for _, v in walk] == ["https://alfredwesterveld.github.io/3x/a.mp4"], walk
    sample = (":root{--bg:#fff;--ink:#000}"
              "@media (prefers-color-scheme: dark){"
              ":root:not([data-theme=\"light\"]){--bg:#000;--ink:#fff}"
              "html{--mut:#888}}"
              ".x{--ink:#123}")
    light, dark = css_tables("<style>" + sample + "</style>")
    assert light == {"--bg": "#fff", "--ink": "#000"}, light
    assert dark == {"--bg": "#000", "--ink": "#fff", "--mut": "#888"}, dark
    assert value_of("var(--ink)", dark) == "#fff"
    return "selftest ok"


def value_of(raw, table, depth=0):
    if depth > 20:
        raise ValueError("var() cycle")

    def rep(m):
        name, fb = m.group(1), m.group(2)
        if name in table:
            return value_of(table[name], table, depth + 1)
        if fb is not None:
            return value_of(fb.strip(), table, depth + 1)
        raise KeyError(name)

    return re.sub(r"var\(\s*(--[\w-]+)\s*(?:,\s*([^)]*))?\)", rep, raw.strip())


def to_rgb(s):
    s = s.strip().lower()
    m = re.fullmatch(r"#([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})", s)
    if m:
        h = m.group(1)
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h[:3])
        return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    m = re.fullmatch(r"rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)", s)
    if m:
        return tuple(int(x) / 255 for x in m.groups())
    raise ValueError(f"unsupported colour {s!r}")


def lum(rgb):
    def ch(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted([lum(a), lum(b)], reverse=True)
    return (la + 0.05) / (lb + 0.05)


def c15():
    pairs = []
    for line in read("work/contract.md").splitlines():
        m = re.match(r"^\s*-\s*fg:\s*(--[\w-]+)\s*\|\s*bg:\s*(--[\w-]+)\s*\|\s*size:\s*(normal|large)\b", line)
        if m:
            pairs.append(m.groups())
    if not pairs:
        return False, "no colour pairs listed in work/contract.md"
    light, dark = css_tables(read(PAGE))
    fails, ok_count = [], 0
    for fg, bg, size in pairs:
        need = 4.5 if size == "normal" else 3.0
        for theme, table in (("light", light), ("dark", dark)):
            try:
                r = contrast(to_rgb(value_of(f"var({fg})", table)),
                             to_rgb(value_of(f"var({bg})", table)))
            except (KeyError, ValueError) as e:
                fails.append(f"{fg}/{bg} {theme}: {e}")
                continue
            if r + 1e-9 >= need:
                ok_count += 1
            else:
                fails.append(f"{fg} on {bg} {size} {theme} {r:.2f}:1 < {need}")
    detail = f"{len(pairs)} pairs, {ok_count}/{2 * len(pairs)} theme checks ok"
    return not fails, detail + ("; " + "; ".join(fails) if fails else "")


# ---------------------------------------------------------------- C16
ALLOWED_HOSTS = {"youtube.com", "www.youtube.com", "tidyfirst.substack.com"}


def c16():
    src = read(PAGE)
    urls = re.findall(r"(?:src|href)=\"(https?://[^\"]*)\"", src)
    urls_all = re.findall(r"(src|href)=\"https?://", src)
    bad = []
    for u in urls:
        host = re.match(r"https?://([^/?#]+)", u).group(1).lower()
        if u.startswith(PREFIX) or host in ALLOWED_HOSTS:
            continue
        bad.append(u)
    for tag in re.findall(r"<script\b[^>]*>", src, re.I):
        if re.search(r"\bsrc\s*=\s*[\"']?https?://", tag, re.I):
            bad.append("external script: " + tag)
    for tag in re.findall(r"<link\b[^>]*>", src, re.I):
        if re.search(r"rel\s*=\s*[\"']?[^\"'>]*stylesheet", tag, re.I) and \
                re.search(r"href\s*=\s*[\"']?https?://", tag, re.I):
            bad.append("external stylesheet: " + tag)
    yt = sum(1 for u in urls if re.match(r"https?://(www\.)?youtube\.com", u))
    sub = sum(1 for u in urls if u.startswith("https://tidyfirst.substack.com"))
    can = sum(1 for u in urls if u.startswith(PREFIX))
    detail = (f"{len(urls_all)} external src/href; youtube {yt}, substack {sub}, "
              f"3x canonical/self {can}")
    return not bad, detail + ("; disallowed: " + " | ".join(bad) if bad else "")


CHECKS = [(1, c1), (2, c2), (3, c3), (4, c4), (5, c5), (6, c6), (7, c7), (8, c8),
          (9, c9), (12, c12), (13, c13), (14, c14), (15, c15), (16, c16)]


def main():
    all_ok = True
    for n, fn in CHECKS:
        try:
            ok, detail = fn()
        except Exception as e:  # a checker bug must not crash the run
            ok, detail = False, f"checker error: {type(e).__name__}: {e}"
        detail = " ".join(str(detail).split())
        all_ok &= bool(ok)
        print(f"C{n} {'PASS' if ok else 'FAIL'} {detail}", flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        print(selftest())
        sys.exit(0)
    sys.exit(main())
