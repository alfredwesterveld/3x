import { spyOn } from "bun:test";
// @ts-ignore - classic script with a module.exports hook
import { initDeck } from "../assets/deck.js";

export const BASE_URL = "https://alfredwesterveld.github.io/3x/";
export const IDS = [
  "intro", "curve", "idea", "side-by-side", "mistakes",
  "which-phase", "experiment-size", "how-many-people", "coin-flip", "decision-plan",
];
const TOC_IDS = IDS.filter((i) => i !== "intro" && i !== "curve");

const g: any = globalThis;
const restores: Array<() => void> = [];
let current: any = null;

/** Build a synthetic page with `n` slides (ids from IDS), a TOC, a Present slot and a video. */
export function mountDeck(n = 10) {
  const doc = document;
  doc.documentElement.className = "js";
  const ids = IDS.slice(0, n);
  const toc = TOC_IDS.filter((i) => ids.includes(i))
    .map((i) => `<li><a href="#${i}">${i}</a></li>`).join("");
  const slides = ids.map((id, i) => {
    if (id === "intro") {
      return `<header class="slide" id="intro"><h1 tabindex="-1">Title</h1><p class="lede">x</p><div class="present-slot"></div><video></video></header>`;
    }
    const extra = id === "side-by-side"
      ? `<div class="table-wrap" id="tw"><table><tbody><tr><td id="cell">c</td></tr></tbody></table></div>`
      : id === "experiment-size" ? `<p id="inner">inner</p>` : "";
    return `<section class="slide" id="${id}"><h2 tabindex="-1">Slide ${i + 1}</h2>${extra}</section>`;
  });
  const nav = `<nav aria-label="Contents"><details class="toc" open><summary>Contents</summary><ol>${toc}</ol></details></nav>`;
  doc.body.innerHTML = `<a class="skip" href="#main">skip</a>${slides[0] || ""}${nav}<main id="main">${slides.slice(1).join("")}</main><footer>f</footer>`;
}

export function init() {
  current = initDeck(document, window);
  return current;
}

export function cleanup() {
  if (current) current.destroy();
  current = null;
  while (restores.length) restores.pop()!();
  document.body.innerHTML = "";
  document.documentElement.className = "";
  (window as any).happyDOM.setURL(BASE_URL);
}

export function setURL(u: string) { (window as any).happyDOM.setURL(u); }

export function key(k: string, opts: any = {}, target: any = document.body) {
  const e = new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true, ...opts });
  target.dispatchEvent(e);
  return e;
}

export function $(sel: string) { return document.querySelector(sel) as any; }
export function count() { return $(".deck-count").textContent; }
export function present() { ($(".present") as HTMLElement).click(); }

export function setScroll(el: any, { sh, ch, st }: { sh: number; ch: number; st: number }) {
  let top = st;
  Object.defineProperty(el, "scrollHeight", { value: sh, configurable: true });
  Object.defineProperty(el, "clientHeight", { value: ch, configurable: true });
  Object.defineProperty(el, "scrollTop", { get: () => top, set: (v) => { top = v; }, configurable: true });
  const calls: any[] = [];
  el.scrollTo = (o: any) => { calls.push(o); top = o.top; };
  return calls;
}

export function mockMatchMedia(initial: Record<string, boolean> = {}) {
  const orig = window.matchMedia;
  const state = { ...initial };
  const subs: Record<string, Array<() => void>> = {};
  (window as any).matchMedia = (q: string) => ({
    get matches() { return !!state[q]; },
    media: q,
    addEventListener: (_: string, fn: () => void) => { (subs[q] ||= []).push(fn); },
    removeEventListener: (_: string, fn: () => void) => { subs[q] = (subs[q] || []).filter((f) => f !== fn); },
  });
  restores.push(() => { (window as any).matchMedia = orig; });
  return { set(q: string, v: boolean) { state[q] = v; (subs[q] || []).slice().forEach((f) => f()); } };
}

