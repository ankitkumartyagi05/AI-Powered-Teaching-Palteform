import { requireAuth } from "../auth/guards.js";
import { mountAppShell } from "../components/sidebar.js";
import { applyTheme, getTheme } from "../utils/theme.js";
import { getApiBaseUrl, setApiBaseUrl } from "../utils/paths.js";
import { updateProfile } from "../api/auth.js";
import { checkApiHealth } from "../components/connection-modal.js";
import { showToast } from "../components/toast.js";

async function init() {
  const user = await requireAuth();
  if (!user) return;
  mountAppShell({ activeNav: "settings", pageTitle: "Settings" });

  const themeSel = document.getElementById("settings-theme");
  const apiInput = document.getElementById("settings-api-url");
  themeSel.value = user.preferred_theme || getTheme();
  apiInput.value = window.localStorage.getItem("VIDYORA_API_BASE") || "";
  apiInput.placeholder = getApiBaseUrl();

  document.getElementById("settings-save-btn")?.addEventListener("click", async () => {
    const theme = applyTheme(themeSel.value);
    setApiBaseUrl(apiInput.value.trim());
    try {
      await updateProfile({ preferred_theme: theme });
    } catch {}
    await checkApiHealth();
    showToast("Settings saved!");
  });
}

init();

