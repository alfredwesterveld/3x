import { describe, test, expect } from "bun:test";
import { readFileSync } from "node:fs";
import { IDS } from "./helpers";

const src = readFileSync(new URL("../index.html", import.meta.url), "utf8");
const doc = new DOMParser().parseFromString(src, "text/html");
const css = [...src.matchAll(/<style[^>]*>([\s\S]*?)<\/style>/g)].map((m) => m[1]).join("\n").replace(/\/\*[\s\S]*?\*\//g, "");

describe("real index.html structure", () => {
  test("uppercase doctype and the exact head script", () => {
    expect(src.startsWith("<!DOCTYPE html>")).toBe(true);
    expect(src).toContain(
      "<script>var d=document.documentElement;d.className='js'+(/[?&]present(=|&|$)/.test(location.search)?' presenting':'');setTimeout(function(){if(!window.deckReady)d.className=''},3000)</script>",
    );
    expect(src).toContain('<script src="assets/deck.js" defer></script>');
  });
  test("exactly 10 slides with the contract ids, unique", () => {
    const ids = [...doc.querySelectorAll(".slide")].map((s) => s.id);
    expect(ids).toEqual(IDS);
    expect(new Set(ids).size).toBe(10);
  });
  test("all ids in the document are unique", () => {
    const ids = [...doc.querySelectorAll("[id]")].map((e) => e.id);
    expect(new Set(ids).size).toBe(ids.length);
  });
  test("every slide has a tabindex=-1 heading (figcaption for curve)", () => {
    for (const s of doc.querySelectorAll(".slide")) {
      const h = s.querySelector('[tabindex="-1"]')!;
      expect(h).not.toBeNull();
      const want = s.id === "curve" ? "FIGCAPTION" : s.id === "intro" ? "H1" : /^(H2|H3)$/.test(h.tagName) ? h.tagName : "H2";
      expect(h.tagName).toBe(want);
    }
  });
  test("slides carry no aria-labelledby", () => {
    for (const s of doc.querySelectorAll(".slide")) expect(s.hasAttribute("aria-labelledby")).toBe(false);
  });
  test("every TOC href resolves to a slide id; intro and curve are not listed", () => {
    const hrefs = [...doc.querySelectorAll('nav[aria-label="Contents"] a')].map((a) => a.getAttribute("href")!.slice(1));
    expect(hrefs).toEqual(["idea", "side-by-side", "mistakes", "which-phase", "experiment-size", "how-many-people", "coin-flip", "decision-plan"]);
    for (const h of hrefs) expect(doc.getElementById(h)!.classList.contains("slide")).toBe(true);
  });
  test("TOC is an open details inside nav", () => {
    expect(doc.querySelector('nav[aria-label="Contents"] > details.toc')!.hasAttribute("open")).toBe(true);
  });
  test("the Present slot follows the video in the DOM (focus order on mobile)", () => {
    const hero = doc.querySelector(".hero-in")!;
    const kids = [...hero.children].map((c) => c.className);
    expect(kids.indexOf("hero-media")).toBeLessThan(kids.indexOf("present-slot"));
  });
  test("the Present button is not in the source; the slot is empty", () => {
    expect(doc.querySelector(".present")).toBeNull();
    expect(doc.querySelector(".present-slot")!.children.length).toBe(0);
  });
  test("no inline style attributes; every th has scope", () => {
    expect(/\sstyle=/.test(src.replace(/<style[\s\S]*?<\/style>/g, ""))).toBe(false);
    for (const th of doc.querySelectorAll("th")) expect(["col", "row"]).toContain(th.getAttribute("scope"));
  });
  test("one h1; video has captions track and poster", () => {
    expect(doc.querySelectorAll("h1").length).toBe(1);
    const v = doc.querySelector("video")!;
    expect(v.hasAttribute("muted") && v.hasAttribute("controls") && v.hasAttribute("playsinline")).toBe(true);
    expect(v.hasAttribute("autoplay")).toBe(false);
    expect(v.getAttribute("preload")).toBe("metadata");
    expect(v.querySelector('track[kind="captions"][default]')).not.toBeNull();
  });
  test("transcript equals the VTT cue text", () => {
    const vtt = readFileSync(new URL("../assets/3x-explained.en.vtt", import.meta.url), "utf8");
    const cues = vtt.split(/\n\n+/).filter((b) => b.includes("-->")).map((b) => b.split("\n").slice(1).join(" "));
    const t = doc.getElementById("video-transcript")!.textContent!.replace(/\s+/g, " ").trim();
    expect(t).toBe(cues.join(" ").replace(/\s+/g, " ").trim());
  });
  test("corrected stats copy", () => {
    expect(src).toContain("±18 points");
    expect(src).not.toContain("±15 points");
    expect(src).toContain("a pioneer of Test-Driven Development");
  });
});

describe("CSS contract", () => {
  test("slide-hiding rules exist only under html.presenting", () => {
    let checked = 0;
    for (const [, sel, body] of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      const d = body.replace(/\s+/g, "");
      if (!/display:none|visibility:hidden/.test(d)) continue;
      for (const part of sel.split(",")) {
        if (!/\.slide|section/.test(part)) continue;
        checked++;
        expect(part).toContain("presenting");
      }
    }
    expect(checked).toBeGreaterThan(0);
  });
  test("html.js rules only reserve space or collapse the TOC", () => {
    for (const [, sel, body] of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      if (!/(^|[\s,])\.js\b|html\.js/.test(sel)) continue;
      expect(sel).toMatch(/present-slot|\.toc/);
      expect(body).not.toMatch(/visibility:hidden/);
    }
  });
  test("theme tokens incl. -text and card/band exist in both theme blocks", () => {
    const dark = css.slice(css.indexOf("prefers-color-scheme:dark"));
    for (const t of ["--bg", "--surface", "--text", "--muted", "--explore-text", "--expand-text", "--extract-text", "--explore-soft"]) {
      expect(css.slice(0, css.indexOf("@media")).includes(t + ":")).toBe(true);
      expect(dark.slice(0, dark.indexOf("}")).includes(t + ":")).toBe(true);
    }
    expect(css).toContain("color-scheme:light dark");
    expect(css).toContain(":focus-visible");
  });
  test("motion is only declared inside a prefers-reduced-motion:no-preference block", () => {
    const outside = css.replace(/@media \(prefers-reduced-motion:no-preference\)\{[\s\S]*?\n\}\n/, "");
    expect(outside).not.toMatch(/(^|[;{\s])(animation|scroll-behavior|transition):/);
  });
});
