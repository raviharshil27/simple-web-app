"""Unit tests for displaying the current release version in Year Calendar."""

from html.parser import HTMLParser
from pathlib import Path
import re
import shutil
import subprocess
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
INDEX_HTML = REPO_ROOT / "index.html"
APP_JS = REPO_ROOT / "app.js"
STYLE_CSS = REPO_ROOT / "style.css"

SEMVER_PATTERN = re.compile(
    r"^v\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$"
)
REQUIRED_THEME_VARS = (
    "--bg",
    "--card",
    "--text",
    "--muted",
    "--border",
    "--accent",
    "--weekend",
    "--today-bg",
    "--today-text",
)
EXPECTED_VERSION = "v0.2.0"


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    value = hex_color.lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def _relative_luminance(hex_color: str) -> float:
    def channel(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = _hex_to_rgb(hex_color)
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def _contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1 = _relative_luminance(fg_hex)
    l2 = _relative_luminance(bg_hex)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


class _StructureParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.events: list[tuple[str, str, dict[str, str | None]]] = []
        self.ids: list[str] = []
        self.headings: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        self.events.append(("start", tag, attr_map))
        if "id" in attr_map and attr_map["id"] is not None:
            self.ids.append(attr_map["id"])
        if re.fullmatch(r"h[1-6]", tag):
            self.headings.append(tag)

    def handle_endtag(self, tag: str) -> None:
        self.events.append(("end", tag, {}))


def _strip_css_comments(raw_css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", raw_css, flags=re.S)


def _extract_css_block(css: str, selector: str) -> str:
    match = re.search(rf"(?:^|\n|\}})\s*{re.escape(selector)}\s*\{{([^}}]*)\}}", css, flags=re.S)
    return match.group(1) if match else ""


class ReleaseVersionTests(unittest.TestCase):
    def test_html_footer_structure_and_ordering(self) -> None:
        html = INDEX_HTML.read_text(encoding="utf-8")
        parser = _StructureParser()
        parser.feed(html)

        self.assertEqual(len(parser.ids), len(set(parser.ids)), f"Duplicate IDs found: {parser.ids}")
        self.assertEqual(parser.headings, ["h1"], f"Unexpected heading tags: {parser.headings}")

        footer_starts = [i for i, e in enumerate(parser.events) if e[0] == "start" and e[1] == "footer"]
        footer_ends = [i for i, e in enumerate(parser.events) if e[0] == "end" and e[1] == "footer"]
        self.assertEqual(len(footer_starts), 1, "Expected exactly one <footer> start tag")
        self.assertEqual(len(footer_ends), 1, "Expected exactly one <footer> end tag")
        self.assertLess(footer_starts[0], footer_ends[0])

        main_ends = [i for i, e in enumerate(parser.events) if e[0] == "end" and e[1] == "main"]
        script_starts = [
            i
            for i, e in enumerate(parser.events)
            if e[0] == "start" and e[1] == "script" and e[2].get("src") == "app.js"
        ]
        self.assertEqual(len(main_ends), 1)
        self.assertEqual(len(script_starts), 1)
        self.assertLess(main_ends[0], footer_starts[0], "<footer> must follow </main>")
        self.assertLess(footer_ends[0], script_starts[0], "<footer> must precede app.js script")

        inner = parser.events[footer_starts[0] + 1 : footer_ends[0]]
        self.assertEqual(len(inner), 2, f"Expected single closed <p> inside <footer>, got {inner}")
        self.assertEqual(inner[0][0], "start")
        self.assertEqual(inner[0][1], "p")
        self.assertEqual(inner[0][2].get("id"), "release-version")
        self.assertEqual(inner[0][2].get("class"), "release-version")
        self.assertEqual(inner[1][0], "end")
        self.assertEqual(inner[1][1], "p")

        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)

    def test_app_js_release_version_contract(self) -> None:
        js = APP_JS.read_text(encoding="utf-8")

        match = re.search(r'const\s+RELEASE_VERSION\s*=\s*"([^"]+)"\s*;', js)
        self.assertIsNotNone(match, "app.js must define const RELEASE_VERSION = \"...\";")
        version = match.group(1)
        self.assertEqual(version, EXPECTED_VERSION)
        self.assertRegex(version, SEMVER_PATTERN)

        self.assertRegex(
            js,
            r'document\.getElementById\(\s*["\']release-version["\']\s*\)',
        )
        self.assertIn("versionEl.textContent = `Release ${RELEASE_VERSION}`;", js)
        self.assertIn("versionEl.dataset.version = RELEASE_VERSION;", js)
        self.assertNotRegex(js, r"versionEl\.innerHTML\s*=")
        self.assertNotRegex(js, r"\binnerHTML\b.*release-version|release-version.*\binnerHTML\b")

        self.assertNotIn(".factory/", js)
        self.assertNotRegex(js, r"\bfetch\s*\(")
        self.assertNotIn("XMLHttpRequest", js)
        self.assertNotIn("http://", js)
        self.assertNotIn("https://", js)

    def test_css_theme_tokens_layout_and_contrast(self) -> None:
        css = _strip_css_comments(STYLE_CSS.read_text(encoding="utf-8"))

        self.assertEqual(css.count("{"), css.count("}"), "Unbalanced braces in style.css")

        theme_pattern = re.compile(r'\[data-theme="([^"]+)"\]\s*\{([^}]*)\}', flags=re.S)
        themes = {m.group(1): m.group(2) for m in theme_pattern.finditer(css)}
        for theme_name in ("dark", "light"):
            self.assertIn(theme_name, themes, f"Missing [data-theme=\"{theme_name}\"] block")
            block = themes[theme_name]
            vars_map: dict[str, str] = {}
            for var in REQUIRED_THEME_VARS:
                var_match = re.search(rf"{re.escape(var)}\s*:\s*([^;]+);", block)
                self.assertIsNotNone(var_match, f"Theme '{theme_name}' missing {var}")
                vars_map[var] = var_match.group(1).strip()

            contrast = _contrast_ratio(vars_map["--muted"], vars_map["--bg"])
            self.assertGreaterEqual(
                contrast,
                4.5,
                f"Theme '{theme_name}' contrast ratio {contrast:.2f} < 4.5",
            )

        outside_themes = theme_pattern.sub("", css)
        hardcoded = re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", outside_themes)
        self.assertEqual(hardcoded, [], f"Hardcoded colors outside theme blocks: {hardcoded}")

        footer_block = _extract_css_block(css, "footer")
        self.assertTrue(footer_block, "Missing footer rule in style.css")
        self.assertRegex(footer_block, r"max-width\s*:\s*1100px\s*;")
        self.assertIn("var(--border)", footer_block)
        self.assertNotRegex(footer_block, r"position\s*:\s*(fixed|sticky)")

        version_block = _extract_css_block(css, ".release-version")
        self.assertTrue(version_block, "Missing .release-version rule in style.css")
        self.assertIn("var(--muted)", version_block)
        self.assertNotRegex(version_block, r"position\s*:\s*(fixed|sticky)")

        self.assertNotIn("url(", css)
        self.assertNotIn("http://", css)
        self.assertNotIn("https://", css)

    def test_app_js_runtime_in_node_harness(self) -> None:
        if shutil.which("node"):
            harness = r"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const htmlSource = fs.readFileSync("index.html", "utf8");
const appSource = fs.readFileSync("app.js", "utf8");

const initialThemeMatch = htmlSource.match(/data-theme="([^"]+)"/);
assert.ok(initialThemeMatch, "Expected initial data-theme attribute on <html>");

