from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

VIEWPORT_MATRIX = (
    {
        "name": "desktop_1440x900",
        "width": 1440,
        "height": 900,
        "reduced_motion": "no-preference",
        "check_hit_targets": False,
    },
    {
        "name": "halfscreen_820x900",
        "width": 820,
        "height": 900,
        "reduced_motion": "no-preference",
        "check_hit_targets": False,
    },
    {
        "name": "mobile_375x812",
        "width": 375,
        "height": 812,
        "reduced_motion": "no-preference",
        "check_hit_targets": True,
    },
    {
        "name": "mobile_320x568",
        "width": 320,
        "height": 568,
        "reduced_motion": "no-preference",
        "check_hit_targets": True,
    },
    {
        "name": "mobile_375x812_reduced_motion",
        "width": 375,
        "height": 812,
        "reduced_motion": "reduce",
        "check_hit_targets": True,
    },
)

DOM_AUDIT_JS = """
(opts) => {
  const checkHitTargets = Boolean(opts && opts.checkHitTargets);
  const isReducedMotion = Boolean(opts && opts.isReducedMotion);
  const compactWaiverSelectors = Array.isArray(opts && opts.compactWaiverSelectors)
    ? opts.compactWaiverSelectors
    : [];
  const toLinear = (c) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  };
  const colorCanvas = document.createElement('canvas');
  colorCanvas.width = 1;
  colorCanvas.height = 1;
  const colorCtx = colorCanvas.getContext('2d', { willReadFrequently: true });
  const parseRgba = (str) => {
    if (!str || str === 'transparent') return { r: 0, g: 0, b: 0, a: 0 };
    const m = str.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
    if (m) return { r: +m[1], g: +m[2], b: +m[3], a: m[4] === undefined ? 1 : +m[4] };
    if (!colorCtx) return null;
    colorCtx.clearRect(0, 0, 1, 1);
    colorCtx.fillStyle = '#000000';
    colorCtx.fillStyle = str;
    colorCtx.fillRect(0, 0, 1, 1);
    const d = colorCtx.getImageData(0, 0, 1, 1).data;
    return { r: d[0], g: d[1], b: d[2], a: +(d[3] / 255).toFixed(3) };
  };
  const luminance = (rgb) => (
    0.2126 * toLinear(rgb.r) + 0.7152 * toLinear(rgb.g) + 0.0722 * toLinear(rgb.b)
  );
  const contrastRatio = (c1, c2) => {
    const l1 = luminance(c1);
    const l2 = luminance(c2);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  };
  const compositeOver = (fg, bg) => {
    const a = Math.max(0, Math.min(1, fg.a));
    return {
      r: fg.r * a + bg.r * (1 - a),
      g: fg.g * a + bg.g * (1 - a),
      b: fg.b * a + bg.b * (1 - a),
      a: 1,
    };
  };
  const resolveBg = (el) => {
    const layers = [];
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const cs = getComputedStyle(cur);
      if (cs.backgroundImage && cs.backgroundImage !== 'none') return null;
      const bg = parseRgba(cs.backgroundColor);
      if (bg && bg.a > 0) layers.push(bg);
      cur = cur.parentElement;
    }
    let acc = { r: 255, g: 255, b: 255, a: 1 };
    for (let i = layers.length - 1; i >= 0; i--) {
      acc = compositeOver(layers[i], acc);
    }
    return acc;
  };
  const parseMaxSec = (raw) => {
    return (raw || '0s').split(',').reduce((acc, part) => {
      const s = part.trim();
      const val = parseFloat(s) || 0;
      return Math.max(acc, s.endsWith('ms') ? val / 1000 : val);
    }, 0);
  };

  let crossOriginIframes = 0;
  const collectRoots = (root, out) => {
    out.push(root);
    for (const el of root.querySelectorAll('*')) {
      if (el.shadowRoot) collectRoots(el.shadowRoot, out);
      if (el.tagName && el.tagName.toLowerCase() === 'iframe') {
        let doc = null;
        try {
          doc = el.contentDocument;
        } catch (_e) {
          doc = null;
        }
        if (doc) {
          collectRoots(doc, out);
        } else {
          const srcAttr = (el.getAttribute('src') || '').trim();
          if (el.contentWindow || (srcAttr && !srcAttr.startsWith('about:blank'))) {
            crossOriginIframes += 1;
          }
        }
      }
    }
  };
  const allRoots = [];
  collectRoots(document, allRoots);
  const queryAllDeep = (sel) => {
    const res = [];
    for (const r of allRoots) {
      for (const el of r.querySelectorAll(sel)) res.push(el);
    }
    return res;
  };
  const shortSel = (el) => {
    const tag = el.tagName.toLowerCase();
    const id = el.id ? '#' + el.id : '';
    const cls = typeof el.className === 'string'
      ? el.className.trim().split(/\\s+/).filter(Boolean).slice(0, 2).map((c) => '.' + c).join('')
      : '';
    if (id || cls) return tag + id + cls;
    const p = el.parentElement;
    if (p && typeof p.className === 'string') {
      const pCls = p.className
        .trim().split(/\\s+/).filter(Boolean).slice(0, 2).map((c) => '.' + c).join('');
      if (pCls) return `${p.tagName.toLowerCase()}${pCls} > ${tag}`;
    }
    return tag;
  };
  const overflowPx = document.documentElement.scrollWidth - document.documentElement.clientWidth;

  const brokenImages = [];
  const distortedImages = [];
  for (const img of queryAllDeep('img')) {
    const rect = img.getBoundingClientRect();
    const isDeferredLazy = (
      img.loading === 'lazy' &&
      !img.complete &&
      (rect.top >= window.innerHeight || rect.bottom <= 0)
    );
    if (isDeferredLazy) continue;
    if (!img.complete || img.naturalWidth === 0) {
      brokenImages.push(img.getAttribute('src') || '(empty src)');
      continue;
    }
    const cs = getComputedStyle(img);
    if (rect.width > 0 && rect.height > 0 && !['cover', 'contain'].includes(cs.objectFit)) {
      const natRatio = img.naturalWidth / img.naturalHeight;
      const renRatio = rect.width / rect.height;
      const diff = Math.abs(natRatio - renRatio) / Math.max(natRatio, renRatio);
      if (diff > 0.2) {
        distortedImages.push({
          src: img.getAttribute('src') || '',
          naturalRatio: +natRatio.toFixed(2),
          renderedRatio: +renRatio.toFixed(2),
        });
      }
    }
  }

  const smallHitTargets = [];
  if (checkHitTargets) {
    const sel = 'a, button, input, select, textarea, [role="button"]';
    for (const el of queryAllDeep(sel)) {
      const tag = el.tagName.toLowerCase();
      if (tag === 'a' && el.closest('p, li, blockquote, dd') && !el.closest('nav')) continue;
      if (tag === 'input' && (el.type === 'checkbox' || el.type === 'radio')) continue;
      const rect = el.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) continue;
      const isPrimary = el.matches('[data-primary], .btn-primary, [type="submit"]');
      const isWaivedCompact = compactWaiverSelectors.some((ws) => {
        try { return el.matches(ws); } catch (_e) { return false; }
      });
      const isCompact = el.hasAttribute('data-compact-target') && isWaivedCompact && !isPrimary;
      const minFloor = isCompact ? 36 : 44;
      let compactGapFail = false;
      if (isCompact) {
        for (const sib of queryAllDeep(sel)) {
          if (sib === el) continue;
          const sr = sib.getBoundingClientRect();
          if (sr.width === 0 || sr.height === 0) continue;
          const gx = Math.max(0, Math.max(rect.left - sr.right, sr.left - rect.right));
          const gy = Math.max(0, Math.max(rect.top - sr.bottom, sr.top - rect.bottom));
          const gap = Math.hypot(gx, gy);
          if (gap < 8) { compactGapFail = true; break; }
        }
      }
      if (rect.width < minFloor || rect.height < minFloor || compactGapFail) {
        smallHitTargets.push({
          tag: el.tagName.toLowerCase(),
          selector: shortSel(el),
          text: (el.textContent || '').trim().slice(0, 30),
          width: Math.round(rect.width),
          height: Math.round(rect.height),
        });
      }
    }
  }

  const missingTabularNums = [];
  const numSel = '[data-numeric], [data-counter], .kpi-value, td.num';
  const numericTextRe = /^-?[$€£¥]?\\d[\\d,.\\s/%]*$/;
  const checkedNumEls = new Set();
  for (const el of queryAllDeep(numSel)) {
    checkedNumEls.add(el);
    const fvn = getComputedStyle(el).fontVariantNumeric || '';
    if (!fvn.includes('tabular-nums')) {
      missingTabularNums.push({
        text: (el.textContent || '').trim().slice(0, 30),
        fontVariantNumeric: fvn || 'normal',
      });
    }
  }
  const hasTabularDescendant = (root) => {
    for (const child of root.querySelectorAll('*')) {
      if ((child.textContent || '').trim() &&
          (getComputedStyle(child).fontVariantNumeric || '').includes('tabular-nums')) {
        return true;
      }
    }
    return false;
  };
  for (const el of queryAllDeep('td, [role="cell"]')) {
    if (checkedNumEls.has(el) || el.querySelector(numSel)) continue;
    const txt = (el.textContent || '').trim();
    if (!txt || !numericTextRe.test(txt)) continue;
    const fvn = getComputedStyle(el).fontVariantNumeric || '';
    if (!fvn.includes('tabular-nums') && !hasTabularDescendant(el)) {
      missingTabularNums.push({
        text: txt.slice(0, 30),
        fontVariantNumeric: fvn || 'normal',
      });
    }
  }

  const lowContrast = [];
  let skippedContrastCount = 0;
  const hasDirectText = (el) => Array.from(el.childNodes).some(
    (n) => n.nodeType === 3 && n.textContent && n.textContent.trim()
  );
  const contrastSel = (
    'h1, h2, h3, h4, p, a, button, span, td, th, label, small, strong, em, code, div, li'
  );
  for (const el of queryAllDeep(contrastSel)) {
    if (el.closest('[aria-hidden=true]')) continue;
    const tName = el.tagName.toLowerCase();
    if ((tName === 'div' || tName === 'li') && !hasDirectText(el)) continue;
    if (!el.textContent || !el.textContent.trim()) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) continue;
    if (el.classList && el.classList.contains('sr-only')) continue;
    if (
      (rect.width <= 1 && rect.height <= 1 && cs.overflow === 'hidden') ||
      cs.clipPath === 'inset(50%)'
    ) continue;
    const rawFg = parseRgba(cs.color);
    const bg = resolveBg(el);
    if (!rawFg || !bg) {
      skippedContrastCount += 1;
      continue;
    }
    const fg = rawFg.a < 1 ? compositeOver(rawFg, bg) : rawFg;
    const ratio = contrastRatio(fg, bg);
    const fontSize = parseFloat(cs.fontSize) || 16;
    const fontWeight = parseInt(cs.fontWeight, 10) || 400;
    const isLarge = fontSize >= 24 || (fontSize >= 18.66 && fontWeight >= 700);
    const threshold = isLarge ? 3.0 : 4.5;
    if (ratio < threshold) {
      lowContrast.push({
        tag: el.tagName.toLowerCase(),
        selector: shortSel(el),
        text: el.textContent.trim().slice(0, 24),
        ratio: +ratio.toFixed(2),
        threshold,
      });
    }
  }

  const activeMotionUnderReduced = [];
  if (isReducedMotion) {
    const allowedReducedProps = new Set([
      'opacity', 'color', 'background-color', 'border-color',
      'fill', 'stroke', 'box-shadow', 'filter'
    ]);
    for (const el of queryAllDeep('*')) {
      const rect = el.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) continue;
      const cs = getComputedStyle(el);
      const tProp = (cs.transitionProperty || 'none').trim().toLowerCase();
      const tProps = tProp.split(',').map((s) => s.trim()).filter(Boolean);
      const tDur = tProp !== 'none' ? parseMaxSec(cs.transitionDuration) : 0;
      const aDur = cs.animationName !== 'none' ? parseMaxSec(cs.animationDuration) : 0;
      const isAllowedVisualFade = (
        tProps.length > 0 &&
        tProps.every((p) => allowedReducedProps.has(p)) &&
        tDur <= 0.21 &&
        aDur <= 0.1
      );
      if (!isAllowedVisualFade && (tDur > 0.1 || aDur > 0.1)) {
        activeMotionUnderReduced.push({
          tag: el.tagName.toLowerCase(),
          transitionProperty: tProp,
          transitionDuration: cs.transitionDuration,
          animationDuration: cs.animationDuration,
        });
      }
    }
  }

  let totalNowrap = 0, visibleNowrap = 0, hiddenNowrap = 0;
  const visibleNowrapItems = [];
  const visibleSeen = new Set();
  const overflowingNowrap = [];
  const buildChain = (node) => {
    const chain = [];
    let cur = node;
    while (cur && cur.nodeType === 1) {
      chain.unshift({ tag: cur.tagName.toLowerCase(), classes: Array.from(cur.classList || []) });
      cur = cur.parentElement;
    }
    return chain;
  };
  for (const el of queryAllDeep("*")) {
    const cs = getComputedStyle(el);
    const ws = (cs.whiteSpace || "").toLowerCase();
    if (ws !== "nowrap" && ws !== "pre") continue;
    totalNowrap += 1;
    const r = el.getBoundingClientRect();
    const vis = r.width > 0 && r.height > 0 && cs.display !== "none" && cs.visibility !== "hidden";
    if (!vis) { hiddenNowrap += 1; continue; }
    visibleNowrap += 1;
    const tag = el.tagName.toLowerCase();
    const classes = Array.from(el.classList || []);
    const chain = buildChain(el);
    if (el.scrollWidth > el.clientWidth + 1 && !["hidden","auto","scroll"].includes(cs.overflowX)) {
      overflowingNowrap.push({ tag, classes, chain });
    } else {
      const key = chain.map((n) => n.tag + "." + n.classes.join(".")).join(">");
      if (!visibleSeen.has(key)) {
        visibleSeen.add(key);
        visibleNowrapItems.push({ tag, classes, chain });
      }
    }
  }

  const missingA11y = [];
  for (const el of queryAllDeep("button, a[href], input:not([type=hidden]), [role=button]")) {
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) continue;
    if (cs.display === "none" || cs.visibility === "hidden") continue;
    const txt = (el.innerText || el.value || "").trim();
    const imgAlt = Array.from(el.querySelectorAll("img[alt], svg[aria-label], svg title"))
      .map((n) => (
        n.getAttribute("alt") || n.getAttribute("aria-label") || n.textContent || ""
      ).trim())
      .find(Boolean) || "";
    const al = (
      el.getAttribute("aria-label") || el.getAttribute("aria-labelledby")
      || el.getAttribute("title") || ""
    ).trim();
    const id = el.getAttribute("id");
    const sel = id ? ("label[for=" + CSS.escape(id) + "]") : "";
    const hasLbl = sel ? Boolean(document.querySelector(sel)) : false;
    if (!txt && !imgAlt && !al && !hasLbl) {
      missingA11y.push({ tag: el.tagName.toLowerCase(), id: id || null });
    }
  }

  const seenDomIds = new Set();
  const duplicateIds = [];
  for (const el of queryAllDeep("[id]")) {
    const idv = (el.getAttribute("id") || "").trim();
    if (!idv) continue;
    if (seenDomIds.has(idv)) duplicateIds.push(idv);
    else seenDomIds.add(idv);
  }

  const isShown = (cs) => (
    cs.display !== 'none' && cs.visibility !== 'hidden' && parseFloat(cs.opacity) !== 0
  );
  const hitTargetOverlap = [];
  const interactiveEls = [];
  const overlapSel = (
    'a[href], button, input:not([type="hidden"]), select, textarea, [role="button"]'
  );
  for (const el of queryAllDeep(overlapSel)) {
    const cs = getComputedStyle(el);
    if (!isShown(cs) || cs.pointerEvents === 'none') continue;
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) continue;
    interactiveEls.push({ el, rect: r });
  }
  for (let i = 0; i < interactiveEls.length; i++) {
    for (let j = i + 1; j < interactiveEls.length; j++) {
      const a = interactiveEls[i], b = interactiveEls[j];
      if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
      const ix = Math.max(
        0, Math.min(a.rect.right, b.rect.right) - Math.max(a.rect.left, b.rect.left)
      );
      const iy = Math.max(
        0, Math.min(a.rect.bottom, b.rect.bottom) - Math.max(a.rect.top, b.rect.top)
      );
      if (ix > 2 && iy > 2) {
        hitTargetOverlap.push({
          a: shortSel(a.el), b: shortSel(b.el), overlap_px: Math.round(ix * iy),
        });
      }
    }
  }
  const visibleActions = [], seenActionKeys = new Set();
  const actionSel = (
    'a[href], button, input:not([type="hidden"]), select, textarea, '
    + '[role="button"], [role="tab"]'
  );
  for (const el of queryAllDeep(actionSel)) {
    const cs = getComputedStyle(el);
    if (!isShown(cs)) continue;
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) continue;
    const rawLbl = (
      el.getAttribute('aria-label') || el.innerText || el.value
      || el.getAttribute('title') || ''
    );
    const lbl = rawLbl.trim().replace(/\\s+/g, ' ').slice(0, 40);
    const key = el.id
      ? '#' + el.id
      : (lbl ? el.tagName.toLowerCase() + ':' + lbl : shortSel(el));
    if (!seenActionKeys.has(key)) { seenActionKeys.add(key); visibleActions.push(key); }
  }
  const severeTextTruncation = [];
  const truncSel = 'h1, h2, h3, h4, p, a, button, span, td, th, label, div, li';
  for (const el of queryAllDeep(truncSel)) {
    const cs = getComputedStyle(el);
    if (!isShown(cs)) continue;
    const clipX = cs.overflowX === 'hidden' || cs.overflow === 'hidden';
    if (cs.textOverflow !== 'ellipsis' || !clipX) continue;
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0 || el.scrollWidth <= el.clientWidth + 1) continue;
    const txt = (el.textContent || '').trim();
    if (txt.length <= 2) continue;
    const padX = (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0);
    const availW = el.clientWidth - padX;
    if (availW <= 0 || !colorCtx) continue;
    colorCtx.font = cs.font || `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
    const minW = colorCtx.measureText(txt.slice(0, 2)).width + colorCtx.measureText('...').width;
    if (availW <= minW) {
      severeTextTruncation.push({
        selector: shortSel(el), text: txt.slice(0, 24), clientWidth: Math.round(el.clientWidth),
      });
    }
  }
  return {
    horizontal_overflow_px: overflowPx,
    broken_images: brokenImages,
    distorted_images: distortedImages,
    small_hit_targets: smallHitTargets,
    hit_target_overlap: hitTargetOverlap.slice(0, 20),
    visible_actions: visibleActions.slice(0, 200),
    severe_text_truncation: severeTextTruncation.slice(0, 20),
    missing_tabular_nums: missingTabularNums,
    low_contrast: lowContrast.slice(0, 20),
    skipped_contrast_count: skippedContrastCount,
    missing_accessible_names: missingA11y.slice(0, 20),
    duplicate_ids: duplicateIds.slice(0, 20),
    cross_origin_iframes: crossOriginIframes,
    active_motion_under_reduced_motion: activeMotionUnderReduced.slice(0, 20),
    nowrap_audit: {
      total: totalNowrap,
      visible: visibleNowrap,
      hidden: hiddenNowrap,
      visible_items: visibleNowrapItems.slice(0, 100),
      overflowing: overflowingNowrap.slice(0, 20),
    },
  };
}
"""


