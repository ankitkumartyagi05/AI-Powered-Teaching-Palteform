import { initTheme } from "../utils/theme.js";
import { initFloatingDock } from "../components/connection-modal.js";
import { initPasswordToggles } from "../utils/password-toggle.js";
import { initDobCalendar } from "../utils/dob-calendar.js";
import { redirectIfAuthenticated } from "../auth/guards.js";
import { consumeSessionExpiredNotice } from "../auth/session.js";
import { login, register, forgotPassword, resetPassword } from "../api/auth.js";
import { resolveFrontendUrl } from "../utils/paths.js";
import { showToast } from "../components/toast.js";

initTheme();
initFloatingDock();
initPasswordToggles();

const alertEl = document.getElementById("auth-alert");
function showAlert(msg, type = "danger") {
  if (!alertEl) return;
  alertEl.className = `alert alert-${type}`;
  alertEl.textContent = msg;
  alertEl.classList.remove("hidden");
}

// Login page
const loginForm = document.getElementById("login-form");
if (loginForm) {
  const params = new URLSearchParams(window.location.search);
  const expiredNotice = consumeSessionExpiredNotice() || (params.get("expired") === "1" ? "inactivity" : null);
  if (expiredNotice) {
    showAlert("Your session expired after 5 minutes of inactivity for your protection. Please sign in to continue.", "warning");
  }

  redirectIfAuthenticated();
  loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("login-submit-btn");
    const totpGroup = document.getElementById("login-totp-group");
    const totpInput = document.getElementById("login-totp");
    btn.disabled = true;
    alertEl?.classList.add("hidden");
    try {
      const totpVal = totpInput?.value.trim();
      const res = await login({
        email: document.getElementById("login-email").value.trim(),
        password: document.getElementById("login-password").value,
        ...(totpVal ? { totp_code: totpVal } : {}),
      });
      showToast("Signed in successfully.");
      const returnUrl = params.get("return_url");
      if (returnUrl) {
        window.location.href = decodeURIComponent(returnUrl);
      } else {
        const target = res?.user?.role === "admin" ? "pages/admin.html" : "pages/dashboard.html";
        window.location.href = resolveFrontendUrl(target);
      }
    } catch (err) {
      const errMsg = err.message || "Invalid email or password.";
      if (
        (errMsg.toLowerCase().includes("mfa") || errMsg.toLowerCase().includes("totp")) &&
        totpGroup
      ) {
        totpGroup.classList.remove("hidden");
        totpInput?.focus();
        showAlert("This account requires Two-Factor Authentication. Please enter your 6-digit Authenticator code above.", "warning");
      } else {
        showAlert(errMsg);
      }
      btn.disabled = false;
    }
  });
}

// Register page
const registerForm = document.getElementById("register-form");
if (registerForm) {
  redirectIfAuthenticated();
  const guardianCard = document.getElementById("reg-guardian-card");
  const guardianInputs = ["reg-g-name", "reg-g-rel", "reg-g-phone", "reg-g-email"].map((id) =>
    document.getElementById(id)
  );

  const dobWidget = initDobCalendar({
    container: document.getElementById("reg-dob-calendar"),
    onChange: ({ isMinor }) => {
      if (guardianCard) {
        guardianCard.classList.toggle("hidden", !isMinor);
      }
      guardianInputs.forEach((inp) => {
        if (!inp) return;
        if (isMinor && (inp.id === "reg-g-name" || inp.id === "reg-g-rel" || inp.id === "reg-g-phone")) {
          inp.required = true;
        } else {
          inp.required = false;
        }
      });
    },
  });

  registerForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("reg-submit-btn");
    btn.disabled = true;
    alertEl?.classList.add("hidden");
    try {
      const agreeTerms = document.getElementById("reg-agree-terms");
      if (agreeTerms && !agreeTerms.checked) {
        showAlert("You must accept the Terms & Conditions and acknowledge the Privacy Policy to proceed.");
        btn.disabled = false;
        return;
      }

      const dob = dobWidget?.getValue() || null;
      const payload = {
        display_name: document.getElementById("reg-name").value.trim(),
        email: document.getElementById("reg-email").value.trim(),
        password: document.getElementById("reg-password").value,
        agree_terms: true,
        ...(dob ? { date_of_birth: dob } : {}),
      };
      if (guardianCard && !guardianCard.classList.contains("hidden")) {
        const gConsent = document.getElementById("reg-g-consent");
        if (gConsent && !gConsent.checked) {
          showAlert("Parent or legal guardian consent is mandatory for learners under 18 years of age.");
          btn.disabled = false;
          return;
        }
        payload.guardian_name = document.getElementById("reg-g-name").value.trim() || null;
        payload.guardian_relationship = document.getElementById("reg-g-rel").value.trim() || null;
        payload.guardian_phone = document.getElementById("reg-g-phone").value.trim() || null;
        payload.guardian_email = document.getElementById("reg-g-email").value.trim() || null;
        payload.guardian_consent_confirmed = true;
      }
      await register(payload);
      showToast("Welcome to PathZeo Learning!");
      window.location.href = resolveFrontendUrl("pages/dashboard.html");
    } catch (err) {
      showAlert(err.message || "Could not create account.");
      btn.disabled = false;
    }
  });
}

// Forgot & Reset Password page
const forgotForm = document.getElementById("forgot-form");
const resetForm = document.getElementById("reset-form");
if (forgotForm || resetForm) {
  const urlToken = new URLSearchParams(window.location.search).get("token");
  if (urlToken && document.getElementById("reset-token")) {
    document.getElementById("reset-token").value = urlToken;
  }

  forgotForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("forgot-submit-btn");
    btn.disabled = true;
    try {
      const res = await forgotPassword(document.getElementById("forgot-email").value.trim());
      showAlert(
        res?.message || "If an active account matches this email, secure recovery instructions have been sent. Please check your Inbox and Spam / Junk folder.",
        "success"
      );
    } catch (err) {
      showAlert(err.message || "Unable to request recovery token.");
    } finally {
      btn.disabled = false;
    }
  });

  resetForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("reset-submit-btn");
    btn.disabled = true;
    try {
      const res = await resetPassword({
        token: document.getElementById("reset-token").value.trim(),
        new_password: document.getElementById("reset-password").value,
      });
      showAlert(res?.message || "Password updated! Redirecting to login...", "success");
      showToast("Password reset complete.");
      window.setTimeout(() => {
        window.location.href = resolveFrontendUrl("pages/login.html");
      }, 1500);
    } catch (err) {
      showAlert(err.message || "Invalid or expired recovery token.");
      btn.disabled = false;
    }
  });
}

