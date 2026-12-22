const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const app = require("./app.js");

const ROOT = __dirname;
const STYLE_CSS = fs.readFileSync(path.join(ROOT, "style.css"), "utf8");
const INDEX_HTML = fs.readFileSync(path.join(ROOT, "index.html"), "utf8");
const APP_JS = fs.readFileSync(path.join(ROOT, "app.js"), "utf8");

function createMockStorage(initial = {}) {
  const store = new Map(Object.entries(initial));
  return {
    getItem(key) {
      return store.has(key) ? store.get(key) : null;
    },
    setItem(key, value) {
      store.set(key, String(value));
    },
    removeItem(key) {
      store.delete(key);
    },
    _store: store,
  };
}

function createThrowingStorage() {
  return {
    getItem() {
      throw new Error("SecurityError: storage blocked");
    },
    setItem() {
      throw new Error("QuotaExceededError: storage blocked");
    },
  };
}

function createMockElement(tagName) {
  const attributes = new Map();
  const listeners = new Map();
  const classes = new Set();

  const el = {
    tagName: tagName.toUpperCase(),
    id: "",
    type: "",
    dataset: {},
    children: [],
    _textContent: "",
    get textContent() {
      return this._textContent;
    },
    set textContent(value) {
      this._textContent = String(value);
      if (value === "") this.children = [];
    },
    get className() {
      return Array.from(classes).join(" ");
    },
    set className(value) {
      classes.clear();
      String(value)
        .split(/\s+/)
        .filter(Boolean)
        .forEach((cls) => classes.add(cls));
    },
    classList: {
      add(...names) {
        names.forEach((n) => classes.add(n));
      },
      contains(name) {
        return classes.has(name);
      },
    },
    setAttribute(name, value) {
      attributes.set(name, String(value));
    },
    getAttribute(name) {
      return attributes.has(name) ? attributes.get(name) : null;
    },
    appendChild(child) {
      this.children.push(child);
      return child;
    },
    addEventListener(event, handler) {
      if (!listeners.has(event)) listeners.set(event, []);
      listeners.get(event).push(handler);
    },
    click() {
      (listeners.get("click") || []).forEach((fn) => fn());
    },
  };
  return el;
}

function createMockDocument(initialTheme = "dark") {
  const titleEl = createMockElement("h1");
  titleEl.id = "title";
  const switcherEl = createMockElement("div");
  switcherEl.id = "theme-switcher";
  const calendarEl = createMockElement("main");
  calendarEl.id = "calendar";

  const byId = {
    title: titleEl,
    "theme-switcher": switcherEl,
    calendar: calendarEl,
  };

  function walk(node, results = []) {
    results.push(node);
    node.children.forEach((child) => walk(child, results));
    return results;
  }

  return {
    title: "",
    documentElement: {
      dataset: { theme: initialTheme },
    },
    getElementById(id) {
      return byId[id] || null;
    },
    createElement(tagName) {
      return createMockElement(tagName);
    },
    querySelectorAll(selector) {
      if (selector === ".theme-btn[data-theme-value]") {
        return walk(switcherEl).filter(
          (el) => el.classList.contains("theme-btn") && Boolean(el.dataset.themeValue)
        );
      }
      throw new Error(`Unsupported selector in mock: ${selector}`);
    },
    _elements: byId,
  };
}

function createMockWindow() {
  const listeners = new Map();
  return {
    addEventListener(event, handler) {
      if (!listeners.has(event)) listeners.set(event, []);
      listeners.get(event).push(handler);
    },
    dispatch(event, payload) {
      (listeners.get(event) || []).forEach((fn) => fn(payload));
    },
  };
}

function parseThemeBlock(css, themeName) {
  const pattern = new RegExp(`\\[data-theme="${themeName}"\\]\\s*\\{([^}]*)\\}`);
  const match = css.match(pattern);
  assert.ok(match, `Expected [data-theme="${themeName}"] block in style.css`);
  const vars = {};
  for (const line of match[1].split("\n")) {
    const varMatch = line.match(/^\s*(--[a-z-]+)\s*:\s*([^;]+);/);
    if (varMatch) vars[varMatch[1]] = varMatch[2].trim();
  }
  return vars;
}