def normalize_target_url(target: str) -> str:
    if target.startswith(("http://", "https://", "file://")):
        return target
    path = Path(target).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Target HTML file not found: {path}")
    return path.as_uri()


def _resolve_axe_source(axe_script_path: Path | None = None) -> str | None:
    cands: list[Path] = []
    if axe_script_path is not None:
        cands.append(axe_script_path)
    env_p = os.environ.get("DEV_SKILLS_AXE_JS", "").strip()
    if env_p:
        cands.append(Path(env_p))
    root = Path(__file__).resolve().parent.parent
    cands.append(root / "node_modules" / "axe-core" / "axe.min.js")
    cands.append(Path.cwd() / "node_modules" / "axe-core" / "axe.min.js")
    for cand in cands:
        if cand.is_file():
            return cand.read_text(encoding="utf-8")
    spec = importlib.util.find_spec("axe_playwright_python")
    if spec and spec.origin:
        for cand in sorted(Path(spec.origin).parent.rglob("axe*.js")):
            if cand.is_file():
                return cand.read_text(encoding="utf-8")
    return None

def _default_playwright_loader() -> Any | None:
    try:
        return importlib.import_module("playwright.sync_api")
    except ImportError:
        return None


def _normalize_failed_response_target(raw_url: str) -> str:
    from urllib.parse import urlparse

    parsed = urlparse(raw_url)
    if parsed.hostname in {"127.0.0.1", "localhost", "::1"}:
        path = parsed.path or "/"
        return f"{path}?{parsed.query}" if parsed.query else path
    return raw_url


