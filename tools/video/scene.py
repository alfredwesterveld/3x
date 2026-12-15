"""3X explainer, v2 animation (Manim CE, one MovingCameraScene).

Every motion is a pure function of the clock t and is conformed to the word
timings in $WORDS_JSON (cue lookup by (line, word, nth); no hardcoded seconds).
Length = words.duration + 4.0 s end hold. Also writes work/video-build/sfx_cues.json.

Render:
  WORDS_JSON=work/video-build/words.json uv run --python 3.12 --with manim \
    manim -qh --fps 30 -r 1280,720 --disable_caching \
    --media_dir work/video-build/manim -o threex_silent tools/video/scene.py ThreeX
"""
import json
import math
import os
from pathlib import Path

import numpy as np
from manim.constants import CapStyleType, LineJointType
from manim import (
    Circle, DashedVMobject, Group, Line, MarkupText, MovingCameraScene, Mobject,
    RoundedRectangle, Text, VGroup, VMobject, config, interpolate_color, ManimColor,
)

ROOT = Path(__file__).resolve().parents[2]

BG, INK, MUTED, GREY = "#fbfaf7", "#1d1c1a", "#5f5c55", "#b9b4aa"
EXP, EXP_S = "#2f7d6d", "#e3f1ed"
EXN, EXN_S = "#c0692b", "#f8e9dd"
EXT, EXT_S, EXT_S2 = "#3d5a99", "#e3e9f6", "#d2dcf1"
FONT = "Avenir Next"
FW = 14.0 + 2.0 / 9.0          # manim default frame width at 16:9
PX = 1280.0                     # output pixel width
UP = np.array([0.0, 1.0, 0.0])
RIGHT_ = np.array([1.0, 0.0, 0.0])
config.background_color = BG


# ---------------------------------------------------------------- easing
def clamp01(x):
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def prog(t, t0, d):
    return clamp01((t - t0) / d) if d > 0 else float(t >= t0)


def smooth(u):
    u = clamp01(u)
    return u * u * u * (u * (6 * u - 15) + 10)


def out3(u):
    u = clamp01(u)
    return 1 - (1 - u) ** 3


def in_p(u, p=2.0):
    return clamp01(u) ** p


def out_back(u, s=1.9):
    u = clamp01(u)
    c3 = s + 1
    return 1 + c3 * (u - 1) ** 3 + s * (u - 1) ** 2


def bump(u):
    return math.sin(math.pi * u) if 0 < u < 1 else 0.0


def lerp(a, b, u):
    return a + (b - a) * u


def lerpcam(a, b, u):
    """camera state (x, y, width): centre linear, width geometric (reads as a true zoom)."""
    return np.array([lerp(a[0], b[0], u), lerp(a[1], b[1], u),
                     math.exp(lerp(math.log(a[2]), math.log(b[2]), u))])


def squash(t, t_hit, dur=0.14, amt=0.16):
    """(sx, sy) impact squash: wide along tangent, short along normal. ~4 frames."""
    k = bump(prog(t, t_hit, dur))
    return 1 + amt * k, 1 - amt * k


def col(a, b, u):
    return interpolate_color(ManimColor(a), ManimColor(b), clamp01(u))


def fadec(c, a):
    """colour faded toward the paper (opaque, so overlaps never blotch)."""
    return col(BG, c, a)


def sw(px, ppu):
    """manim stroke width giving `px` screen pixels at `ppu` pixels per unit."""
    return px / (0.01 * ppu)


# ---------------------------------------------------------------- cues
class Cues:
    def __init__(self, path):
        d = json.load(open(path))
        self.dur = float(d["duration"])
        self.words = d["words"]

    def w(self, line, word, nth=0):
        m = [x for x in self.words if x["line"] == line and x["w"] == word]
        if len(m) <= nth:
            raise KeyError((line, word, nth))
        return m[nth]

    def at(self, line, word, nth=0):
        return float(self.w(line, word, nth)["start"])

    def end(self, line, word, nth=0):
        return float(self.w(line, word, nth)["end"])

    def line_start(self, line):
        return min(float(x["start"]) for x in self.words if x["line"] == line)

    def line_end(self, line):
        return max(float(x["end"]) for x in self.words if x["line"] == line)


# ---------------------------------------------------------------- curve
K = 0.014


def sv(x, y):
    return np.array([(x - 415) * K, (282 - y) * K - 1.3, 0.0])


SEGS = [((60, 282), (180, 280), (240, 276), (290, 250)),
        ((290, 250), (340, 224), (430, 90), (520, 62)),
        ((520, 62), (600, 40), (700, 44), (770, 42))]


class Curve:
    def __init__(self, n=700):
        pts, seg_id = [], []
        for i, (a, b, c, d) in enumerate(SEGS):
            A, B, C, D = (sv(*p) for p in (a, b, c, d))
            us = np.linspace(0, 1, n)[: -1 if i < 2 else None]
            for u in us:
                pts.append((1 - u) ** 3 * A + 3 * (1 - u) ** 2 * u * B + 3 * (1 - u) * u * u * C + u ** 3 * D)
                seg_id.append(i)
        self.pts = np.array(pts)
        dl = np.linalg.norm(np.diff(self.pts, axis=0), axis=1)
        cum = np.concatenate([[0], np.cumsum(dl)])
        self.L = cum[-1]
        self.S = cum / self.L
        sid = np.array(seg_id)
        self.sb = [0.0, self.S[np.argmax(sid == 1)], self.S[np.argmax(sid == 2)], 1.0]
        tan = np.gradient(self.pts, axis=0)
        tan /= np.linalg.norm(tan, axis=1)[:, None]
        self.tan = tan
        self.nrm = np.stack([-tan[:, 1], tan[:, 0], 0 * tan[:, 0]], axis=1)

    def _i(self, arr, s):
        s = min(1.0, max(0.0, s))
        out = np.empty(3)
        for k in range(3):
            out[k] = np.interp(s, self.S, arr[:, k])
        return out

    def P(self, s):
        if s > 1:   # straight continuation (plateau extension)
            return self._i(self.pts, 1) + np.array([1, 0, 0]) * (s - 1) * self.L
        return self._i(self.pts, s)

    def N(self, s):
        n = self._i(self.nrm, s)
        return n / np.linalg.norm(n)

    def T(self, s):
        t = self._i(self.tan, s)
        return t / np.linalg.norm(t)

    def g(self, seg, u):
        return self.sb[seg] + u * (self.sb[seg + 1] - self.sb[seg])

    def seg_len(self, seg):
        return (self.sb[seg + 1] - self.sb[seg]) * self.L


# ---------------------------------------------------------------- puppets
class DotP:
    def __init__(self, color):
        self.m = Circle(radius=1, num_components=17).set_fill(color, 1).set_stroke(width=0)
        self.base = self.m.points.copy()

    def draw(self, c, n, r, sx=1.0, sy=1.0, lift=None, color=None, op=1.0, scale=1.0):
        p = self.base.copy()
        p[:, 0] *= r * sx * scale
        p[:, 1] *= r * sy * scale
        a = math.atan2(n[1], n[0]) - math.pi / 2
        ca, sa = math.cos(a), math.sin(a)
        x, y = p[:, 0].copy(), p[:, 1].copy()
        p[:, 0], p[:, 1] = x * ca - y * sa, x * sa + y * ca
        ctr = c + n * r * sy * scale
        if lift is not None:
            ctr = ctr + lift
        p += ctr
        self.m.points = p
        self.m.set_fill(color, opacity=op) if color else self.m.set_fill(opacity=op)
        return ctr


class Puppet:
    """Any mobject with fixed topology; base points stored centred at origin."""

    def __init__(self, mob, center=True):
        if center:
            mob.move_to(np.zeros(3))
        self.m = mob
        self.fam = [x for x in mob.family_members_with_points()]
        self.base = [x.points.copy() for x in self.fam]

    def draw(self, pos, scale=1.0, op=1.0, rot=0.0, sx=1.0, sy=1.0, pivot=None, fill=True, stroke=False):
        ca, sa = math.cos(rot), math.sin(rot)
        pv = np.zeros(3) if pivot is None else pivot
        for x, b in zip(self.fam, self.base):
            p = b - pv
            p = p * scale
            p[:, 0] *= sx
            p[:, 1] *= sy
            if rot:
                xx, yy = p[:, 0].copy(), p[:, 1].copy()
                p[:, 0], p[:, 1] = xx * ca - yy * sa, xx * sa + yy * ca
            x.points = p + pv + pos
        if fill:
            self.m.set_fill(opacity=op)
        if stroke:
            self.m.set_stroke(opacity=op)


