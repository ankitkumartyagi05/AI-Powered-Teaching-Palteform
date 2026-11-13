import { resolveFrontendUrl } from "../utils/paths.js";
import { getTheme, initTheme } from "../utils/theme.js";
import { escapeHtml } from "../utils/sanitizer.js";
import { getUserProfile } from "../auth/session.js";
import { logout } from "../api/auth.js";
import { initFloatingDock } from "./connection-modal.js";
import { initCookieBanner } from "./cookie-banner.js";
import { showToast } from "./toast.js";

let focusLockActive = false;

export function setFocusLockNav(locked) {
  focusLockActive = Boolean(locked);
  document.querySelectorAll("[data-exit-nav]").forEach((el) => {
    el.classList.toggle("locked-nav-disabled", focusLockActive);
    if (focusLockActive) {
      el.setAttribute("aria-disabled", "true");
    } else {
      el.removeAttribute("aria-disabled");
    }
  });
}

export function mountAppShell({ activeNav = "", pageTitle = "PathZeo Learning" } = {}) {
  initTheme();
  initFloatingDock();
  initCookieBanner();

  const user = getUserProfile() || { display_name: "Learner", role: "student" };
  const isAdminUser = user.role === "admin";
  const logoSrc = resolveFrontendUrl(getTheme() === "dark" ? "assets/logo-dark.svg" : "assets/logo.svg");

  const navItems = [
    { key: "dashboard", label: "Dashboard", href: "pages/dashboard.html", icon: "🏠" },
    { key: "videos", label: "My Lectures", href: "pages/videos.html", icon: "🎬" },
    { key: "add-video", label: "Add Lecture", href: "pages/add-video.html", icon: "➕" },
    { key: "analytics", label: "Analytics", href: "pages/analytics.html", icon: "📊" },
    { key: "community", label: "Reviews & Support", href: "pages/community.html", icon: "💬" },
    { key: "profile", label: "Profile", href: "pages/profile.html", icon: "👤" },
    { key: "settings", label: "Settings", href: "pages/settings.html", icon: "⚙️" },
  ];
  if (isAdminUser) {
    navItems.push({ key: "admin", label: "Admin Console", href: "pages/admin.html", icon: "🛡️" });
  }

  const sidebarHost = document.getElementById("app-sidebar");
  if (sidebarHost) {
    sidebarHost.className = "app-sidebar";
    sidebarHost.innerHTML = `
      <a class="brand-logo" data-exit-nav href="${resolveFrontendUrl("index.html")}">
        <img data-brand-logo src="${logoSrc}" alt="PathZeo Learning" />
      </a>
      <nav class="sidebar-nav">
        ${navItems
          .map(
            (item) => `
          <a class="sidebar-link ${item.key === activeNav ? "active" : ""}"
             data-exit-nav
             href="${resolveFrontendUrl(item.href)}">
            <span>${item.icon}</span>
            <span>${item.label}</span>
          </a>`
          )
          .join("")}
      </nav>
      <div style="border-top:1px solid var(--border-color); padding-top:0.85rem;">
        <div style="font-size:0.85rem; font-weight:700;">${escapeHtml(user.display_name || "Learner")}</div>
        <div class="text-muted" style="font-size:0.75rem; margin-bottom:0.65rem;">${escapeHtml(user.email || "")}</div>
        <button type="button" class="btn btn-secondary btn-sm btn-block" data-exit-nav id="sidebar-logout-btn">Sign Out</button>
      </div>
    `;
  }

  const topbarHost = document.getElementById("app-topbar");
  if (topbarHost) {
    topbarHost.className = "app-topbar";
    topbarHost.innerHTML = `
      <div style="display:flex; align-items:center; gap:0.75rem;">
        <button type="button" class="mobile-menu-btn" id="mobile-menu-btn" aria-label="Open menu">☰</button>
        <h2 style="margin:0; font-size:1.1rem;">${escapeHtml(pageTitle)}</h2>
      </div>
      <div style="display:flex; align-items:center; gap:0.5rem;">
        <button type="button" class="btn btn-ghost btn-sm" data-theme-toggle title="Toggle light/dark theme"></button>
        <a class="btn btn-primary btn-sm" data-exit-nav href="${resolveFrontendUrl("pages/add-video.html")}">+ Add Lecture</a>
      </div>
    `;

    initTheme();
    const topbarThemeBtn = topbarHost.querySelector("[data-theme-toggle]");
    if (topbarThemeBtn) {
      topbarThemeBtn.addEventListener("click", () => {
        const next = toggleTheme();
        try {
          updateProfile({ preferred_theme: next });
        } catch {}
      });
    }
  }

  let backdrop = document.getElementById("sidebar-backdrop");
  if (!backdrop) {
    backdrop = document.createElement("div");
    backdrop.id = "sidebar-backdrop";
    backdrop.className = "sidebar-backdrop";
    document.body.appendChild(backdrop);
  }

  const menuBtn = document.getElementById("mobile-menu-btn");
  if (menuBtn && sidebarHost) {
    menuBtn.addEventListener("click", () => {
      sidebarHost.classList.toggle("open");
      backdrop.classList.toggle("open");
    });
    backdrop.addEventListener("click", () => {
      sidebarHost.classList.remove("open");
      backdrop.classList.remove("open");
    });
  }

  document.querySelectorAll("[data-exit-nav]").forEach((el) => {
    el.addEventListener("click", (e) => {
      if (focusLockActive) {
        e.preventDefault();
        showToast("Focus Lock is active. Complete the locked 1-hour segment first.", "warning");
      }
    });
  });

  const logoutBtn = document.getElementById("sidebar-logout-btn");
  if (logoutBtn) {
    logoutBtn.addEventListener("click", async () => {
      if (focusLockActive) return;
      await logout();
      window.location.href = resolveFrontendUrl("pages/login.html");
    });
  }
}