def _attach_error_listeners(
    page: Any,
    console_errors: list[str],
    page_errors: list[str],
    network_errors: list[str] | None = None,
) -> None:
    failed_responses: list[str] = []

    def _on_response(resp: Any) -> None:
        status = getattr(resp, "status", None)
        if isinstance(status, int) and status >= 400:
            req = getattr(resp, "request", None)
            method = getattr(req, "method", "GET") if req is not None else "GET"
            url = _normalize_failed_response_target(str(getattr(resp, "url", "") or ""))
            entry = f"{status} {method} {url}".strip()
            failed_responses.append(entry)
            if status == 410 and network_errors is not None:
                network_errors.append(entry)

    def _on_requestfailed(req: Any) -> None:
        fail = getattr(req, "failure", None)
        fail_txt = str(fail.information if hasattr(fail, "information") else fail or "")
        if "ERR_ABORTED" in fail_txt.upper():
            return
        if fail_txt and network_errors is not None:
            url = _normalize_failed_response_target(str(getattr(req, "url", "") or ""))
            network_errors.append(f"{fail_txt} {url}".strip())

    def _on_console(msg: Any) -> None:
        if msg.type == "error":
            text = msg.text
            if "ERR_ABORTED" in text.upper():
                return
            if (
                "Failed to load resource: the server responded with a status of " in text
                and failed_responses
            ):
                text = f"{text} ({failed_responses[-1]})"
            console_errors.append(text)

    def _on_pageerror(err: Any) -> None:
        page_errors.append(str(err))

    page.on("response", _on_response)
    page.on("requestfailed", _on_requestfailed)
    page.on("console", _on_console)
    page.on("pageerror", _on_pageerror)


