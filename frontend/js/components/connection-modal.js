import { getApiBaseUrl } from "../utils/paths.js";
import { initTheme } from "../utils/theme.js";

/**
 * Initializes theme and provides clean health checks.
 * Floating dock and internal API connection modals have been removed from user-facing UI.
 */
export function initFloatingDock() {
  initTheme();
}

export async function checkApiHealth() {
  try {
    const res = await fetch(`${getApiBaseUrl()}/health`, { method: "GET" });
    return res.ok;
  } catch {
    return false;
  }
}
