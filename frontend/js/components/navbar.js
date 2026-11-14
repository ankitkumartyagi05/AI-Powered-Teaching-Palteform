import { resolveFrontendUrl } from "../utils/paths.js";
import { getTheme, toggleTheme, initTheme } from "../utils/theme.js";
import { isAuthenticated, isAdmin, initInactivityTracker } from "../auth/session.js";
import { logout } from "../api/auth.js";
import { initFloatingDock } from "./connection-modal.js";
import { initCookieBanner } from "./cookie-banner.js";

export function mountPublicNavbar(containerId = "site-navbar") {
  initTheme();
  initFloatingDock();
  initCookieBanner();
  const host = document.getElementById(containerId);
  if (!host) return;

  const authed = isAuthenticated();
  if (authed) {
    initInactivityTracker();
  }
  const logoSrc = resolveFrontendUrl(getTheme() === "dark" ? "assets/logo-dark.svg" : "assets/logo.svg");
  const dashboardHref = resolveFrontendUrl(isAdmin() ? "pages/admin.html" : "pages/dashboard.html");

  host.innerHTML = `
    <header class="site-navbar">
      <div class="container navbar-inner">
        <a class="brand-logo" href="${resolveFrontendUrl("index.html")}">
          <img data-brand-logo src="${logoSrc}" alt="PathZeo Learning" />
        </a>
        <nav class="navbar-links">
          <a href="${resolveFrontendUrl("index.html")}#features">Features</a>
          <a href="${resolveFrontendUrl("index.html")}#reviews">Reviews</a>
          <a href="${resolveFrontendUrl("index.html")}#contact">Feedback & Support</a>
        </nav>
        <div class="navbar-actions">
          <button type="button" class="btn btn-ghost btn-sm" data-theme-toggle title="Toggle theme"></button>
          ${
            authed
              ? `<a class="btn btn-primary btn-sm" href="${dashboardHref}">Dashboard</a>
                 <button type="button" class="btn btn-secondary btn-sm" id="nav-logout-btn">Logout</button>`
              : `<a class="btn btn-ghost btn-sm" href="${resolveFrontendUrl("pages/login.html")}">Log In</a>
                 <a class="btn btn-primary btn-sm" href="${resolveFrontendUrl("pages/register.html")}">Get Started</a>`
          }
        </div>
      </div>
    </header>
  `;

  initTheme();
  const themeBtn = host.querySelector("[data-theme-toggle]");
  if (themeBtn) {
    themeBtn.addEventListener("click", () => toggleTheme());
  }
  const logoutBtn = host.querySelector("#nav-logout-btn");
  if (logoutBtn) {
    logoutBtn.addEventListener("click", async () => {
      await logout();
      window.location.href = resolveFrontendUrl("pages/login.html");
    });
  }
}

