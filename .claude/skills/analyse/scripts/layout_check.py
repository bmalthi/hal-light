#!/usr/bin/env python3
"""Measure a finished HTML deliverable in headless Chrome and list exact layout faults.

verify_brief.py checks what the HTML contains; preview_brief.py makes PNGs to look at.
Neither tells you *which* element overflows or *which* two labels collide. This loads a
document brief.html or a Marp slide deck .html in Chrome, measures the real layout, and
prints one line per fault so each can be fixed from the list instead of found by eye.

Checks (all measured on the rendered page):
  1. Page bleed (documents): the page scrolls sideways; lists the outermost elements that
     poke past the 1024 px viewport.
  2. Clipped container: an element with overflow hidden/clip whose content is bigger than
     its box (overflow auto/scroll is ignored as an intentional scroller). In decks, also
     any element that extends past its slide's edge, and slides whose content overflows.
  3. Chart text collisions: two text labels inside a chart SVG whose boxes overlap, or a
     label that sticks out of its SVG. Rotated text is skipped.
  4. Small chart text (decks): chart text that renders under 10 pt (13.33 px) on the slide.
  5. Orphan headline: an h1 that wraps onto two or more lines with one word alone on the
     last line.

Not checked: whether a chart tells the right story, colour meaning, visual balance, the
phone layout or print layout, or anything that needs judgement. Those stay for the one PNG
look. A clean result means the geometry above is fine, not that the page is good.

A deck is detected like verify_brief.py does (Marp's div.marpit / svg[data-marpit-svg]).
For decks the slides are laid out at their native 1280 x 720; Marp's own scripts are
removed from a temporary copy so they cannot fight the measurement. The copy lives in
<html folder>/scratch/ and is deleted afterwards. The original file is never changed.

Usage:
  uv run layout_check.py <run>/brief.html
  uv run layout_check.py <run>/deck.html --chrome "/path/to/Chrome"
  (Chrome defaults to /Applications/Google Chrome.app/..., or set env CHROME_PATH.)

Output: one line per fault, `where | check | detail`, then a final line
`ok: <n> elements checked, 0 layout faults` or `fail: <k> layout faults`.

Exit codes: 0 no faults, 1 faults found, 2 could not measure (Chrome missing or failed,
no result written). Exit 2 is never a pass: report that layout was not measured.
"""

from __future__ import annotations

import argparse
import html as htmllib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

DEFAULT_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
MARP_DECK_RE = re.compile(r'<div\s+class="marpit"|<svg[^>]*\bdata-marpit-svg\b', re.I)
HEAD_END = re.compile(r"</head\s*>", re.I)
BODY_END = re.compile(r"</body\s*>", re.I)
SCRIPT_RE = re.compile(r"<script\b[^>]*>.*?</script\s*>", re.I | re.S)
RESULT_RE = re.compile(r'<pre id="layout-check-result"[^>]*>(.*?)</pre>', re.S)
TIMEOUT_S = 60

DECK_CSS = """
svg[data-marpit-svg]{display:block!important;width:1280px!important;height:720px!important;
position:static!important;content-visibility:visible!important;opacity:1!important;
transform:none!important;pointer-events:none!important}
html,body{height:auto!important;overflow:visible!important}
"""

