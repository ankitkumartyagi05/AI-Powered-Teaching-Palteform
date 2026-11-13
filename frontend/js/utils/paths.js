const API_BASE_KEY = "VIDYORA_API_BASE";

export function isInsidePagesDir() {
  return window.location.pathname.includes("/pages/");
}

export function resolveFrontendUrl(relativeFromRoot) {
  const clean = String(relativeFromRoot || "").replace(/^\/+/, "");
  if (window.location.protocol === "file:") {
    return isInsidePagesDir() ? `../${clean}` : `./${clean}`;
  }
  const idx = window.location.pathname.indexOf("/frontend/");
  if (idx !== -1) {
    const prefix = window.location.pathname.slice(0, idx + "/frontend/".length);
    return `${prefix}${clean}`;
  }
  return `/${clean}`;
}

export function getApiBaseUrl() {
  const override = window.localStorage.getItem(API_BASE_KEY);
  if (override && override.trim()) {
    return override.trim().replace(/\/+$/, "");
  }
  const { protocol, hostname, port } = window.location;
  if (protocol === "file:" || (port && port !== "8000")) {
    const host = hostname || "127.0.0.1";
    const scheme = protocol === "https:" ? "https:" : "http:";
    return `${scheme}//${host}:8000/api/v1`;
  }
  return "/api/v1";
}

export function setApiBaseUrl(url) {
  const trimmed = String(url || "").trim().replace(/\/+$/, "");
  if (!trimmed) {
    window.localStorage.removeItem(API_BASE_KEY);
  } else {
    window.localStorage.setItem(API_BASE_KEY, trimmed);
  }
}

