// Apply the saved theme before first paint. Keep in sync with src/theme/useTheme.ts.
(function () {
  var p = {};
  try { p = JSON.parse(localStorage.getItem("marches.theme") || "{}") || {}; } catch (e) {}
  var themes = ["parchment", "frost", "verdant", "arcane", "ember", "tide"];
  var mode = p.mode === "light" || p.mode === "dark" ? p.mode
    : window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.documentElement.dataset.theme = themes.indexOf(p.theme) >= 0 ? p.theme : "parchment";
  document.documentElement.dataset.mode = mode;
})();
