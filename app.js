const now = new Date();
const year = now.getFullYear();
const DOW = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];
// Tracks the current release bundle version (e.g. v0.2.0).
const RELEASE_VERSION = "v0.2.0";

const html = document.documentElement;
const toggle = document.getElementById("theme-toggle");

function setTheme(theme) {
  html.dataset.theme = theme;
  toggle.textContent = theme === "dark" ? "Light mode" : "Dark mode";
}

// localStorage throws when the browser blocks site data; the theme then just isn't saved.
let saved = null;
try { saved = localStorage.getItem("theme"); } catch {}
setTheme(saved === "light" ? "light" : "dark");

toggle.addEventListener("click", () => {
  const next = html.dataset.theme === "dark" ? "light" : "dark";
  setTheme(next);
  try { localStorage.setItem("theme", next); } catch {}
});

document.getElementById("title").textContent = year;
document.title = `${year} Calendar`;

const root = document.getElementById("calendar");

for (let m = 0; m < 12; m++) {
  const month = document.createElement("section");
  month.className = "month";

  const name = new Date(year, m, 1).toLocaleString("default", { month: "long" });
  month.innerHTML = `<h2>${name}</h2>`;

  const grid = document.createElement("div");
  grid.className = "grid";
  DOW.forEach(d => grid.insertAdjacentHTML("beforeend", `<div class="dow">${d}</div>`));

  const offset = new Date(year, m, 1).getDay();
  for (let i = 0; i < offset; i++) grid.appendChild(document.createElement("div"));

  const days = new Date(year, m + 1, 0).getDate();
  for (let d = 1; d <= days; d++) {
    const dow = new Date(year, m, d).getDay();
    const cell = document.createElement("div");
    cell.className = "day";
    if (dow === 0 || dow === 6) cell.classList.add("weekend");
    if (m === now.getMonth() && d === now.getDate()) cell.classList.add("today");
    cell.textContent = d;
    grid.appendChild(cell);
  }

  month.appendChild(grid);
  root.appendChild(month);
}

const versionEl = document.getElementById("release-version");
versionEl.textContent = `Release ${RELEASE_VERSION}`;
versionEl.dataset.version = RELEASE_VERSION;
