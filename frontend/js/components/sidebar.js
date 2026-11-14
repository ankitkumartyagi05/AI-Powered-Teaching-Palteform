import { resolveFrontendUrl, getApiBaseUrl } from "../utils/paths.js";
import { getTheme, initTheme } from "../utils/theme.js";
import { escapeHtml } from "../utils/sanitizer.js";
import { getUserProfile, initInactivityTracker } from "../auth/session.js";
import { logout } from "../api/auth.js";
import { initFloatingDock } from "./connection-modal.js";
import { initCookieBanner } from "./cookie-banner.js";
import { showToast } from "./toast.js";

let focusLockActive = false;

export function getAvatarHtml(user, size = 34) {
  const initial = escapeHtml((user?.display_name || "L").slice(0, 1).toUpperCase());
  if (user?.avatar_url) {
    const base = getApiBaseUrl().replace(/\/api\/v1$/, "");
    const src = user.avatar_url.startsWith("http")
      ? user.avatar_url
      : `${base}${user.avatar_url}`;
    return `
      <img src="${escapeHtml(src)}" alt="${escapeHtml(user.display_name || "User")}"
           onerror="this.onerror=null; this.style.display='none'; if(this.nextElementSibling) this.nextElementSibling.style.display='flex';"
           style="width:${size}px; height:${size}px; border-radius:50%; object-fit:cover; display:block;" />
      <div style="display:none; width:${size}px; height:${size}px; border-radius:50%; background:var(--color-success-bg); color:var(--color-primary); align-items:center; justify-content:center; font-weight:700; font-size:${Math.max(11, Math.round(size * 0.42))}px;">${initial}</div>
    `;
  }
  return `<div style="width:${size}px; height:${size}px; border-radius:50%; background:var(--color-success-bg); color:var(--color-primary); display:flex; align-items:center; justify-content:center; font-weight:700; font-size:${Math.max(11, Math.round(size * 0.42))}px;">${initial}</div>`;
}

export function updateSidebarUser(user) {
  if (!user) return;
  const sidebarWrap = document.getElementById("sidebar-user-avatar-wrap");
  if (sidebarWrap) {
    sidebarWrap.innerHTML = getAvatarHtml(user, 34);
  }
  const topbarWrap = document.getElementById("topbar-user-avatar-wrap");
  if (topbarWrap) {
    topbarWrap.innerHTML = getAvatarHtml(user, 30);
    topbarWrap.title = `My Profile (${user.display_name || "Learner"})`;
  }
  const nameEl = document.getElementById("sidebar-user-display-name");
  if (nameEl) {
    nameEl.textContent = user.display_name || "Learner";
  }
}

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
  initInactivityTracker();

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
      <div style="border-top:1px solid var(--border-color); padding-top:0.85rem; margin-top:auto;">
        <div style="display:flex; align-items:center; gap:0.6rem; margin-bottom:0.75rem;">
          <div id="sidebar-user-avatar-wrap" style="width:34px; height:34px; border-radius:50%; overflow:hidden; flex-shrink:0; display:flex; align-items:center; justify-content:center; background:var(--color-success-bg);">
            ${getAvatarHtml(user, 34)}
          </div>
          <div style="min-width:0; flex:1;">
            <div id="sidebar-user-display-name" style="font-size:0.85rem; font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${escapeHtml(user.display_name || "Learner")}</div>
            <div class="text-muted" style="font-size:0.72rem; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${escapeHtml(user.email || "")}</div>
          </div>
        </div>
        <button type="button" class="btn btn-secondary btn-sm btn-block" data-exit-nav id="sidebar-logout-btn">
          <span>🚪</span> Sign Out
        </button>
      </div>
    `;
  }

  const topbarHost = document.getElementById("app-topbar");
  if (topbarHost) {
    topbarHost.className = "app-topbar";
    topbarHost.innerHTML = `
      <div class="topbar-left">
        <button type="button" class="mobile-menu-btn" id="mobile-menu-btn" aria-label="Open navigation menu">☰</button>
        <h2 class="topbar-title">${escapeHtml(pageTitle)}</h2>
      </div>
      <div class="topbar-right">
        <span class="badge badge-muted topbar-session-badge" title="Automatic 5-minute inactivity security active">
          <span class="status-pulse-dot"></span>
          <span class="topbar-session-text">Session Active</span>
        </span>
        <button type="button" class="btn btn-ghost btn-sm topbar-theme-btn" data-theme-toggle title="Toggle light/dark theme"></button>
        <a class="btn btn-primary btn-sm topbar-action-btn" data-exit-nav href="${resolveFrontendUrl("pages/add-video.html")}">
          <span class="btn-text-full">+ Add Lecture</span>
          <span class="btn-text-short">+ Add</span>
        </a>
        <a href="${resolveFrontendUrl("pages/profile.html")}" id="topbar-user-avatar-wrap" title="My Profile (${escapeHtml(user.display_name || "Learner")})" style="width:32px; height:32px; border-radius:50%; overflow:hidden; display:inline-flex; align-items:center; justify-content:center; border:1px solid var(--border-color); flex-shrink:0; text-decoration:none;">
          ${getAvatarHtml(user, 30)}
        </a>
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

  const closeSidebar = () => {
    if (sidebarHost) sidebarHost.classList.remove("open");
    if (backdrop) backdrop.classList.remove("open");
  };

  const menuBtn = document.getElementById("mobile-menu-btn");
  if (menuBtn && sidebarHost) {
    menuBtn.addEventListener("click", () => {
      sidebarHost.classList.toggle("open");
      backdrop.classList.toggle("open");
    });
    backdrop.addEventListener("click", closeSidebar);

    // Auto-close drawer on link click in mobile view
    sidebarHost.querySelectorAll(".sidebar-link").forEach((link) => {
      link.addEventListener("click", () => {
        if (window.innerWidth <= 768) {
          closeSidebar();
        }
      });
    });

    // Close on Escape key
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && sidebarHost.classList.contains("open")) {
        closeSidebar();
      }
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

