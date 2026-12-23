/* Presentation mode, table-of-contents behaviour and slide navigation for the 3X page. */
(function (root) {
  'use strict';

  var SKIP = 'a,button,summary,input,select,textarea,video,[contenteditable]:not([contenteditable="false"])';

  function initDeck(doc, win) {
    doc = doc || document;
    win = win || window;
    var html = doc.documentElement;

    // First: tell the head script we ran, and restore `js` if its timeout already dropped it.
    win.deckReady = true;
    html.classList.add('js');
    if (html.__deck) html.__deck.destroy();

    var offs = [], timers = [];
    var slides = [].slice.call(doc.querySelectorAll('.slide'));
    var n = slides.length;
    var cur = 0, active = 0, presenting = false, fsExitAt = 0, io = null, idleT = null;
    var vis = {};
    var els = {};
    var touch = null;

    function on(t, ev, fn, o) {
      t.addEventListener(ev, fn, o);
      offs.push(function () { t.removeEventListener(ev, fn, o); });
    }
    function mq(q) { return win.matchMedia ? win.matchMedia(q) : null; }
    function listen(m, fn) {
      if (!m) return;
      if (m.addEventListener) on(m, 'change', fn);
      else if (m.addListener) { m.addListener(fn); offs.push(function () { m.removeListener && m.removeListener(fn); }); }
    }
    function el(tag, cls, text) {
      var e = doc.createElement(tag);
      if (cls) e.className = cls;
      if (text) e.textContent = text;
      return e;
    }
    function fsEl() { return doc.fullscreenElement || doc.webkitFullscreenElement; }
    var fsOK = !!(doc.fullscreenEnabled || doc.webkitFullscreenEnabled);

    try {
      // ---- TOC: collapsed below 1100px, open above
      var toc = doc.querySelector('details.toc');
      var wide = mq('(min-width: 1100px)');
      var syncToc = function () {
        if (!toc) return;
        toc.open = wide ? wide.matches : true;
        toc.classList.add('ready');
      };
      syncToc();
      listen(wide, syncToc);
      if (toc) {
        on(toc, 'click', function (e) {
          var a = e.target && e.target.closest && e.target.closest('a');
          if (a && wide && !wide.matches) toc.open = false;
        });
      }

      // ---- TOC highlight
      var linkFor = {};
      [].forEach.call(doc.querySelectorAll('nav a[href^="#"]'), function (a) { linkFor[a.getAttribute('href').slice(1)] = a; });
      var mark = function (idx) {
        active = idx;
        var id = slides[idx] && slides[idx].id;
        [].forEach.call(doc.querySelectorAll('nav a[aria-current]'), function (a) { a.removeAttribute('aria-current'); });
        if (id && linkFor[id]) linkFor[id].setAttribute('aria-current', 'true');
      };
      if (win.IntersectionObserver && n) {
        io = new win.IntersectionObserver(function (entries) {
          entries.forEach(function (en) { vis[en.target.id] = en.isIntersecting; });
          if (presenting) return;
          var last = -1;
          slides.forEach(function (s, i) { if (vis[s.id]) last = i; });
          if (last >= 0) mark(last);
        }, { rootMargin: '-35% 0px -60% 0px' });
        slides.forEach(function (s) { io.observe(s); });
      }

      // ---- UI
      var ui = el('div', 'deck-ui');
      var progress = el('div', 'deck-progress');
      progress.setAttribute('aria-hidden', 'true');
      els.fill = el('i');
      progress.appendChild(els.fill);
      var bar = el('div', 'deck-bar');
      bar.setAttribute('role', 'group');
      bar.setAttribute('aria-label', 'Presentation controls');
      var btn = function (label, text, cls) {
        var b = el('button', cls || '', text);
        b.type = 'button';
        b.setAttribute('aria-label', label);
        return b;
      };
      els.prev = btn('Previous slide', '‹');
      els.next = btn('Next slide', '›');
      els.count = el('span', 'deck-count');
      els.count.setAttribute('aria-live', 'polite');
      els.count.setAttribute('aria-atomic', 'true');
      els.fs = fsOK ? btn('Fullscreen', 'Fullscreen', 'txt') : null;
      if (els.fs) els.fs.setAttribute('aria-pressed', 'false');
      els.exit = btn('Exit presentation', 'Exit', 'txt');
      bar.appendChild(els.prev);
      bar.appendChild(els.count);
      bar.appendChild(els.next);
      if (els.fs) bar.appendChild(els.fs);
      bar.appendChild(els.exit);
      ui.appendChild(progress);
      ui.appendChild(bar);
      doc.body.appendChild(ui);

      els.present = el('button', 'present');
      els.present.type = 'button';
      var glyph = el('span', '', '▶');
      glyph.setAttribute('aria-hidden', 'true');
      els.present.appendChild(glyph);
      els.present.appendChild(doc.createTextNode(' Present'));
      var slot = doc.querySelector('.present-slot') || doc.querySelector('.lede');
      if (slot && slot.className.indexOf('present-slot') >= 0) slot.appendChild(els.present);
      else if (slot) slot.parentNode.insertBefore(els.present, slot.nextSibling);
      else doc.body.insertBefore(els.present, doc.body.firstChild);
    } catch (err) {
      html.classList.remove('js', 'presenting');
      throw err;
    }

    // ---- navigation
    function url(id, pres) {
      var parts = win.location.search.replace(/^\?/, '').split('&').filter(function (p) { return p && !/^present(=|$)/.test(p); });
      if (pres) parts.push('present');
      return win.location.pathname + (parts.length ? '?' + parts.join('&') : '') + (id ? '#' + id : '');
    }
    function replace(u) { try { win.history.replaceState(null, '', u); } catch (e) { /* Safari rate limit, file: */ } }
    function focusHead(s) {
      var h = s.querySelector('[tabindex="-1"]');
      if (!h) { s.setAttribute('tabindex', '-1'); h = s; }
      try { h.focus({ preventScroll: true }); } catch (e) { h.focus(); }
    }
    function pauseVideos(s) {
      [].forEach.call(s.querySelectorAll('video'), function (v) { if (v.pause) v.pause(); });
    }
    function go(i) {
      i = Math.max(0, Math.min(n - 1, i));
      var s = slides[i];
      if (!s) return;
      if (i !== cur) pauseVideos(slides[cur]);
      slides.forEach(function (x) { x.classList.remove('is-current'); });
      cur = i;
      s.classList.add('is-current');
      s.scrollTop = 0;
      els.count.textContent = (i + 1) + ' / ' + n;
      els.prev.disabled = i === 0;
      els.next.disabled = i === n - 1;
      els.fill.style.transform = 'scaleX(' + (i + 1) / n + ')';
      replace(url(s.id, true));
      focusHead(s);
    }
    function exitFs() {
      var x = doc.exitFullscreen || doc.webkitExitFullscreen;
      if (x) { var p = x.call(doc); if (p && p.catch) p.catch(function () {}); }
    }
    function enter(i) {
      try {
        presenting = true;
        html.classList.add('presenting');
        if (win.scrollTo) win.scrollTo(0, 0);
        wake();
        go(i == null ? 0 : i);
      } catch (err) {
        presenting = false;
        html.classList.remove('presenting');
        slides.forEach(function (x) { x.classList.remove('is-current'); });
        throw err;
      }
    }
    function exit() {
      presenting = false;
      html.classList.remove('presenting', 'idle');
      if (idleT) { win.clearTimeout(idleT); idleT = null; }
      if (fsEl()) exitFs();
      var s = slides[cur];
      s.classList.remove('is-current');
      replace(url(s.id, false));
      if (s.scrollIntoView) s.scrollIntoView({ block: 'start', behavior: 'instant' });
      focusHead(s);
    }
    function fsToggle() {
      var d = doc.documentElement, r = d.requestFullscreen || d.webkitRequestFullscreen;
      if (fsEl()) exitFs();
      else if (r) { var p = r.call(d); if (p && p.catch) p.catch(function () {}); }
    }
    function onFs() {
      var on_ = !!fsEl();
      if (els.fs) els.fs.setAttribute('aria-pressed', String(on_));
      if (!on_) fsExitAt = Date.now();
      wake();
    }
    function wake() {
      html.classList.remove('idle');
      if (idleT) { win.clearTimeout(idleT); idleT = null; }
      if (presenting && fsEl()) idleT = win.setTimeout(function () { html.classList.add('idle'); }, 3000);
    }
    function reduced() { var m = mq('(prefers-reduced-motion: reduce)'); return !!(m && m.matches); }

    on(doc, 'fullscreenchange', onFs);
    on(doc, 'webkitfullscreenchange', onFs);
    ['mousemove', 'pointerdown', 'touchstart'].forEach(function (ev) { on(doc, ev, wake, { passive: true }); });

    function onKey(e) {
      if (!presenting) return;
      wake();
      if (e.defaultPrevented || e.isComposing || e.ctrlKey || e.metaKey || e.altKey) return;
      var t = e.target, k = e.key, s = slides[cur];
      var skip = t && t.closest && t.closest(SKIP);
      if (skip && !(k === 'Escape' && /^(BUTTON|VIDEO|SUMMARY|A)$/.test(skip.tagName))) return;
      var down = k === 'ArrowDown' || k === 'PageDown' || (k === ' ' && !e.shiftKey);
      var up = k === 'ArrowUp' || k === 'PageUp' || (k === ' ' && e.shiftKey);
      if (k === 'ArrowRight') { if (!e.repeat) go(cur + 1); }
      else if (k === 'ArrowLeft') { if (!e.repeat) go(cur - 1); }
      else if (k === 'Home') { if (!e.repeat) go(0); }
      else if (k === 'End') { if (!e.repeat) go(n - 1); }
      else if (k === 'f' || k === 'F') { if (!fsOK || e.repeat) return; fsToggle(); }
      else if (k === 'Escape') {
        if (fsEl() || Date.now() - fsExitAt < 400) return;
        exit();
      } else if (down || up) {
        var max = s.scrollHeight - s.clientHeight;
        var step = k.indexOf('Arrow') === 0 ? 80 : s.clientHeight * 0.9;
        if (down ? s.scrollTop < max - 1 : s.scrollTop > 0) {
          var top = Math.max(0, Math.min(max, s.scrollTop + (down ? step : -step)));
          if (s.scrollTo) s.scrollTo({ top: top, behavior: reduced() ? 'auto' : 'smooth' });
          else s.scrollTop = top;
        } else if (!e.repeat) go(cur + (down ? 1 : -1));
      } else return;
      e.preventDefault();
    }
    on(doc, 'keydown', onKey);

    // ---- swipe
    on(doc, 'touchstart', function (e) {
      touch = null;
      if (!presenting || !e.touches || e.touches.length !== 1) return;
      var t = e.touches[0], target = e.target;
      if (target && target.closest && target.closest('video,input,[role="slider"]')) return;
      for (var x = target; x && x !== slides[cur] && x.nodeType === 1; x = x.parentElement) {
        if (x.scrollWidth > x.clientWidth + 1) return;
      }
      touch = { x: t.clientX, y: t.clientY };
    }, { passive: true });
    on(doc, 'touchend', function (e) {
      var st = touch;
      touch = null;
      if (!st || !presenting) return;
      var t = e.changedTouches && e.changedTouches[0];
      if (!t) return;
      var dx = t.clientX - st.x, dy = t.clientY - st.y;
      if (Math.abs(dx) >= 60 && Math.abs(dx) > 2 * Math.abs(dy)) go(cur + (dx < 0 ? 1 : -1));
    }, { passive: true });
    on(doc, 'touchcancel', function () { touch = null; }, { passive: true });

    // ---- buttons
    on(els.prev, 'click', function () { go(cur - 1); });
    on(els.next, 'click', function () { go(cur + 1); });
    on(els.exit, 'click', exit);
    if (els.fs) on(els.fs, 'click', function () { fsToggle(); focusHead(slides[cur]); });
    on(els.present, 'click', function () {
      enter((win.scrollY || 0) > 0 ? active : 0);
    });

    // ---- hash changes while presenting
    on(win, 'hashchange', function () {
      if (!presenting) return;
      var h = win.location.hash.slice(1), t = h && doc.getElementById(h), s = t && t.closest('.slide');
      var i = s ? slides.indexOf(s) : -1;
      if (i >= 0 && i !== cur) go(i);
    });

    var api = {
      go: go, enter: enter, exit: exit,
      get index() { return cur; },
      get presenting() { return presenting; },
      destroy: function () {
        offs.forEach(function (f) { f(); });
        offs = [];
        if (io) io.disconnect();
        if (idleT) win.clearTimeout(idleT);
        timers.forEach(function (t) { win.clearTimeout(t); });
        slides.forEach(function (s) { s.classList.remove('is-current'); });
        [].forEach.call(doc.querySelectorAll('nav a[aria-current]'), function (a) { a.removeAttribute('aria-current'); });
        html.classList.remove('presenting', 'idle');
        if (els.present.parentNode) els.present.parentNode.removeChild(els.present);
        if (ui.parentNode) ui.parentNode.removeChild(ui);
        if (html.__deck === api) delete html.__deck;
      }
    };
    html.__deck = api;

    var h = win.location.hash.slice(1), target = h && doc.getElementById(h), sl = target && target.closest('.slide');
    if (/[?&]present(=|&|$)/.test(win.location.search)) enter(Math.max(0, slides.indexOf(sl)));

    // Start once on a normal visit. Keep native controls available if autoplay is blocked.
    var video = doc.querySelector('#intro video');
    var connection = win.navigator.connection;
    if (video && !presenting && (!h || h === 'intro') && !reduced() && !(connection && connection.saveData)) {
      video.muted = true;
      var playback = video.play();
      if (playback) playback.catch(function () {});
    }
    return api;
  }

  root.initDeck = initDeck;
  if (typeof module === 'object' && module.exports) module.exports = { initDeck: initDeck };
  else if (root.document) initDeck(root.document, root);
})(typeof window !== 'undefined' ? window : this);