MEASURE_JS = r"""
(function () {
var DECK = __DECK__;

function measure() {
  var out = [];
  var checked = 0;
  var seq = 0;
  var vw = window.innerWidth;
  var sections = [];
  if (DECK) {
    sections = Array.prototype.slice.call(document.querySelectorAll('svg[data-marpit-svg] > foreignObject > section'));
    if (!sections.length) sections = Array.prototype.slice.call(document.querySelectorAll('section'));
  }
  var headings = Array.prototype.slice.call(document.querySelectorAll('h1,h2,h3'));

  function trunc(s, n) { s = (s || '').replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n - 1) + '…' : s; }
  function r1(x) { return Math.round(x * 10) / 10; }
  function chartSvgOf(el) {
    var s = el.closest('svg');
    return (s && !s.hasAttribute('data-marpit-svg')) ? s : null;
  }
  function visible(el) {
    if (el.checkVisibility) return el.checkVisibility({opacityProperty: true, visibilityProperty: true});
    return true;
  }
  function slideNo(el) {
    var s = el.closest('section');
    var i = sections.indexOf(s);
    return i;
  }
  function locate(el) {
    if (DECK) { var i = slideNo(el); return i >= 0 ? 'slide ' + (i + 1) : 'slide ?'; }
    var best = null;
    for (var k = 0; k < headings.length; k++) {
      var h = headings[k];
      if (h === el) { best = h; break; }
      if (h.compareDocumentPosition(el) & 4) best = h; else break;
    }
    return best ? 'under "' + trunc(best.textContent, 40) + '"' : 'top of page';
  }
  function desc(el) {
    var t = el.tagName.toLowerCase();
    var c = ((el.getAttribute && el.getAttribute('class')) || '').trim().split(/\s+/)[0];
    var tx = trunc(el.textContent, 30);
    return t + (c ? '.' + c : '') + (tx ? ' "' + tx + '"' : '');
  }
  function add(el, kind, detail, slideOverride) {
    var s = DECK ? (slideOverride !== undefined ? slideOverride : slideNo(el)) : 0;
    out.push({s: s, q: seq++, loc: DECK ? 'slide ' + (s + 1) : locate(el), kind: kind, detail: detail});
  }
  function clipsAncestor(el, limit) {
    // a clipping/scrolling ancestor (below limit) that itself fits inside the viewport
    for (var p = el.parentElement; p && p !== limit; p = p.parentElement) {
      var cs = getComputedStyle(p);
      if (/^(hidden|clip|auto|scroll)$/.test(cs.overflowX)) return true;
    }
    return false;
  }

  var all = Array.prototype.slice.call(document.body.querySelectorAll('*'));
  var htmlEls = all.filter(function (el) { return el instanceof HTMLElement && !chartSvgOf(el); });
  checked += htmlEls.length;

  // 1. page bleed (documents)
  if (!DECK && document.documentElement.scrollWidth > vw + 2) {
    var reported = [];
    htmlEls.forEach(function (el) {
      if (el === document.body) return;
      if (reported.some(function (r) { return r.contains(el); })) return;
      var rc = el.getBoundingClientRect();
      if (rc.width === 0 && rc.height === 0) return;
      if (rc.right <= vw + 2) return;
      if (!visible(el)) return;
      if (clipsAncestor(el, document.body)) return;
      var cs = getComputedStyle(el);
      if (cs.position === 'fixed') return;
      reported.push(el);
      add(el, 'page bleed', desc(el) + ' right edge ' + r1(rc.right) + ' px > viewport ' + vw + ' px (+' + r1(rc.right - vw) + ')');
    });
    if (!reported.length) {
      out.push({s: 0, q: seq++, loc: 'page', kind: 'page bleed',
        detail: 'scrollWidth ' + document.documentElement.scrollWidth + ' px > viewport ' + vw + ' px (no single element found)'});
    }
  }

  // 2. clipped containers
  htmlEls.forEach(function (el) {
    if (el === document.body) return;
    var cs = getComputedStyle(el);
    var cx = /^(hidden|clip)$/.test(cs.overflowX);
    var cy = /^(hidden|clip)$/.test(cs.overflowY);
    if (!cx && !cy) return;
    if (cs.display === 'inline' || cs.display === 'none' || cs.display === 'contents') return;
    var isSection = DECK && sections.indexOf(el) >= 0;
    if (!isSection) {
      if (el.clientWidth <= 1 || el.clientHeight <= 1) return; // visually-hidden utility boxes
      if (!visible(el)) return;
      if (cs.webkitLineClamp && cs.webkitLineClamp !== 'none') return; // deliberate clamp
    }
    var parts = [];
    if (cx && el.scrollWidth > el.clientWidth + 2) parts.push('content ' + el.scrollWidth + ' px wide in a ' + el.clientWidth + ' px box (+' + (el.scrollWidth - el.clientWidth) + ' clipped)');
    if (cy && el.scrollHeight > el.clientHeight + 2) parts.push('content ' + el.scrollHeight + ' px tall in a ' + el.clientHeight + ' px box (+' + (el.scrollHeight - el.clientHeight) + ' clipped)');
    if (parts.length) add(el, 'clipped container', desc(el) + ' overflow:' + cs.overflowX + '/' + cs.overflowY + ': ' + parts.join('; '));
  });

  if (DECK) {
    sections.forEach(function (sec, si) {
      var sr = sec.getBoundingClientRect();
      function walk(parent) {
        for (var c = parent.firstElementChild; c; c = c.nextElementSibling) {
          var isSvg = c instanceof SVGElement;
          if (!(c instanceof HTMLElement) && !isSvg) continue;
          if (!visible(c)) continue;
          var rc = c.getBoundingClientRect();
          var cs = getComputedStyle(c);
          if (cs.display !== 'contents' && (rc.width > 0 || rc.height > 0)) {
            var over = [];
            if (rc.right > sr.right + 2) over.push('right +' + r1(rc.right - sr.right));
            if (rc.bottom > sr.bottom + 2) over.push('bottom +' + r1(rc.bottom - sr.bottom));
            if (rc.left < sr.left - 2) over.push('left -' + r1(sr.left - rc.left));
            if (rc.top < sr.top - 2) over.push('top -' + r1(sr.top - rc.top));
            if (over.length) { add(c, 'past slide edge', desc(c) + ' extends beyond the slide: ' + over.join(', ') + ' px', si); continue; }
          }
          if (isSvg) continue;
          if (/^(hidden|clip|auto|scroll)$/.test(cs.overflowX) || /^(hidden|clip|auto|scroll)$/.test(cs.overflowY)) continue;
          walk(c);
        }
      }
      walk(sec);
    });
  }

  // 3 + 4. chart text
  var svgs = Array.prototype.slice.call(document.querySelectorAll('svg:not([data-marpit-svg])')).filter(function (s) {
    return !(s.parentElement && s.parentElement.closest('svg:not([data-marpit-svg])'));
  });
  var smallSeen = {};
  svgs.forEach(function (svg) {
    var leaves = [];
    Array.prototype.forEach.call(svg.querySelectorAll('tspan, text'), function (el) {
      var tag = el.tagName.toLowerCase();
      if (el.querySelector('tspan')) return;
      var txt = (el.textContent || '').replace(/\s+/g, ' ').trim();
      if (!txt) return;
      if (!visible(el)) return;
      var textEl = tag === 'text' ? el : el.closest('text');
      var ctm = textEl && textEl.getScreenCTM ? textEl.getScreenCTM() : null;
      var rc = el.getBoundingClientRect();
      if (rc.width === 0 && rc.height === 0) return;
      var scale = ctm ? Math.hypot(ctm.a, ctm.b) : 1;
      var fs = parseFloat(getComputedStyle(el).fontSize) * scale;
      var rotated = ctm ? (Math.abs(ctm.b) > 0.01 || Math.abs(ctm.c) > 0.01) : false;
      leaves.push({el: el, text: txt, textEl: textEl, rc: rc, fs: fs, rotated: rotated});
    });
    checked += leaves.length;
    var sr = svg.getBoundingClientRect();
    var where = DECK ? slideNo(svg) : 0;

    // 3a. overlaps
    var flat = leaves.filter(function (l) { return !l.rotated; });
    for (var i = 0; i < flat.length; i++) {
      for (var j = i + 1; j < flat.length; j++) {
        var a = flat[i], b = flat[j];
        if (a.textEl === b.textEl) continue;
        var ox = Math.min(a.rc.right, b.rc.right) - Math.max(a.rc.left, b.rc.left);
        if (ox <= 2) continue;
        var oy = Math.min(a.rc.bottom, b.rc.bottom) - Math.max(a.rc.top, b.rc.top);
        if (oy > 0.35 * Math.min(a.fs, b.fs)) {
          add(svg, 'chart text overlap', '"' + trunc(a.text, 28) + '" × "' + trunc(b.text, 28) + '" (' + Math.round(ox) + '×' + Math.round(oy) + ' px)', where);
        }
      }
    }
    // 3b. outside the svg
    flat.forEach(function (l) {
      var out4 = [];
      if (l.rc.left < sr.left - 4) out4.push('left ' + r1(sr.left - l.rc.left));
      if (l.rc.right > sr.right + 4) out4.push('right ' + r1(l.rc.right - sr.right));
      if (l.rc.top < sr.top - 4) out4.push('top ' + r1(sr.top - l.rc.top));
      if (l.rc.bottom > sr.bottom + 4) out4.push('bottom ' + r1(l.rc.bottom - sr.bottom));
      if (out4.length) add(svg, 'chart text outside svg', '"' + trunc(l.text, 28) + '" sticks out of its chart: ' + out4.join(', ') + ' px', where);
    });
    // 4. small text (decks)
    if (DECK) {
      leaves.forEach(function (l) {
        if (l.fs < 13.33) {
          // one line per slide: the fix is a chart width in chart_specs.json, not per label
          var key = String(where);
          if (smallSeen[key]) {
            var e0 = smallSeen[key];
            e0.n++;
            if (l.fs < e0.fs) { e0.fs = l.fs; e0.text = l.text; }
            return;
          }
          smallSeen[key] = {n: 1, where: where, fs: l.fs, text: l.text, svg: svg};
        }
      });
    }
  });
  Object.keys(smallSeen).forEach(function (k) {
    var e = smallSeen[k];
    add(e.svg, 'small chart text', e.n + ' label(s) under 10 pt, smallest ' + r1(e.fs * 0.75) + ' pt ("' + trunc(e.text, 28) + '"); set a smaller chart width in chart_specs.json so it scales up (packaging.md sizing)', e.where);
  });

  // 5. orphan h1
  Array.prototype.forEach.call(document.querySelectorAll('h1'), function (h) {
    if (!visible(h)) return;
    var cs = getComputedStyle(h);
    var fsz = parseFloat(cs.fontSize);
    var lh = parseFloat(cs.lineHeight);
    if (isNaN(lh)) lh = 1.2 * fsz;
    var words = [];
    var tw = document.createTreeWalker(h, NodeFilter.SHOW_TEXT);
    var n;
    while ((n = tw.nextNode())) {
      var re = /\S+/g, m, s = n.nodeValue;
      while ((m = re.exec(s))) {
        var rg = document.createRange();
        rg.setStart(n, m.index);
        rg.setEnd(n, m.index + m[0].length);
        var rs = rg.getClientRects();
        if (rs.length) words.push({t: m[0], top: rs[0].top});
      }
    }
    if (words.length < 2) return;
    var lines = [[words[0]]];
    var top = words[0].top;
    for (var w = 1; w < words.length; w++) {
      if (words[w].top > top + 0.5 * lh) { lines.push([words[w]]); top = words[w].top; }
      else lines[lines.length - 1].push(words[w]);
    }
    checked += 1;
    if (lines.length >= 2 && lines[lines.length - 1].length === 1) {
      add(h, 'orphan headline', 'h1 wraps to ' + lines.length + ' lines; last line is the single word "' + trunc(lines[lines.length - 1][0].t, 30) + '"');
    }
  });

  out.sort(function (x, y) { return x.s - y.s || x.q - y.q; });
  return {checked: checked, findings: out};
}

function done(obj) {
  var pre = document.createElement('pre');
  pre.id = 'layout-check-result';
  pre.textContent = JSON.stringify(obj);
  document.body.appendChild(pre);
}
async function run() {
  try {
    if (document.fonts && document.fonts.ready) await document.fonts.ready;
    void document.body.offsetHeight;
    // two animation frames; headless Chrome may not tick frames, so a timer is the fallback
    await new Promise(function (r) {
      setTimeout(r, 300);
      requestAnimationFrame(function () { requestAnimationFrame(r); });
    });
    done(measure());
  } catch (e) {
    done({error: String((e && e.stack) || e)});
  }
}
if (document.readyState === 'complete') run(); else window.addEventListener('load', run);
})();
"""