_CLS_OBSERVER_INIT_JS = """() => {
  try {
    window.__devSkillsCls = 0;
    if (typeof PerformanceObserver === 'undefined') return;
    const obs = new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) {
        if (!entry.hadRecentInput && typeof entry.value === 'number') {
          window.__devSkillsCls += entry.value;
        }
      }
    });
    obs.observe({ type: 'layout-shift', buffered: true });
    window.__devSkillsClsObs = obs;
  } catch (e) {}
}"""

_CLS_READ_JS = """() => {
  try {
    if (window.__devSkillsClsObs && typeof window.__devSkillsClsObs.takeRecords === 'function') {
      for (const entry of window.__devSkillsClsObs.takeRecords()) {
        if (!entry.hadRecentInput && typeof entry.value === 'number') {
          window.__devSkillsCls += entry.value;
        }
      }
      window.__devSkillsClsObs.disconnect();
    }
    return Number((window.__devSkillsCls || 0).toFixed(4));
  } catch (e) {
    return 0;
  }
}"""

_DIRTY_STRESS_JS = """() => {
  const dirtyText = '超长中文标题边界压测_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_https://example.test/unbroken/segment/overflow';
  const targets = Array.from(
    document.querySelectorAll('h1, h2, h3, td, th, button, a, p')
  ).slice(0, 12);
  const backups = [];
  for (const el of targets) {
    if (!el || el.closest('svg, script, style')) continue;
    if (el.children.length > 0) continue;
    backups.push([el, el.textContent]);
    el.textContent = el.tagName === 'TD' ? '999,999,999' : dirtyText;
  }
  const overflow = Math.max(0, document.documentElement.scrollWidth - window.innerWidth);
  for (const [el, prev] of backups) {
    el.textContent = prev;
  }
  return Math.round(overflow);
}"""


