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

// Refraction maps bend the backdrop most strongly along the curved glass rim.
(() => {
  if (!document.querySelector(".global-bar") || !window.ResizeObserver ||
      matchMedia("(prefers-reduced-transparency: reduce)").matches) return;
  const ns = "http://www.w3.org/2000/svg";
  const defs = document.querySelector(".glass-filters defs");
  if (!defs || !CSS.supports("backdrop-filter", 'url("#liquid-refraction")')) return;
  let index = 0;
  const sizes = new WeakMap();
  function updateGlass(el) {
    const w = Math.round(el.offsetWidth), h = Math.round(el.offsetHeight);
    if (!w || !h || sizes.get(el) === w + ":" + h) return;
    sizes.set(el, w + ":" + h);
    const id = el.dataset.lensId || "irms-lens-" + (++index);
    el.dataset.lensId = id;
    const canvas = document.createElement("canvas");
    canvas.width = w; canvas.height = h;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const pixels = ctx.createImageData(w, h);
    const radius = Math.min(parseFloat(getComputedStyle(el).borderTopLeftRadius) || 20, w / 2, h / 2);
    const rim = Math.min(16, w / 3, h / 3);
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const cx = x - w / 2, cy = y - h / 2;
        const qx = Math.abs(cx) - (w / 2 - radius);
        const qy = Math.abs(cy) - (h / 2 - radius);
        const ox = Math.max(qx, 0), oy = Math.max(qy, 0);
        const length = Math.hypot(ox, oy);
        const distance = length + Math.min(Math.max(qx, qy), 0) - radius;
        const strength = Math.pow(Math.max(0, 1 - Math.max(0, -distance) / rim), 2);
        let nx = 0, ny = 0;
        if (length > 0) {
          nx = Math.sign(cx) * ox / length; ny = Math.sign(cy) * oy / length;
        } else if (qx > qy) nx = Math.sign(cx);
        else ny = Math.sign(cy);
        const p = (y * w + x) * 4;
        pixels.data[p] = 128 + Math.round(nx * strength * 120);
        pixels.data[p + 1] = 128 + Math.round(ny * strength * 120);
        pixels.data[p + 2] = 128; pixels.data[p + 3] = 255;
      }
    }
    ctx.putImageData(pixels, 0, 0);
    document.getElementById(id)?.remove();
    const filter = document.createElementNS(ns, "filter");
    for (const [key, value] of Object.entries({id, filterUnits:"userSpaceOnUse", x:"0", y:"0",
      width:String(w), height:String(h), "color-interpolation-filters":"sRGB"})) filter.setAttribute(key, value);
    const map = document.createElementNS(ns, "feImage");
    for (const [key, value] of Object.entries({href:canvas.toDataURL(), x:"0", y:"0",
      width:String(w), height:String(h), preserveAspectRatio:"none", result:"rim"})) map.setAttribute(key, value);
    filter.append(map);
    // Slightly different refraction for each color channel creates a fine rim.
    for (const [channel, scale, matrix] of [
      ["red", "32", "1 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0"],
      ["green", "36", "0 0 0 0 0  0 1 0 0 0  0 0 0 0 0  0 0 0 1 0"],
      ["blue", "40", "0 0 0 0 0  0 0 0 0 0  0 0 1 0 0  0 0 0 1 0"]
    ]) {
      const displacement = document.createElementNS(ns, "feDisplacementMap");
      for (const [key, value] of Object.entries({in:"SourceGraphic", in2:"rim", scale,
        xChannelSelector:"R", yChannelSelector:"G", result:channel + "Lens"})) displacement.setAttribute(key, value);
      const color = document.createElementNS(ns, "feColorMatrix");
      color.setAttribute("in", channel + "Lens"); color.setAttribute("type", "matrix");
      color.setAttribute("values", matrix); color.setAttribute("result", channel);
      filter.append(displacement, color);
    }
    for (const [first, second, result] of [["red", "green", "yellow"], ["yellow", "blue", "glass"]]) {
      const blend = document.createElementNS(ns, "feBlend");
      for (const [key, value] of Object.entries({in:first, in2:second, mode:"screen", result})) blend.setAttribute(key, value);
      filter.append(blend);
    }
    defs.append(filter);
    el.style.setProperty("--lens-filter", 'url("#' + id + '")');
    el.classList.add("has-lens");
  }
  const controls = document.querySelectorAll(".global-bar, .app-sidebar");
  const observer = new ResizeObserver(entries => entries.forEach(entry => updateGlass(entry.target)));
  controls.forEach(el => { updateGlass(el); observer.observe(el); });
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  document.querySelectorAll(".global-bar, .app-sidebar, .button-primary").forEach(el => {
    el.addEventListener("pointermove", event => {
      const rect = el.getBoundingClientRect();
      el.style.setProperty("--light-x", (event.clientX - rect.left) + "px");
      el.style.setProperty("--light-y", (event.clientY - rect.top) + "px");
      el.classList.add("glass-lit");
    }, {passive:true});
    el.addEventListener("pointerleave", () => el.classList.remove("glass-lit"));
  });
})();
