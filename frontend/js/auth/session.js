const ACCESS_TOKEN_KEY = "vidyora_access_token";
const REFRESH_TOKEN_KEY = "vidyora_refresh_token";
const USER_PROFILE_KEY = "vidyora_user_profile";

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
}

export function setUserProfile(user) {
  if (!user) return;
  window.localStorage.setItem(USER_PROFILE_KEY, JSON.stringify(user));
}

export function clearSession() {
  window.localStorage.removeItem(ACCESS_TOKEN_KEY);
  window.localStorage.removeItem(REFRESH_TOKEN_KEY);
  window.localStorage.removeItem(USER_PROFILE_KEY);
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

export function isAuthenticated() {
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