def _run_safe_interaction_probe(page: Any) -> list[dict[str, Any]]:
    if not hasattr(page, "locator") or not hasattr(page, "keyboard"):
        return []
    issues: list[dict[str, Any]] = []
    destructive = (
        "delete",
        "remove",
        "destroy",
        "reset",
        "logout",
        "sign out",
        "publish",
        "pay",
        "approve",
        "archive",
        "send",
        "confirm",
        "submit",
        "删除",
        "重置",
        "退出",
        "注销",
        "发布",
        "结算",
        "提交",
        "确认",
        "支付",
        "归档",
    )
    if hasattr(page, "route"):
        try:
            page.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if getattr(route.request, "method", "GET") in {"GET", "HEAD", "OPTIONS"}
                    else route.abort()
                ),
            )
        except Exception as exc:  # noqa: BLE001
            issues.append({"kind": "interaction_route_guard_error", "detail": str(exc)[:100]})
    try:
        btns = page.locator("button:visible, [role='button']:visible")
        count = min(btns.count(), 8)
    except Exception as exc:  # noqa: BLE001
        return [{"kind": "interaction_query_error", "detail": str(exc)[:100]}]
    if count > 0:
        try:
            page.keyboard.press("Tab")
            kb = page.evaluate(
                "() => { const a = document.activeElement; if (!a) return {}; "
                "const cs = getComputedStyle(a); return { tag: a.tagName, "
                "ring: cs.outlineStyle !== 'none' || cs.boxShadow !== 'none' }; }"
            )
            if isinstance(kb, dict) and kb.get("tag") == "BODY":
                issues.append({"kind": "keyboard_tab_stuck"})
            elif isinstance(kb, dict) and kb.get("tag") and not kb.get("ring", True):
                issues.append({"kind": "missing_focus_ring", "tag": kb["tag"]})
        except Exception as exc:
            issues.append({"kind": "interaction_tab_error", "detail": str(exc)[:100]})
    clicked = 0
    for idx in range(count):
        if clicked >= 3:
            break
        loc = btns.nth(idx)
        try:
            if not loc.is_enabled():
                continue
            label = (loc.inner_text(timeout=300) or "").strip()
            if any(tok in label.lower() for tok in destructive):
                continue
            if loc.get_attribute("type") == "submit":
                continue
            if hasattr(loc, "evaluate"):
                loc.evaluate("function(el){el.scrollIntoView({block:'center',behavior:'instant'})}")
            if hasattr(loc, "hover") and hasattr(loc, "bounding_box"):
                bb_before = loc.bounding_box()
                loc.hover(timeout=3000)
                bb_after = loc.bounding_box()
                if (
                    isinstance(bb_before, dict)
                    and isinstance(bb_after, dict)
                    and "y" in bb_before
                    and "y" in bb_after
                ):
                    dy = abs(float(bb_after["y"]) - float(bb_before["y"]))
                    if dy > 2.0:
                        issues.append(
                            {
                                "kind": "hover_layout_shift",
                                "button": label[:24],
                                "shift_y_px": round(dy, 2),
                            }
                        )
            loc.click(timeout=3000)
            clicked += 1
            if hasattr(page, "wait_for_timeout"):
                page.wait_for_timeout(120)
            state = page.evaluate(
                """() => {
                  const docEl = document.documentElement;
                  const overflow = docEl.scrollWidth - docEl.clientWidth;
                  const modalSel =
                    "[role='dialog']:not([hidden]), dialog[open], [aria-modal='true']";
                  const modal = document.querySelector(modalSel);
                  let modalFocusOk = true;
                  if (modal) {
                    const cs = getComputedStyle(modal);
                    if (cs.display !== 'none' && cs.visibility !== 'hidden') {
                      const ae = document.activeElement;
                      modalFocusOk = Boolean(ae && (modal.contains(ae) || modal === ae));
                    }
                  }
                  return { overflow, hasModal: Boolean(modal), modalFocusOk };
                }"""
            )
            if isinstance(state, dict):
                if state.get("overflow", 0) > 0:
                    issues.append(
                        {
                            "kind": "interaction_overflow",
                            "button": label[:24],
                            "overflow": state["overflow"],
                        }
                    )
                if state.get("hasModal"):
                    if not state.get("modalFocusOk", True):
                        issues.append({"kind": "modal_focus_not_trapped", "button": label[:24]})
                    page.keyboard.press("Escape")
        except Exception as exc:  # noqa: BLE001
            issues.append({"kind": "interaction_click_error", "detail": str(exc)[:100]})
    return issues


def _load_compact_waivers(target: str) -> list[str]:
    from datetime import date

    start = Path.cwd()
    if not target.startswith(("http://", "https://")):
        p = Path(target).resolve()
        start = p.parent if p.is_file() else p
    today = date.today().isoformat()
    for base in (start, *start.parents):
        wf = base / ".ui-waivers.json"
        if wf.is_file():
            try:
                raw = json.loads(wf.read_text(encoding="utf-8"))
                items = raw.get("compact_targets", []) if isinstance(raw, dict) else raw
                if not isinstance(items, list):
                    return []
                out: list[str] = []
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    sel = str(item.get("selector") or "").strip()
                    reason = str(item.get("reason") or "").strip()
                    exp = str(item.get("expires") or "").strip()
                    if sel and reason and (not exp or exp >= today):
                        out.append(sel)
                return out
            except (OSError, ValueError):
                return []
    return []


