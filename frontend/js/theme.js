/* Customer page theme — one palette.
 *
 * Until Dec 2026 the customer pages had a System / Light / Dark switch. The
 * blue rebrand (logo blue does the page, white the type, red the calls to
 * action) replaced both palettes with a single one, and the switch went with
 * it: there is nothing left to choose between.
 *
 * Still loaded in <head>, not deferred, and still writes `data-theme`: the blue
 * palette lives under :root[data-theme="dark"] in theme.css, and an old saved
 * "light" preference must not get a chance to paint first. The markup ships
 * data-theme="dark" as well, so the no-JS result is the same.
 *
 * The `[data-theme-toggle]` slots left in the page headers are emptied, not
 * filled. The staff pages load none of this.
 */
window.SPSTheme = (function () {
  const THEME = "dark";
  const BAR_COLOR = "#1b3c80";

  document.documentElement.dataset.theme = THEME;
  try { localStorage.removeItem("sps_theme"); } catch { /* private mode */ }

  function paintBar() {
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", BAR_COLOR);
    document.querySelectorAll("[data-theme-toggle]").forEach((slot) => slot.remove());
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", paintBar);
  else paintBar();

  // Kept so any caller from the two-palette days keeps working.
  return { get: () => THEME, set() {}, resolve: () => THEME, current: () => THEME, mountAll() {} };
})();
