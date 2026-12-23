import { describe, test, expect, afterEach, spyOn } from "bun:test";
import {
  IDS, mountDeck, init, cleanup, setURL, key, $, count, present, setScroll,
  mockMatchMedia, mockMatchMediaLegacy, mockIO, noIO, mockFs, noFs, touch, swipe,
  spyReplace, mockNow, BASE_URL,
} from "./helpers";

afterEach(cleanup);

const slideEl = (i: number) => document.querySelectorAll(".slide")[i] as any;
const start = () => { mountDeck(); const api = init(); present(); return api; };
const cur = () => document.querySelector(".slide.is-current") as any;

describe("bootstrap", () => {
  test("sets deckReady and restores html.js after the head timeout cleared it", () => {
    mountDeck();
    document.documentElement.className = "";
    delete (window as any).deckReady;
    init();
    expect((window as any).deckReady).toBe(true);
    expect(document.documentElement.classList.contains("js")).toBe(true);
  });
  test("keeps html.js without duplicating it", () => {
    mountDeck();
    document.documentElement.className = "js";
    init();
    expect(document.documentElement.className.split(/\s+/).filter((c) => c === "js").length).toBe(1);
  });
  test("init twice does not double-bind", () => {
    mountDeck();
    init(); init(); present();
    key("ArrowRight");
    expect(count()).toBe("2 / 10");
    expect(document.querySelectorAll(".deck-bar").length).toBe(1);
  });
  test("destroy removes listeners, UI and presenting", () => {
    mountDeck();
    const api = init(); present();
    api.destroy();
    expect(document.querySelector(".deck-bar")).toBeNull();
    expect(document.querySelector(".present")).toBeNull();
    expect(document.documentElement.classList.contains("presenting")).toBe(false);
    key("ArrowRight");
    expect(document.querySelector(".is-current")).toBeNull();
  });
  test("slides are discovered in DOM order", () => {
    mountDeck();
    init();
    expect([...document.querySelectorAll(".slide")].map((s) => s.id)).toEqual(IDS);
  });
  test("Present button is created by JS inside the present slot", () => {
    mountDeck();
    expect($(".present-slot .present")).toBeNull();
    init();
    expect($(".present-slot .present").textContent).toContain("Present");
  });
});

describe("entering and counter", () => {
  test("click Present adds html.presenting and marks slide 0 current", () => {
    start();
    expect(document.documentElement.classList.contains("presenting")).toBe(true);
    expect(cur().id).toBe("intro");
  });
  test("counter reads 1 / 10 and is aria-live polite", () => {
    start();
    expect(count()).toBe("1 / 10");
    expect($(".deck-count").getAttribute("aria-live")).toBe("polite");
  });
  test("normal mode: keys do nothing and are not prevented; URL untouched", () => {
    mountDeck();
    const spy = spyReplace();
    init();
    const e = key("ArrowRight");
    expect(e.defaultPrevented).toBe(false);
    expect(document.querySelector(".is-current")).toBeNull();
    expect(spy).not.toHaveBeenCalled();
  });
});

describe("keyboard navigation", () => {
  test("ArrowRight / ArrowLeft change slide and counter", () => {
    start();
    key("ArrowRight");
    expect(count()).toBe("2 / 10");
    key("ArrowLeft");
    expect(count()).toBe("1 / 10");
  });
  test("clamps at both ends", () => {
    start();
    key("ArrowLeft");
    expect(count()).toBe("1 / 10");
    key("End");
    key("ArrowRight");
    expect(count()).toBe("10 / 10");
  });
  test("Home and End", () => {
    start();
    key("End");
    expect(count()).toBe("10 / 10");
    key("Home");
    expect(count()).toBe("1 / 10");
  });
  test("ctrl / meta / alt combinations are ignored", () => {
    start();
    for (const o of [{ metaKey: true }, { ctrlKey: true }, { altKey: true }]) key("ArrowRight", o);
    expect(count()).toBe("1 / 10");
  });
  test("repeat ArrowRight does not advance", () => {
    start();
    key("ArrowRight", { repeat: true });
    expect(count()).toBe("1 / 10");
  });
  test("prev disabled on first slide, next disabled on last; buttons navigate", () => {
    start();
    expect($('button[aria-label="Previous slide"]').disabled).toBe(true);
    $('button[aria-label="Next slide"]').click();
    expect(count()).toBe("2 / 10");
    expect($('button[aria-label="Previous slide"]').disabled).toBe(false);
    key("End");
    expect($('button[aria-label="Next slide"]').disabled).toBe(true);
    $('button[aria-label="Previous slide"]').click();
    expect(count()).toBe("9 / 10");
  });
  test("progress bar equals (i+1)/10", () => {
    start();
    key("ArrowRight"); key("ArrowRight");
    expect($(".deck-progress i").style.transform).toBe("scaleX(0.3)");
  });
});