def probe_target(
    target: str,
    playwright_loader: Callable[[], Any | None] = _default_playwright_loader,
    axe_script_path: Path | None = None,
    require_runtime: bool = False,
    interact: bool = False,
    compact_waivers: list[str] | None = None,
    stress: bool = False,
    screenshot_dir: Path | None = None,
    theme: str = "default",
    channel: str | None = None,
) -> dict[str, Any]:
    url = normalize_target_url(target)
    eff_waivers = compact_waivers if compact_waivers is not None else _load_compact_waivers(target)
    pw_mod = playwright_loader()
    if pw_mod is None:
        return {
            "status": "SKIPPED_MISSING_RUNTIME",
            "passed": None,
            "target": url,
            "reason": (
                "Python package 'playwright' is not installed; install playwright "
                "and Chromium to run live DOM probes."
            ),
            "viewports": [],
        }

    axe_src = _resolve_axe_source(axe_script_path)
    results: list[dict[str, Any]] = []
    any_fail = False
    with pw_mod.sync_playwright() as p:
        try:
            launch_kw: dict[str, Any] = {"headless": True}
            if channel:
                launch_kw["channel"] = channel
            browser = p.chromium.launch(**launch_kw)
        except Exception as exc:  # noqa: BLE001
            return {
                "status": "ERROR",
                "passed": False,
                "target": url,
                "reason": f"Headless Chromium launch failed: {exc}",
                "viewports": [],
            }
        schemes = (
            ["light", "dark"]
            if theme == "both"
            else ([theme] if theme in ("light", "dark") else [None])
        )
        try:
            for scheme in schemes:
              desk_actions: list[str] | None = None
              for vp in VIEWPORT_MATRIX:
                ctx_kw: dict[str, Any] = {
                    "viewport": {"width": vp["width"], "height": vp["height"]},
                    "reduced_motion": vp["reduced_motion"],
                }
                if scheme is not None:
                    ctx_kw["color_scheme"] = scheme
                context = browser.new_context(**ctx_kw)
                try:
                    page = context.new_page()
                    console_errors: list[str] = []
                    page_errors: list[str] = []
                    network_errors: list[str] = []
                    _attach_error_listeners(page, console_errors, page_errors, network_errors)
                    page.goto(url, wait_until="load")
                    if hasattr(page, "wait_for_load_state"):
                        try:
                            page.wait_for_load_state("networkidle", timeout=1500)
                        except Exception as exc:  # noqa: BLE001
                            if "timeout" not in type(exc).__name__.lower():
                                raise
                    if hasattr(page, "wait_for_timeout"):
                        page.wait_for_timeout(450)
                        page.evaluate(
                            "() => new Promise(r => requestAnimationFrame("
                            "() => requestAnimationFrame(r)))"
                        )
                    dom_metrics = page.evaluate(
                        DOM_AUDIT_JS,
                        {
                            "checkHitTargets": vp["check_hit_targets"],
                            "isReducedMotion": vp["reduced_motion"] == "reduce",
                            "compactWaiverSelectors": eff_waivers,
                        },
                    )
                    interaction_issues: list[Any] = []
                    cls_score = 0.0
                    if interact and vp["name"] == "desktop_1440x900":
                        if hasattr(page, "evaluate"):
                            page.evaluate(_CLS_OBSERVER_INIT_JS)
                        interaction_issues = list(_run_safe_interaction_probe(page))
                        if hasattr(page, "evaluate"):
                            raw_cls = page.evaluate(_CLS_READ_JS)
                            if isinstance(raw_cls, (int, float)) and not isinstance(raw_cls, bool):
                                cls_score = float(raw_cls)
                        if cls_score > 0.1:
                            interaction_issues.append(
                                {
                                    "kind": "cls_exceeded",
                                    "cls_score": cls_score,
                                    "detail": f"post-interaction CLS={cls_score:.3f} (>0.10)",
                                }
                            )
                    if interact and vp["name"] == "desktop_1440x900" and hasattr(page, "evaluate"):
                        page.evaluate("window.scrollTo({top:0,left:0,behavior:'instant'})")
                    stress_overflow_px = 0
                    if stress and vp["name"] in ("desktop_1440x900", "mobile_375x812"):
                        if hasattr(page, "evaluate"):
                            raw_stress = page.evaluate(_DIRTY_STRESS_JS)
                            if isinstance(raw_stress, (int, float)) and not isinstance(
                                raw_stress, bool
                            ):
                                stress_overflow_px = int(raw_stress)
                    shot_path: str | None = None
                    if (
                        screenshot_dir is not None
                        and vp["name"] in ("desktop_1440x900", "mobile_375x812")
                        and hasattr(page, "screenshot")
                    ):
                        screenshot_dir.mkdir(parents=True, exist_ok=True)
                        dest = screenshot_dir / f"{vp['name']}.png"
                        page.screenshot(path=str(dest), full_page=False)
                        shot_path = str(dest)
                    axe_violations: list[dict[str, Any]] = []
                    axe_engine = "unavailable"
                    if (
                        vp["name"] == "desktop_1440x900"
                        and axe_src
                        and hasattr(page, "add_script_tag")
                    ):
                        page.add_script_tag(content=axe_src)
                        axe_raw = page.evaluate(
                            "async () => { const r = await window.axe.run(document, { "
                            "runOnly: { type: 'tag', "
                            "values: ['wcag2a', 'wcag2aa', "
                            "'wcag21a', 'wcag21aa', 'wcag22aa'] } }); "
                            "return (r.violations || []).map(v => ({ id: v.id, impact: v.impact, "
                            "help: v.help, nodes: (v.nodes || []).length, "
                            "targets: (v.nodes || []).slice(0, 5).map(n => "
                            "Array.isArray(n.target) ? n.target.join(' ') "
                            ": String(n.target || '')), "
                            "summaries: (v.nodes || []).slice(0, 3).map(n => "
                            "String(n.failureSummary || '').slice(0, 220)) })); }"
                        )
                        axe_violations = axe_raw if isinstance(axe_raw, list) else []
                        axe_engine = "axe-core"
                except Exception as exc:  # noqa: BLE001
                    return {
                        "status": "ERROR",
                        "passed": False,
                        "target": url,
                        "reason": f"Page execution failed on {vp['name']}: {exc}",
                        "viewports": results,
                    }
                finally:
                    context.close()

                vis_actions = list(dom_metrics.get("visible_actions") or [])
                if vp["name"] == "desktop_1440x900":
                    desk_actions = vis_actions
                halfscreen_evaporated: list[str] = []
                if vp["name"] == "halfscreen_820x900" and desk_actions is not None:
                    half_set = set(vis_actions)
                    halfscreen_evaporated = [a for a in desk_actions if a not in half_set]
                reduced_violations = dom_metrics.get("active_motion_under_reduced_motion", [])
                vp_failed = (
                    bool(console_errors)
                    or bool(page_errors)
                    or bool(network_errors)
                    or dom_metrics["horizontal_overflow_px"] > 0
                    or bool(dom_metrics["broken_images"])
                    or bool(dom_metrics["distorted_images"])
                    or bool(dom_metrics["small_hit_targets"])
                    or bool(dom_metrics.get("hit_target_overlap"))
                    or bool(dom_metrics.get("severe_text_truncation"))
                    or bool(halfscreen_evaporated)
                    or bool(dom_metrics["missing_tabular_nums"])
                    or bool(dom_metrics["low_contrast"])
                    or bool(dom_metrics.get("missing_accessible_names"))
                    or bool(dom_metrics.get("duplicate_ids"))
                    or bool(reduced_violations)
                    or bool(interaction_issues)
                    or stress_overflow_px > 0
                    or bool(axe_violations)
                )
                if vp_failed:
                    any_fail = True
                vp_label = (
                    f"{vp['name']}_{scheme}"
                    if scheme is not None and theme == "both"
                    else vp["name"]
                )
                results.append(
                    {
                        "viewport": vp_label,
                        "theme": scheme,
                        "passed": not vp_failed,
                        "console_errors": console_errors,
                        "page_errors": page_errors,
                        "network_errors": network_errors,
                        "halfscreen_action_evaporated": halfscreen_evaporated,
                        "interaction_issues": interaction_issues,
                        "cls_score": cls_score,
                        "stress_overflow_px": stress_overflow_px,
                        "screenshot": shot_path,
                        "axe_engine": axe_engine,
                        "axe_violations": axe_violations,
                        **dom_metrics,
                    }
                )
        finally:
            browser.close()

    axe_missing_under_req = require_runtime and any(
        vp.get("viewport") == "desktop_1440x900" and vp.get("axe_engine") == "unavailable"
        for vp in results
    )
    any_unknown = axe_missing_under_req or any(
        vp.get("cross_origin_iframes", 0) > 0
        for vp in results
    )
    if any_fail:
        status, passed, reason = "FAIL", False, "One or more viewport checks failed."
    elif any_unknown:
        status, passed, reason = (
            "UNKNOWN",
            None,
            (
                "axe-core runtime unavailable under --require-runtime."
                if axe_missing_under_req
                else "Cross-origin iframe encountered."
            ),
        )
    else:
        status, passed, reason = "PASS", True, ""
    return {
        "status": status,
        "passed": passed,
        "target": url,
        "reason": reason,
        "viewports": results,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ui_runtime_probe",
        description="Live DOM & viewport UI runtime probe.",
    )
    parser.add_argument(
        "target",
        help="URL, local HTML file path, or 'self-test' for embedded browser checks.",
    )
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format.")
    parser.add_argument(
        "--require-runtime",
        action="store_true",
        help="Exit 3 if Playwright/Chromium is missing instead of returning explicit SKIPPED.",
    )
    parser.add_argument(
        "--interact",
        action="store_true",
        help="Enable bounded opt-in click/keyboard probing + CLS check on desktop viewport.",
    )
    parser.add_argument(
        "--stress",
        action="store_true",
        help="Inject worst-case CJK/unbroken-URL dirty strings to test layout overflow resilience.",
    )
    parser.add_argument(
        "--screenshot",
        type=Path,
        default=None,
        help="Directory to save desktop_1440x900.png and mobile_375x812.png viewport screenshots.",
    )
    parser.add_argument(
        "--save",
        type=Path,
        default=None,
        help="Save probe JSON report as a visual/DOM baseline.",
    )
    parser.add_argument(
        "--compare",
        type=Path,
        default=None,
        help="Compare current probe report against a saved baseline JSON and fail on regressions.",
    )
    parser.add_argument(
        "--urls",
        default="",
        help="Comma-separated list of additional routes/URLs to probe in the same run.",
    )
    parser.add_argument(
        "--theme",
        choices=["default", "light", "dark", "both"],
        default="default",
        help="Color scheme traversal mode (default, light, dark, or both).",
    )
    parser.add_argument(
        "--channel",
        default=None,
        help="Optional Playwright browser channel (e.g. msedge, chrome) to reuse system browsers.",
    )
    return parser


