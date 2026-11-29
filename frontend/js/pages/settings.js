import { requireAuth } from "../auth/guards.js";
import { mountAppShell } from "../components/sidebar.js";
import { applyTheme, getTheme } from "../utils/theme.js";
import { getApiBaseUrl, setApiBaseUrl } from "../utils/paths.js";
import { updateProfile } from "../api/auth.js";
import { checkApiHealth } from "../components/connection-modal.js";
import { showToast } from "../components/toast.js";
import { confirmDialog } from "../components/confirm-dialog.js";

async function init() {
  const user = await requireAuth();
  if (!user) return;
  mountAppShell({ activeNav: "settings", pageTitle: "Settings" });

  const focusMode = document.getElementById("settings-focus-mode");
  if (focusMode) {
    focusMode.value = window.localStorage.getItem("pz_focus_mode") || "session30";
  }

  document.getElementById("settings-save-btn")?.addEventListener("click", () => {
    if (focusMode) {
      window.localStorage.setItem("pz_focus_mode", focusMode.value);
    }
    showToast("Preferences saved!");
  });

  // DPDP Act Section 11: Export Data
  document.getElementById("btn-export-data")?.addEventListener("click", async () => {
    try {
      const token = window.localStorage.getItem("pz_access_token") || "";
      const res = await fetch("/api/v1/privacy/export-data", {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) throw new Error("Failed to export personal data.");
      const data = await res.json();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `pathzeo_privacy_export_${Date.now()}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showToast("Personal data archive downloaded.");
    } catch (err) {
      alert(err.message || "Failed to download data export.");
    }
  });

  // Manage Cookie & Consent Preferences
  document.getElementById("btn-cookie-prefs")?.addEventListener("click", () => {
    try {
      window.localStorage.removeItem("pz_cookie_consent_v2026_1");
    } catch {}
    import("../components/cookie-banner.js").then((m) => m.initCookieBanner());
    showToast("Consent preferences opened below.");
  });

  // Clear Learning Data
  document.getElementById("btn-clear-data")?.addEventListener("click", async () => {
    const confirmed = await confirmDialog({
      title: "Clear your learning data?",
      message: "Your imported lectures and quiz progress will be deleted. Your profile remains active.",
      confirmLabel: "Clear learning data",
      danger: true,
    });
    if (!confirmed) return;
    try {
      const token = window.localStorage.getItem("pz_access_token") || "";
      const res = await fetch("/api/v1/auth/data", {
        method: "DELETE",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) throw new Error("Could not clear data.");
      showToast("Lecture and study data cleared.");
    } catch (err) {
      alert(err.message || "Failed to clear learning data.");
    }
  });

  // DPDP Section 12: Right to Erasure / Permanently Delete Account
  document.getElementById("btn-delete-account")?.addEventListener("click", async () => {
    const password = prompt("To permanently delete your PathZeo Learning account and all associated personal records, enter your current password:");
    if (!password) return;
    try {
      const token = window.localStorage.getItem("pz_access_token") || "";
      const res = await fetch("/api/v1/auth/account", {
        method: "DELETE",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({ password }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Account deletion failed.");
      alert("Your account and all personal data have been permanently erased pursuant to DPDP Act Section 12.");
      window.localStorage.clear();
      window.location.href = "../index.html";
    } catch (err) {
      alert(err.message || "Could not delete account.");
    }
  });
}

init();