describe("key target filter", () => {
  const targets: Array<[string, () => any]> = [
    ["a", () => { const a = document.createElement("a"); a.href = "#x"; return a; }],
    ["button", () => document.createElement("button")],
    ["summary", () => { const d = document.createElement("details"); const s = document.createElement("summary"); d.appendChild(s); document.body.appendChild(d); return s; }],
    ["input", () => document.createElement("input")],
    ["select", () => document.createElement("select")],
    ["textarea", () => document.createElement("textarea")],
    ["video", () => document.querySelector("video")],
    ["contenteditable", () => { const d = document.createElement("div"); d.setAttribute("contenteditable", "true"); return d; }],
  ];
  for (const [name, make] of targets) {
    test(`ArrowRight on ${name} is ignored and not prevented`, () => {
      start();
      const t = make();
      if (!t.isConnected) document.body.appendChild(t);
      const e = key("ArrowRight", {}, t);
      expect(count()).toBe("1 / 10");
      expect(e.defaultPrevented).toBe(false);
    });
  }
  test('contenteditable="false" is not ignored', () => {
    start();
    const d = document.createElement("div");
    d.setAttribute("contenteditable", "false");
    document.body.appendChild(d);
    key("ArrowRight", {}, d);
    expect(count()).toBe("2 / 10");
  });
});

describe("scrolling inside a slide", () => {
  test("ArrowDown scrolls an overflowing slide and keeps it", () => {
    start();
    key("ArrowRight");
    const calls = setScroll(cur(), { sh: 2000, ch: 800, st: 0 });
    key("ArrowDown");
    expect(calls.length).toBe(1);
    expect(count()).toBe("2 / 10");
  });
  test("Space and PageDown scroll by ~0.9 viewport, clamped to max", () => {
    start();
    const calls = setScroll(cur(), { sh: 2000, ch: 800, st: 0 });
    key(" ");
    expect(calls[0].top).toBeCloseTo(720);
    key("PageDown");
    expect(calls[1].top).toBeCloseTo(1200); // clamped (max = 1200)
    expect(count()).toBe("1 / 10");
  });
  for (const k of ["ArrowDown", " ", "PageDown"]) {
    test(`${JSON.stringify(k)} at the bottom edge advances one slide`, () => {
      start();
      setScroll(cur(), { sh: 2000, ch: 800, st: 1200 });
      key(k);
      expect(count()).toBe("2 / 10");
    });
  }
  test("within 1px of the bottom counts as the edge", () => {
    start();
    setScroll(cur(), { sh: 2000, ch: 800, st: 1199.5 });
    key("ArrowDown");
    expect(count()).toBe("2 / 10");
  });
  test("ArrowUp / Shift+Space / PageUp scroll up when scrolled, previous slide at top", () => {
    start();
    key("ArrowRight");
    const calls = setScroll(cur(), { sh: 2000, ch: 800, st: 1000 });
    key("ArrowUp"); key(" ", { shiftKey: true }); key("PageUp");
    expect(calls.length).toBe(3);
    expect(count()).toBe("2 / 10");
    setScroll(cur(), { sh: 2000, ch: 800, st: 0 });
    key("PageUp");
    expect(count()).toBe("1 / 10");
  });
  test("slide without overflow advances immediately on Space", () => {
    start();
    setScroll(cur(), { sh: 800, ch: 800, st: 0 });
    key(" ");
    expect(count()).toBe("2 / 10");
  });
  test("changing slide resets the new slide's scrollTop", () => {
    start();
    const next = slideEl(1);
    next.scrollTop = 500;
    key("ArrowRight");
    expect(next.scrollTop).toBe(0);
  });
  test("reduced motion: behavior auto, otherwise smooth", () => {
    mountDeck();
    const mm = mockMatchMedia({ "(prefers-reduced-motion: reduce)": true });
    init(); present();
    let calls = setScroll(cur(), { sh: 2000, ch: 800, st: 0 });
    key("ArrowDown");
    expect(calls[0].behavior).toBe("auto");
    mm.set("(prefers-reduced-motion: reduce)", false);
    key("ArrowDown");
    expect(calls[1].behavior).toBe("smooth");
  });
});

