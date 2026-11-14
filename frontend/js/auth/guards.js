import {
  getAccessToken,
  getRefreshToken,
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
  if (isSessionTimedOut()) {
    handleSessionTimeout("inactivity");
    return null;
  }
  const token = getAccessToken();
  const refreshToken = getRefreshToken();
  if (!token && !refreshToken) {
    window.location.replace(resolveFrontendUrl("pages/login.html"));
    return null;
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
    window.location.replace(resolveFrontendUrl("pages/login.html"));
    return null;
  }
}

export async function requireAdmin() {
  const user = await requireAuth();
  if (!user) return null;
  if (!isAdmin() && user.role !== "admin") {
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

