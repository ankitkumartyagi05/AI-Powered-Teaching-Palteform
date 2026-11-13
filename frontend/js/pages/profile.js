import { requireAuth } from "../auth/guards.js";
import { mountAppShell } from "../components/sidebar.js";
import { initPasswordToggles } from "../utils/password-toggle.js";
import { initDobCalendar } from "../utils/dob-calendar.js";
import {
  updateProfile,
  updatePassword,
  uploadProfilePhoto,
  deleteProfilePhoto,
  clearMyData,
  deleteMyAccount,
} from "../api/auth.js";
import { getApiBaseUrl, resolveFrontendUrl } from "../utils/paths.js";
import { escapeHtml } from "../utils/sanitizer.js";
import { showToast } from "../components/toast.js";

function renderAvatar(user) {
  const box = document.getElementById("prof-avatar-box");
  const delBtn = document.getElementById("prof-photo-delete");
  if (user.avatar_url) {
    const src = user.avatar_url.startsWith("http")
      ? user.avatar_url
      : `${getApiBaseUrl().replace(/\/api\/v1$/, "")}${user.avatar_url}`;
    box.innerHTML = `<img src="${escapeHtml(src)}" alt="Profile Photo" style="width:100%;height:100%;border-radius:50%;object-fit:cover;" />`;
    delBtn.classList.remove("hidden");
  } else {
    box.textContent = (user.display_name || "L").slice(0, 1).toUpperCase();
    delBtn.classList.add("hidden");
  }
}

async function init() {
  const user = await requireAuth();
  if (!user) return;
  mountAppShell({ activeNav: "profile", pageTitle: "Student Profile" });
  initPasswordToggles();
  renderAvatar(user);

  document.getElementById("prof-name").value = user.display_name || "";
  document.getElementById("prof-phone").value = user.phone || "";
  document.getElementById("prof-inst").value = user.institution || "";
  document.getElementById("prof-grade").value = user.grade_or_course || "";
  document.getElementById("prof-city").value = user.city || "";
  document.getElementById("prof-goal").value = user.learning_goal || "";
  document.getElementById("prof-bio").value = user.bio || "";
  document.getElementById("prof-g-name").value = user.guardian_name || "";
  document.getElementById("prof-g-rel").value = user.guardian_relationship || "";
  document.getElementById("prof-g-phone").value = user.guardian_phone || "";
  document.getElementById("prof-g-email").value = user.guardian_email || "";

  const guardianCard = document.getElementById("prof-guardian-card");
  const dobWidget = initDobCalendar({
    container: document.getElementById("prof-dob-calendar"),
    initialValue: user.date_of_birth || "",
    onChange: ({ isMinor }) => {
      guardianCard.classList.toggle("hidden", !isMinor);
    },
  });

  document.getElementById("prof-photo-input")?.addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const updated = await uploadProfilePhoto(file);
      renderAvatar(updated);
      showToast("Profile photo updated!");
    } catch (err) {
      showToast(err.message || "Photo upload failed.", "error");
    }
  });

  document.getElementById("prof-photo-delete")?.addEventListener("click", async () => {
    try {
      const updated = await deleteProfilePhoto();
      renderAvatar(updated);
      showToast("Profile photo removed.");
    } catch (err) {
      showToast(err.message || "Could not remove photo.", "error");
    }
  });

  document.getElementById("profile-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const dob = dobWidget?.getValue() || null;
      await updateProfile({
        display_name: document.getElementById("prof-name").value.trim(),
        phone: document.getElementById("prof-phone").value.trim() || null,
        date_of_birth: dob,
        institution: document.getElementById("prof-inst").value.trim() || null,
        grade_or_course: document.getElementById("prof-grade").value.trim() || null,
        city: document.getElementById("prof-city").value.trim() || null,
        learning_goal: document.getElementById("prof-goal").value.trim() || null,
        bio: document.getElementById("prof-bio").value.trim() || null,
        guardian_name: document.getElementById("prof-g-name").value.trim() || null,
        guardian_relationship: document.getElementById("prof-g-rel").value.trim() || null,
        guardian_phone: document.getElementById("prof-g-phone").value.trim() || null,
        guardian_email: document.getElementById("prof-g-email").value.trim() || null,
      });
      showToast("Profile saved!");
    } catch (err) {
      showToast(err.message || "Failed to save profile.", "error");
    }
  });

  document.getElementById("password-change-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await updatePassword({
        current_password: document.getElementById("pwd-current").value,
        new_password: document.getElementById("pwd-new").value,
      });
      e.target.reset();
      showToast("Password updated!");
    } catch (err) {
      showToast(err.message || "Password update failed.", "error");
    }
  });

  document.getElementById("btn-clear-data")?.addEventListener("click", async () => {
    if (!window.confirm("Delete all your imported lectures, notes, and quiz attempts?")) return;
    try {
      await clearMyData(false);
      showToast("All lecture data cleared.");
    } catch (err) {
      showToast(err.message || "Failed to clear data.", "error");
    }
  });

  document.getElementById("delete-account-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!window.confirm("Permanently delete your PathZeo Learning account? This cannot be undone.")) return;
    try {
      await deleteMyAccount(document.getElementById("del-acc-pwd").value);
      window.location.href = resolveFrontendUrl("index.html");
    } catch (err) {
      showToast(err.message || "Could not delete account.", "error");
    }
  });
}

init();

