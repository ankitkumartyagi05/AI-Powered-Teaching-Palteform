import { getApiBaseUrl, setApiBaseUrl } from "../utils/paths.js";
import { escapeHtml } from "../utils/sanitizer.js";
import { toggleTheme, initTheme } from "../utils/theme.js";
import { isAuthenticated } from "../auth/session.js";
import { updateProfile } from "../api/auth.js";
import { showToast } from "./toast.js";

export function initFloatingDock() {
  initTheme();
  if (document.getElementById("pz-floating-dock")) return;

  const dock = document.createElement("div");
  dock.id = "pz-floating-dock";
  dock.className = "floating-status-dock";
  dock.innerHTML = `
    <button type="button" class="theme-fab" data-theme-toggle title="Toggle theme"></button>
    <button type="button" class="api-status-pill" id="pz-api-pill" title="Backend connection status">
      <span class="status-dot" id="pz-api-dot"></span>
      <span id="pz-api-label">Checking API...</span>
    </button>
  `;
  document.body.appendChild(dock);
  initTheme();

  dock.querySelector("[data-theme-toggle]").addEventListener("click", async () => {
    const next = toggleTheme();
    if (isAuthenticated()) {
      try {
        await updateProfile({ preferred_theme: next });
      } catch {
        // Ignore silent theme sync failure
      }
    }
  });

  dock.querySelector("#pz-api-pill").addEventListener("click", openConnectionModal);
  checkApiHealth();
}

export async function checkApiHealth() {
  const dot = document.getElementById("pz-api-dot");
  const label = document.getElementById("pz-api-label");
  if (!dot || !label) return false;
  try {
    const res = await fetch(`${getApiBaseUrl()}/health`, { method: "GET" });
    if (res.ok) {
      dot.className = "status-dot online";
      label.textContent = "API Online";
      return true;
    }
  } catch {
    // Offline
  }
  dot.className = "status-dot offline";
  label.textContent = "API Offline";
  return false;
}

function openConnectionModal() {
  const existing = document.getElementById("pz-conn-modal");
  if (existing) existing.remove();

  const modal = document.createElement("div");
  modal.id = "pz-conn-modal";
  modal.className = "modal-backdrop";
  modal.innerHTML = `
    <div class="modal-card" role="dialog" aria-modal="true" aria-labelledby="pz-conn-title">
      <div class="card-header">
        <h3 id="pz-conn-title">Backend API Connection</h3>
        <button type="button" class="btn btn-ghost btn-sm" id="pz-conn-close">✕</button>
      </div>
      <p class="text-secondary">Configure the PathZeo Learning API endpoint used by this browser.</p>
      <div class="form-group">
        <label class="form-label" for="pz-api-base-input">API Base URL</label>
        <input id="pz-api-base-input" class="form-control" type="url" value="${escapeHtml(getApiBaseUrl())}" placeholder="http://127.0.0.1:8000/api/v1" />
        <span class="form-help">Leave blank to auto-detect (recommended when served by FastAPI).</span>
      </div>
      <div style="display:flex; gap:0.5rem; justify-content:flex-end;">
        <button type="button" class="btn btn-secondary" id="pz-conn-reset">Auto-Detect</button>
        <button type="button" class="btn btn-primary" id="pz-conn-save">Save & Test</button>
      </div>
    </div>
  `;
  document.body.appendChild(modal);

  modal.querySelector("#pz-conn-close").addEventListener("click", () => modal.remove());
  modal.addEventListener("click", (e) => {
    if (e.target === modal) modal.remove();
  });

  modal.querySelector("#pz-conn-reset").addEventListener("click", async () => {
    setApiBaseUrl("");
    modal.remove();
    const ok = await checkApiHealth();
    showToast(ok ? "API connected on auto-detected URL." : "API offline.", ok ? "info" : "warning");
  });

  modal.querySelector("#pz-conn-save").addEventListener("click", async () => {
    const val = modal.querySelector("#pz-api-base-input").value;
    setApiBaseUrl(val);
    modal.remove();
    const ok = await checkApiHealth();
    showToast(ok ? "API connected." : "Unable to reach that API URL.", ok ? "info" : "error");
  });
}