describe("fullscreen", () => {
  test("F requests fullscreen on documentElement, F again exits", () => {
    mountDeck(); const fs = mockFs(); init(); present();
    key("f");
    expect(fs.req).toBe(1);
    key("F");
    expect(fs.exit).toBe(1);
  });
  test("falls back to the webkit API", () => {
    mountDeck(); const fs = mockFs({ unprefixed: false, webkit: true }); init(); present();
    key("f");
    expect(fs.webReq).toBe(1);
    key("f");
    expect(fs.webExit).toBe(1);
  });
  test("button hidden when unsupported, F is a no-op and not prevented, presenting still works", () => {
    mountDeck(); noFs(); init(); present();
    expect($('button[aria-label="Fullscreen"]')).toBeNull();
    const e = key("f");
    expect(e.defaultPrevented).toBe(false);
    key("ArrowRight");
    expect(count()).toBe("2 / 10");
  });
  test("Fullscreen button present when supported", () => {
    mountDeck(); mockFs(); init();
    expect($('button[aria-label="Fullscreen"]')).not.toBeNull();
  });
  test("Esc when presenting and not fullscreen exits presentation", () => {
    mountDeck(); const fs = mockFs(); init(); present();
    key("Escape");
    expect(document.documentElement.classList.contains("presenting")).toBe(false);
    expect(fs.exit).toBe(0);
  });
  test("Esc while fullscreen keeps presentation mode", () => {
    mountDeck(); const fs = mockFs(); init(); present();
    fs.enter();
    key("Escape");
    expect(document.documentElement.classList.contains("presenting")).toBe(true);
  });
  test("Esc within 400 ms after leaving fullscreen is ignored, later Esc exits", () => {
    mountDeck(); const fs = mockFs(); const now = mockNow(); init(); present();
    fs.enter();
    fs.leave(); fs.fire();
    now.t += 100;
    key("Escape");
    expect(document.documentElement.classList.contains("presenting")).toBe(true);
    now.t += 400;
    key("Escape");
    expect(document.documentElement.classList.contains("presenting")).toBe(false);
  });
  test("webkitfullscreenchange behaves the same; double-fired change is harmless", () => {
    mountDeck(); const fs = mockFs({ unprefixed: false, webkit: true }); const now = mockNow(); init(); present();
    fs.enter(); fs.leave();
    fs.fire("webkitfullscreenchange"); fs.fire("fullscreenchange");
    now.t += 100;
    key("Escape");
    expect(document.documentElement.classList.contains("presenting")).toBe(true);
    now.t += 500;
    key("Escape");
    expect(document.documentElement.classList.contains("presenting")).toBe(false);
  });
  test("Esc with the fullscreen button focused exits; ArrowRight there is still ignored", () => {
    mountDeck(); mockFs(); init(); present();
    const b = $('button[aria-label="Fullscreen"]');
    key("ArrowRight", {}, b);
    expect(count()).toBe("1 / 10");
    key("Escape", {}, b);
    expect(document.documentElement.classList.contains("presenting")).toBe(false);
  });
  test("exiting presentation while fullscreen calls exitFullscreen", () => {
    mountDeck(); const fs = mockFs(); const api = init(); present();
    fs.enter();
    api.exit();
    expect(fs.exit).toBe(1);
  });
});