def poly(vm, pts):
    if len(pts) < 2:
        pts = [pts[0], pts[0] + np.array([1e-4, 0, 0])] if len(pts) else [np.zeros(3), np.array([1e-4, 0, 0])]
    vm.set_points_as_corners(np.asarray(pts))


# ---------------------------------------------------------------- text
_EM = {}


def em_of(weight="NORMAL"):
    if weight not in _EM:
        h = Text("H", font=FONT, font_size=100, weight=weight).height
        _EM[weight] = h / 0.708        # Avenir Next cap height ~0.708 em
    return _EM[weight]


def txt(s, px, ppu, color=INK, weight="MEDIUM"):
    t = Text(s, font=FONT, font_size=100, weight=weight, color=color)
    t.scale((px / ppu) / em_of(weight))
    return t


def mtxt(markup, px, ppu, color=INK):
    t = MarkupText(markup, font=FONT, font_size=100, color=color)
    t.scale((px / ppu) / em_of("NORMAL"))
    return t


# ================================================================ scene
class ThreeX(MovingCameraScene):
    END_HOLD = 5.0

    def construct(self):
        path = os.environ.get("WORDS_JSON", str(ROOT / "work/video-build/words.json"))
        if not os.path.isabs(path):
            path = str(ROOT / path)
        C = Cues(path)
        self.C = C
        self.T = C.dur + self.END_HOLD
        self.cv = Curve()
        self.setup_times()
        self.build()
        self.write_sfx()
        self.clock = 0.0
        self.root.add_updater(self._tick)
        self.add(self.root)
        self.render_at(0.0)
        self.wait(self.T)

    def _tick(self, m, dt):
        self.clock += dt
        self.render_at(self.clock)

    # ------------------------------------------------------------ timing
    def setup_times(self):
        C, cv = self.C, self.cv
        a = C.at
        A = 0.10                                   # anticipation lead
        self.A = A
        self.t_fast, self.t_care = a(0, "fast"), a(0, "careful")
        self.t_argue, self.t_annoy = a(1, "argue"), a(1, "annoyingly")
        self.t_both, self.t_right = a(1, "both"), a(1, "right")
        self.t_product = a(2, "product")
        self.t_phase = [a(2, "explore"), a(2, "expand"), a(2, "extract")]
        self.t_at = a(3, "at")
        self.t_anything = a(3, "anything")
        self.t_make, self.t_lots = a(3, "make"), a(3, "lots")
        self.t_cheap = a(3, "cheap")
        self.t_fail, self.t_fine_end = a(4, "fail"), C.end(4, "fine")
        self.t_one, self.t_off = a(5, "one"), a(5, "off")
        self.t_break = a(6, "breaking")
        self.t_bottleneck = a(7, "bottleneck")
        self.t_nobody = a(3, "nobody")
        self.t_tags = [a(6, "servers"), a(6, "support"), a(6, "process")]
        self.t_forget, self.t_pretty = a(7, "forget"), a(7, "pretty")
        self.t_fast2, self.t_growth = a(7, "fast"), a(7, "growth")
        self.t_event, self.t_levels = a(8, "eventually"), a(8, "levels")
        self.t_careful9, self.t_small9, self.t_years = a(9, "careful"), a(9, "small"), a(9, "years")
        self.t_l9_end = C.line_end(9)
        self.t_so = a(10, "so")
        self.t_careful10, self.t_fast10 = a(10, "careful"), a(10, "fast")
        self.t_here, self.t_there = a(10, "here"), a(10, "there")
        self.t_argues11, self.t_ask, self.t_first = a(11, "argues"), a(11, "ask"), a(11, "first")
        self.t_next = a(11, "next")
        self.t_run = a(9, "run")
        self.t_l11 = [a(11, "which"), a(11, "phase"), a(11, "are"), a(11, "we"), a(11, "in")]
        self.t_endcard = self.T - 2.55            # URL card on screen ~2.55 s; full question holds ~2.5 s before it

        # shot-1 geometry: the arguers stand on the (nearly flat) start of the curve
        xs = cv.pts[:, 0]
        self.s_at_x = lambda x: float(np.interp(x, xs, cv.S))
        self.s_win1 = self.s_at_x(-2.55)
        self.s_f0, self.s_c0 = self.s_at_x(-4.50), self.s_at_x(-3.02)
        self.s_fastdot = cv.g(0, 0.04)
        self.s_care = cv.g(2, 0.975)             # where the hero's glide ends = careful dot in the callback

        # bets: (start u, landing u, height); index 0 is the lone first bet, last is the survivor.
        # clustered, short and overlapping hops, one long shot; nothing like a conveyor.
        spec = [(0.42, 0.47, 0.45), (0.14, 0.20, 0.30), (0.24, 0.165, 0.55), (0.20, 0.27, 0.22),
                (0.58, 0.625, 0.85), (0.66, 0.575, 0.35), (0.52, 0.545, 0.26), (0.31, 0.37, 1.00),
                (0.74, 0.885, 0.70)]
        lags = [0, 0.05, 0.16, 0.20, 0.33, 0.38, 0.47, 0.62]
        bets = []
        for i, (u0, u1, H) in enumerate(spec):
            th = self.t_make - A if i == 0 else self.t_lots - A + lags[i - 1]
            ta = self.t_at - A + 0.35 if i == 0 else th - 0.22
            bets.append(dict(u0=u0, u1=u1, H=H, t_hop=th, t_app=ta, dur=0.34 + 0.32 * math.sqrt(H),
                             surv=(i == len(spec) - 1), t_fail=self.t_fail - A + 0.045 * i))
        self.bets = bets
        self.surv = bets[-1]
        self.s_surv = cv.g(0, self.surv["u1"])

        # hero + the expand gauntlet: gates on servers / support / process, a 4th on "bottleneck"
        self.r_bet, self.r_hero = 0.085, 0.11
        self.g_u = [0.30, 0.42, 0.52, 0.78]
        self.g_thick = [12, 12, 13, 16]
        self.g_len = [0.46, 0.46, 0.50, 0.60]
        self.s_g = [cv.g(1, u) for u in self.g_u]
        ppu_g = PX / 6.3
        self.stops = [sg - (self.r_hero + th / 2 / ppu_g + 0.01) / cv.L for sg, th in zip(self.s_g, self.g_thick)]
        tg = self.t_tags
        self.t_hit = [tg[0], tg[1], tg[2] + 0.15, self.t_bottleneck]
        self.t_open = [tg[0] + 0.40, tg[1] + 0.20, tg[2] + 0.62, self.t_fast2 - 0.02]
        self.t_crest = self.t_growth
        self.t_glide_end = self.t_l9_end
        # plateau glide keyframes (s, velocity in s/sec); bars rise in the hero's wake
        Lx = cv.seg_len(2)
        self.bar_px = [14, 21, 29, 38, 48, 59, 70, 82]
        self.bar_gap = 0.08
        t_b0 = self.t_small9 - 0.05
        t_b1 = t_b0 + 7 * 0.19
        v_bar = 7 * self.bar_gap / (t_b1 - t_b0)
        t_over = min(self.t_crest - 0.4, self.t_open[3] + 0.8)      # rockets over the crest well before "growth"
        # after the crest: a calm glide that never drops below ~0.3 units/s (~60 px/s on screen)
        d1 = 0.55
        d0 = d1 + 0.35 * (t_b0 - (t_over + 1.2))
        self.v_end = 0.10
        self.tau_end = 0.35
        s_end = self.s_care - self.v_end * self.tau_end / cv.L
        self.glide_keys = [
            (self.t_open[3], self.stops[3], 2.6 / cv.L),
            (t_over, cv.sb[2], 0.9 / cv.L),
            (t_over + 1.2, cv.sb[2] + d1 / cv.L, 0.32 / cv.L),
            (t_b0, cv.sb[2] + d0 / cv.L, v_bar / cv.L),
            (t_b1, cv.sb[2] + (d0 + 7 * self.bar_gap) / cv.L, v_bar / cv.L),
            (self.t_glide_end, s_end, self.v_end / cv.L),
        ]
        self.s_bar = [cv.sb[2] + (d0 + k * self.bar_gap) / cv.L for k in range(8)]
        lag_s = self.r_hero * 1.3 / cv.L
        self.t_bars = [self.time_at_s(sb + lag_s) for sb in self.s_bar]
        self.s_levels = self.hero_s(self.t_levels - A)

    def time_at_s(self, s_target):
        lo, hi = self.t_open[3], self.t_glide_end
        for _ in range(50):
            mid = (lo + hi) / 2
            if self.hero_s(mid) < s_target:
                lo = mid
            else:
                hi = mid
        return hi

    # ------------------------------------------------------------ sfx
    def write_sfx(self):
        cues = [dict(t=self.t_fast - 0.05, kind="whoosh-soft"), dict(t=self.t_care, kind="thud")]
        for p in self.t_phase:
            cues.append(dict(t=p, kind="click"))
        for b in self.bets:
            cues.append(dict(t=b["t_hop"], kind="pop"))
        cues.append(dict(t=self.t_off - 0.05, kind="whoosh-soft"))
        for th in self.t_hit:
            cues.append(dict(t=th, kind="thud"))
        for to in self.t_open:
            cues.append(dict(t=to, kind="snap"))
        for k, tb in enumerate(self.t_bars):
            cues.append(dict(t=tb + 0.05, kind="tick", pitch=k))
        cues.append(dict(t=self.t_here, kind="chime"))
        cues.append(dict(t=self.t_there, kind="chime"))
        cues.append(dict(t=self.t_l11[-1], kind="chime", pitch=4))
        cues.append(dict(t=self.t_endcard + 0.1, kind="chime", pitch=2, gain=0.6))
        out = []
        for c in sorted(cues, key=lambda c: c["t"]):
            c = dict(c)
            c["t"] = round(c["t"], 3)
            out.append(c)
        path = ROOT / "work/video-build/sfx_cues.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out, indent=1))

    # ------------------------------------------------------------ build
    def build(self):
        cv = self.cv
        L = []
        ppu_full = PX / FW
        # area fades under each phase segment (vertical strips with a top->paper gradient)
        self.strips = []
        for i in range(3):
            n = 26 if i < 2 else 34
            row = []
            for _ in range(n):
                v = VMobject().set_stroke(width=0)
                v.set_sheen_direction(np.array([0, -1, 0]))
                row.append(v)
                L.append(v)
            self.strips.append(row)
        # curve
        rnd = dict(joint_type=LineJointType.ROUND, cap_style=CapStyleType.ROUND)
        self.grey = VMobject(**rnd).set_stroke(GREY, 5).set_fill(opacity=0)
        self.segcol = [VMobject(**rnd).set_stroke(c, 5).set_fill(opacity=0) for c in (EXP, EXN, EXT)]
        self.ext_line = VMobject(**rnd).set_stroke(EXT, 5).set_fill(opacity=0)
        L += [self.grey, *self.segcol, self.ext_line]
        # staircase fill + bars
        self.stair = VMobject().set_stroke(width=0).set_fill(EXT_S, 1)
        L.append(self.stair)
        self.bars = [Line(np.zeros(3), UP, cap_style=CapStyleType.ROUND).set_stroke(EXT, 7) for _ in range(8)]
        L += self.bars
        # bet traces
        for b in self.bets:
            s0, s1 = cv.g(0, b["u0"]), cv.g(0, b["u1"])
            c0 = cv.P(s0) + cv.N(s0) * self.r_bet
            c1 = cv.P(s1) + cv.N(s1) * self.r_bet
            b["c0"], b["c1"] = c0, c1
            us = np.linspace(0, 1, 70)
            pts = [lerp(c0, c1, u) + UP * b["H"] * 4 * u * (1 - u) for u in us]
            d = DashedVMobject(VMobject().set_points_as_corners(pts), num_dashes=20, dashed_ratio=0.5)
            d.set_stroke(EXP, 3.5).set_fill(opacity=0)
            b["trace"] = d
            b["trace_base"] = [x.points.copy() for x in d.submobjects]
            b["dot"] = DotP(EXP)
            b["shadow"] = DotP(INK)
            L.append(d)
        # trail
        self.trail_o = VMobject(**rnd).set_stroke(EXN, 9).set_fill(opacity=0)
        self.trail_b = VMobject(**rnd).set_stroke(EXT, 7).set_fill(opacity=0)
        L += [self.trail_o, self.trail_b]
        # gates
        self.gates = [[Line(np.zeros(3), RIGHT_, cap_style=CapStyleType.ROUND).set_stroke(INK, 12) for _ in range(2)]
                      for _ in range(4)]
        for g in self.gates:
            L += g
        # strain ticks
        self.strain = [Line(np.zeros(3), RIGHT_, cap_style=CapStyleType.ROUND).set_stroke(EXN, 4) for _ in range(3)]
        L += self.strain
        # badges (pill + bold word)
        ppu_g = PX / 6.3
        self.badges = []
        for word in ("servers", "support", "process"):
            t = txt(word, 27, ppu_g, INK, "SEMIBOLD")
            pill = RoundedRectangle(width=t.width + 30 / ppu_g, height=t.height + 22 / ppu_g,
                                    corner_radius=(t.height + 22 / ppu_g) / 2)
            pill.set_fill("#ffffff", 1).set_stroke(EXN, 2.5)
            grp = VGroup(pill, t)
            bp = Puppet(grp)
            bp.h = pill.height
            bp.stem = Line(np.zeros(3), RIGHT_, cap_style=CapStyleType.ROUND).set_stroke(EXN, 2.5)
            self.badges.append(bp)
            L += [bp.stem, grp]
        # shadows + dots
        self.sh_fast, self.sh_care = DotP(INK), DotP(INK)
        L += [b["shadow"].m for b in self.bets] + [self.sh_fast.m, self.sh_care.m]
        L += [b["dot"].m for b in self.bets]
        self.d_fast, self.d_care = DotP(EXP), DotP(EXT)
        L += [self.d_fast.m, self.d_care.m]
        # speed dashes + clash sparks
        self.dashes = [Line(np.zeros(3), RIGHT_, cap_style=CapStyleType.ROUND).set_stroke(EXP, 4) for _ in range(3)]
        self.sparks = [Line(np.zeros(3), RIGHT_, cap_style=CapStyleType.ROUND).set_stroke(MUTED, 4) for _ in range(3)]
        L += self.dashes + self.sparks
        # labels
        ppu0 = PX / FW * 2.6
        self.lab_fast = Puppet(txt("move fast", 54, ppu0, EXP, "SEMIBOLD"))
        self.lab_care = Puppet(txt("be careful", 54, ppu0, EXT, "SEMIBOLD"))
        self.lab_fast10 = Puppet(txt("fast", 30, ppu_full, EXP, "BOLD"))
        self.lab_care10 = Puppet(txt("careful", 30, ppu_full, EXT, "BOLD"))
        self.phase_lab = [Puppet(txt(w, 26, ppu_full, c, "SEMIBOLD"))
                          for w, c in (("explore", EXP), ("expand", EXN), ("extract", EXT))]
        # phase names sit below their stretch of curve (inside its wash), clear of fast / careful
        self.phase_lab_pos = [np.array([-3.45, -1.58, 0]), np.array([0.85, -0.25, 0]), np.array([2.75, 1.55, 0])]
        L += [self.lab_fast.m, self.lab_care.m, self.lab_fast10.m, self.lab_care10.m] + [p.m for p in self.phase_lab]
        # rings
        self.rings = {k: Circle(radius=1, num_components=25).set_stroke(INK, 3).set_fill(opacity=0)
                      for k in ("plant", "both_f", "both_c", "search", "search2", "launch", "here1", "here2", "there1", "there2")}
        self.ring_base = {k: r.points.copy() for k, r in self.rings.items()}
        L += list(self.rings.values())

        # ---- HUD
        ppu = ppu_full
        hdr = mtxt(f'<span fgcolor="{INK}" weight="bold">3X</span><span fgcolor="{MUTED}"> · </span>'
                   f'<span fgcolor="{EXP}">explore</span>  <span fgcolor="{EXN}">expand</span>  '
                   f'<span fgcolor="{EXT}">extract</span>', 22, ppu)
        hdr.move_to(np.array([-FW / 2 + 40 / ppu + hdr.width / 2, 4 - 38 / ppu, 0]))
        glyph_groups = [(0, 2), (2, 3), (3, 10), (10, 16), (16, 23)]
        self.hdr = []
        for a_, b_ in glyph_groups:
            g = VGroup(*hdr[a_:b_])
            c = g.get_center()
            p = Puppet(g)
            p.c = c
            self.hdr.append(p)
        un = txt("unofficial explainer", 18, ppu, MUTED, "MEDIUM")
        self.un = Puppet(un)
        self.un_pos = np.array([FW / 2 - 40 / ppu - un.width / 2, 4 - 38 / ppu, 0])
        L += [hdr, un]
        # closing question, 88 px
        l1 = txt("which phase", 88, ppu, INK, "MEDIUM")
        l2 = MarkupText('are <span weight="bold">we</span> in?', font=FONT, font_size=100, color=INK)
        l2.scale((88 / ppu) / em_of("NORMAL"))
        l1.move_to(np.array([0, (360 - 215) / ppu, 0]))
        l2.move_to(np.array([0, (360 - 322) / ppu, 0]))
        groups = [VGroup(*l1[0:5]), VGroup(*l1[5:10]), VGroup(*l2[0:3]), VGroup(*l2[3:5]), VGroup(*l2[5:8])]
        self.qwords = []
        for g in groups:
            c = g.get_center()
            p = Puppet(g)
            p.c = c
            self.qwords.append(p)
        L += [l1, l2]
        # end card
        url = txt("alfredwesterveld.github.io/3x", 40, ppu, INK, "SEMIBOLD")
        url.move_to(np.array([0, (360 - 290) / ppu, 0]))
        self.url_c = url.get_center()
        self.url_w = url.width
        self.uline_y = url.get_bottom()[1] - 0.12
        self.url = Puppet(url)
        self.uline = Line(np.zeros(3), RIGHT_, cap_style=CapStyleType.ROUND).set_stroke(EXT, 4)
        sub = txt("unofficial explainer of Kent Beck's 3X", 22, ppu, MUTED, "MEDIUM")
        sub.move_to(np.array([0, (360 - 362) / ppu, 0]))
        self.sub_c = sub.get_center()
        self.sub = Puppet(sub)
        L += [url, self.uline, sub]
        self.root = Group(*L)

    # ------------------------------------------------------------ camera
    def C0(self):
        ppu = PX / (FW / 2.6)
        base = self.cv.P(self.s_at_x(-3.76))[1]
        return np.array([-3.76, base + (390 - 360) / ppu, FW / 2.6])

    CFULL = np.array([0.0, 0.0, FW])
    CEXP = np.array([-3.36, -0.86, 5.5])
    CPLAT = np.array([3.30, 1.76, 6.4])

    def track(self, t):
        acc = np.zeros(3)
        for w, lag in zip([0.15, 0.25, 0.3, 0.2, 0.1], [0.08, 0.16, 0.24, 0.32, 0.40]):
            acc += w * self.cv.P(self.hero_s(t - lag))
        wdt = 6.3
        wdt = lerp(wdt, 5.8, smooth(prog(t, self.t_hit[3] - 0.4, 0.5)))
        wdt = lerp(wdt, 7.2, smooth(prog(t, self.t_open[3], 1.2)))
        return np.array([acc[0] + 0.30, acc[1] - 0.22, wdt])

    def cam(self, t):
        A = self.A
        st = self.C0()
        st = lerpcam(st, st * np.array([1, 1, 0.88]) + np.array([0.05, 0, 0]), smooth(prog(t, 0.3, self.t_annoy)))
        st = lerpcam(st, self.CFULL, smooth(prog(t, self.t_product - A, 2.6)))
        st = lerpcam(st, self.CEXP, smooth(prog(t, self.t_at - A, 1.8)))
        if t > self.t_off - 0.4:
            st = lerpcam(st, self.track(t), smooth(prog(t, self.t_off - 0.4, 1.0)))
        if t > self.t_open[3] + 0.3:     # camera stops early; the hero travels across the frame
            st = lerpcam(st, self.CPLAT, smooth(prog(t, self.t_open[3] + 0.3, 1.25)))
        if t > self.t_next - A:          # gentle push-in for the line-11 re-argue
            st = lerpcam(st, np.array([0.0, 0.25, FW * 0.92]), smooth(prog(t, self.t_next - A, 1.0)))
        if t > self.t_so - A:
            st = lerpcam(st, self.CFULL, smooth(prog(t, self.t_so - A, 2.3)))
        # impact shakes on each gate slam (heavier on the bottleneck)
        for k, th in enumerate(self.t_hit):
            u = (t - th) / 0.35
            if 0 <= u <= 1:
                amp = (6.0 if k == 3 else 4.0) / (PX / st[2]) * (1 - u) ** 2
                st = st + np.array([amp * math.sin(u * 41 + k), amp * math.cos(u * 33 + k), 0])
        return st

    # ------------------------------------------------------------ hero path
    def strain_pushes(self):
        tp, out = self.t_hit[3] + 0.3, []
        while tp < self.t_open[3] - 0.25:
            out.append(tp)
            tp += 0.42
        return out

    def hero_s(self, t):
        A, cv, st, th, to = self.A, self.cv, self.stops, self.t_hit, self.t_open
        t0 = self.t_off - A
        if t < t0:
            return self.s_surv
        if t < th[0]:
            return lerp(self.s_surv, st[0], in_p(prog(t, t0, th[0] - t0), 1.25))
        if t < to[0]:
            return st[0]
        if t < th[1]:
            return lerp(st[0], st[1], in_p(prog(t, to[0], th[1] - to[0]), 1.3))
        if t < to[1]:
            return st[1]
        if t < th[2]:
            return lerp(st[1], st[2], in_p(prog(t, to[1], th[2] - to[1]), 1.2))
        if t < to[2]:
            return st[2]
        if t < th[3]:
            return lerp(st[2], st[3], in_p(prog(t, to[2], th[3] - to[2]), 1.15))
        if t < to[3]:
            k = sum(bump(prog(t, tp, 0.22)) for tp in self.strain_pushes())
            return st[3] + 0.010 / cv.L * k
        keys = self.glide_keys
        if t >= keys[-1][0]:      # coast to rest just after "years"
            return keys[-1][1] + self.v_end * self.tau_end / cv.L * (1 - math.exp(-(t - keys[-1][0]) / self.tau_end))
        for (ta, sa, va), (tb, sb_, vb) in zip(keys[:-1], keys[1:]):
            if t < tb:
                h = tb - ta
                u = (t - ta) / h
                h00, h10 = 2 * u ** 3 - 3 * u ** 2 + 1, u ** 3 - 2 * u ** 2 + u
                h01, h11 = -2 * u ** 3 + 3 * u ** 2, u ** 3 - u ** 2
                return h00 * sa + h10 * h * va + h01 * sb_ + h11 * h * vb
        return keys[-1][1]

    def pt(self, s, t=None):
        cv = self.cv
        return cv.P(s), (cv.N(s) if s <= 1 else UP)

    # ------------------------------------------------------------ render
    def render_at(self, t):
        cv, A = self.cv, self.A
        cam = self.cam(t)
        fr = self.camera.frame
        fr.set_width(cam[2])
        fr.move_to(np.array([cam[0], cam[1], 0]))
        ppu = PX / cam[2]
        zoom = FW / cam[2]
        self.ppu, self.zoom, self.camst = ppu, zoom, cam
        # the curve world fades out while the question comes in (no blank beat)
        f0 = self.t_first - 0.05
        dl = 1 - smooth(prog(t, f0, self.t_l11[0] + 0.1 - f0))
        df = dl
        self.dl, self.df = dl, df
        s_now = self.hero_s(t)
        launched = t >= self.t_off - A
        self.s_now = s_now
        for r_ in self.rings.values():          # pooled one-shot marks: hidden unless drawn this frame
            r_.set_stroke(opacity=0)
        for ln in self.strain:
            ln.set_stroke(opacity=0)

        # ---- curve: grey window (shots 1-2) then phase colours
        win = smooth(prog(t, self.t_product - A + 0.1, 2.3))
        sb_ = lerp(self.s_win1, 1.0, win)
        grey_on = 1 - smooth(prog(t, self.t_phase[2] + 0.1, 0.3))
        if grey_on > 0:
            ss = np.linspace(0.0, sb_, int(60 + 500 * sb_))
            poly(self.grey, [cv.P(s) for s in ss])
            self.grey.set_stroke(fadec(GREY, dl * grey_on), sw(5, ppu), opacity=1)
        else:
            self.grey.set_stroke(opacity=0)
        hard = (EXP, EXN, EXT)
        for i in range(3):
            tc = self.t_phase[i] - A
            r = out3(prog(t, tc - 0.02, 0.24))
            seg = self.segcol[i]
            s0, s1 = cv.sb[i], lerp(cv.sb[i], cv.sb[i + 1], r)
            if launched:
                if i == 0:
                    s1 = min(s1, self.s_surv)
                else:
                    s0 = max(s0, s_now)
            if r > 0 and s1 > s0 + 1e-4:
                poly(seg, [cv.P(s) for s in np.linspace(s0, s1, 160)])
                w = 5 + (2 * smooth(prog(t, self.t_careful9 - A, 0.6)) if i == 2 else 0)
                seg.set_stroke(fadec(hard[i], dl), sw(w, ppu), opacity=1)
            else:
                seg.set_stroke(opacity=0)
        # plateau runs on to the open right edge on "years"
        e = smooth(prog(t, self.t_run - 1.9, 1.8))
        if e > 0:
            ext_len = (8.0 - sv(770, 0)[0]) / cv.L
            poly(self.ext_line, [cv.P(s) for s in np.linspace(1.0, 1.0 + ext_len * e, 30)])
            self.ext_line.set_stroke(fadec(EXT, dl), sw(7, ppu), opacity=1)
        else:
            self.ext_line.set_stroke(opacity=0)
        self.ext_e = e

        self.draw_bands(t, cam, ppu, df)
        self.draw_bars(t, ppu, dl)
        self.draw_arguers(t, ppu, zoom, dl)
        self.draw_bets(t, ppu, dl)
        self.draw_trail(t, ppu, dl)
        self.draw_gates(t, ppu, dl)
        self.draw_badges(t, dl)
        self.draw_phase_labels(t, dl)
        self.draw_hud(t, cam)

    # ------------------------------------------------------------ bands (area fades)
    def draw_bands(self, t, cam, ppu, df):
        cv, A = self.cv, self.A
        soft = (EXP_S, EXN_S, EXT_S)
        floor = cam[1] + (360 - 512) / ppu          # nothing below ~512 px on screen
        top_clamp = cam[1] + (360 - 78) / ppu        # never behind the header row
        depth = 200 / ppu
        for i, row in enumerate(self.strips):
            u = smooth(prog(t, self.t_phase[i] - A, 0.5))
            a = u * df
            if a <= 0.003:
                for v in row:
                    v.set_fill(opacity=0)
                continue
            s0, s1 = cv.sb[i], cv.sb[i + 1]
            if i == 2 and self.ext_e > 0:
                s1 = 1.0 + (8.0 - sv(770, 0)[0]) / cv.L * self.ext_e
            n = len(row)
            edges = np.linspace(s0, s1, n + 1)
            x_end = cv.P(s1)[0]
            for j, v in enumerate(row):
                sa, sb_ = edges[j], edges[j + 1] + (edges[1] - edges[0]) * 0.15
                tops = [cv.P(s) for s in np.linspace(sa, min(sb_, s1 + 0.0001) if i < 2 else sb_, 4)]
                tops = [np.array([p[0], min(p[1], top_clamp), 0]) for p in tops]
                ytop = max(p[1] for p in tops)
                ybot = max(floor, min(p[1] for p in tops) - depth)
                if ytop - ybot < 0.01:
                    v.set_fill(opacity=0)
                    continue
                cbot = BG
                pts = tops + [np.array([tops[-1][0], ybot, 0]), np.array([tops[0][0], ybot, 0]), tops[0]]
                v.set_points_as_corners(pts)
                # soften near the header row and at the open right end of the plateau
                top_px = 360 - (ytop - cam[1]) * ppu
                k = clamp01((top_px - 78) / 110)
                if i == 2:
                    k *= clamp01((x_end - tops[0][0]) / (0.9 if self.ext_e <= 0 else 1.6))
                ctop = fadec(soft[i], a * smooth(k))
                v.set_fill([ctop, cbot], opacity=1)
                v.set_sheen_direction(np.array([0, -1, 0]))

    # ------------------------------------------------------------ compounding bars
    def draw_bars(self, t, ppu, dl):
        cv = self.cv
        ppu_p = PX / self.CPLAT[2]
        hs = []
        for k, (bar, tb) in enumerate(zip(self.bars, self.t_bars)):
            u = prog(t, tb, 0.22)
            p = cv.P(self.s_bar[k])
            h = self.bar_px[k] / ppu_p * out_back(u, 2.2)
            hs.append((p, h, u))
            if u <= 0:
                bar.set_stroke(opacity=0)
                continue
            base = p + UP * (3.5 / ppu_p)
            bar.put_start_and_end_on(base, base + UP * max(h, 1e-3))
            bar.set_stroke(fadec(EXT, dl * 0.92), sw(7, ppu), opacity=1)
        # staircase under the bar tops
        if hs[0][2] > 0:
            half = (cv.P(self.s_bar[1])[0] - cv.P(self.s_bar[0])[0]) / 2
            pts = []
            y0 = hs[0][0][1]
            for p, h, u in hs:
                if u <= 0:
                    break
                pts += [np.array([p[0] - half, y0 + h, 0]), np.array([p[0] + half, y0 + h, 0])]
            pts = [np.array([pts[0][0], y0, 0])] + pts + [np.array([pts[-1][0], y0, 0])]
            pts.append(pts[0])
            self.stair.set_points_as_corners(pts)
            self.stair.set_fill(fadec("#c9d4ee", dl * 0.9), opacity=1)
        else:
            self.stair.set_fill(opacity=0)

    # ------------------------------------------------------------ arguers
    def arguer_r(self, zoom):
        rpx = lerp(18, 36, clamp01((zoom - 1) / 1.6))
        return rpx / (PX / FW * zoom)

    def ring(self, key, ctr, r0, r1, u, color, ppu, op=0.9, width=3.0, decay=1.4):
        ring = self.rings[key]
        if u <= 0 or u >= 1:
            ring.set_stroke(opacity=0)
            return
        rad = lerp(r0, r1, out3(u))
        ring.points = self.ring_base[key] * rad + ctr
        ring.set_stroke(color, sw(width, ppu), opacity=op * (1 - u) ** decay)

    def shadow(self, dot, contact, n, r, air, op):
        w = 1.35 * r * (1 - 0.45 * clamp01(air))
        dot.draw(contact - n * 0.08 * r, n, 1.0, sx=w, sy=0.14 * r, color=INK,
                 op=0.13 * op * (1 - 0.6 * clamp01(air)))

    def clash_track(self, t, t_start, t_stop, D, period=0.55, push=0.08, lean=0.16, stretch=0.25):
        """alternating surges toward each other along the curve.
        per dot: [ds (toward the other), lift, sx, sy, lean]; plus the meet times."""
        out = [[0.0, 0.0, 1.0, 1.0, 0.0], [0.0, 0.0, 1.0, 1.0, 0.0]]
        meets = []
        tb, k = t_start, 0
        while tb + period <= t_stop + 1e-6:
            j, o = k % 2, 1 - k % 2
            u = prog(t, tb, period)
            if 0 < u < 1:
                f = out3(u / 0.42) if u < 0.42 else 1 - smooth((u - 0.42) / 0.58)
                out[j][0] += D * f
                out[j][1] += 0.05 * bump(u)
                sp = bump(clamp01(u / 0.42)) if u < 0.42 else 0.0
                out[j][2] *= 1 + stretch * sp
                out[j][3] *= 1 - 0.6 * stretch * sp
                out[j][4] += lean * bump(u)
                if push:
                    pu = prog(u, 0.38, 0.4)
                    out[o][0] -= push * bump(pu)
            if push:
                a, b = squash(t, tb + 0.42 * period, 0.16, 0.16)
                out[o][2] *= b       # the pushed dot is squeezed along the tangent
                out[o][3] *= a
            meets.append(tb + 0.42 * period)
            tb += period
            k += 1
        return out, meets

    def draw_arguers(self, t, ppu, zoom, dl):
        cv, A = self.cv, self.A
        r = self.arguer_r(zoom)
        tf = self.t_fast - A
        zip_ = 0.6 * out3(prog(t, tf, 0.18)) - 0.6 * smooth(prog(t, tf + 0.24, 0.36))
        st = [[0.0, 0.0, 1.0, 1.0, 0.0], [0.0, 0.0, 1.0, 1.0, 0.0]]   # ds, lift, sx, sy, lean
        scale = 1.0
        st[0][0] += zip_
        # "fast": zip with stretch
        k = bump(prog(t, tf, 0.2))
        st[0][2] *= 1 + 0.35 * k
        st[0][3] *= 1 - 0.22 * k
        a, b = squash(t, tf + 0.2, 0.14, 0.14)
        st[0][2] *= a
        st[0][3] *= b
        # "careful": firm plant
        a, b = squash(t, self.t_care - 0.06, 0.32, 0.26)
        st[1][2] *= a
        st[1][3] *= b
        # "argue": two-sided clash; line 11: a gentle rock along the curve (never left deformed)
        o1, meets = self.clash_track(t, self.t_argue - A, self.t_annoy - 0.08, 0.34)
        o2, meets2 = self.clash_track(t, self.t_argues11 - A, self.t_ask - 0.08, 0.60, period=0.38,
                                      push=0.12, lean=0.18, stretch=0.32)
        self.meets2 = meets2
        self.meets = meets
        self.clash_ds = (o1[0][0], o1[1][0])
        for j in range(2):
            for o in (o1, o2):
                st[j][0] += o[j][0]
                st[j][1] += o[j][1]
                st[j][2] *= o[j][2]
                st[j][3] *= o[j][3]
                st[j][4] += o[j][4]
        # "annoyingly": both sag back apart; "both": come together, halos, bounce; "right": nod
        ta = self.t_annoy - A
        back = out3(prog(t, ta, 0.4)) * (1 - smooth(prog(t, self.t_both - A, 0.28)))
        for j in range(2):
            st[j][0] -= 0.11 * back                     # ~28 px apart, reluctantly
            st[j][2] *= 1 + 0.10 * back
            st[j][3] *= 1 - 0.14 * back                 # slumped
            for hk, th_ in enumerate((ta + 0.48, ta + 0.80)):   # two small exasperated hops
                u = prog(t, th_ + 0.05 * j, 0.24)
                if 0 < u < 1:
                    st[j][1] += 0.10 * 4 * u * (1 - u)
                    st[j][3] *= 1 + 0.12 * bump(u)
                a, b = squash(t, th_ + 0.05 * j + 0.24, 0.13, 0.16)
                st[j][2] *= a
                st[j][3] *= b
            # "both": swing back in past centre, then settle
            sw_ = bump(prog(t, self.t_both - A, 0.45))
            st[j][0] += 0.07 * sw_
            st[j][4] += 0.12 * sw_
        # after "right": both turn to look up the curve (lean right, edge right) into the pull-back
        look = smooth(prog(t, self.t_right + 0.2, 0.6)) * (1 - smooth(prog(t, self.t_product + 0.6, 0.8)))
        st[0][4] += 0.22 * look
        st[0][0] += 0.05 * look
        st[1][4] -= 0.22 * look                         # careful dot's lean is mirrored; this tips it right too
        st[1][0] -= 0.05 * look
        scale *= 1 + 0.12 * bump(prog(t, self.t_both - A, 0.42))
        for tn, dur, amt in ((self.t_right - A, 0.22, 0.2), (self.t_there + 0.3, 0.24, 0.2), (self.t_ask - 0.06, 0.22, 0.12)):
            a, b = squash(t, tn, dur, amt)
            for j in range(2):
                st[j][2] *= a
                st[j][3] *= b
        # idle breathing from "right" into the pull-back, so nothing freezes
        br = smooth(prog(t, self.t_right + 0.1, 0.4)) * (1 - smooth(prog(t, self.t_product + 1.5, 0.6)))
        for j in range(2):
            st[j][1] += br * 0.03 * (0.5 + 0.5 * math.sin((t - self.t_right) * 2 * math.pi * 1.1 + j * 2.1))
        sf = lerp(self.s_f0 + st[0][0] / cv.L, self.s_fastdot + st[0][0] / cv.L,
                  smooth(prog(t, self.t_product - A + 0.3, 2.0)))
        sc = lerp(self.s_c0 - st[1][0] / cv.L, self.s_care - st[1][0] / cv.L,
                  smooth(prog(t, self.t_product - A + 0.15, 2.5)))
        vis = 1 - smooth(prog(t, self.t_at - A, 0.45))
        vis = max(vis, smooth(prog(t, self.t_so - A + 0.2, 0.7)))
        pf, nf = self.pt(sf)
        pc, nc = self.pt(sc)
        ctrs = []
        for j, (dot, sh, p, n, colr) in enumerate(((self.d_fast, self.sh_fast, pf, nf, EXP),
                                                   (self.d_care, self.sh_care, pc, nc, EXT))):
            _ds, lift, sx, sy, lean = st[j]
            toward = 1 if j == 0 else -1
            ang = toward * -lean
            nn = np.array([n[0] * math.cos(ang) - n[1] * math.sin(ang), n[0] * math.sin(ang) + n[1] * math.cos(ang), 0])
            rr = r
            if j == 1 and t >= self.t_so - A:
                rr = lerp(self.r_hero, r, smooth(prog(t, self.t_so - A + 0.3, 2.0)))
            opv = vis * dl
            if j == 1 and t >= self.t_so - A:
                opv = dl                         # the hero hands over to the careful dot in place
            c = dot.draw(p - n * (1.5 / ppu), nn, rr, sx, sy, UP * lift, color=fadec(colr, 1.0), op=opv, scale=scale)
            self.shadow(sh, p, n, rr, lift / 0.3, opv)
            ctrs.append((c, rr))
        self.arg_ctr = ctrs
        (cf, rf), (cc, rc) = ctrs
        # speed dashes behind the zipping fast dot
        for i_, ln in enumerate(self.dashes):
            u = prog(t, tf + 0.02 * i_, 0.32)
            if 0 < u < 1:
                y = cf[1] + (i_ - 1) * rf * 0.55
                x1 = cf[0] - rf * 1.25
                ln.put_start_and_end_on(np.array([x1 - rf * (1.4 - 0.3 * i_) * bump(u) - 1e-3, y, 0]), np.array([x1, y, 0]))
                ln.set_stroke(EXP, sw(4, ppu), opacity=0.8 * bump(u))
            else:
                ln.set_stroke(opacity=0)
        # clash sparks midway between the dots on each landing of the argument
        mid = (cf + cc) / 2
        sp = 0.0
        for tl in meets:
            sp = max(sp, bump(prog(t, tl - 0.04, 0.26)))
        for m_, tl in enumerate(self.meets2):     # line 11: ticks flare at the front of whoever surges
            v = bump(prog(t, tl - 0.04, 0.26))
            if v > sp:
                sp = v
                if m_ % 2 == 0:
                    mid = cf + self.cv.T(sf) * rf * 1.9
                else:
                    mid = cc - self.cv.T(sc) * rc * 1.9
        for i_, ln in enumerate(self.sparks):
            if sp > 0:
                ang = math.pi / 2 + (i_ - 1) * 0.6
                d = np.array([math.cos(ang), math.sin(ang), 0])
                p0 = mid + UP * rf * 0.6 + d * rf * 0.5
                tick_len = max(rf * (0.25 + 0.45 * sp), (12 + 10 * sp) / ppu)
                ln.put_start_and_end_on(p0, p0 + d * tick_len)
                ln.set_stroke(MUTED, sw(4, ppu), opacity=sp)
            else:
                ln.set_stroke(opacity=0)
        # rings: plant, "both right" halos, callback
        self.ring("plant", cc, rc * 1.15, rc * 1.95, prog(t, self.t_care - 0.06, 0.7), EXT, ppu, 0.7)
        self.ring("both_f", cf, rf * 1.25, rf * 2.1, prog(t, self.t_both - A, 0.85), EXP, ppu, 1.0, 4.5, 0.7)
        self.ring("both_c", cc, rc * 1.25, rc * 2.1, prog(t, self.t_both - A, 0.85), EXT, ppu, 1.0, 4.5, 0.7)
        rmax = 48 / ppu
        self.ring("here1", cc, rc * 1.8, rmax, prog(t, self.t_here - 0.06, 0.9), EXT, ppu, 0.95 * dl, 3.5)
        self.ring("here2", cc, rc * 1.8, rmax, prog(t, self.t_here + 0.18, 0.9), EXT, ppu, 0.95 * dl, 3.5)
        self.ring("there1", cf, rf * 1.8, rmax, prog(t, self.t_there - 0.06, 0.9), EXP, ppu, 0.95 * dl, 3.5)
        self.ring("there2", cf, rf * 1.8, rmax, prog(t, self.t_there + 0.18, 0.9), EXP, ppu, 0.95 * dl, 3.5)

        # shot 1-2 labels (54 px)
        ppu0 = PX / FW * 2.6
        fade = smooth(prog(t, self.t_product - A, 0.45))
        pulse = 1 + 0.12 * bump(prog(t, self.t_both - A, 0.35))
        for j, (lab, (c, rr), tcue) in enumerate(((self.lab_fast, ctrs[0], self.t_fast), (self.lab_care, ctrs[1], self.t_care))):
            u = prog(t, tcue - 0.08, 0.22)
            lx = c[0] - (1 if j == 0 else -1) * self.clash_ds[j] * 0.85      # labels hold their ground in the clash
            pos = np.array([lx, c[1] + rr + 46 / ppu0 + 27 / ppu0 * 0.0, 0]) + UP * (0.12 * fade + 0.04)
            lab.draw(pos, scale=out_back(u, 2.2) * pulse + 1e-3, op=clamp01(u * 4) * (1 - fade))
        # callback labels, 62 px above the dot centre
        for lab, (c, rr), tcue in ((self.lab_care10, ctrs[1], self.t_careful10), (self.lab_fast10, ctrs[0], self.t_fast10)):
            u = prog(t, tcue - 0.08, 0.26)
            lab.draw(c + UP * (62 / ppu), scale=lerp(0.5, 1, out_back(u)), op=clamp01(u * 4) * dl)

    # ------------------------------------------------------------ bets
    def draw_bets(self, t, ppu, dl):
        cv, A = self.cv, self.A
        hoops = 1 - smooth(prog(t, self.t_off - A, 0.5))     # all dashed hoops leave before the expand pan
        for i, b in enumerate(self.bets):
            dot, sh = b["dot"], b["shadow"]
            if b["surv"] and t >= self.t_off - A:
                self.draw_hero(t, dot, ppu, dl)
                sh.m.set_fill(opacity=0)
                self.draw_trace(b, 1.0, 0.0, dl * hoops)
                continue
            app = prog(t, b["t_app"], 0.2)
            if app <= 0:
                dot.m.set_fill(opacity=0)
                sh.m.set_fill(opacity=0)
                for d in b["trace"].submobjects:
                    d.set_stroke(opacity=0)
                continue
            sc = out_back(app, 2.0)
            u = prog(t, b["t_hop"], b["dur"])
            s0, s1 = cv.g(0, b["u0"]), cv.g(0, b["u1"])
            sx = sy = 1.0
            lift = np.zeros(3)
            air = 0.0
            if i == 0 and t < b["t_hop"]:          # the lone bet tries a little, unsure: anything here?
                w = t - b["t_app"]
                k = math.sin(w * 2 * math.pi * 1.6) * 0.06
                sx, sy = 1 + k, 1 - k
                nud = 0.06 * bump(prog(t, self.t_nobody - A, 0.55)) - 0.06 * bump(prog(t, self.t_anything - A, 0.55))
                s0 = s0 + nud / cv.L
                lift = UP * 0.05 * (bump(prog(t, self.t_nobody - A, 0.55)) + bump(prog(t, self.t_anything - A, 0.55)))
            a, bb = squash(t, b["t_hop"] - 0.09, 0.11, 0.18)
            sx, sy = sx * a, sy * bb
            if 0 < u < 1:
                p0, n0 = self.pt(s0)
                p1, n1 = self.pt(s1)
                pc = lerp(p0, p1, u)
                n = lerp(n0, n1, u)
                n = n / np.linalg.norm(n)
                lift = UP * b["H"] * 4 * u * (1 - u)
                air = 4 * u * (1 - u)
                v = abs(1 - 2 * u)
                sx, sy = sx * (1 - 0.14 * v), sy * (1 + 0.22 * v)
            elif u >= 1:
                pc, n = self.pt(s1)
            else:
                pc, n = self.pt(s0)
            a, bb = squash(t, b["t_hop"] + b["dur"], 0.15, 0.24)
            sx, sy = sx * a, sy * bb
            r = self.r_bet
            colr = EXP
            fail = 0.0
            if not b["surv"]:
                fail = smooth(prog(t, b["t_fail"], 0.4))
                colr = col(EXP, GREY, fail)
                sx, sy = sx * lerp(1, 1.12, fail), sy * lerp(1, 0.62, fail)
                r *= lerp(1, 0.62, fail)
                lift = lift + UP * (-0.35 * r * fail)
                a, bb = squash(t, b["t_fail"], 0.18, 0.2)
                sx, sy = sx * a, sy * bb
            else:
                tk = prog(t, self.t_one - A, 0.2)
                colr = col(EXP, EXN, clamp01(tk * 2.5))
                r = lerp(self.r_bet, self.r_hero, out_back(tk, 2.5))
                pulse = bump(prog(t, self.t_one - A, 0.28))
                sx, sy = sx * (1 + 0.22 * pulse), sy * (1 + 0.22 * pulse)
                a, bb = squash(t, self.t_off - A - 0.14, 0.16, 0.24)
                sx, sy = sx * a, sy * bb
            c = dot.draw(pc, n, r, sx, sy, lift, color=fadec(colr, dl), op=1.0, scale=sc)
            self.shadow(sh, pc, n, r * sc, air, dl * (1 - fail * 0.5))
            self.draw_trace(b, u, fail, dl * hoops)
            if i == 0:
                self.ring("search", c, r * 1.3, r * 3.4, prog(t, self.t_nobody - A, 0.9), EXP, ppu, 0.55, 2.5)
                self.ring("search2", c, r * 1.3, r * 3.4, prog(t, self.t_anything - A, 0.9), EXP, ppu, 0.55, 2.5)
            if b["surv"]:
                self.ring("launch", c, r * 1.2, r * 3.4, prog(t, self.t_one - A, 0.55), EXN, ppu, 0.9, 4)

    def draw_trace(self, b, u, fail, dl):
        d = b["trace"]
        n = len(d.submobjects)
        sag = lerp(1.0, 0.35, fail)
        alpha = lerp(0.6, 0.3, fail) * dl
        c0y = b["c0"][1]
        colr = fadec(col(EXP, GREY, fail), alpha)
        for k, (sub, base) in enumerate(zip(d.submobjects, b["trace_base"])):
            on = (k + 0.5) / n <= u
            p = base.copy()
            p[:, 1] = c0y + (p[:, 1] - c0y) * sag
            sub.points = p
            sub.set_stroke(colr, sw(3.5, self.ppu), opacity=1 if on else 0)

    # ------------------------------------------------------------ hero
    def draw_hero(self, t, dot, ppu, dl):
        cv, A = self.cv, self.A
        s = self.hero_s(t)
        p, n = self.pt(s)
        sx = sy = 1.0
        k = bump(prog(t, self.t_off - A, 0.35))
        sx, sy = sx * (1 + 0.32 * k), sy * (1 - 0.2 * k)
        for i_, th in enumerate(self.t_hit):
            kb = bump(prog(t, th, 0.17))
            sx, sy = sx * (1 - 0.3 * kb), sy * (1 + 0.24 * kb)
            ko = bump(prog(t, self.t_open[i_], 0.3))
            sx, sy = sx * (1 + 0.3 * ko), sy * (1 - 0.18 * ko)
        pushes = self.strain_pushes()
        for tp in pushes:
            kk = bump(prog(t, tp + 0.1, 0.15))
            sx, sy = sx * (1 - 0.16 * kk), sy * (1 + 0.12 * kk)
        jit = 0.0
        if self.t_hit[3] < t < self.t_open[3]:
            jit = 2.5 / ppu * math.sin(t * 71)
        lift = UP * 0.07 * (1 - smooth(prog(t, self.t_off - A, 0.2))) + cv.T(s) * jit
        colr = col(EXN, EXT, smooth(prog(t, self.t_levels - A, 0.22)))
        if t >= self.t_so - A:
            dot.m.set_fill(opacity=0)
            return
        a, b = squash(t, self.t_glide_end, 0.2, 0.08)
        dot.draw(p, n, self.r_hero, sx * a, sy * b, lift, color=fadec(colr, dl), op=1.0)
        # strain sparks against the bottleneck gate
        sk = max([bump(prog(t, tp + 0.08, 0.3)) for tp in pushes] + [bump(prog(t, self.t_hit[3], 0.3))])
        if self.t_hit[3] + 0.15 < t < self.t_open[3]:
            sk = max(sk, 0.45 + 0.25 * math.sin(t * 2 * math.pi * 7.0))
        tg = cv.T(s)
        ctr = p + n * self.r_hero
        for i_, ln in enumerate(self.strain):
            if sk > 0 and t < self.t_open[3]:
                ang = (i_ - 1) * 0.75
                d = n * math.cos(ang) * 1.0 + tg * math.sin(ang) * -1.0
                d = (d + n * 0.4) / np.linalg.norm(d + n * 0.4)
                p0 = ctr + d * self.r_hero * 1.45
                ln.put_start_and_end_on(p0, p0 + d * self.r_hero * (0.5 + 0.8 * sk))
                ln.set_stroke(EXN, sw(5, ppu), opacity=sk * dl)
            else:
                ln.set_stroke(opacity=0)

    def draw_trail(self, t, ppu, dl):
        cv, A = self.cv, self.A
        if t < self.t_off - A:
            self.trail_o.set_stroke(opacity=0)
            self.trail_b.set_stroke(opacity=0)
            return
        s_now = self.s_now
        s_lv = self.s_levels if t >= self.t_levels - A else 9
        s_o_end = min(s_now, s_lv)
        crude = smooth(prog(t, self.t_pretty - A, 0.4))
        amp = (4.0 + 5.0 * crude) / ppu
        boil = math.floor(t * 10) if (crude > 0 and t < self.t_event) else (math.floor(self.t_event * 10) if crude > 0 else 0)
        ph = (boil * 2.399) % (2 * math.pi)
        ss = np.linspace(self.s_surv, max(self.s_surv + 1e-4, s_o_end), 300)
        pts = []
        for s in ss:
            p, n = self.pt(s)
            x = s * cv.L
            fin = clamp01((s - self.s_surv) * cv.L / 0.3)
            fend = clamp01((s_o_end - s) * cv.L / 0.15) if s_o_end == s_now else 1
            w = math.sin(x * 6.3 + ph) * 0.6 + math.sin(x * 13.1 + 1.7 * ph) * 0.4
            pts.append(p + n * amp * w * fin * fend)
        poly(self.trail_o, pts)
        self.trail_o.set_stroke(fadec(EXN, dl), sw(9, ppu), opacity=1)
        if s_now > s_lv:
            poly(self.trail_b, [cv.P(s) for s in np.linspace(s_lv, s_now, 120)])
            self.trail_b.set_stroke(fadec(EXT, dl), sw(7, ppu), opacity=1)
        else:
            self.trail_b.set_stroke(opacity=0)

    # ------------------------------------------------------------ gates
    def draw_gates(self, t, ppu, dl):
        """each gate is one solid bar across the path that splits from the centre when broken."""
        cv = self.cv
        for k, halves in enumerate(self.gates):
            ui = prog(t, self.t_hit[k] - 0.40, 0.15)
            uo = prog(t, self.t_open[k], 0.30)
            if ui <= 0 or uo >= 1:
                for h in halves:
                    h.set_stroke(opacity=0)
                continue
            sg = self.s_g[k]
            p, n = self.pt(sg)
            tg = cv.T(sg)
            c = p + n * self.r_hero
            half = self.g_len[k] / 2
            vib = 0.03 * math.sin((t - self.t_hit[k]) * 60) * math.exp(-9 * max(0, t - self.t_hit[k])) * (t > self.t_hit[k])
            drop = (1 - out_back(ui, 1.4)) * 0.8          # slams down onto the path from above
            grow = clamp01(ui * 1.6)
            for side, h in zip((1, -1), halves):
                fly = out3(uo) * 0.55
                rot = side * out3(uo) * 0.9
                inner = c + n * (drop + side * fly) + tg * (vib + out3(uo) * 0.12)
                d = n * side * half * grow
                ca, sa = math.cos(rot), math.sin(rot)
                d = np.array([d[0] * ca - d[1] * sa, d[0] * sa + d[1] * ca, 0])
                h.put_start_and_end_on(inner, inner + d + tg * 1e-4)
                h.set_stroke(fadec(INK, dl * (1 - smooth(clamp01(uo * 1.15)))), sw(self.g_thick[k], ppu), opacity=1)

    def draw_badges(self, t, dl):
        cv = self.cv
        for k, bd in enumerate(self.badges):
            tp = self.t_tags[k] - 0.06
            u = prog(t, tp, 0.22)
            fo = smooth(prog(t, self.t_open[k] + 0.8, 0.3))
            if u <= 0 or fo >= 1:
                bd.m.set_fill(opacity=0)
                bd.m.set_stroke(opacity=0)
                bd.stem.set_stroke(opacity=0)
                continue
            sg = self.s_g[k]
            p, n = self.pt(sg)
            tg = cv.T(sg)
            c = p + n * self.r_hero
            top = c + n * (self.g_len[k] / 2 + 0.05)
            pos = top + n * 0.30 + UP * (bd.h / 2 + 0.06) - tg * 0.05
            rot = (0.05 if k % 2 == 0 else -0.05) * out_back(prog(t, tp + 0.1, 0.15), 3.0)
            op = clamp01(u * 3) * (1 - fo) * dl
            bd.draw(pos, scale=lerp(0.6, 1, out_back(u, 2.4)), rot=rot, fill=False)
            bd.m[0].set_fill(opacity=op)
            bd.m[0].set_stroke(opacity=op)
            bd.m[1].set_fill(opacity=op)
            stem_end = pos - UP * bd.h / 2
            g = clamp01(u * 2)
            bd.stem.put_start_and_end_on(top, lerp(top, stem_end, g) + RIGHT_ * 1e-4)
            bd.stem.set_stroke(EXN, sw(2.5, self.ppu), opacity=op)

    def draw_phase_labels(self, t, dl):
        A = self.A
        for i, lab in enumerate(self.phase_lab):
            u = prog(t, self.t_phase[i] - A, 0.32)
            out = 1 - smooth(prog(t, self.t_at - A, 0.5))
            back = 0.75 * smooth(prog(t, self.t_so - A + 0.8, 0.8))
            op = max(clamp01(u * 3) * out, back) * dl
            lab.draw(self.phase_lab_pos[i] + UP * 0.1 * (1 - out3(u)), scale=lerp(0.6, 1, out_back(u)), op=op)

    # ------------------------------------------------------------ HUD
    def header_clear(self, cam):
        """0..1: how clear of the curve the top-right label's box is (px distance, smooth)."""
        ppu = PX / cam[2]
        cv = self.cv
        pts = cv.pts[::6]
        sx = (pts[:, 0] - cam[0]) * ppu + 640
        sy = 360 - (pts[:, 1] - cam[1]) * ppu
        x0, x1, y1 = 1030.0, 1280.0, 62.0
        dx = np.maximum(0, np.maximum(x0 - sx, sx - x1))
        dy = np.maximum(0, sy - y1)
        d = float(np.min(np.hypot(dx, dy)))
        return smooth(clamp01((d - 12) / 45))

    def draw_hud(self, t, cam):
        A = self.A
        z = cam[2] / FW
        c = np.array([cam[0], cam[1], 0])

        def H(p):
            return c + p * z

        f0 = self.t_first - 0.05
        chrome = 1 - smooth(prog(t, f0, self.t_l11[0] + 0.1 - f0))     # both corner items leave with the curve
        cues = [0.0, self.t_phase[0] - A, self.t_phase[0] - A, self.t_phase[1] - A, self.t_phase[2] - A]
        # live phase tracker: the phase being shown is in colour, the others go pale while zoomed
        spans = [(self.t_at - A, self.t_off - A), (self.t_off - A, self.t_levels - A), (self.t_levels - A, self.t_so - A)]
        zoomed = smooth(prog(t, self.t_at - A, 0.4)) * (1 - smooth(prog(t, self.t_so - A, 0.6)))
        hard = (EXP, EXN, EXT)
        for idx, (p, tc) in enumerate(zip(self.hdr, cues)):
            u = prog(t, tc, 0.3) if tc > 0 else 1.0
            if idx >= 2:
                i = idx - 2
                ta, tb = spans[i]
                act = smooth(prog(t, ta - 0.2, 0.4)) * (1 - smooth(prog(t, tb - 0.2, 0.4)))
                w = 1 - zoomed * (1 - act)
                p.m.set_fill(col("#d3cfc7", hard[i], w))
            p.draw(H(p.c + UP * 0.06 * (1 - out3(u))), scale=z * lerp(0.7, 1, out_back(u)), op=clamp01(u * 2) * chrome)
        un_op = (1 - smooth(prog(t, self.t_at - A, 0.5))) + smooth(prog(t, self.t_so - A + 0.8, 0.6))
        self.un.draw(H(self.un_pos), scale=z, op=clamp01(un_op) * chrome)
        q_out = smooth(prog(t, self.t_endcard - 0.22, 0.25))           # both question lines leave together
        ghost = 0.0 * smooth(prog(t, self.t_l11[1] - 0.08, 0.3))
        for i, (w, tw) in enumerate(zip(self.qwords, self.t_l11)):
            u = prog(t, tw - 0.08, 0.3)
            pos = H(w.c + UP * (0.10 * (1 - out3(u)) + 0.25 * q_out))
            base = ghost if i >= 2 else 0.0
            w.draw(pos, scale=z, op=max(base, clamp01(u * 3)) * (1 - q_out))
        u = prog(t, self.t_endcard, 0.4)
        self.url.draw(H(self.url_c + UP * 0.12 * (1 - out3(u))), scale=z, op=clamp01(u * 2))
        lu = smooth(prog(t, self.t_endcard + 0.15, 0.5))
        x0 = self.url_c[0] - self.url_w / 2
        a = H(np.array([x0, self.uline_y, 0]))
        b = H(np.array([x0 + max(1e-3, self.url_w * lu), self.uline_y, 0]))
        self.uline.put_start_and_end_on(a, b)
        self.uline.set_stroke(EXT, sw(4, PX / cam[2]), opacity=1.0 if lu > 0 else 0)
        su = prog(t, self.t_endcard + 0.3, 0.4)
        self.sub.draw(H(self.sub_c + UP * 0.08 * (1 - out3(su))), scale=z, op=clamp01(su * 2))
