import { requireAuth } from "../auth/guards.js";
import { mountAppShell, updateSidebarUser } from "../components/sidebar.js";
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
import { confirmDialog } from "../components/confirm-dialog.js";

function renderAvatar(user) {
  const box = document.getElementById("prof-avatar-box");
  const delBtn = document.getElementById("prof-photo-delete");
  if (!box) return;
  box.style.position = "relative";
  if (user && user.avatar_url) {
    const base = getApiBaseUrl().replace(/\/api\/v1$/, "");
    const src = user.avatar_url.startsWith("http")
      ? user.avatar_url
      : `${base}${user.avatar_url}?t=${Date.now()}`;
    box.innerHTML = `
      <img src="${escapeHtml(src)}" alt="Profile Photo" style="width:100%;height:100%;border-radius:50%;object-fit:cover;" onerror="this.onerror=null; this.style.display='none'; if(this.nextElementSibling) this.nextElementSibling.style.display='flex';" />
      <div style="display:none; width:100%; height:100%; border-radius:50%; background:var(--color-success-bg); color:var(--color-primary); align-items:center; justify-content:center; font-weight:700; font-size:1.75rem;">${escapeHtml((user.display_name || "L").slice(0, 1).toUpperCase())}</div>
    `;
    if (delBtn) delBtn.classList.remove("hidden");
  } else {
    box.innerHTML = `<div style="width:100%; height:100%; border-radius:50%; background:var(--color-success-bg); color:var(--color-primary); display:flex; align-items:center; justify-content:center; font-weight:700; font-size:1.75rem;">${escapeHtml((user?.display_name || "L").slice(0, 1).toUpperCase())}</div>`;
    if (delBtn) delBtn.classList.add("hidden");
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

  const photoInput = document.getElementById("prof-photo-input");
  photoInput?.addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;

    if (file.size > 5 * 1024 * 1024) {
      showToast("Image is too large. Maximum allowed size is 5 MB.", "error");
      photoInput.value = "";
      return;
    }

    const box = document.getElementById("prof-avatar-box");
    const prevHtml = box.innerHTML;
    // Immediate instant client-side preview for 0ms visual feedback
    const objectUrl = URL.createObjectURL(file);
    box.innerHTML = `
      <img src="${objectUrl}" alt="Preview" style="width:100%;height:100%;border-radius:50%;object-fit:cover;opacity:0.65;filter:brightness(0.9);" />
      <div style="position:absolute; inset:0; display:flex; align-items:center; justify-content:center; background:rgba(0,0,0,0.45); border-radius:50%; color:#ffffff; font-size:0.75rem; font-weight:700;">Uploading...</div>
    `;

    try {
      const updated = await uploadProfilePhoto(file);
      renderAvatar(updated);
      updateSidebarUser(updated);
      showToast("Profile photo updated successfully!");
    } catch (err) {
      box.innerHTML = prevHtml;
      showToast(err.message || "Photo upload failed. Please try another image.", "error");
    } finally {
      photoInput.value = ""; // Clear file input so same file can be re-selected
      URL.revokeObjectURL(objectUrl);
    }
  });

  document.getElementById("prof-photo-delete")?.addEventListener("click", async () => {
    try {
      const updated = await deleteProfilePhoto();
      renderAvatar(updated);
      updateSidebarUser(updated);
      showToast("Profile photo removed.");
    } catch (err) {
      showToast(err.message || "Could not remove photo.", "error");
    }
  });

  document.getElementById("profile-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const saveBtn = document.getElementById("prof-save-btn");
    const originalText = saveBtn ? saveBtn.innerHTML : "Save Profile";
    if (saveBtn) {
      saveBtn.disabled = true;
      saveBtn.innerHTML = `<span>⏳ Saving...</span>`;
    }
    try {
      const dob = dobWidget?.getValue() || null;
      const updated = await updateProfile({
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
      renderAvatar(updated);
      updateSidebarUser(updated);
      showToast("Profile saved successfully!");
    } catch (err) {
      showToast(err.message || "Failed to save profile.", "error");
    } finally {
      if (saveBtn) {
        saveBtn.disabled = false;
        saveBtn.innerHTML = originalText;
      }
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
    const confirmed = await confirmDialog({
      title: "Clear your learning data?",
      message: "All imported lectures, notes, and quiz attempts will be permanently deleted.",
      confirmLabel: "Clear learning data",
      danger: true,
    });
    if (!confirmed) return;
    try {
      await clearMyData(false);
      showToast("All lecture data cleared.");
    } catch (err) {
      showToast(err.message || "Failed to clear data.", "error");
    }
  });

  document.getElementById("delete-account-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const confirmed = await confirmDialog({
      title: "Delete your account?",
      message: "Your PathZeo Learning account and associated personal data will be permanently deleted.",
      confirmLabel: "Delete account",
      danger: true,
    });
    if (!confirmed) return;
    try {
      await deleteMyAccount(document.getElementById("del-acc-pwd").value);
      window.location.href = resolveFrontendUrl("index.html");
    } catch (err) {
      showToast(err.message || "Could not delete account.", "error");
    }
  });
}

init();

