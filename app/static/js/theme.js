try {
  document.documentElement.dataset.theme = localStorage.getItem("irms-theme") === "dark" ? "dark" : "light";
} catch (_) {
  document.documentElement.dataset.theme = "light";
}