class ClassList {
  constructor() { this.set = new Set(); }
  add(name) { this.set.add(name); }
  contains(name) { return this.set.has(name); }
}

class Element {
  constructor(tag, id = "") {
    this.tagName = tag.toUpperCase();
    this.id = id;
    this._className = "";
    this.classList = new ClassList();
    this.dataset = {};
    this.textContent = "";
    this._innerHTML = "";
    this.children = [];
    this.listeners = {};
  }
  get className() { return this._className; }
  set className(val) {
    this._className = val;
    this.classList.set = new Set(String(val).split(/\s+/).filter(Boolean));
  }
  get innerHTML() { return this._innerHTML; }
  set innerHTML(val) { this._innerHTML = val; }
  appendChild(child) { this.children.push(child); return child; }
  insertAdjacentHTML(_pos, html) { this._innerHTML += html; }
  addEventListener(type, fn) {
    if (!this.listeners[type]) this.listeners[type] = [];
    this.listeners[type].push(fn);
  }
  click() {
    for (const fn of this.listeners.click || []) fn();
  }
}

const htmlEl = new Element("html");
htmlEl.dataset.theme = initialThemeMatch[1];

const byId = {
  "title": new Element("h1", "title"),
  "theme-toggle": new Element("button", "theme-toggle"),
  "calendar": new Element("main", "calendar"),
  "release-version": new Element("p", "release-version"),
};

const consoleErrors = [];
const failedRequests = [];
const storage = new Map();

const context = {
  Date,
  console: {
    log: () => {},
    warn: () => {},
    error: (...args) => consoleErrors.push(args.join(" ")),
  },
  document: {
    title: "Year Calendar",
    documentElement: htmlEl,
    getElementById: (id) => byId[id] || null,
    createElement: (tag) => new Element(tag),
  },
  localStorage: {
    getItem: (k) => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => storage.set(k, String(v)),
  },
  fetch: () => {
    failedRequests.push("fetch");
    throw new Error("Unexpected fetch call");
  },
  XMLHttpRequest: function () {
    failedRequests.push("XMLHttpRequest");
    throw new Error("Unexpected XMLHttpRequest call");
  },
};

vm.runInNewContext(appSource, context, { filename: "app.js" });

assert.strictEqual(byId["release-version"].textContent, "Release v0.2.0");
assert.strictEqual(byId["release-version"].dataset.version, "v0.2.0");

const months = byId["calendar"].children.filter(
  (el) => el.tagName === "SECTION" && el.className === "month"
);
assert.strictEqual(months.length, 12, "Expected 12 section.month cards");

let todayCount = 0;
for (const month of months) {
  for (const child of month.children) {
    for (const cell of child.children) {
      if (cell.classList.contains("day") && cell.classList.contains("today")) {
        todayCount += 1;
      }
    }
  }
}
assert.ok(todayCount >= 1, "Expected at least 1 .day.today cell");

assert.strictEqual(htmlEl.dataset.theme, "dark");
byId["theme-toggle"].click();
assert.strictEqual(htmlEl.dataset.theme, "light");
byId["theme-toggle"].click();
assert.strictEqual(htmlEl.dataset.theme, "dark");

assert.deepStrictEqual(consoleErrors, [], "Expected zero console errors");
assert.deepStrictEqual(failedRequests, [], "Expected zero network requests");
"""
            result = subprocess.run(
                ["node", "-e", harness],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                result.returncode,
                0,
                f"Node harness failed:\nSTDOUT: {result.stdout}\nSTDERR: {result.stderr}",
            )


if __name__ == "__main__":
    unittest.main()