describe("history and hash", () => {
  test("replaceState gets the slide id; pushState never; hash not assigned", () => {
    mountDeck(); const spy = spyReplace(); const push = spyOn(window.history, "pushState");
    init(); present();
    key("ArrowRight"); key("ArrowRight");
    const last = spy.mock.calls.at(-1)!;
    expect(last[0]).toBeNull();
    expect(last[2]).toBe("/3x/?present#idea");
    expect(push).not.toHaveBeenCalled();
    expect(window.location.hash).toBe("");
  });
  test("replaceState throwing does not break navigation", () => {
    mountDeck();
    spyOn(window.history, "replaceState").mockImplementation(() => { throw new Error("SecurityError"); });
    init(); present();
    key("ArrowRight");
    expect(count()).toBe("2 / 10");
  });
  test("?present#how-many-people opens at slide 8", () => {
    mountDeck(); setURL(BASE_URL + "?present#how-many-people"); spyReplace(); init();
    expect(count()).toBe("8 / 10");
  });
  test("?present without hash opens slide 1; unknown hash falls back to slide 1", () => {
    mountDeck(); setURL(BASE_URL + "?present"); spyReplace(); init();
    expect(count()).toBe("1 / 10");
    cleanup();
    mountDeck(); setURL(BASE_URL + "?present#nope"); spyReplace(); init();
    expect(count()).toBe("1 / 10");
  });
  test("an inner id resolves to its slide via closest", () => {
    mountDeck(); setURL(BASE_URL + "?present#inner"); spyReplace(); init();
    expect(count()).toBe("7 / 10");
  });
  test("#coin-flip without ?present stays in normal mode", () => {
    mountDeck(); setURL(BASE_URL + "#coin-flip"); init();
    expect(document.documentElement.classList.contains("presenting")).toBe(false);
  });
  test("exit drops present from the URL and keeps #id", () => {
    mountDeck(); const spy = spyReplace(); const api = init(); present();
    key("ArrowRight"); key("ArrowRight");
    api.exit();
    expect(spy.mock.calls.at(-1)![2]).toBe("/3x/#idea");
  });
});

describe("focus and video", () => {
  test("focus moves to the new slide's heading on go and on exit", () => {
    mountDeck(); const api = init(); present();
    key("ArrowRight"); key("ArrowRight");
    expect(document.activeElement).toBe(slideEl(2).querySelector("h2"));
    api.exit();
    expect(document.activeElement).toBe(slideEl(2).querySelector("h2"));
  });
  test("changing slide pauses the previous slide's video", () => {
    mountDeck();
    const v: any = document.querySelector("video");
    let paused = 0;
    v.pause = () => { paused++; };
    init(); present();
    key("ArrowRight");
    expect(paused).toBe(1);
  });

  for (const [scenario, suffix, reduced, saveData, expected] of [
    ["normal visit", "", false, false, 1],
    ["intro link", "#intro", false, false, 1],
    ["presentation", "?present", false, false, 0],
    ["deep link", "#idea", false, false, 0],
    ["reduced motion", "", true, false, 0],
    ["data saver", "", false, true, 0],
  ] as const) {
    test(`muted intro playback on ${scenario}`, () => {
      mountDeck();
      setURL(BASE_URL + suffix);
      mockMatchMedia({ "(prefers-reduced-motion: reduce)": reduced });
      const previous = Object.getOwnPropertyDescriptor(window.navigator, "connection");
      Object.defineProperty(window.navigator, "connection", { configurable: true, value: { saveData } });
      try {
        const video = document.querySelector("video")!;
        const play = spyOn(video, "play").mockImplementation(async () => {});
        init();
        expect(play).toHaveBeenCalledTimes(expected);
        if (expected) expect(video.muted).toBe(true);
      } finally {
        if (previous) Object.defineProperty(window.navigator, "connection", previous);
        else delete (window.navigator as any).connection;
      }
    });
  }
});