function relativeLuminance(hex) {
  const [r, g, b] = hex
    .slice(1)
    .match(/../g)
    .map((h) => {
      const v = parseInt(h, 16) / 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrastRatio(hexA, hexB) {
  const l1 = Math.max(relativeLuminance(hexA), relativeLuminance(hexB));
  const l2 = Math.min(relativeLuminance(hexA), relativeLuminance(hexB));
  return (l1 + 0.05) / (l2 + 0.05);
}

test("style.css defines matching variables for dark and playstation themes", () => {
  const expectedVars = [
    "--accent",
    "--bg",
    "--border",
    "--card",
    "--muted",
    "--text",
    "--today-bg",
    "--today-text",
    "--weekend",
  ];

  const darkVars = parseThemeBlock(STYLE_CSS, "dark");
  const psVars = parseThemeBlock(STYLE_CSS, "playstation");

  assert.deepEqual(Object.keys(darkVars).sort(), expectedVars);
  assert.deepEqual(Object.keys(psVars).sort(), expectedVars);

  for (const [name, value] of Object.entries(psVars)) {
    assert.match(value, /^#[0-9a-fA-F]{6}$/, `${name} must be a 6-digit hex color`);
  }
});

test("playstation theme meets WCAG AA contrast thresholds (>= 4.5:1)", () => {
  const ps = parseThemeBlock(STYLE_CSS, "playstation");

  assert.ok(contrastRatio(ps["--text"], ps["--bg"]) >= 4.5, "text on bg");
  assert.ok(contrastRatio(ps["--text"], ps["--card"]) >= 4.5, "text on card");
  assert.ok(contrastRatio(ps["--muted"], ps["--card"]) >= 4.5, "muted on card");
  assert.ok(contrastRatio(ps["--accent"], ps["--bg"]) >= 4.5, "accent on bg");
  assert.ok(contrastRatio(ps["--accent"], ps["--card"]) >= 4.5, "accent on card");
  assert.ok(contrastRatio(ps["--weekend"], ps["--card"]) >= 4.5, "weekend on card");
  assert.ok(contrastRatio(ps["--today-text"], ps["--today-bg"]) >= 4.5, "today-text on today-bg");
});

test("style.css has no hardcoded colors outside theme blocks and balanced braces", () => {
  const withoutThemeBlocks = STYLE_CSS.replace(/\[data-theme="[^"]+"\]\s*\{[^}]*\}/g, "");
  assert.doesNotMatch(
    withoutThemeBlocks,
    /#[0-9a-fA-F]{3,8}\b|\brgba?\s*\(|\bhsla?\s*\(/i,
    "Found hardcoded color outside [data-theme] blocks"
  );

  const opens = (STYLE_CSS.match(/\{/g) || []).length;
  const closes = (STYLE_CSS.match(/\}/g) || []).length;
  assert.equal(opens, closes, "CSS braces must be balanced");
  assert.match(STYLE_CSS, /@media\s*\(prefers-reduced-motion:\s*reduce\)/);
});

test("index.html includes accessible theme switcher container and FOUC prevention script", () => {
  assert.match(INDEX_HTML, /<html\s+lang="en"\s+data-theme="dark">/);
  assert.match(INDEX_HTML, /id="theme-switcher"[^>]*role="group"[^>]*aria-label="[^"]+"/);
  assert.match(INDEX_HTML, /<script src="app\.js"><\/script>/);

  const inlineScriptMatch = INDEX_HTML.match(/<script>([\s\S]*?)<\/script>/);
  assert.ok(inlineScriptMatch, "Expected inline FOUC-prevention script in <head>");

  const headScript = inlineScriptMatch[1];

  // Restores valid stored theme before first paint
  const docPs = { documentElement: { dataset: { theme: "dark" } } };
  vm.runInNewContext(headScript, {
    document: docPs,
    localStorage: createMockStorage({ "calendar-theme": "playstation" }),
  });
  assert.equal(docPs.documentElement.dataset.theme, "playstation");

  // Ignores invalid stored theme
  const docInvalid = { documentElement: { dataset: { theme: "dark" } } };
  vm.runInNewContext(headScript, {
    document: docInvalid,
    localStorage: createMockStorage({ "calendar-theme": "unknown" }),
  });
  assert.equal(docInvalid.documentElement.dataset.theme, "dark");

  // Survives throwing localStorage
  const docThrowing = { documentElement: { dataset: { theme: "dark" } } };
  vm.runInNewContext(headScript, {
    document: docThrowing,
    localStorage: createThrowingStorage(),
  });
  assert.equal(docThrowing.documentElement.dataset.theme, "dark");
});

test("theme validation and storage helpers handle valid, invalid, and throwing storage", () => {
  assert.equal(app.isValidTheme("dark"), true);
  assert.equal(app.isValidTheme("playstation"), true);
  assert.equal(app.isValidTheme("light"), false);
  assert.equal(app.isValidTheme(""), false);
  assert.equal(app.isValidTheme(null), false);
  assert.equal(app.isValidTheme("__proto__"), false);

  const storage = createMockStorage();
  assert.equal(app.readStoredTheme(storage), null);
  assert.equal(app.saveTheme("playstation", storage), true);
  assert.equal(app.readStoredTheme(storage), "playstation");
  assert.equal(app.saveTheme("invalid", storage), false);
  assert.equal(app.readStoredTheme(storage), "playstation");

  const corrupted = createMockStorage({ [app.THEME_STORAGE_KEY]: "neon" });
  assert.equal(app.readStoredTheme(corrupted), null);

  const throwing = createThrowingStorage();
  assert.equal(app.readStoredTheme(throwing), null);
  assert.equal(app.saveTheme("playstation", throwing), false);
});

test("resolveInitialTheme applies precedence: stored > htmlTheme > default", () => {
  assert.equal(
    app.resolveInitialTheme({
      storage: createMockStorage({ [app.THEME_STORAGE_KEY]: "playstation" }),
      htmlTheme: "dark",
    }),
    "playstation"
  );
  assert.equal(
    app.resolveInitialTheme({
      storage: createMockStorage(),
      htmlTheme: "playstation",
    }),
    "playstation"
  );
  assert.equal(
    app.resolveInitialTheme({
      storage: createMockStorage({ [app.THEME_STORAGE_KEY]: "invalid" }),
      htmlTheme: "invalid",
    }),
    "dark"
  );
});

test("applyTheme falls back to default theme for invalid theme values", () => {
  const doc = createMockDocument("playstation");
  const storage = createMockStorage();
  const applied = app.applyTheme("bogus", { doc, storage, persist: true });

  assert.equal(applied, "dark");
  assert.equal(doc.documentElement.dataset.theme, "dark");
  assert.equal(storage.getItem(app.THEME_STORAGE_KEY), "dark");
});

test("initApp renders switcher, switches themes with persistence, and renders calendar", () => {
  const doc = createMockDocument("dark");
  const win = createMockWindow();
  const storage = createMockStorage();
  const fixedDate = new Date(2026, 11, 22); // Dec 22, 2026

  app.initApp({ doc, win, storage, now: fixedDate });

  assert.equal(doc.title, "2026 Calendar");
  assert.equal(doc._elements.title.textContent, "2026");
  assert.equal(doc.documentElement.dataset.theme, "dark");
  assert.equal(storage.getItem(app.THEME_STORAGE_KEY), null);

  const buttons = doc.querySelectorAll(".theme-btn[data-theme-value]");
  assert.equal(buttons.length, 2);
  assert.equal(buttons[0].type, "button");
  assert.equal(buttons[0].textContent, "Dark");
  assert.equal(buttons[0].getAttribute("aria-pressed"), "true");
  assert.equal(buttons[1].textContent, "PlayStation");
  assert.equal(buttons[1].getAttribute("aria-pressed"), "false");

  // Click PlayStation theme
  buttons[1].click();
  assert.equal(doc.documentElement.dataset.theme, "playstation");
  assert.equal(storage.getItem(app.THEME_STORAGE_KEY), "playstation");
  assert.equal(buttons[0].getAttribute("aria-pressed"), "false");
  assert.equal(buttons[1].getAttribute("aria-pressed"), "true");

  // Reload restores PlayStation theme from localStorage
  const reloadedDoc = createMockDocument("dark");
  app.initApp({ doc: reloadedDoc, win: createMockWindow(), storage, now: fixedDate });
  assert.equal(reloadedDoc.documentElement.dataset.theme, "playstation");
  const reloadedButtons = reloadedDoc.querySelectorAll(".theme-btn[data-theme-value]");
  assert.equal(reloadedButtons[0].getAttribute("aria-pressed"), "false");
  assert.equal(reloadedButtons[1].getAttribute("aria-pressed"), "true");

  // Switch back to Dark
  reloadedButtons[0].click();
  assert.equal(reloadedDoc.documentElement.dataset.theme, "dark");
  assert.equal(storage.getItem(app.THEME_STORAGE_KEY), "dark");

  // Calendar rendered 12 months with Dec 22 marked as today and weekends highlighted
  assert.equal(doc._elements.calendar.children.length, 12);
  const decGrid = doc._elements.calendar.children[11].children[1];
  const todayCells = decGrid.children.filter((cell) => cell.classList.contains("today"));
  assert.equal(todayCells.length, 1);
  assert.equal(todayCells[0].textContent, "22");
  const weekendCells = decGrid.children.filter((cell) => cell.classList.contains("weekend"));
  assert.equal(weekendCells.length, 8); // Dec 2026 has 4 Saturdays + 4 Sundays
});

test("storage event syncs theme across tabs without throwing on invalid values", () => {
  const doc = createMockDocument("dark");
  const win = createMockWindow();
  const storage = createMockStorage();

  app.initApp({ doc, win, storage, now: new Date(2026, 0, 1) });

  win.dispatch("storage", { key: app.THEME_STORAGE_KEY, newValue: "playstation" });
  assert.equal(doc.documentElement.dataset.theme, "playstation");
  const buttons = doc.querySelectorAll(".theme-btn[data-theme-value]");
  assert.equal(buttons[1].getAttribute("aria-pressed"), "true");

  // Ignores unrelated keys or invalid values
  win.dispatch("storage", { key: "other-key", newValue: "dark" });
  assert.equal(doc.documentElement.dataset.theme, "playstation");

  win.dispatch("storage", { key: app.THEME_STORAGE_KEY, newValue: "bogus" });
  assert.equal(doc.documentElement.dataset.theme, "playstation");
});

test("app.js auto-initializes in classic browser script context (no module global)", () => {
  const doc = createMockDocument("dark");
  const win = createMockWindow();
  const storage = createMockStorage({ "calendar-theme": "playstation" });

  vm.runInNewContext(APP_JS, {
    document: doc,
    window: win,
    localStorage: storage,
    Date,
  });

  assert.equal(doc.documentElement.dataset.theme, "playstation");
  assert.equal(doc._elements.calendar.children.length, 12);
  assert.equal(doc.querySelectorAll(".theme-btn[data-theme-value]").length, 2);
});