export function mockMatchMediaLegacy(initial: Record<string, boolean> = {}) {
  const orig = window.matchMedia;
  const subs: Record<string, Array<() => void>> = {};
  const state = { ...initial };
  (window as any).matchMedia = (q: string) => ({
    get matches() { return !!state[q]; },
    addListener: (fn: () => void) => { (subs[q] ||= []).push(fn); },
    removeListener: () => {},
  });
  restores.push(() => { (window as any).matchMedia = orig; });
  return { set(q: string, v: boolean) { state[q] = v; (subs[q] || []).forEach((f) => f()); } };
}

export function mockIO() {
  const orig = (window as any).IntersectionObserver;
  const box: any = { cb: null, opts: null };
  (window as any).IntersectionObserver = class {
    constructor(cb: any, opts: any) { box.cb = cb; box.opts = opts; }
    observe() {}
    disconnect() {}
  };
  restores.push(() => { (window as any).IntersectionObserver = orig; });
  return { box, fire(entries: Array<[string, boolean]>) {
    box.cb(entries.map(([id, isIntersecting]) => ({ target: document.getElementById(id), isIntersecting })));
  } };
}

export function noIO() {
  const orig = (window as any).IntersectionObserver;
  (window as any).IntersectionObserver = undefined;
  restores.push(() => { (window as any).IntersectionObserver = orig; });
}

function define(obj: any, prop: string, value: any) {
  const had = Object.getOwnPropertyDescriptor(obj, prop);
  Object.defineProperty(obj, prop, { value, configurable: true, writable: true });
  restores.push(() => { if (had) Object.defineProperty(obj, prop, had); else delete obj[prop]; });
}

/** Mock the Fullscreen API. `unprefixed` / `webkit` choose which flavour exists. */
export function mockFs({ unprefixed = true, webkit = false }: { unprefixed?: boolean; webkit?: boolean } = {}) {
  const doc: any = document, root: any = document.documentElement;
  const st: any = { el: null, req: 0, webReq: 0, exit: 0, webExit: 0 };
  for (const p of ["fullscreenEnabled", "webkitFullscreenEnabled", "fullscreenElement", "webkitFullscreenElement", "exitFullscreen", "webkitExitFullscreen"]) define(doc, p, undefined);
  for (const p of ["requestFullscreen", "webkitRequestFullscreen"]) define(root, p, undefined);
  if (unprefixed) {
    define(doc, "fullscreenEnabled", true);
    define(root, "requestFullscreen", () => { st.req++; st.el = root; return Promise.resolve(); });
    define(doc, "exitFullscreen", () => { st.exit++; st.el = null; return Promise.resolve(); });
    Object.defineProperty(doc, "fullscreenElement", { get: () => st.el, configurable: true });
  }
  if (webkit) {
    define(doc, "webkitFullscreenEnabled", true);
    define(root, "webkitRequestFullscreen", () => { st.webReq++; st.el = root; });
    define(doc, "webkitExitFullscreen", () => { st.webExit++; st.el = null; });
    Object.defineProperty(doc, "webkitFullscreenElement", { get: () => st.el, configurable: true });
  }
  st.fire = (name = "fullscreenchange") => document.dispatchEvent(new Event(name, { bubbles: true }));
  st.enter = () => { st.el = root; };
  st.leave = () => { st.el = null; };
  return st;
}

export function noFs() { return mockFs({ unprefixed: false, webkit: false }); }

export function touch(type: string, x: number, y: number, target: any, extra: any = {}) {
  const e: any = new Event(type, { bubbles: true, cancelable: true });
  const pt = { clientX: x, clientY: y };
  const list = type === "touchend" || type === "touchcancel" ? [] : [pt];
  Object.defineProperty(e, "touches", { value: extra.touches || list });
  Object.defineProperty(e, "changedTouches", { value: [pt] });
  target.dispatchEvent(e);
  return e;
}

export function swipe(dx: number, dy: number, target: any = document.body) {
  touch("touchstart", 200, 200, target);
  touch("touchend", 200 + dx, 200 + dy, target);
}

export function spyReplace() { return spyOn(window.history, "replaceState").mockImplementation(() => {}); }
export function mockNow(start = 1_000_000) {
  const box = { t: start };
  const s = spyOn(Date, "now").mockImplementation(() => box.t);
  restores.push(() => s.mockRestore());
  return box;
}
