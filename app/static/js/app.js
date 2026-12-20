const root = document.documentElement;
const themeToggle = document.querySelector(".theme-toggle");
function updateThemeControl() {
  if (themeToggle) themeToggle.setAttribute("aria-pressed", String(root.dataset.theme === "dark"));
}
updateThemeControl();
themeToggle?.addEventListener("click", () => {
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  try { localStorage.setItem("irms-theme", root.dataset.theme); } catch (_) {}
  updateThemeControl();
});

document.querySelectorAll(".flash button").forEach(button => {
  button.addEventListener("click", () => button.parentElement.remove());
  window.setTimeout(() => button.parentElement?.remove(), 6000);
});
document.addEventListener("submit", event => {
  const message = event.target.dataset.confirm || event.submitter?.dataset.confirmClick;
  if (message && !window.confirm(message)) event.preventDefault();
});
document.addEventListener("invalid", event => {
  const field = event.target;
  if (!field.matches("input, select, textarea")) return;
  let message = field.parentElement.querySelector(".field-error");
  if (!message) {
    message = document.createElement("small");
    message.className = "field-error";
    message.setAttribute("role", "alert");
    field.parentElement.append(message);
  }
  message.textContent = field.validationMessage;
  field.setAttribute("aria-invalid", "true");
}, true);
document.addEventListener("input", event => {
  const field = event.target;
  if (!field.matches("input, select, textarea") || !field.validity.valid) return;
  field.removeAttribute("aria-invalid");
  field.parentElement.querySelector(".field-error")?.remove();
});
document.querySelectorAll(".table-wrap table").forEach(table => {
  const headings = Array.from(table.querySelectorAll("thead th"), th => th.textContent.trim());
  table.querySelectorAll("tbody tr").forEach(row => {
    Array.from(row.cells).forEach((cell, index) => { cell.dataset.label = headings[index] || ""; });
  });
});

const toggle = document.querySelector(".drawer-toggle");
const sidebar = document.querySelector("#main-sidebar");
if (toggle && sidebar) {
  const backdrop = document.querySelector(".drawer-backdrop");
  const mobile = matchMedia("(max-width: 767px)");
  const tablet = matchMedia("(min-width: 768px) and (max-width: 1100px)");
  let expanded = true;
  function apply(open, focus = false) {
    expanded = open;
    document.body.classList.toggle("drawer-open", mobile.matches && open);
    document.body.classList.toggle("sidebar-collapsed", !mobile.matches && !tablet.matches && !open);
    document.body.classList.toggle("sidebar-expanded", tablet.matches && open);
    toggle.setAttribute("aria-expanded", String(open));
    toggle.setAttribute("aria-label", open ? "Collapse navigation" : "Expand navigation");
    backdrop.hidden = !mobile.matches || !open;
    sidebar.inert = mobile.matches && !open;
    if (focus && mobile.matches) (open ? sidebar.querySelector(".drawer-close") : toggle).focus();
  }
  function initialize() {
    let desktopOpen = true;
    try { desktopOpen = localStorage.getItem("irms-sidebar") !== "collapsed"; } catch (_) {}
    apply(mobile.matches ? false : tablet.matches ? false : desktopOpen);
  }
  toggle.addEventListener("click", () => {
    apply(!expanded, true);
    if (!mobile.matches && !tablet.matches) {
      try { localStorage.setItem("irms-sidebar", expanded ? "expanded" : "collapsed"); } catch (_) {}
    }
  });
  sidebar.querySelector(".drawer-close").addEventListener("click", () => apply(false, true));
  backdrop.addEventListener("click", () => apply(false, true));
  document.addEventListener("keydown", event => {
    if (!mobile.matches || !expanded) return;
    if (event.key === "Escape") apply(false, true);
    if (event.key === "Tab") {
      const items = Array.from(sidebar.querySelectorAll("button, a[href]"));
      if (event.shiftKey && document.activeElement === items[0]) { event.preventDefault(); items.at(-1).focus(); }
      else if (!event.shiftKey && document.activeElement === items.at(-1)) { event.preventDefault(); items[0].focus(); }
    }
  });
  mobile.addEventListener("change", initialize);
  tablet.addEventListener("change", initialize);
  initialize();
}
const userMenu = document.querySelector(".user-menu");
if (userMenu) {
  document.addEventListener("click", event => { if (!userMenu.contains(event.target)) userMenu.open = false; });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && userMenu.open) { userMenu.open = false; userMenu.querySelector("summary").focus(); }
  });
}

const searchToggle = document.querySelector(".mobile-search-toggle");
if (searchToggle) {
  const form = document.querySelector("#global-search-form");
  const setSearch = open => {
    document.body.classList.toggle("mobile-search-open", open);
    searchToggle.setAttribute("aria-expanded", String(open));
    searchToggle.setAttribute("aria-label", open ? "Close search" : "Open search");
    if (open) form.querySelector("input").focus();
  };
  searchToggle.addEventListener("click", () => setSearch(searchToggle.getAttribute("aria-expanded") !== "true"));
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && searchToggle.getAttribute("aria-expanded") === "true") {
      setSearch(false); searchToggle.focus();
    }
  });
  matchMedia("(min-width: 768px)").addEventListener("change", () => setSearch(false));
}

const palette = document.querySelector(".command-palette");
if (palette) {
  const input = palette.querySelector("input"), results = palette.querySelector(".command-results");
  const links = Array.from(document.querySelectorAll("#main-nav a[href]"));
  function render() {
    results.replaceChildren();
    const query = input.value.trim().toLowerCase();
    for (const link of links.filter(a => a.textContent.toLowerCase().includes(query))) {
      const item = document.createElement("a");
      item.href = link.href; item.textContent = link.querySelector(".nav-text")?.textContent || link.textContent.trim();
      results.append(item);
    }
    if (query) {
      const search = document.createElement("a");
      search.href = "/search?q=" + encodeURIComponent(input.value.trim());
      search.textContent = "Search campus for “" + input.value.trim() + "”"; results.append(search);
    }
  }
  function open() { input.value = ""; render(); palette.showModal(); input.focus(); }
  document.querySelector(".command-trigger")?.addEventListener("click", open);
  palette.querySelector(".command-close").addEventListener("click", () => palette.close());
  input.addEventListener("input", render);
  input.addEventListener("keydown", event => {
    if (event.key === "Enter") results.querySelector("a")?.click();
  });
  document.addEventListener("keydown", event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
      event.preventDefault(); if (!palette.open) open(); else palette.close();
    }
  });
}
document.querySelector("#save-resource-filter")?.addEventListener("click", () => {
  const form = document.querySelector(".inventory-filters");
  const query = new URLSearchParams(new FormData(form)).toString();
  try {
    localStorage.setItem("irms-resource-filter", query);
    document.querySelector("#filter-feedback").textContent = "Filters saved on this device.";
  } catch (_) { document.querySelector("#filter-feedback").textContent = "Browser storage is unavailable."; }
});
document.querySelector("#load-resource-filter")?.addEventListener("click", () => {
  try {
    const saved = localStorage.getItem("irms-resource-filter");
    if (saved) location.assign("/resources?" + saved);
    else document.querySelector("#filter-feedback").textContent = "No saved filters yet.";
  } catch (_) {}
});
if ("serviceWorker" in navigator && window.isSecureContext) {
  navigator.serviceWorker.register("/service-worker.js").catch(() => {});
}