describe("swipe", () => {
  test("left swipe goes next, right swipe goes previous", () => {
    start();
    swipe(-80, 10);
    expect(count()).toBe("2 / 10");
    swipe(80, 10);
    expect(count()).toBe("1 / 10");
  });
  test("59 px ignored, 60 px accepted", () => {
    start();
    swipe(-59, 0);
    expect(count()).toBe("1 / 10");
    swipe(-60, 0);
    expect(count()).toBe("2 / 10");
  });
  test("not more than twice the vertical distance is ignored; mostly vertical ignored", () => {
    start();
    swipe(-70, 40);
    swipe(-20, 200);
    expect(count()).toBe("1 / 10");
  });
  test("starting inside a horizontally scrollable table is ignored", () => {
    start();
    key("ArrowRight"); key("ArrowRight"); key("ArrowRight"); // side-by-side
    const tw: any = $("#tw");
    Object.defineProperty(tw, "scrollWidth", { value: 900, configurable: true });
    Object.defineProperty(tw, "clientWidth", { value: 400, configurable: true });
    swipe(-100, 0, $("#cell"));
    expect(count()).toBe("4 / 10");
  });
  test("a table that does not overflow does not block the swipe", () => {
    start();
    key("ArrowRight"); key("ArrowRight"); key("ArrowRight");
    const tw: any = $("#tw");
    Object.defineProperty(tw, "scrollWidth", { value: 400, configurable: true });
    Object.defineProperty(tw, "clientWidth", { value: 400, configurable: true });
    swipe(-100, 0, $("#cell"));
    expect(count()).toBe("5 / 10");
  });
  test("starting on video is ignored", () => {
    start();
    swipe(-100, 0, document.querySelector("video"));
    expect(count()).toBe("1 / 10");
  });
  test("two-finger touch is ignored", () => {
    start();
    touch("touchstart", 200, 200, document.body, { touches: [{ clientX: 1, clientY: 1 }, { clientX: 2, clientY: 2 }] });
    touch("touchend", 100, 200, document.body);
    expect(count()).toBe("1 / 10");
  });
  test("touchcancel resets", () => {
    start();
    touch("touchstart", 200, 200, document.body);
    touch("touchcancel", 200, 200, document.body);
    touch("touchend", 100, 200, document.body);
    expect(count()).toBe("1 / 10");
  });
  test("touch in normal mode is ignored", () => {
    mountDeck(); init();
    swipe(-100, 0);
    expect(document.querySelector(".is-current")).toBeNull();
  });
});

describe("table of contents", () => {
  test("below 1100px the TOC loses open and gains ready", () => {
    mountDeck(); mockMatchMedia({ "(min-width: 1100px)": false }); init();
    const toc = $("details.toc");
    expect(toc.open).toBe(false);
    expect(toc.classList.contains("ready")).toBe(true);
  });
  test("at or above 1100px the TOC stays open", () => {
    mountDeck(); mockMatchMedia({ "(min-width: 1100px)": true }); init();
    expect($("details.toc").open).toBe(true);
  });
  test("a media query change toggles open", () => {
    mountDeck(); const mm = mockMatchMedia({ "(min-width: 1100px)": false }); init();
    mm.set("(min-width: 1100px)", true);
    expect($("details.toc").open).toBe(true);
    mm.set("(min-width: 1100px)", false);
    expect($("details.toc").open).toBe(false);
  });
  test("works with the legacy addListener API", () => {
    mountDeck(); const mm = mockMatchMediaLegacy({ "(min-width: 1100px)": false }); init();
    expect($("details.toc").open).toBe(false);
    mm.set("(min-width: 1100px)", true);
    expect($("details.toc").open).toBe(true);
  });
  test("highlight: intersecting slide gets aria-current, previous cleared", () => {
    mountDeck(); const io = mockIO(); init();
    io.fire([["idea", true]]);
    expect($('a[href="#idea"]').getAttribute("aria-current")).toBe("true");
    io.fire([["idea", false], ["side-by-side", true]]);
    expect($('a[href="#idea"]').hasAttribute("aria-current")).toBe(false);
    expect($('a[href="#side-by-side"]').getAttribute("aria-current")).toBe("true");
  });
  test("highlight: a slide without TOC link clears all", () => {
    mountDeck(); const io = mockIO(); init();
    io.fire([["idea", true]]);
    io.fire([["idea", false], ["curve", true]]);
    expect(document.querySelectorAll("[aria-current]").length).toBe(0);
  });
  test("highlight callbacks are ignored while presenting", () => {
    mountDeck(); const io = mockIO(); init(); present();
    io.fire([["idea", true]]);
    expect(document.querySelectorAll("[aria-current]").length).toBe(0);
  });
  test("no crash without IntersectionObserver", () => {
    mountDeck(); noIO();
    expect(() => init()).not.toThrow();
  });
  test("Present opens at the highlighted slide when scrolled", () => {
    mountDeck(); const io = mockIO(); init();
    io.fire([["mistakes", true]]);
    Object.defineProperty(window, "scrollY", { value: 500, configurable: true });
    present();
    Object.defineProperty(window, "scrollY", { value: 0, configurable: true });
    expect(cur().id).toBe("mistakes");
  });
});

