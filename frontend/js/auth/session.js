import { resolveFrontendUrl } from "../utils/paths.js";
import { showToast } from "../components/toast.js";

const ACCESS_TOKEN_KEY = "vidyora_access_token";
const REFRESH_TOKEN_KEY = "vidyora_refresh_token";
const USER_PROFILE_KEY = "vidyora_user_profile";
const LAST_ACTIVITY_KEY = "pz_last_activity";
const SESSION_EXPIRED_KEY = "pz_session_expired";

export const INACTIVITY_TIMEOUT_MS = 5 * 60 * 1000; // 5 minutes
export const WARNING_TIMEOUT_MS = 4.5 * 60 * 1000;  // 4.5 minutes (30s grace warning)

export function getAccessToken() {
  return window.localStorage.getItem(ACCESS_TOKEN_KEY);
}

export function getRefreshToken() {
  return window.localStorage.getItem(REFRESH_TOKEN_KEY);
}

export function getUserProfile() {
  try {
    const raw = window.localStorage.getItem(USER_PROFILE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function setSession({ access_token, refresh_token, user }) {
  if (access_token) window.localStorage.setItem(ACCESS_TOKEN_KEY, access_token);
  if (refresh_token) window.localStorage.setItem(REFRESH_TOKEN_KEY, refresh_token);
  if (user) setUserProfile(user);
  updateLastActivity();
}

export function setUserProfile(user) {
  if (!user) return;
  window.localStorage.setItem(USER_PROFILE_KEY, JSON.stringify(user));
}

export function clearSession() {
  window.localStorage.removeItem(ACCESS_TOKEN_KEY);
  window.localStorage.removeItem(REFRESH_TOKEN_KEY);
  window.localStorage.removeItem(USER_PROFILE_KEY);
  window.localStorage.removeItem(LAST_ACTIVITY_KEY);
}

export function isTokenExpired(token) {
  if (!token) return true;
  try {
    const parts = token.split(".");
    if (parts.length !== 3) return true;
    const payload = JSON.parse(atob(parts[1].replace(/-/g, "+").replace(/_/g, "/")));
    if (!payload.exp) return false;
    return Date.now() >= payload.exp * 1000;
  } catch {
    return true;
  }
}

export function updateLastActivity() {
  try {
    window.localStorage.setItem(LAST_ACTIVITY_KEY, String(Date.now()));
  } catch {}
}

export function getLastActivity() {
  const val = window.localStorage.getItem(LAST_ACTIVITY_KEY);
  return val ? Number(val) : Date.now();
}

export function isSessionTimedOut() {
  if (!getAccessToken() && !getRefreshToken()) return false;
  const last = getLastActivity();
  return Date.now() - last >= INACTIVITY_TIMEOUT_MS;
}

export function handleSessionTimeout(reason = "inactivity") {
  clearSession();
  try {
    window.localStorage.setItem(SESSION_EXPIRED_KEY, reason);
  } catch {}
  const target = resolveFrontendUrl("pages/login.html?expired=1");
  if (window.location.href !== target && !window.location.pathname.includes("login.html")) {
    window.location.replace(target);
  }
}

export function consumeSessionExpiredNotice() {
  try {
    const val = window.localStorage.getItem(SESSION_EXPIRED_KEY);
    window.localStorage.removeItem(SESSION_EXPIRED_KEY);
    return val;
  } catch {
    return null;
  }
}

export function isAuthenticated() {
  if (isSessionTimedOut()) {
    handleSessionTimeout("inactivity");
    return false;
  }
  const token = getAccessToken();
  if (!token) return false;
  if (isTokenExpired(token)) {
    return Boolean(getRefreshToken());
  }
  return true;
}

export function isAdmin() {
  const user = getUserProfile();
  return Boolean(user && user.role === "admin");
}

let trackerInitialized = false;
let warningShown = false;
let lastThrottleTime = 0;

export function initInactivityTracker() {
  if (trackerInitialized || typeof window === "undefined") return;
  trackerInitialized = true;
  updateLastActivity();

  const onActivity = () => {
    const now = Date.now();
    if (now - lastThrottleTime > 3000) {
      lastThrottleTime = now;
      updateLastActivity();
      warningShown = false;
    }
  };

  const activityEvents = ["mousemove", "mousedown", "keydown", "scroll", "touchstart", "click", "wheel"];
  activityEvents.forEach((ev) => {
    window.addEventListener(ev, onActivity, { passive: true });
  });

  window.addEventListener("storage", (e) => {
    if (e.key === LAST_ACTIVITY_KEY) {
      warningShown = false;
    }
  });

  window.setInterval(() => {
    if (!isAuthenticated()) return;
    const elapsed = Date.now() - getLastActivity();
    if (elapsed >= INACTIVITY_TIMEOUT_MS) {
      handleSessionTimeout("inactivity");
    } else if (elapsed >= WARNING_TIMEOUT_MS && !warningShown) {
      warningShown = true;
      const secondsLeft = Math.max(1, Math.round((INACTIVITY_TIMEOUT_MS - elapsed) / 1000));
      showToast(`Your session will expire in ${secondsLeft}s due to inactivity. Move mouse to stay logged in.`, "warning", 6000);
    }
  }, 5000);
}

