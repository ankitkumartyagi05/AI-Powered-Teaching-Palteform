import { getApiBaseUrl } from "../utils/paths.js";
import {
  getAccessToken,
  getRefreshToken,
  setSession,
  clearSession,
  isSessionTimedOut,
  handleSessionTimeout,
  updateLastActivity,
} from "../auth/session.js";

const NO_REFRESH_PATHS = [
  "/auth/login",
  "/auth/register",
  "/auth/refresh",
  "/auth/logout",
  "/auth/forgot-password",
  "/auth/reset-password",
];

export class ApiError extends Error {
  constructor(message, status = 500, details = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.details = details;
  }
}

let refreshInFlight = null;

async function refreshAccessToken() {
  if (refreshInFlight) return refreshInFlight;
  const refreshToken = getRefreshToken();
  if (!refreshToken) return null;

  refreshInFlight = (async () => {
    try {
      const res = await fetch(`${getApiBaseUrl()}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken }),
        credentials: "include",
      });
      if (!res.ok) {
        clearSession();
        return null;
      }
      const data = await res.json();
      setSession(data);
      return data.access_token;
    } catch {
      return null;
    } finally {
      refreshInFlight = null;
    }
  })();

  return refreshInFlight;
}

function extractErrorMessage(payload, status) {
  if (!payload) return `Request failed (${status})`;
  if (payload.details?.errors?.length) {
    const first = payload.details.errors[0];
    if (typeof first === "string") return first;
    if (first?.msg) return first.msg;
    if (first?.message) return first.message;
  }
  if (Array.isArray(payload.detail) && payload.detail.length) {
    const first = payload.detail[0];
    if (typeof first === "string") return first;
    if (first?.msg) return first.msg;
    if (first?.message) return first.message;
    return String(first);
  }
  if (typeof payload.detail === "string") return payload.detail;
  if (typeof payload.detail === "object" && payload.detail !== null) {
    return payload.detail.msg || payload.detail.message || JSON.stringify(payload.detail);
  }
  if (typeof payload.message === "string") return payload.message;
  if (typeof payload.error === "string") return payload.error;
  return `Request failed (${status})`;
}

export async function apiRequest(path, options = {}, retryOn401 = true) {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;

  // Enforce 5-minute inactivity session expiration across authenticated calls
  if (!NO_REFRESH_PATHS.some((p) => normalizedPath.startsWith(p)) && isSessionTimedOut()) {
    handleSessionTimeout("inactivity");
    throw new ApiError("Your session expired due to 5 minutes of inactivity. Please sign in again.", 401);
  }

  const url = `${getApiBaseUrl()}${normalizedPath}`;
  const headers = new Headers(options.headers || {});
  const isFormData = options.body instanceof FormData;

  if (!isFormData && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const token = getAccessToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  let response;
  try {
    response = await fetch(url, { credentials: "include", ...options, headers });
  } catch (err) {
    if (err instanceof ApiError) throw err;
    throw new ApiError(
      "Unable to connect to server. Please check your internet connection or verify the backend is running.",
      0,
      err
    );
  }
  if (response.ok) {
    updateLastActivity();
  }

  if (
    response.status === 401 &&
    retryOn401 &&
    !NO_REFRESH_PATHS.some((p) => normalizedPath.startsWith(p))
  ) {
    const newToken = await refreshAccessToken();
    if (newToken) {
      return apiRequest(path, options, false);
    }
  }

  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json")
    ? await response.json().catch(() => null)
    : await response.text().catch(() => null);

  if (!response.ok) {
    throw new ApiError(extractErrorMessage(data, response.status), response.status, data);
  }

  return data;
}

export const apiGet = (path) => apiRequest(path, { method: "GET" });
export const apiPost = (path, body) =>
  apiRequest(path, {
    method: "POST",
    body: body instanceof FormData ? body : JSON.stringify(body ?? {}),
  });
export const apiPut = (path, body) =>
  apiRequest(path, {
    method: "PUT",
    body: body instanceof FormData ? body : JSON.stringify(body ?? {}),
  });
export const apiPatch = (path, body) =>
  apiRequest(path, {
    method: "PATCH",
    body: JSON.stringify(body ?? {}),
  });
export const apiDelete = (path, body = undefined) =>
  apiRequest(path, {
    method: "DELETE",
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
  });