def build_copy(text: str, deck: bool) -> str:
    """The HTML with the measurement style and script injected (and Marp's scripts removed)."""
    if deck:
        text = SCRIPT_RE.sub("", text)
    style = f"<style>{DECK_CSS}</style>" if deck else ""
    script = (
        "<script>"
        + MEASURE_JS.replace("__DECK__", "true" if deck else "false")
        + "</script>"
    )
    if style:
        if HEAD_END.search(text):
            text = HEAD_END.sub(lambda m: style + m.group(0), text, count=1)
        else:
            text = style + text
    bodies = list(BODY_END.finditer(text))
    if bodies:
        at = bodies[-1].start()
        return text[:at] + script + text[at:]
    return text + script


def run_chrome(chrome: str, page: Path, width: int) -> tuple[str, str]:
    profile = tempfile.mkdtemp(prefix="layout_check_profile_")
    cmd = [
        chrome,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--dump-dom",
        "--no-first-run",
        "--no-default-browser-check",
        f"--user-data-dir={profile}",
        "--virtual-time-budget=10000",
        f"--window-size={width},900",
        page.as_uri(),
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=TIMEOUT_S, errors="replace"
        )
        return proc.stdout, proc.stderr
    finally:
        shutil.rmtree(profile, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Report exact layout faults in a brief.html or Marp deck."
    )
    ap.add_argument("html", help="path to brief.html or a Marp deck .html")
    ap.add_argument(
        "--chrome", help="Chrome binary (default: env CHROME_PATH, else the macOS app)"
    )
    args = ap.parse_args()

    src = Path(args.html).expanduser().resolve()
    if not src.is_file():
        print(f"could not measure: {src} does not exist")
        return 2
    chrome = args.chrome or os.environ.get("CHROME_PATH") or DEFAULT_CHROME
    if not Path(chrome).is_file():
        print(
            f"skipped: Chrome not found at {chrome}; note in run_log.md that layout was not measured and check geometry in the PNG look instead"
        )
        return 2

    raw = src.read_text(encoding="utf-8", errors="replace")
    deck = bool(MARP_DECK_RE.search(raw))
    scratch = src.parent / "scratch"
    created = not scratch.exists()
    scratch.mkdir(exist_ok=True)
    copy = scratch / f".layout_check_{os.getpid()}_{uuid.uuid4().hex[:8]}.html"
    try:
        copy.write_text(build_copy(raw, deck), encoding="utf-8")
        try:
            dom, err = run_chrome(chrome, copy, 1280 if deck else 1024)
        except subprocess.TimeoutExpired:
            print(f"could not measure: Chrome did not finish within {TIMEOUT_S} s")
            return 2
        except OSError as exc:
            print(f"could not measure: Chrome failed to start ({exc})")
            return 2
    finally:
        copy.unlink(missing_ok=True)
        if created:
            try:
                scratch.rmdir()
            except OSError:
                pass

    match = RESULT_RE.search(dom)
    if not match:
        tail = " ".join(err.strip().splitlines()[-2:])[:200]
        print(
            f"could not measure: Chrome produced no layout result{(' (' + tail + ')') if tail else ''}"
        )
        return 2
    try:
        result = json.loads(htmllib.unescape(match.group(1)))
    except ValueError as exc:
        print(f"could not measure: result was not valid JSON ({exc})")
        return 2
    if "error" in result:
        print(f"could not measure: script error: {str(result['error'])[:300]}")
        return 2

    findings = result["findings"]
    for f in findings:
        print(f"{f['loc']} | {f['kind']} | {f['detail']}")
    if findings:
        print(f"fail: {len(findings)} layout faults")
        return 1
    print(f"ok: {result['checked']} elements checked, 0 layout faults")
    return 0


if __name__ == "__main__":
    sys.exit(main())