describe("post-build fixes", () => {
  test("IntersectionObserver gets the expected rootMargin", () => {
    mountDeck(); const io = mockIO(); init();
    expect(io.box.opts).toEqual({ rootMargin: "-35% 0px -60% 0px" });
  });
  test("TOC link click closes the TOC below 1100px, not above", () => {
    mountDeck(); const mm = mockMatchMedia({ "(min-width: 1100px)": false }); init();
    const toc = $("details.toc");
    toc.open = true;
    $('a[href="#idea"]').click();
    expect(toc.open).toBe(false);
    mm.set("(min-width: 1100px)", true);
    $('a[href="#idea"]').click();
    expect(toc.open).toBe(true);
  });
  test("hashchange while presenting jumps to that slide; ignored otherwise", () => {
    mountDeck(); spyReplace(); init();
    setURL(BASE_URL + "#mistakes");
    window.dispatchEvent(new Event("hashchange"));
    expect(document.querySelector(".is-current")).toBeNull();
    present();
    setURL(BASE_URL + "#mistakes");
    window.dispatchEvent(new Event("hashchange"));
    expect(count()).toBe("5 / 10");
  });
  test("head script already added html.presenting with ?present: init still marks a slide current", () => {
    mountDeck(); setURL(BASE_URL + "?present#coin-flip"); spyReplace();
    document.documentElement.className = "js presenting";
    init();
    expect(cur().id).toBe("coin-flip");
    expect(count()).toBe("9 / 10");
  });
  for (const name of ["video", "summary", "a"]) {
    test(`Esc on ${name} exits presentation`, () => {
      mountDeck(); init(); present();
      let t: any = document.querySelector(name);
      if (!t) { t = document.createElement(name); document.body.appendChild(t); }
      key("Escape", {}, t);
      expect(document.documentElement.classList.contains("presenting")).toBe(false);
    });
  }
  test("repeat Home, End and F are ignored", () => {
    mountDeck(); const fs = mockFs(); init(); present();
    key("ArrowRight"); key("ArrowRight");
    key("End", { repeat: true });
    key("Home", { repeat: true });
    key("f", { repeat: true });
    expect(count()).toBe("3 / 10");
    expect(fs.req).toBe(0);
  });
  test("exit scrolls with behavior instant", () => {
    mountDeck(); const api = init(); present();
    const calls: any[] = [];
    slideEl(0).scrollIntoView = (o: any) => calls.push(o);
    api.exit();
    expect(calls[0].behavior).toBe("instant");
  });
  test("enter failure removes presenting and rethrows", () => {
    mountDeck(); const api = init();
    const orig = window.scrollTo;
    (window as any).scrollTo = () => { throw new Error("boom"); };
    try {
      expect(() => api.enter(0)).toThrow("boom");
    } finally { (window as any).scrollTo = orig; }
    expect(document.documentElement.classList.contains("presenting")).toBe(false);
    expect(document.querySelector(".is-current")).toBeNull();
  });
});