def run_self_test(
    playwright_loader: Callable[[], Any | None] = _default_playwright_loader,
) -> int:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        good = base / "good.html"
        good.write_text(
            "<!doctype html><html lang='en'><head><title>Self Test</title></head>"
            "<body style='background:#0b0c10;color:#ffffff'><main>"
            "<button style='width:46px;height:46px;color:#fff;"
            "background:#1f2937'>Go</button>"
            "<span style='display:inline-block;padding:4px 8px;"
            "background:rgba(255,255,255,0.08);color:#ffffff'>Chip</span>"
            "<table><tr><td style='font-variant-numeric:tabular-nums'>1,234</td>"
            "<td style='font-variant-numeric:tabular-nums'>2024</td></tr></table>"
            "</main></body></html>",
            encoding="utf-8",
        )
        bad = base / "bad.html"
        bad.write_text(
            "<!doctype html><html><body>"
            "<button style='width:36px;height:36px'>Sm</button>"
            "<small style='color:#ccc'>Low</small>"
            "<div id='root'>Loading</div>"
            "<script>setTimeout(() => {"
            "document.getElementById('root').innerHTML = '<table><tr><td>1,234</td></tr></table>';"
            "}, 400);</script>"
            "</body></html>",
            encoding="utf-8",
        )
        r_good = probe_target(str(good), playwright_loader=playwright_loader)
        if r_good["status"] == "SKIPPED_MISSING_RUNTIME":
            print("[SKIPPED_MISSING_RUNTIME] ui_runtime_probe self-test skipped")
            return 0
        r_bad = probe_target(str(bad), playwright_loader=playwright_loader)
        async_caught = r_bad["status"] == "FAIL" and any(
            vp.get("missing_tabular_nums") for vp in r_bad.get("viewports", [])
        )
        ok = r_good["status"] == "PASS" and async_caught
        if ok:
            print("[PASS] ui_runtime_probe self-test OK")
        else:
            bad_vps = [
                {k: v for k, v in vp.items() if v and k != "nowrap_audit"}
                for vp in r_good.get("viewports", [])
                if not vp.get("passed")
            ]
            print(
                f"[FAIL] self-test failed (good={r_good['status']}, "
                f"bad={r_bad['status']}, fails={bad_vps})"
            )
        return 0 if ok else 1


