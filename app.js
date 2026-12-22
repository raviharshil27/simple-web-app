const DOW = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];
const THEME_STORAGE_KEY = "calendar-theme";
const DEFAULT_THEME = "dark";
const THEMES = [
  { id: "dark", label: "Dark" },
  { id: "playstation", label: "PlayStation" },
];

function isValidTheme(theme) {
  return typeof theme === "string" && THEMES.some((entry) => entry.id === theme);
}

function getDefaultStorage() {
  try {
    return typeof localStorage !== "undefined" ? localStorage : null;
  } catch (_) {
    return null;
  }
}

function readStoredTheme(storage = getDefaultStorage()) {
  if (!storage) return null;
  try {
    const value = storage.getItem(THEME_STORAGE_KEY);
    return isValidTheme(value) ? value : null;
  } catch (_) {
    return null;
  }
}

function saveTheme(theme, storage = getDefaultStorage()) {
  if (!isValidTheme(theme) || !storage) return false;
  try {
    storage.setItem(THEME_STORAGE_KEY, theme);
    return true;
  } catch (_) {
    return false;
  }
}

function resolveInitialTheme({ storage = getDefaultStorage(), htmlTheme = null } = {}) {
  const stored = readStoredTheme(storage);
  if (stored) return stored;
  if (isValidTheme(htmlTheme)) return htmlTheme;
  return DEFAULT_THEME;
}

function syncSwitcherButtons(activeTheme, doc = document) {
  const buttons = doc.querySelectorAll(".theme-btn[data-theme-value]");
  buttons.forEach((button) => {
    const isSelected = button.dataset.themeValue === activeTheme;
    button.setAttribute("aria-pressed", String(isSelected));
  });
}

function applyTheme(theme, { doc = document, storage = getDefaultStorage(), persist = true } = {}) {
  const nextTheme = isValidTheme(theme) ? theme : DEFAULT_THEME;
  doc.documentElement.dataset.theme = nextTheme;
  syncSwitcherButtons(nextTheme, doc);
  if (persist) {
    saveTheme(nextTheme, storage);
  }
  return nextTheme;
}

function renderThemeSwitcher(container, activeTheme, onSelect, doc = document) {
  if (!container) return;
  container.textContent = "";

  THEMES.forEach(({ id, label }) => {
    const button = doc.createElement("button");
    button.type = "button";
    button.className = "theme-btn";
    button.dataset.themeValue = id;
    button.setAttribute("aria-pressed", String(id === activeTheme));
    button.textContent = label;
    button.addEventListener("click", () => onSelect(id));
    container.appendChild(button);
  });
}

function renderCalendar(root, now = new Date(), doc = document) {
  if (!root) return;
  const year = now.getFullYear();
  root.textContent = "";

  for (let m = 0; m < 12; m++) {
    const month = doc.createElement("section");
    month.className = "month";

    const heading = doc.createElement("h2");
    heading.textContent = new Date(year, m, 1).toLocaleString("default", { month: "long" });
    month.appendChild(heading);

    const grid = doc.createElement("div");
    grid.className = "grid";
    DOW.forEach((d) => {
      const dowEl = doc.createElement("div");
      dowEl.className = "dow";
      dowEl.textContent = d;
      grid.appendChild(dowEl);
    });

    const offset = new Date(year, m, 1).getDay();
    for (let i = 0; i < offset; i++) grid.appendChild(doc.createElement("div"));

    const days = new Date(year, m + 1, 0).getDate();
    for (let d = 1; d <= days; d++) {
      const dow = new Date(year, m, d).getDay();
      const cell = doc.createElement("div");
      cell.className = "day";
      if (dow === 0 || dow === 6) cell.classList.add("weekend");
      if (m === now.getMonth() && d === now.getDate()) cell.classList.add("today");
      cell.textContent = d;
      grid.appendChild(cell);
    }

    month.appendChild(grid);
    root.appendChild(month);
  }
}

function initApp({
  doc = document,
  win = typeof window !== "undefined" ? window : null,
  storage = getDefaultStorage(),
  now = new Date(),
} = {}) {
  const year = now.getFullYear();
  const titleEl = doc.getElementById("title");
  if (titleEl) titleEl.textContent = year;
  doc.title = `${year} Calendar`;

  const initialTheme = resolveInitialTheme({
    storage,
    htmlTheme: doc.documentElement.dataset.theme,
  });

  const switcher = doc.getElementById("theme-switcher");
  renderThemeSwitcher(
    switcher,
    initialTheme,
    (selectedTheme) => applyTheme(selectedTheme, { doc, storage, persist: true }),
    doc
  );
  applyTheme(initialTheme, { doc, storage, persist: false });

  if (win && typeof win.addEventListener === "function") {
    win.addEventListener("storage", (event) => {
      if (event.key === THEME_STORAGE_KEY && isValidTheme(event.newValue)) {
        applyTheme(event.newValue, { doc, storage, persist: false });
      }
    });
  }

  renderCalendar(doc.getElementById("calendar"), now, doc);
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    DOW,
    THEME_STORAGE_KEY,
    DEFAULT_THEME,
    THEMES,
    isValidTheme,
    readStoredTheme,
    saveTheme,
    resolveInitialTheme,
    applyTheme,
    renderThemeSwitcher,
    renderCalendar,
    initApp,
  };
} else if (typeof document !== "undefined") {
  initApp();
}
