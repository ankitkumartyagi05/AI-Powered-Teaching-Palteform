import {
  getAccessToken,
  getRefreshToken,
  getUserProfile,
  isAuthenticated,
  isAdmin,
  setUserProfile,
  clearSession,
  isSessionTimedOut,
  handleSessionTimeout,
  initInactivityTracker,
  updateLastActivity,
} from "./session.js";
import { resolveFrontendUrl } from "../utils/paths.js";
import { applyTheme } from "../utils/theme.js";
import { getMe } from "../api/auth.js";

export async function requireAuth() {
  const currentUrl = window.location.pathname + window.location.search;
  if (isSessionTimedOut()) {
    handleSessionTimeout("inactivity");
    window.location.replace(resolveFrontendUrl(`pages/login.html?expired=1&return_url=${encodeURIComponent(currentUrl)}`));
    return null;
  }
  const token = getAccessToken();
  const refreshToken = getRefreshToken();
  if (!token && !refreshToken) {
    window.location.replace(resolveFrontendUrl(`pages/login.html?return_url=${encodeURIComponent(currentUrl)}`));
    return null;
  }

  // Fast path: If active user profile is cached and token is valid, render page immediately (0ms stall)
  const cachedUser = getUserProfile();
  if (token && cachedUser) {
    updateLastActivity();
    initInactivityTracker();
    // Revalidate session profile in background without blocking initial rendering
    getMe()
      .then((fresh) => {
        if (fresh) setUserProfile(fresh);
      })
      .catch((err) => {
        if (err?.status === 401) {
          clearSession();
          window.location.replace(resolveFrontendUrl(`pages/login.html?return_url=${encodeURIComponent(currentUrl)}`));
        }
      });
    return cachedUser;
  }

  try {
    const user = await getMe();
    setUserProfile(user);
    updateLastActivity();
    initInactivityTracker();
    if (user?.preferred_theme) {
      applyTheme(user.preferred_theme);
    }
    return user;
  } catch {
    clearSession();
    window.location.replace(resolveFrontendUrl(`pages/login.html?return_url=${encodeURIComponent(currentUrl)}`));
    return null;
  }
}

export async function requireAdmin() {
  const user = await requireAuth();
  if (!user) return null;
  if (!isAdmin() && user.role !== "admin") {
    try {
      const fresh = await getMe();
      if (fresh && fresh.role === "admin") {
        setUserProfile(fresh);
        return fresh;
      }
    } catch {}
    window.location.replace(resolveFrontendUrl("pages/dashboard.html"));
    return null;
  }
  return user;
}

export function redirectIfAuthenticated() {
  if (isAuthenticated()) {
    window.location.replace(
      resolveFrontendUrl(isAdmin() ? "pages/admin.html" : "pages/dashboard.html")
    );
    return true;
  }
  return false;
}