def _compare_against_baseline(
    report: dict[str, Any], baseline: dict[str, Any]
) -> list[dict[str, Any]]:
    base_vps = {
        vp.get("viewport"): vp
        for vp in baseline.get("viewports", [])
        if isinstance(vp, dict)
    }
    regressions: list[dict[str, Any]] = []
    metric_keys = (
        "horizontal_overflow_px",
        "broken_images",
        "distorted_images",
        "small_hit_targets",
        "hit_target_overlap",
        "severe_text_truncation",
        "halfscreen_action_evaporated",
        "network_errors",
        "missing_tabular_nums",
        "low_contrast",
        "missing_accessible_names",
        "duplicate_ids",
        "active_motion_under_reduced_motion",
        "axe_violations",
    )
    for vp in report.get("viewports", []):
        vname = vp.get("viewport")
        bvp = base_vps.get(vname, {})
        for mk in metric_keys:
            cur_val = vp.get(mk)
            old_val = bvp.get(mk)
            cur_n = cur_val if isinstance(cur_val, (int, float)) else len(cur_val or [])
            old_n = old_val if isinstance(old_val, (int, float)) else len(old_val or [])
            if cur_n > old_n:
                regressions.append(
                    {"viewport": vname, "metric": mk, "baseline": old_n, "current": cur_n}
                )
    return regressions


def main(
    argv: list[str] | None = None,
    playwright_loader: Callable[[], Any | None] = _default_playwright_loader,
) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    if args.target == "self-test":
        return run_self_test(playwright_loader=playwright_loader)
    targets = [args.target] + [u.strip() for u in (args.urls or "").split(",") if u.strip()]
    try:
        reports = [
            probe_target(
                t,
                playwright_loader=playwright_loader,
                require_runtime=args.require_runtime,
                interact=args.interact,
                stress=args.stress,
                screenshot_dir=args.screenshot,
                theme=args.theme,
                channel=args.channel,
            )
            for t in targets
        ]
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    if len(reports) == 1:
        report = reports[0]
    else:
        any_fail = any(r.get("status") == "FAIL" for r in reports)
        any_err = any(r.get("status") == "ERROR" for r in reports)
        any_skip = any(r.get("status") == "SKIPPED_MISSING_RUNTIME" for r in reports)
        any_unk = any(r.get("status") == "UNKNOWN" for r in reports)
        agg_status = (
            "ERROR" if any_err else
            "FAIL" if any_fail else
            "SKIPPED_MISSING_RUNTIME" if any_skip else
            "UNKNOWN" if any_unk else "PASS"
        )
        report = {
            "status": agg_status,
            "passed": agg_status == "PASS" if agg_status in {"PASS", "FAIL", "ERROR"} else None,
            "target": ", ".join(targets),
            "reason": "; ".join(r.get("reason", "") for r in reports if r.get("reason")),
            "viewports": [
                {**vp, "target": r.get("target")}
                for r in reports
                for vp in r.get("viewports", [])
            ],
            "routes": reports,
        }

    if args.compare is not None:
        try:
            baseline_data = json.loads(args.compare.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"[ERROR] Cannot read baseline {args.compare}: {exc}", file=sys.stderr)
            return 2
        regs = _compare_against_baseline(report, baseline_data)
        report["diff_regressions"] = regs
        if regs and report.get("status") == "PASS":
            report["status"] = "FAIL"
            report["passed"] = False
            report["reason"] = f"Visual/DOM baseline regressions: {len(regs)}"

    if args.save is not None:
        args.save.parent.mkdir(parents=True, exist_ok=True)
        args.save.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = report["status"]
        if status == "SKIPPED_MISSING_RUNTIME":
            print(f"[SKIPPED_MISSING_RUNTIME] {report['reason']}")
        elif status == "ERROR":
            print(f"[ERROR] {report['reason']}")
        elif status == "UNKNOWN":
            print(f"[UNKNOWN] {report['reason']}")
        elif status == "PASS":
            total_skipped = sum(vp.get("skipped_contrast_count", 0) for vp in report["viewports"])
            note = f" (skipped_contrast_gradient={total_skipped})" if total_skipped else ""
            vp_names = ", ".join(vp["viewport"] for vp in report["viewports"])
            print(
                f"[PASS] runtime probe clean across {len(report['viewports'])} viewports "
                f"({vp_names}){note}"
            )
        else:
            print(f"[FAIL] runtime probe detected defects on {report['target']}")
            for vp in report["viewports"]:
                if not vp["passed"]:
                    print(
                        f"  - {vp['viewport']}: overflow={vp['horizontal_overflow_px']}px, "
                        f"broken_img={len(vp['broken_images'])}, "
                        f"small_hit={len(vp['small_hit_targets'])}, "
                        f"no_tabular={len(vp['missing_tabular_nums'])}, "
                        f"low_contrast={len(vp['low_contrast'])}, "
                        f"distorted_img={len(vp['distorted_images'])}, "
                        f"reduced_motion={len(vp['active_motion_under_reduced_motion'])}"
                    )

    if report["status"] == "SKIPPED_MISSING_RUNTIME":
        return 3 if args.require_runtime else 0
    if report["status"] == "UNKNOWN":
        return 1 if args.require_runtime else 0
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
