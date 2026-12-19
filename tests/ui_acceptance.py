#!/usr/bin/env python3
"""Repeatable browser acceptance for the PrintCalc editorial rework.

Run from the repository root (or anywhere):

    E:\\python\\python.exe tests/ui_acceptance.py

The script serves this checkout itself on 127.0.0.1:8812, drives the installed
Chrome through Playwright, cleans up its server and browser, and exits non-zero
if any check fails. No background process is left running.

Set PRINT_CALC_SHOTS=only to refresh the two documentation screenshots after
all other checks are green; default mode runs everything including screenshots.
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import struct
import sys
import threading
import time
import traceback
from pathlib import Path

from playwright.sync_api import sync_playwright

# PowerShell/cmd may redirect stdout as GBK on Windows, while the numeric result
# labels and formatted outputs in this report contain characters such as ² and ×.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
HOST = "127.0.0.1"
PORT = 8812
BASE = f"http://{HOST}:{PORT}"
NEW_CACHE = "printcalc-static-v1.1.0-r1"
NEW_TITLE = "印相尺 PrintCalc｜暗房曝光、局部加减光与测试条计算"
NEW_H1 = "暗房曝光计算与测试条时刻表"
NEW_TOKENS = {
    "--paper": "#eef0ec",
    "--print": "#f8f9f6",
    "--ink": "#0b0c0c",
    "--safelight": "#e03224",
}
FORBIDDEN_OLD_COPY = [
    "把暗房曝光",
    "变成可核对的数字",
    "别等拍完才问",
    "画面有多大",
    "时间不是玄学",
    "开灯前的算术",
    "暗房曝光计算纸",
    "为什么不是直接成比例",
]
FORBIDDEN_OLD_TOKENS = [
    "#faf9f5",
    "#f5f4ed",
    "#f5e8ce",
    "#e8e6dc",
    "#b36b50",
    "#d97757",
    "--clay",
    "--oat",
    "--sand",
    "--amber",
    "--terracotta",
    "anthropic-inspired",
]


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".webmanifest": "application/manifest+json",
        ".woff2": "font/woff2",
        ".js": "text/javascript",
        ".css": "text/css",
        ".svg": "image/svg+xml",
    }

    def log_message(self, fmt, *args):  # keep the acceptance output readable
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


class Suite:
    def __init__(self):
        self.passed = 0
        self.failures = []
        self.name = ""

    def section(self, name):
        self.name = name
        print(f"\n== {name}")

    def check(self, name, condition, detail=""):
        if condition:
            self.passed += 1
            print(f"  PASS  {name}")
            return True
        self.failures.append(f"{self.name} :: {name} :: {detail}")
        print(f"  FAIL  {name}  {detail}")
        return False

    def run(self, name, fn, *args):
        try:
            fn(*args)
        except Exception as exc:  # a broken page should not abort the whole report
            self.failures.append(f"{self.name} :: exception :: {type(exc).__name__}: {exc}")
            print(f"  FAIL  {name} raised {type(exc).__name__}: {exc}")
            traceback.print_exc(limit=1)


suite = Suite()


def rect_of(page, selector):
    return page.evaluate(
        """(sel) => {
          const el = document.querySelector(sel);
          if (!el) return null;
          const r = el.getBoundingClientRect();
          const cs = getComputedStyle(el);
          return {x: r.x, y: r.y, top: r.top, left: r.left, right: r.right,
                  bottom: r.bottom, width: r.width, height: r.height,
                  display: cs.display, visibility: cs.visibility, opacity: cs.opacity};
        }""",
        selector,
    )


def visible_in_viewport(page, selector, bottom_limit=None):
    r = rect_of(page, selector)
    if not r:
        return False, "missing"
    vw = page.evaluate("window.innerWidth")
    vh = page.evaluate("window.innerHeight")
    limit = vh if bottom_limit is None else min(vh, bottom_limit)
    ok = (
        r["display"] != "none"
        and r["visibility"] != "hidden"
        and float(r["opacity"]) > 0.05
        and r["width"] > 1
        and r["height"] > 1
        and r["top"] >= -0.5
        and r["left"] >= -0.5
        and r["right"] <= vw + 0.5
        and r["bottom"] <= limit + 0.5
    )
    return ok, f"rect={ {k: round(v, 1) if isinstance(v, (int, float)) else v for k, v in r.items()} } vw={vw} limit={limit}"


def viewport_size(page):
    return page.evaluate("[window.innerWidth, window.innerHeight]")


def open_home(page, path="/index.html"):
    page.goto(BASE + path, wait_until="load")
    page.evaluate("document.fonts && document.fonts.ready")


def new_page(browser, width, height, **context_options):
    context = browser.new_context(
        viewport={"width": width, "height": height},
        reduced_motion="reduce",
        **context_options,
    )
    context.set_default_timeout(4000)
    context.set_default_navigation_timeout(15000)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
    page.on("console", lambda msg: errors.append(f"console.error: {msg.text}") if msg.type == "error" else None)
    page.on("requestfailed", lambda req: errors.append(f"requestfailed: {req.method} {req.url} {req.failure}"))
    return context, page, errors


def text(page, selector):
    loc = page.locator(selector)
    return loc.inner_text().strip() if loc.count() else ""


def attr(page, selector, name):
    loc = page.locator(selector)
    return loc.get_attribute(name) if loc.count() else None


def input_value(page, selector):
    return page.input_value(selector)


# --------------------------------------------------------------------------
# 1. First screen: usable calculator above the fold on desktop and phone
# --------------------------------------------------------------------------
def test_desktop_first_screen(browser):
    context, page, errors = new_page(browser, 1440, 900)
    try:
        open_home(page)
        suite.check("page h1 is the new declarative title", text(page, "#page-title") == NEW_H1, repr(text(page, "#page-title")))
        suite.check("document title is rewritten", page.title() == NEW_TITLE, repr(page.title()))
        for field in ["oldTime", "oldMag", "newMag", "oldAperture", "newAperture"]:
            ok, detail = visible_in_viewport(page, f"#enlarge-{field}")
            suite.check(f"input {field} visible on first load (1440x900)", ok, detail)
        ok, detail = visible_in_viewport(page, ".copy-btn[data-copy='enlarge']")
        suite.check("desktop: copy result action visible without scrolling", ok, detail)
        ok, detail = visible_in_viewport(page, "[data-reset='enlarge']")
        suite.check("desktop: restore-defaults action visible without scrolling", ok, detail)
        for tab in ["enlarge", "local", "strip"]:
            ok, detail = visible_in_viewport(page, f"#tab-{tab}")
            suite.check(f"desktop: mode tab {tab} visible without scrolling", ok, detail)
        ok, detail = visible_in_viewport(page, "#intro-trigger")
        suite.check("desktop: intro entry visible without scrolling", ok, detail)
        ok, detail = visible_in_viewport(page, "#enlarge-result")
        suite.check("desktop: full result sheet fits in the first viewport", ok, detail)
        suite.check("desktop: default result is 51.05 seconds", text(page, "#enlarge-headline") == "51.05", repr(text(page, "#enlarge-headline")))
        suite.check("no marketing hero block precedes the calculator", page.evaluate("document.querySelector('.hero, .timer-scene') === null"))
        masthead = rect_of(page, ".masthead-index")
        suite.check("editorial title strip is compact, not a hero", bool(masthead and masthead["height"] < 190), f"height={masthead['height'] if masthead else 'missing'}")
        suite.check("fresh desktop session has no console/page errors", not errors, "; ".join(errors))
    finally:
        context.close()


def test_mobile_first_screen(browser):
    context, page, errors = new_page(browser, 390, 844, is_mobile=True, has_touch=True, device_scale_factor=1)
    try:
        open_home(page)
        suite.check("mobile: page h1 is the new declarative title", text(page, "#page-title") == NEW_H1, repr(text(page, "#page-title")))
        dock = rect_of(page, "#proof-dock")
        suite.check("mobile: proof dock exists", bool(dock), "missing #proof-dock")
        dock_visible, detail = visible_in_viewport(page, "#proof-dock")
        suite.check("mobile: proof dock is fixed and visible on first load", dock_visible, detail)
        dock_top = dock["top"] if dock else 844
        for field in ["oldTime", "oldMag", "newMag", "oldAperture", "newAperture"]:
            ok, detail = visible_in_viewport(page, f"#enlarge-{field}", bottom_limit=dock_top)
            suite.check(f"mobile: input {field} visible above the dock on first load", ok, detail)
        suite.check("mobile: dock shows the real default result", text(page, "#dock-value") == "51.05" and "秒" in text(page, "#dock-unit"), f"value={text(page, '#dock-value')!r} unit={text(page, '#dock-unit')!r}")
        suite.check("mobile: dock label names the result", "新曝光" in text(page, "#dock-label"), repr(text(page, "#dock-label")))
        link = page.locator("#dock-link")
        suite.check("mobile: dock links to the full proof sheet", bool(link.count()) and attr(page, "#dock-link", "href") == "#enlarge-result", repr(attr(page, "#dock-link", "href")))
        if link.count():
            link.click()
            page.wait_for_function("document.querySelector('#enlarge-result .result-headline').getBoundingClientRect().top < window.innerHeight")
            ok, detail = visible_in_viewport(page, "#enlarge-result .result-headline", bottom_limit=dock_top)
            suite.check("mobile: tapping dock scrolls the full headline into view above dock", ok, detail)
        suite.check("mobile first load has no console/page errors", not errors, "; ".join(errors))
    finally:
        context.close()


# --------------------------------------------------------------------------
# 2. Tool introduction dialog: content, focus, close paths, scroll lock
# --------------------------------------------------------------------------
def dialog_open(page):
    return page.evaluate("document.getElementById('intro-dialog') && document.getElementById('intro-dialog').open === true")


def wait_dialog_closed(page):
    page.wait_for_function("document.getElementById('intro-dialog') && !document.getElementById('intro-dialog').open")


def open_intro(page):
    page.locator("#intro-trigger").click()
    page.wait_for_function("document.getElementById('intro-dialog') && document.getElementById('intro-dialog').open === true")


def test_intro_desktop(browser):
    context, page, errors = new_page(browser, 1440, 900)
    try:
        open_home(page)
        trigger = page.locator("#intro-trigger")
        suite.check("top entry reads 工具介绍", trigger.count() == 1 and "工具介绍" in trigger.inner_text(), repr(text(page, "#intro-trigger")))
        open_intro(page)
        dialog = page.locator("#intro-dialog")
        suite.check("intro opens as modal dialog", dialog.is_visible() and dialog.get_attribute("open") is not None)
        suite.check("dialog exposes dialog semantics", dialog.get_attribute("role") == "dialog" and dialog.get_attribute("aria-modal") == "true", f"role={dialog.get_attribute('role')} aria-modal={dialog.get_attribute('aria-modal')}")
        suite.check("dialog is named and described via aria", bool(attr(page, "#intro-dialog", "aria-labelledby")) and bool(attr(page, "#intro-dialog", "aria-describedby")))
        suite.check("trigger advertises dialog relationship", attr(page, "#intro-trigger", "aria-haspopup") == "dialog" and attr(page, "#intro-trigger", "aria-controls") == "intro-dialog")
        suite.check("trigger reports expanded state", attr(page, "#intro-trigger", "aria-expanded") == "true", repr(attr(page, "#intro-trigger", "aria-expanded")))
        dialog_text = dialog.inner_text()
        for label in ["用途", "使用步骤", "公式", "边界", "提示"]:
            suite.check(f"dialog covers {label}", label in dialog_text)
        for needle in ["薄透镜", "加光", "减光", "测试条", "揭纸", "试印", "localStorage", "剪贴板"]:
            suite.check(f"dialog explains {needle}", needle in dialog_text)
        section_count = page.locator("#intro-dialog .intro-section").count()
        suite.check("dialog has five numbered content sections", section_count == 5, f"count={section_count}")
        focused = page.evaluate("document.activeElement && document.activeElement.id")
        suite.check("focus moves into dialog on open", focused == "intro-close", repr(focused))
        inside = True
        for _ in range(30):
            page.keyboard.press("Tab")
            in_dialog = page.evaluate("document.getElementById('intro-dialog').contains(document.activeElement)")
            inside = inside and in_dialog
        suite.check("Tab focus stays trapped inside the modal", inside)
        page.keyboard.press("Shift+Tab")
        suite.check("Shift+Tab remains inside the modal", page.evaluate("document.getElementById('intro-dialog').contains(document.activeElement)"))
        suite.check("background scroll is locked while dialog is open", page.evaluate("getComputedStyle(document.documentElement).overflow === 'hidden'"))
        page.evaluate("window.scrollTo(0, 0)")
        page.mouse.move(700, 450)
        page.mouse.wheel(0, 900)
        page.wait_for_timeout(150)
        suite.check("wheel over open dialog does not scroll the document", page.evaluate("window.scrollY") == 0, f"scrollY={page.evaluate('window.scrollY')}")
        # Clicking real content must not dismiss the modal.
        page.locator("#intro-title").click()
        suite.check("clicking dialog content keeps it open", dialog_open(page))
        # Esc
        page.keyboard.press("Escape")
        wait_dialog_closed(page)
        page.wait_for_function("document.activeElement && document.activeElement.id === 'intro-trigger'")
        suite.check("Esc closes dialog and returns focus to trigger", not dialog_open(page) and page.evaluate("document.activeElement.id") == "intro-trigger")
        suite.check("scroll lock is released after Esc", page.evaluate("getComputedStyle(document.documentElement).overflow") != "hidden" and attr(page, "#intro-trigger", "aria-expanded") == "false")
        # Close button
        open_intro(page)
        page.locator("#intro-close").click()
        wait_dialog_closed(page)
        page.wait_for_function("document.activeElement && document.activeElement.id === 'intro-trigger'")
        suite.check("close button closes dialog and restores trigger focus", not dialog_open(page) and page.evaluate("document.activeElement.id") == "intro-trigger")
        # Backdrop
        open_intro(page)
        page.mouse.click(12, 12)
        wait_dialog_closed(page)
        page.wait_for_function("document.activeElement && document.activeElement.id === 'intro-trigger'")
        suite.check("backdrop click closes dialog and restores trigger focus", not dialog_open(page) and page.evaluate("document.activeElement.id") == "intro-trigger")
        # Keyboard activation works
        page.locator("#intro-trigger").focus()
        page.keyboard.press("Enter")
        page.wait_for_function("document.getElementById('intro-dialog').open === true")
        suite.check("keyboard Enter opens dialog and focuses close control", page.evaluate("document.activeElement.id") == "intro-close")
        page.keyboard.press("Escape")
        wait_dialog_closed(page)
        page.wait_for_function("document.activeElement && document.activeElement.id === 'intro-trigger'")
        guide_href = attr(page, "#intro-guide-link", "href")
        suite.check("dialog links to the full offline manual", guide_href == "docs/GUIDE.html", repr(guide_href))
        suite.check("desktop dialog flow has no console/page errors", not errors, "; ".join(errors))
    finally:
        context.close()


def test_intro_mobile(browser):
    context, page, errors = new_page(browser, 390, 844, is_mobile=True, has_touch=True, device_scale_factor=1)
    try:
        open_home(page)
        open_intro(page)
        sheet = rect_of(page, "#intro-dialog .intro-sheet")
        vw, vh = viewport_size(page)
        suite.check("mobile dialog sheet fits the phone viewport", bool(sheet) and sheet["left"] >= -0.5 and sheet["right"] <= vw + 0.5 and sheet["top"] >= -0.5 and sheet["bottom"] <= vh + 0.5, f"sheet={sheet} vw={vw} vh={vh}")
        metrics = page.evaluate("""() => {
          const dialog = document.getElementById('intro-dialog');
          const scroll = dialog.querySelector('.intro-scroll');
          const bar = dialog.querySelector('.intro-bar');
          const close = document.getElementById('intro-close');
          const r = close.getBoundingClientRect();
          return {
            dialogScroll: dialog.scrollWidth - dialog.clientWidth,
            sheetScroll: dialog.querySelector('.intro-sheet').scrollWidth - dialog.querySelector('.intro-sheet').clientWidth,
            contentScroll: scroll.scrollWidth - scroll.clientWidth,
            scrollHeight: scroll.scrollHeight,
            clientHeight: scroll.clientHeight,
            barTop: bar.getBoundingClientRect().top,
            barVisible: bar.getBoundingClientRect().top >= 0 && bar.getBoundingClientRect().bottom <= innerHeight,
            closeRect: {x: r.x, y: r.y, width: r.width, height: r.height, right: r.right}
          };
        }""")
        suite.check("mobile dialog has no horizontal overflow", metrics["dialogScroll"] <= 1 and metrics["sheetScroll"] <= 1 and metrics["contentScroll"] <= 1, json.dumps(metrics, ensure_ascii=False))
        suite.check("mobile dialog body is genuinely scrollable", metrics["scrollHeight"] > metrics["clientHeight"] + 40, json.dumps(metrics))
        suite.check("mobile close button has a touch-sized target", metrics["closeRect"]["width"] >= 44 and metrics["closeRect"]["height"] >= 44 and metrics["closeRect"]["right"] <= vw + 0.5, json.dumps(metrics["closeRect"]))
        box = page.locator("#intro-dialog .intro-scroll").bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, min(box["y"] + 240, 700))
        page.mouse.wheel(0, 900)
        page.wait_for_timeout(200)
        scrolled = page.evaluate("document.querySelector('#intro-dialog .intro-scroll').scrollTop")
        suite.check("touch-sized wheel scrolling moves dialog content", scrolled > 100, f"scrollTop={scrolled}")
        suite.check("dialog top bar and close control stay on screen while scrolled", page.evaluate("""() => {
          const bar = document.querySelector('#intro-dialog .intro-bar').getBoundingClientRect();
          const close = document.getElementById('intro-close').getBoundingClientRect();
          return bar.top >= -0.5 && bar.bottom <= innerHeight && close.top >= 0 && close.bottom <= innerHeight;
        }"""))
        suite.check("document behind mobile dialog does not scroll", page.evaluate("window.scrollY") == 0)
        suite.check("mobile dialog keeps focus inside", page.evaluate("document.getElementById('intro-dialog').contains(document.activeElement)"))
        page.locator("#intro-close").click()
        wait_dialog_closed(page)
        page.wait_for_function("document.activeElement && document.activeElement.id === 'intro-trigger'")
        suite.check("mobile close button closes dialog and restores focus", not dialog_open(page) and page.evaluate("document.activeElement.id") == "intro-trigger")
        page.locator("#intro-trigger").click()
        page.wait_for_function("document.getElementById('intro-dialog').open === true")
        page.mouse.click(4, 4)
        wait_dialog_closed(page)
        suite.check("mobile backdrop tap closes the dialog", not dialog_open(page))
        suite.check("mobile dialog flow has no console/page errors", not errors, "; ".join(errors))
    finally:
        context.close()


# --------------------------------------------------------------------------
# 3. Copy audit: no old slogans or rhetorical-question headings anywhere
# --------------------------------------------------------------------------
def read_utf8(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_copy_and_assets():
    index = read_utf8("index.html")
    guide = read_utf8("docs/GUIDE.html")
    readme = read_utf8("README.md")
    manifest = json.loads(read_utf8("manifest.webmanifest"))
    pkg = json.loads(read_utf8("package.json"))
    for label, content in [("index.html", index), ("docs/GUIDE.html", guide), ("README.md", readme), ("manifest.webmanifest", json.dumps(manifest, ensure_ascii=False)), ("package.json", json.dumps(pkg, ensure_ascii=False))]:
        for phrase in FORBIDDEN_OLD_COPY:
            suite.check(f"{label} no longer says {phrase}", phrase not in content)
    for label, content in [("index.html", index), ("docs/GUIDE.html", guide)]:
        headings = [h.strip() for h in __import__("re").findall(r"<h[123][^>]*>(.*?)</h[123]>", content, flags=__import__("re").S | __import__("re").I)]
        plain = [__import__("re").sub(r"<[^>]+>", "", h) for h in headings]
        suite.check(f"{label} has headings and none is a question", len(plain) > 0 and not any(("？" in h or "?" in h) for h in plain), f"headings={plain}")
    suite.check("manifest name is updated and descriptive", manifest.get("name") == "印相尺 PrintCalc · 暗房曝光计算工具" and manifest.get("short_name") == "印相尺", repr(manifest.get("name")))
    suite.check("manifest description is rewritten", "离线" in manifest.get("description", "") and "暗房" in manifest.get("description", "") and manifest.get("description") != "面向传统暗房的离线曝光计算工具，支持放大曝光换算、局部加减光与等档测试条时刻表。", repr(manifest.get("description")))
    suite.check("manifest colors match the new ink theme", manifest.get("theme_color") == "#0b0c0c" and manifest.get("background_color") == "#eef0ec", f"{manifest.get('theme_color')} / {manifest.get('background_color')}")
    suite.check("package version bumps to 1.1.0", pkg.get("version") == "1.1.0", repr(pkg.get("version")))
    suite.check("package description is rewritten in plain Chinese", "离线" in pkg.get("description", "") and "暗房" in pkg.get("description", "") and not any(p in pkg.get("description", "") for p in FORBIDDEN_OLD_COPY), repr(pkg.get("description")))
    suite.check("README positions PrintCalc as an offline darkroom calculator", "离线" in readme and "暗房" in readme and "放大" in readme and not any(p in readme for p in FORBIDDEN_OLD_COPY))
    suite.check("README points at the new desktop single-screen capture", "docs/screenshots/desktop-enlarge.png" in readme)
    suite.check("README points at the new phone single-screen capture", "docs/screenshots/mobile-enlarge.png" in readme)
    for stale in ["guide-desktop.png", "guide-mobile.png"]:
        suite.check(f"README no longer references stale capture {stale}", stale not in readme)
        suite.check(f"stale capture {stale} removed from docs/screenshots", not (ROOT / "docs" / "screenshots" / stale).exists())
    styles = read_utf8("styles.css")
    guide_css = read_utf8("docs/guide.css")
    for token in FORBIDDEN_OLD_TOKENS:
        suite.check(f"styles.css drops old warm/terracotta token {token}", token not in styles.lower())
        suite.check(f"guide.css drops old warm/terracotta token {token}", token not in guide_css.lower())
    for token, value in NEW_TOKENS.items():
        suite.check(f"styles.css defines {token}: {value}", f"{token}: {value}" in styles.replace(" ", "") or f"{token}:{value}" in styles.replace(" ", ""))
    suite.check("SMIL-free static guide remains script-free", "<script" not in guide.lower())
    sw = read_utf8("sw.js")
    suite.check("service worker cache name is bumped", f"const CACHE = '{NEW_CACHE}'" in sw)
    suite.check("service worker precaches guide stylesheet", "'./docs/guide.css'" in sw)
    site_test = read_utf8("tests/site.test.cjs")
    suite.check("node site test asserts the new manifest name and cache version", "印相尺 PrintCalc · 暗房曝光计算工具" in site_test and "printcalc-static-v1\\.1\\.0" in site_test)


def test_design_tokens(browser):
    context, page, errors = new_page(browser, 1440, 900)
    try:
        open_home(page)
        tokens = page.evaluate("""() => {
          const cs = getComputedStyle(document.documentElement);
          const pick = (name) => cs.getPropertyValue(name).trim().toLowerCase();
          return {paper: pick('--paper'), print: pick('--print'), ink: pick('--ink'), safelight: pick('--safelight')};
        }""")
        expected_tokens = {key.lstrip("-"): value for key, value in NEW_TOKENS.items()}
        suite.check("computed design tokens are the cool silver / ink / safelight set", tokens == expected_tokens, json.dumps(tokens))
        body_bg = page.evaluate("getComputedStyle(document.body).backgroundColor")
        suite.check("page background is cool silver paper, not warm ivory", body_bg in ("rgb(238, 240, 236)",), body_bg)
        card_bg = page.evaluate("getComputedStyle(document.querySelector('#enlarge-result')).backgroundColor")
        suite.check("result is printed on an ink-black block", card_bg == "rgb(11, 12, 12)", card_bg)
        bar_bg = page.evaluate("getComputedStyle(document.querySelector('.mode-bar')).backgroundColor")
        suite.check("mode rail is an ink-black band", bar_bg == "rgb(11, 12, 12)", bar_bg)
        heading = page.evaluate("""() => { const cs = getComputedStyle(document.querySelector('#enlarge-form h2')); return {weight: cs.fontWeight, family: cs.fontFamily, size: cs.fontSize}; }""")
        suite.check("editorial headline uses heavy sans-serif presence", int(heading["weight"]) >= 800 and "Noto Sans SC" in heading["family"], json.dumps(heading))
        num = page.evaluate("""() => { const cs = getComputedStyle(document.querySelector('#enlarge-result .result-headline')); return {weight: parseFloat(cs.fontWeight), family: cs.fontFamily, size: parseFloat(cs.fontSize), color: cs.color, spacing: cs.letterSpacing}; }""")
        suite.check("result uses oversized condensed numerals", num["weight"] >= 600 and num["size"] >= 56 and ("Bahnschrift" in num["family"] or "Arial Narrow" in num["family"] or "Condensed" in num["family"]), json.dumps(num))
        suite.check("result numerals are light on ink", num["color"] in ("rgb(245, 247, 244)", "rgb(243, 245, 242)", "rgb(244, 246, 243)"), num["color"])
        radii = page.evaluate("""() => Object.fromEntries(['.input-sheet', '#enlarge-result', '#enlarge-oldTime', '.copy-btn', '.chip', '.mode-tab', '.intro-trigger'].map(sel => {
          const el = document.querySelector(sel); return [sel, el ? getComputedStyle(el).borderRadius : 'missing'];
        }))""")
        suite.check("editorial controls and sheets are square, not rounded dashboard cards", all(v in ("0px",) for v in radii.values()), json.dumps(radii, ensure_ascii=False))
        red_usage = page.evaluate("""() => {
          const colorOf = (sel) => { const el = document.querySelector(sel); return el ? getComputedStyle(el).color : null; };
          return {unit: colorOf('#enlarge-result .result-headline small'), kicker: colorOf('#enlarge-form .kicker'), body: getComputedStyle(document.body).color};
        }""")
        suite.check("safelight red accents a result unit and kicker", red_usage["unit"] in ("rgb(255, 106, 89)", "rgb(224, 50, 36)") and red_usage["kicker"] in ("rgb(166, 31, 20)", "rgb(224, 50, 36)"), json.dumps(red_usage))
        suite.check("token checks produce no console/page errors", not errors, "; ".join(errors))
    finally:
        context.close()
    # Guide page follows the same editorial system.
    context, page, errors = new_page(browser, 1440, 900)
    try:
        page.goto(BASE + "/docs/GUIDE.html", wait_until="load")
        page.evaluate("document.fonts && document.fonts.ready")
        guide_tokens = page.evaluate("""() => { const cs = getComputedStyle(document.documentElement); return {paper: cs.getPropertyValue('--paper').trim().toLowerCase(), ink: cs.getPropertyValue('--ink').trim().toLowerCase(), safelight: cs.getPropertyValue('--safelight').trim().toLowerCase()}; }""")
        suite.check("guide shares silver / ink / safelight tokens", guide_tokens == {"paper": "#eef0ec", "ink": "#0b0c0c", "safelight": "#e03224"}, json.dumps(guide_tokens))
        body_bg = page.evaluate("getComputedStyle(document.body).backgroundColor")
        suite.check("guide background is cool silver paper", body_bg == "rgb(238, 240, 236)", body_bg)
        suite.check("guide title and heading are rewritten", "公式、假设与边界" in text(page, "#guideTitle") and "印相尺" in page.title(), f"{text(page, '#guideTitle')!r} / {page.title()!r}")
        suite.check("guide keeps six chapters", page.locator("main .chapter").count() == 6)
        suite.check("guide has no horizontal overflow at 1440px", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"))
        suite.check("guide has no console/page errors", not errors, "; ".join(errors))
        context.close()
        # mobile guide overflow
        context, page, errors = new_page(browser, 390, 844, is_mobile=True, has_touch=True, device_scale_factor=1)
        page.goto(BASE + "/docs/GUIDE.html", wait_until="load")
        suite.check("guide has no horizontal overflow at 390px", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), f"scrollWidth={page.evaluate('document.documentElement.scrollWidth')}")
        suite.check("mobile guide has no console/page errors", not errors, "; ".join(errors))
        context.close()
    except Exception:
        try:
            context.close()
        except Exception:
            pass
        raise


# --------------------------------------------------------------------------
# 4. Calculation behavior through the real UI (formulas unchanged)
# --------------------------------------------------------------------------
def test_calculations(browser):
    context, page, errors = new_page(browser, 1440, 900)
    origin = BASE
    context.grant_permissions(["clipboard-read", "clipboard-write"], origin=origin)
    try:
        open_home(page)
        suite.check("default enlargement result 51.05", text(page, "#enlarge-headline") == "51.05", text(page, "#enlarge-headline"))
        suite.check("default enlargement explanation mentions +2.09 stops and 4.254x", "2.09" in text(page, "#enlarge-deck") and "4.254" in text(page, "#enlarge-deck"), text(page, "#enlarge-deck"))
        suite.check("default magnification compensation 2.25x", text(page, "#enlarge-mag-factor") == "2.25×", text(page, "#enlarge-mag-factor"))
        suite.check("default aperture compensation 1.8906x", text(page, "#enlarge-ap-factor") == "1.8906×", text(page, "#enlarge-ap-factor"))
        suite.check("default total exposure factor 4.2539x", text(page, "#enlarge-total-factor") == "4.2539×", text(page, "#enlarge-total-factor"))
        suite.check("bridge repeats old exposure 12 s", text(page, "#enlarge-old-badge") == "12 s", text(page, "#enlarge-old-badge"))
        suite.check("bridge repeats total factor 4.254x", text(page, "#enlarge-factor-badge") == "4.254×", text(page, "#enlarge-factor-badge"))
        suite.check("bridge repeats new exposure 51.05 s", text(page, "#enlarge-new-badge") == "51.05 s", text(page, "#enlarge-new-badge"))
        steps = text(page, "#enlarge-steps")
        for snippet in ["((8 + 1) ÷ (5 + 1))²", "2.25×", "(11 ÷ 8)²", "1.8906×", "2.25 × 1.8906 = 4.2539×", "12 秒 × 4.2539 = 51.0469 秒"]:
            suite.check(f"explanation step contains {snippet}", snippet in steps, steps.replace("\n", " | "))
        # Independent values: 20s, 2x -> 6x, f/5.6 -> f/8 => (49/9)*(100/49)=100/9; 20*100/9=222.2222s
        for sel, val in [("#enlarge-oldTime", "20"), ("#enlarge-oldMag", "2"), ("#enlarge-newMag", "6"), ("#enlarge-oldAperture", "5.6"), ("#enlarge-newAperture", "8")]:
            page.fill(sel, val)
        suite.check("edited enlargement yields 222.22 s", text(page, "#enlarge-headline") == "222.22", text(page, "#enlarge-headline"))
        suite.check("edited magnification factor 5.4444x", text(page, "#enlarge-mag-factor") == "5.4444×", text(page, "#enlarge-mag-factor"))
        suite.check("edited aperture factor 2.0408x", text(page, "#enlarge-ap-factor") == "2.0408×", text(page, "#enlarge-ap-factor"))
        suite.check("edited total factor 11.1111x", text(page, "#enlarge-total-factor") == "11.1111×", text(page, "#enlarge-total-factor"))
        suite.check("edited deck states about +3.47 stops", "3.47" in text(page, "#enlarge-deck"), text(page, "#enlarge-deck"))
        # Equal exposure => zero stop change
        for sel, val in [("#enlarge-oldTime", "10"), ("#enlarge-oldMag", "5"), ("#enlarge-newMag", "5"), ("#enlarge-oldAperture", "8"), ("#enlarge-newAperture", "8")]:
            page.fill(sel, val)
        suite.check("unchanged optics keep exposure unchanged (10.00 s)", text(page, "#enlarge-headline") == "10.00" and "保持不变" in text(page, "#enlarge-deck"), f"{text(page, '#enlarge-headline')} / {text(page, '#enlarge-deck')}")
        # Reset + undo
        page.locator("[data-reset='enlarge']").click()
        suite.check("reset restores default 51.05 s", input_value(page, "#enlarge-oldTime") == "12" and text(page, "#enlarge-headline") == "51.05", text(page, "#enlarge-headline"))
        suite.check("reset toast offers undo", text(page, "#toast").find("已恢复") >= 0 and text(page, "#toast-action") == "撤销", text(page, "#toast"))
        page.locator("#toast-action").click()
        suite.check("undo restores previous edit and hides undo toast", input_value(page, "#enlarge-oldTime") == "10" and text(page, "#enlarge-headline") == "10.00" and not page.locator("#toast-action").is_visible(), text(page, "#enlarge-headline"))
        page.locator("[data-reset='enlarge']").click()
        # Clipboard copies the actual result
        page.locator(".copy-btn[data-copy='enlarge']").click()
        page.wait_for_function("document.getElementById('toast-text').textContent.includes('已复制')")
        copied = page.evaluate("navigator.clipboard.readText()")
        suite.check("copy writes the enlargement worksheet to clipboard", "放大曝光单" in copied and "总曝光系数：4.2539×（+2.089 档）" in copied and "建议新曝光：51.05 秒" in copied, repr(copied[:160]))
        suite.check("copy toast is plain, not chatty", "已复制放大曝光结果" in text(page, "#toast"), text(page, "#toast"))
        # Invalid/empty state
        page.fill("#enlarge-oldTime", "abc")
        suite.check("invalid input hides the result sheet", not page.locator("#enlarge-result").is_visible())
        suite.check("invalid input shows the empty/error state", page.locator("#enlarge-invalid").is_visible() and "修正" in text(page, "#enlarge-invalid"), text(page, "#enlarge-invalid"))
        suite.check("invalid field exposes aria-invalid and a concrete error", attr(page, "#enlarge-oldTime", "aria-invalid") == "true" and "旧曝光时间" in text(page, "#enlarge-oldTime-error") and text(page, "#enlarge-oldTime-error").strip() != "", text(page, "#enlarge-oldTime-error"))
        suite.check("copy is disabled while input is invalid", page.locator(".copy-btn[data-copy='enlarge']").is_disabled())
        page.fill("#enlarge-oldTime", "12")
        suite.check("fixing the input restores result and copy", page.locator("#enlarge-result").is_visible() and not page.locator("#enlarge-invalid").is_visible() and not page.locator(".copy-btn[data-copy='enlarge']").is_disabled())
        suite.check("error message is cleared after recovery", text(page, "#enlarge-oldTime-error").strip() == "" and attr(page, "#enlarge-oldTime", "aria-invalid") is None)

        # Tabs: click + roving tabindex keyboard
        page.locator("#tab-local").click()
        suite.check("clicking local tab activates its panel", page.locator("#panel-local").is_visible() and not page.locator("#panel-enlarge").is_visible() and attr(page, "#tab-local", "aria-selected") == "true")
        suite.check("local default burn result 12.00 s", text(page, "#local-headline") == "12.00" and "补充曝光" in text(page, "#local-caption"), f"{text(page, '#local-headline')} / {text(page, '#local-caption')}")
        suite.check("local burn default context 12 s +1 stop", "+1 档" in text(page, "#local-context") and "12 秒" in text(page, "#local-context"), text(page, "#local-context"))
        suite.check("local burn metrics: 2x light, +12 s, total 24 s", text(page, "#local-m1-value") == "×2" and text(page, "#local-m2-value") == "12 秒" and text(page, "#local-m3-value") == "24 秒", f"{text(page, '#local-m1-value')} {text(page, '#local-m2-value')} {text(page, '#local-m3-value')}")
        suite.check("burn bar uses full extra exposure width", text(page, "#local-accent-label") == "额外加光" and text(page, "#local-accent-value") == "12 s" and page.locator(".local-visual").get_attribute("class").find("is-dodge") < 0)
        page.locator("[data-local-stops='0.5']").click()
        suite.check("half-stop burn preset yields 4.97 s", input_value(page, "#local-stops") == "0.5" and text(page, "#local-headline") == "4.97", text(page, "#local-headline"))
        suite.check("active preset exposes aria-pressed", attr(page, "[data-local-stops='0.5']", "aria-pressed") == "true" and attr(page, "[data-local-stops='1']", "aria-pressed") == "false")
        page.locator("#local-method-dodge").check()
        suite.check("dodge half-stop yields 3.51 s (12*(1-2^-0.5))", text(page, "#local-headline") == "3.51" and "遮挡" in text(page, "#local-caption"), f"{text(page, '#local-headline')} / {text(page, '#local-caption')}")
        suite.check("dodge metrics: retained 0.707x, dodge 3.515 s, local 8.485 s", text(page, "#local-m1-value") == "×0.707" and text(page, "#local-m2-value") == "3.515 秒" and text(page, "#local-m3-value") == "8.485 秒", f"{text(page, '#local-m1-value')} {text(page, '#local-m2-value')} {text(page, '#local-m3-value')}")
        suite.check("dodge visual receives is-dodge class", "is-dodge" in (page.locator(".local-visual").get_attribute("class") or ""))
        suite.check("dodge slider mirror shows the real values", text(page, "#local-accent-label") == "遮住时间" and text(page, "#local-accent-value") == "3.515 s" and text(page, "#local-base-label") == "12 s", f"{text(page, '#local-accent-label')} {text(page, '#local-accent-value')} / {text(page, '#local-base-label')}")
        page.locator("#local-baseTime").fill("0")
        suite.check("invalid local base time hides result and shows error", not page.locator("#local-result").is_visible() and page.locator("#local-invalid").is_visible() and "基准曝光" in text(page, "#local-baseTime-error"), text(page, "#local-baseTime-error"))
        page.locator("[data-reset='local']").click()
        suite.check("reset local returns to burn +1 stop, 12.00 s", input_value(page, "#local-stops") == "1" and page.locator("#local-method-burn").is_checked() and text(page, "#local-headline") == "12.00", text(page, "#local-headline"))
    finally:
        context.close()


def test_strip_and_keyboard(browser):
    context, page, errors = new_page(browser, 1440, 900)
    try:
        open_home(page)
        page.locator("#tab-strip").click()
        suite.check("strip default step is 0.500 stops/cell", text(page, "#strip-headline") == "0.500", text(page, "#strip-headline"))
        suite.check("strip default summary: 3 stops over 7 cells, revealing 7th at t=0", "3 档" in text(page, "#strip-deck") and "7" in text(page, "#strip-deck") and "0 秒" in text(page, "#strip-deck"), text(page, "#strip-deck"))
        suite.check("strip stats: min 4 s, max 32 s, span 3 stops, ratio 8x", text(page, "#strip-min") == "4 秒" and text(page, "#strip-max") == "32 秒" and text(page, "#strip-span") == "3 档" and text(page, "#strip-ratio") == "曝光比 8×", f"{text(page, '#strip-min')} {text(page, '#strip-max')} {text(page, '#strip-span')} {text(page, '#strip-ratio')}")
        rows = page.locator("#strip-rows .strip-row")
        suite.check("strip renders seven chronological rows", rows.count() == 7, f"count={rows.count()}")
        if rows.count() == 7:
            suite.check("first chronological row reveals cell 7 at 00.000s / 32.000s target", rows.nth(0).get_attribute("data-strip-number") == "7" and "00.000s" in rows.nth(0).inner_text() and "揭开第 7 格" in rows.nth(0).inner_text() and "目标曝光 32.000 秒" in rows.nth(0).inner_text(), rows.nth(0).inner_text())
            suite.check("second chronological row reveals cell 6 at 09.373s / 22.627s target", rows.nth(1).get_attribute("data-strip-number") == "6" and "09.373s" in rows.nth(1).inner_text() and "22.627" in rows.nth(1).inner_text(), rows.nth(1).inner_text())
            suite.check("last chronological row reveals cell 1 at 28.000s / 4.000s target", rows.nth(6).get_attribute("data-strip-number") == "1" and "28.000s" in rows.nth(6).inner_text() and "目标曝光 4.000 秒" in rows.nth(6).inner_text(), rows.nth(6).inner_text())
        suite.check("strip finish line ends at 32.000s", "32.000s" in text(page, "#strip-finish") and "取出相纸" in text(page, "#strip-finish"), text(page, "#strip-finish"))
        suite.check("strip default preset is pressed", attr(page, "[data-strip-short='4'][data-strip-long='32'][data-strip-count='7']", "aria-pressed") == "true")
        page.locator("[data-strip-short='4'][data-strip-long='16'][data-strip-count='5']").click()
        suite.check("5-cell 4–16 s preset yields 0.500 stop spacing", text(page, "#strip-headline") == "0.500" and page.locator("#strip-rows .strip-row").count() == 5, f"{text(page, '#strip-headline')} rows={page.locator('#strip-rows .strip-row').count()}")
        suite.check("5-cell stats update to 2 stops / ratio 4x", text(page, "#strip-span") == "2 档" and text(page, "#strip-ratio") == "曝光比 4×", f"{text(page, '#strip-span')} / {text(page, '#strip-ratio')}")
        first5 = page.locator("#strip-rows .strip-row").nth(0)
        suite.check("5-cell first reveal cell 5 at t=0 / target 16s", first5.get_attribute("data-strip-number") == "5" and "00.000s" in first5.inner_text() and "目标曝光 16.000 秒" in first5.inner_text(), first5.inner_text())
        second5 = page.locator("#strip-rows .strip-row").nth(1).inner_text()
        suite.check("5-cell second reveal cell 4 at 04.686s / target 11.314s", "04.686s" in second5 and "揭开第 4 格" in second5 and "目标曝光 11.314 秒" in second5, second5)
        page.locator("[data-strip-short='8'][data-strip-long='32'][data-strip-count='9']").click()
        suite.check("9-cell 8–32 s preset yields 0.250 stop spacing and 9 rows", text(page, "#strip-headline") == "0.250" and page.locator("#strip-rows .strip-row").count() == 9, f"{text(page, '#strip-headline')} rows={page.locator('#strip-rows .strip-row').count()}")
        page.fill("#strip-strips", "1.5")
        suite.check("invalid strip count (1.5) hides result and explains range", not page.locator("#strip-result").is_visible() and page.locator("#strip-invalid").is_visible() and "2" in text(page, "#strip-strips-error") and "12" in text(page, "#strip-strips-error"), text(page, "#strip-strips-error"))
        page.fill("#strip-shortest", "40")
        page.fill("#strip-longest", "30")
        page.fill("#strip-strips", "5")
        suite.check("longest <= shortest is rejected with a concrete message", not page.locator("#strip-result").is_visible() and "最长曝光" in text(page, "#strip-longest-error") and "最短曝光" in text(page, "#strip-longest-error"), text(page, "#strip-longest-error"))
        page.locator("[data-reset='strip']").click()
        suite.check("reset strip restores 4–32 s / 7 cells and 0.500", input_value(page, "#strip-longest") == "32" and input_value(page, "#strip-strips") == "7" and text(page, "#strip-headline") == "0.500", text(page, "#strip-headline"))
        # Copy strip worksheet
        context.grant_permissions(["clipboard-read", "clipboard-write"], origin=BASE)
        page.locator(".copy-btn[data-copy='strip']").click()
        page.wait_for_function("document.getElementById('toast-text').textContent.includes('已复制')")
        copied = page.evaluate("navigator.clipboard.readText()")
        suite.check("strip copy contains timing table and finish", "测试条时刻表" in copied and "t = 00.000s  揭开第 7 格 → 目标曝光 32.000 秒" in copied and "t = 32.000s  结束曝光，取出相纸。" in copied, repr(copied[:220]))
        # Roving keyboard navigation
        page.locator("#tab-strip").focus()
        page.keyboard.press("ArrowLeft")
        suite.check("ArrowLeft moves focus and selection to local tab", page.evaluate("document.activeElement.id") == "tab-local" and attr(page, "#tab-local", "aria-selected") == "true" and page.locator("#panel-local").is_visible())
        page.keyboard.press("Home")
        suite.check("Home jumps to enlarge tab", page.evaluate("document.activeElement.id") == "tab-enlarge" and attr(page, "#tab-enlarge", "aria-selected") == "true")
        page.keyboard.press("End")
        suite.check("End jumps to strip tab", page.evaluate("document.activeElement.id") == "tab-strip" and attr(page, "#tab-strip", "aria-selected") == "true")
        page.keyboard.press("ArrowRight")
        suite.check("ArrowRight wraps from strip to enlarge tab", page.evaluate("document.activeElement.id") == "tab-enlarge" and attr(page, "#tab-enlarge", "aria-selected") == "true")
        suite.check("every tab exposes aria-controls to its panel", all(attr(page, f"#tab-{m}", "aria-controls") == f"panel-{m}" for m in ("enlarge", "local", "strip")))
        suite.check("calculations flow has no console/page errors", not errors, "; ".join(errors))
    finally:
        context.close()


def test_persistence_and_dock_sync(browser):
    context, page, errors = new_page(browser, 390, 844, is_mobile=True, has_touch=True, device_scale_factor=1)
    try:
        open_home(page)
        page.fill("#enlarge-oldTime", "20")
        suite.check("mobile: live edit updates dock to 85.08 s", text(page, "#dock-value") == "85.08", text(page, "#dock-value"))
        page.locator("#enlarge-oldTime").fill("bad")
        suite.check("mobile: invalid input marks dock as awaiting correction", "修正" in text(page, "#dock-value") or "修正" in text(page, "#dock-label"), f"{text(page, '#dock-value')} / {text(page, '#dock-label')}")
        suite.check("mobile: invalid dock link points at the error state", attr(page, "#dock-link", "href") == "#enlarge-invalid", repr(attr(page, "#dock-link", "href")))
        page.fill("#enlarge-oldTime", "20")
        page.locator("#tab-local").click()
        suite.check("mobile: switching mode updates dock to local result", text(page, "#dock-value") == "12.00" and "局部" in text(page, "#dock-label") and attr(page, "#dock-link", "href") == "#local-result", f"{text(page, '#dock-label')} {text(page, '#dock-value')} {attr(page, '#dock-link', 'href')}")
        page.locator("#local-method-dodge").check()
        suite.check("mobile: live local method change updates dock to 6.00 s", text(page, "#dock-value") == "6.00", text(page, "#dock-value"))
        page.locator("#tab-strip").click()
        suite.check("mobile: dock mirrors strip result 0.500", text(page, "#dock-value") == "0.500" and attr(page, "#dock-link", "href") == "#strip-result", f"{text(page, '#dock-value')} / {attr(page, '#dock-link', 'href')}")
        suite.check("mobile: interactive controls meet 44px touch target or spacing", page.evaluate("""() => ['#intro-trigger', '#tab-enlarge', '#tab-local', '#tab-strip'].every(sel => document.querySelector(sel).getBoundingClientRect().height >= 44)"""))
        # Persistence across reload
        page.reload(wait_until="load")
        page.evaluate("document.fonts && document.fonts.ready")
        suite.check("reload restores selected mode (strip)", attr(page, "#tab-strip", "aria-selected") == "true" and page.locator("#panel-strip").is_visible())
        suite.check("reload restores previous local dodge choice in storage", json.loads(page.evaluate("localStorage.getItem('printcalc:workspace:v1')"))["local"]["method"] == "dodge")
        suite.check("reload keeps dock showing restored strip result", text(page, "#dock-value") == "0.500", text(page, "#dock-value"))
        page.locator("#tab-enlarge").click()
        suite.check("restored enlarge edit 20 s persists (85.08 s)", input_value(page, "#enlarge-oldTime") == "20" and text(page, "#enlarge-headline") == "85.08", text(page, "#enlarge-headline"))
        suite.check("mobile flow has no console/page errors", not errors, "; ".join(errors))
    finally:
        context.close()


# --------------------------------------------------------------------------
# 5. Responsive integrity at 390 and 1440 across modes and dialog
# --------------------------------------------------------------------------
def overflow_report(page):
    return page.evaluate("""() => {
      const vw = window.innerWidth;
      const doc = document.documentElement;
      const offenders = [];
      for (const el of document.querySelectorAll('body *')) {
        const cs = getComputedStyle(el);
        if (cs.display === 'none' || cs.visibility === 'hidden' || el.closest('[hidden]') || el.closest('dialog:not([open])')) continue;
        const r = el.getBoundingClientRect();
        if (r.width > 0 && (r.right > vw + 0.6 || r.left < -0.6)) {
          const id = el.id ? '#' + el.id : '';
          const cls = typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\\s+/).join('.') : '';
          offenders.push(el.tagName.toLowerCase() + id + cls + ' ' + Math.round(r.left) + '..' + Math.round(r.right));
          if (offenders.length >= 8) break;
        }
      }
      return {docScroll: doc.scrollWidth, bodyScroll: document.body.scrollWidth, innerWidth: vw, offenders};
    }""")


def test_responsive_integrity(browser):
    for label, width, height, kwargs in [
        ("desktop 1440", 1440, 900, {}),
        ("phone 390", 390, 844, {"is_mobile": True, "has_touch": True, "device_scale_factor": 1}),
    ]:
        context, page, errors = new_page(browser, width, height, **kwargs)
        try:
            open_home(page)
            for mode in ["enlarge", "local", "strip"]:
                page.locator(f"#tab-{mode}").click()
                if mode == "local":
                    page.locator("#local-method-dodge").check()
                page.wait_for_timeout(50)
                report = overflow_report(page)
                suite.check(f"{label}: {mode} mode has no horizontal overflow (doc or element)", report["docScroll"] <= report["innerWidth"] + 1 and report["bodyScroll"] <= report["innerWidth"] + 1 and not report["offenders"], json.dumps(report, ensure_ascii=False))
                # content under a fixed mobile dock must remain reachable
                if width == 390:
                    reachable = page.evaluate("""() => {
                      const dock = document.querySelector('#proof-dock').getBoundingClientRect();
                      window.scrollTo(0, document.documentElement.scrollHeight);
                      const footer = document.querySelector('.site-footer');
                      const footerRect = footer.getBoundingClientRect();
                      const lastLinks = [...footer.querySelectorAll('a')].map(a => a.getBoundingClientRect().bottom);
                      return {dockTop: dock.top, footerBottom: footerRect.bottom, linksBottom: Math.max(...lastLinks)};
                    }""")
                    suite.check(f"{label}: {mode} footer links scroll clear of the proof dock", reachable["linksBottom"] <= reachable["dockTop"] - 2, json.dumps(reachable))
                # errors / empty state fits too
                if mode == "enlarge":
                    page.fill("#enlarge-oldTime", "0")
                    report = overflow_report(page)
                    suite.check(f"{label}: {mode} invalid state has no horizontal overflow", report["docScroll"] <= report["innerWidth"] + 1 and not report["offenders"], json.dumps(report, ensure_ascii=False))
                    page.fill("#enlarge-oldTime", "12")
            page.evaluate("window.scrollTo(0, 0)")
            # Dialog fits the viewport in both environments
            page.locator("#intro-trigger").click()
            page.wait_for_function("document.getElementById('intro-dialog').open === true")
            dlg = page.evaluate("""() => {
              const sheet = document.querySelector('#intro-dialog .intro-sheet').getBoundingClientRect();
              const scroll = document.querySelector('#intro-dialog .intro-scroll');
              return {left: sheet.left, right: sheet.right, top: sheet.top, bottom: sheet.bottom, vw: innerWidth, vh: innerHeight, overflow: scroll.scrollWidth - scroll.clientWidth};
            }""")
            suite.check(f"{label}: intro dialog fits viewport without horizontal scroll", dlg["left"] >= -0.5 and dlg["right"] <= dlg["vw"] + 0.5 and dlg["top"] >= -0.5 and dlg["bottom"] <= dlg["vh"] + 0.5 and dlg["overflow"] <= 1, json.dumps(dlg))
            page.keyboard.press("Escape")
            wait_dialog_closed(page)
            suite.check(f"{label}: responsive checks produce no console/page errors", not errors, "; ".join(errors))
        finally:
            context.close()
    # Short-height desktop still opens the tool introduction with scrollable content
    context, page, errors = new_page(browser, 1024, 560)
    try:
        open_home(page)
        open_intro(page)
        metrics = page.evaluate("""() => { const d = document.getElementById('intro-dialog'); const s = document.querySelector('#intro-dialog .intro-scroll'); return {sheetBottom: d.querySelector('.intro-sheet').getBoundingClientRect().bottom, vh: innerHeight, scrollable: s.scrollHeight > s.clientHeight, closeVisible: document.getElementById('intro-close').getBoundingClientRect().bottom <= innerHeight}; }""")
        suite.check("short desktop viewport: dialog sheet fits and its body scrolls independently", metrics["sheetBottom"] <= metrics["vh"] + 0.5 and metrics["scrollable"] and metrics["closeVisible"], json.dumps(metrics))
        suite.check("short desktop viewport has no errors", not errors, "; ".join(errors))
    finally:
        context.close()


# --------------------------------------------------------------------------
# 6. Offline PWA regression: bumped SW, precache, offline reload + guide
# --------------------------------------------------------------------------
def test_pwa_offline(browser):
    context, page, errors = new_page(browser, 1280, 860)
    try:
        open_home(page)
        page.evaluate("async () => { await navigator.serviceWorker.ready; }")
        page.wait_for_function("navigator.serviceWorker.controller !== null", timeout=8000)
        sw_info = page.evaluate("""async () => {
          const reg = await navigator.serviceWorker.ready;
          return {active: reg.active && reg.active.state, script: reg.active && reg.active.scriptURL, controlled: !!navigator.serviceWorker.controller};
        }""")
        suite.check("service worker activates and controls the page", sw_info["active"] == "activated" and sw_info["script"].endswith("/sw.js"), json.dumps(sw_info))
        cache_info = page.evaluate("""async () => {
          const keys = await caches.keys();
          const names = keys.filter(k => k.startsWith('printcalc-'));
          const cache = await caches.open('printcalc-static-v1.1.0-r1');
          const requests = await cache.keys();
          return {names, entries: requests.map(r => new URL(r.url).pathname)};
        }""")
        suite.check("only the new cache version remains active", cache_info["names"] == [NEW_CACHE], json.dumps(cache_info["names"]))
        entries = set(cache_info["entries"])
        for required in ["/index.html", "/styles.css", "/src/calc.js", "/src/app.js", "/manifest.webmanifest", "/docs/GUIDE.html", "/docs/guide.css", "/assets/fonts/noto-sans-sc.woff2", "/assets/icon-192.png"]:
            suite.check(f"new SW precache contains {required}", required in entries, json.dumps(sorted(entries)))
        pre_errors = list(errors)
        # Go offline and reload the calculator
        context.set_offline(True)
        page.reload(wait_until="load")
        page.evaluate("document.fonts && document.fonts.ready")
        suite.check("offline reload still renders the new app shell", text(page, "#page-title") == NEW_H1)
        suite.check("offline calculator still computes default 51.05 s", text(page, "#enlarge-headline") == "51.05", text(page, "#enlarge-headline"))
        page.locator("#tab-local").click()
        suite.check("offline mode switch still computes local burn 12.00 s", page.locator("#panel-local").is_visible() and text(page, "#local-headline") == "12.00", text(page, "#local-headline"))
        page.locator("#intro-trigger").click()
        page.wait_for_function("document.getElementById('intro-dialog').open === true")
        suite.check("offline intro dialog opens with full content", "薄透镜" in text(page, "#intro-dialog"))
        page.keyboard.press("Escape")
        wait_dialog_closed(page)
        errors_offline_calc = list(errors)[len(pre_errors):]
        # Static guide is served by the SW cache while offline
        guide = context.new_page()
        guide_errors = []
        guide.on("pageerror", lambda exc: guide_errors.append(f"pageerror: {exc}"))
        guide.on("console", lambda msg: guide_errors.append(f"console.error: {msg.text}") if msg.type == "error" else None)
        guide.goto(BASE + "/docs/GUIDE.html", wait_until="load")
        suite.check("offline guide loads from cache", "公式、假设与边界" in guide.locator("#guideTitle").inner_text())
        suite.check("offline guide gets cached stylesheet (cool paper)", guide.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(238, 240, 236)", guide.evaluate("getComputedStyle(document.body).backgroundColor"))
        suite.check("offline guide keeps six chapters", guide.locator("main .chapter").count() == 6)
        guide.close()
        # Back home offline still works after navigating away
        page.goto(BASE + "/index.html", wait_until="load")
        suite.check("offline navigation back home recomputes", text(page, "#page-title") == NEW_H1 and page.locator("#calculator").is_visible())
        suite.check("offline reload/mode/dialog flow logs no console or page errors", not errors_offline_calc, "; ".join(errors_offline_calc))
        suite.check("offline guide logs no console or page errors", not guide_errors, "; ".join(guide_errors))
    finally:
        context.close()


# --------------------------------------------------------------------------
# 7. Real single-screen documentation screenshots
# --------------------------------------------------------------------------
def png_size(path):
    data = Path(path).read_bytes()[:24]
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", data[16:24])


def test_screenshots(browser):
    shots_dir = ROOT / "docs" / "screenshots"
    shots_dir.mkdir(parents=True, exist_ok=True)
    targets = [
        ("desktop-enlarge.png", 1440, 900, {}),
        ("mobile-enlarge.png", 390, 844, {"is_mobile": True, "has_touch": True, "device_scale_factor": 1}),
    ]
    for filename, width, height, kwargs in targets:
        context, page, errors = new_page(browser, width, height, **kwargs)
        try:
            open_home(page)
            token = page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--paper').trim().toLowerCase()")
            suite.check(f"{filename}: new design is active before capture", token == "#eef0ec", f"--paper={token}")
            if token != "#eef0ec":
                continue
            page.evaluate("""async () => {
              if (document.fonts) await document.fonts.ready;
              window.scrollTo(0, 0);
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
            }""")
            path = shots_dir / filename
            # Let the page's own reduced-motion rules settle transitions. Playwright's
            # animations="disabled" injects inline styles, which the app's strict CSP
            # correctly refuses (and logs as a console error).
            page.emulate_media(reduced_motion="reduce")
            page.evaluate("""async () => {
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
            }""")
            # caret="initial" avoids Playwright injecting a caret-hiding style
            # element, which the document's style-src CSP intentionally blocks.
            page.screenshot(path=str(path), full_page=False, caret="initial")
            size = png_size(path)
            suite.check(f"{filename} is a true {width}x{height} single-viewport capture", size == (width, height), f"size={size}")
            suite.check(f"{filename} capture has no console/page errors", not errors, "; ".join(errors))
        finally:
            context.close()


# --------------------------------------------------------------------------
# Runner
# --------------------------------------------------------------------------
def main():
    server = http.server.ThreadingHTTPServer((HOST, PORT), functools.partial(QuietHandler, directory=str(ROOT)))
    thread = threading.Thread(target=server.serve_forever, name="printcalc-acceptance-server", daemon=True)
    thread.start()
    started = time.time()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            try:
                tests = [
                    ("Desktop first screen (1440x900)", lambda: suite.run("desktop-first", test_desktop_first_screen, browser)),
                    ("Phone first screen (390x844)", lambda: suite.run("mobile-first", test_mobile_first_screen, browser)),
                    ("Intro dialog — desktop & keyboard", lambda: suite.run("intro-desktop", test_intro_desktop, browser)),
                    ("Intro dialog — phone scroll & touch", lambda: suite.run("intro-mobile", test_intro_mobile, browser)),
                    ("Copy audit: headlines, meta, manifest, README, manual", lambda: suite.run("copy-audit", test_copy_and_assets)),
                    ("Design tokens and editorial system", lambda: suite.run("design-tokens", test_design_tokens, browser)),
                    ("Calculations through the real UI", lambda: suite.run("calculations", test_calculations, browser)),
                    ("Test strip, copy, undo and keyboard tabs", lambda: suite.run("strip-keyboard", test_strip_and_keyboard, browser)),
                    ("Persistence and mobile proof dock sync", lambda: suite.run("persistence-dock", test_persistence_and_dock_sync, browser)),
                    ("Responsive overflow at 390 / 1440 / short desktop", lambda: suite.run("responsive", test_responsive_integrity, browser)),
                    ("Offline PWA / service worker regression", lambda: suite.run("pwa-offline", test_pwa_offline, browser)),
                    ("Documentation screenshots", lambda: suite.run("screenshots", test_screenshots, browser)),
                ]
                if os.environ.get("PRINT_CALC_SHOTS") == "only":
                    tests = tests[-1:]
                for title, fn in tests:
                    suite.section(title)
                    fn()
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
    elapsed = time.time() - started
    print(f"\n=== PrintCalc UI acceptance: {suite.passed} passed, {len(suite.failures)} failed in {elapsed:.1f}s ===")
    if suite.failures:
        print("Failures:")
        for failure in suite.failures:
            print(" - " + failure)
        return 1
    print("All browser checks passed; local test server on %s:%d has been shut down." % (HOST, PORT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
