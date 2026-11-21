import { initTheme } from "../utils/theme.js";
import { initFloatingDock } from "../components/connection-modal.js";
import { initPasswordToggles } from "../utils/password-toggle.js";
import { initDobCalendar } from "../utils/dob-calendar.js";
import { redirectIfAuthenticated } from "../auth/guards.js";
import { consumeSessionExpiredNotice } from "../auth/session.js";
import {
  getCaptcha,
  login,
  register,
  verifyRegistration,
  resendRegistrationOtp,
  forgotPassword,
  verifyPasswordResetOtp,
  resetPassword,
} from "../api/auth.js";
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

function startCooldownTimer(buttonEl, label = "Resend Code", seconds = 60) {
  if (!buttonEl) return;
  clearInterval(buttonEl.cooldownInterval);
  buttonEl.disabled = true;
  let remaining = seconds;
  buttonEl.textContent = `Resend in ${remaining}s`;
  buttonEl.cooldownInterval = setInterval(() => {
    remaining -= 1;
    if (remaining <= 0) {
      clearInterval(buttonEl.cooldownInterval);
      buttonEl.disabled = false;
      buttonEl.textContent = label;
    } else {
      buttonEl.textContent = `Resend in ${remaining}s`;
    }
  }, 1000);
}

function startOtpExpirationTimer(element, seconds = 300) {
  if (!element) return;
  clearInterval(element.expirationInterval);
  let remaining = seconds;
  const render = () => {
    const minutes = Math.floor(remaining / 60);
    const secondsPart = String(remaining % 60).padStart(2, "0");
    element.textContent = remaining > 0
      ? `Code expires in ${minutes}:${secondsPart}.`
      : "Code expired. Request a new code.";
  };
  render();
  element.expirationInterval = setInterval(() => {
    remaining -= 1;
    render();
    if (remaining <= 0) clearInterval(element.expirationInterval);
  }, 1000);
}

// Login page
const loginForm = document.getElementById("login-form");
let loginCaptchaId = "";

async function loadLoginCaptcha() {
  const wrap = document.getElementById("login-captcha-image-wrap");
  const input = document.getElementById("login-captcha-input");
  if (!wrap) return;
  wrap.innerHTML = '<span class="text-muted" style="font-size:0.75rem;">Loading CAPTCHA...</span>';
  if (input) input.value = "";
  try {
    const res = await getCaptcha();
    loginCaptchaId = res.captcha_id;
    wrap.innerHTML = res.captcha_svg;
  } catch (err) {
    wrap.innerHTML = '<span style="color:var(--color-danger); font-size:0.75rem;">Failed to load. Click 🔄</span>';
  }
}

if (loginForm) {
  const params = new URLSearchParams(window.location.search);
  const expiredNotice = consumeSessionExpiredNotice() || (params.get("expired") === "1" ? "inactivity" : null);
  if (expiredNotice) {
    showAlert("Your session expired after inactivity for your protection. Please sign in to continue.", "warning");
  }

  redirectIfAuthenticated();
  loadLoginCaptcha();

  const loginCaptchaRefresh = document.getElementById("login-captcha-refresh-btn");
  loginCaptchaRefresh?.addEventListener("click", () => {
    loadLoginCaptcha();
  });

  const loginResendBtn = document.getElementById("login-resend-otp-btn");
  if (loginResendBtn) {
    loginResendBtn.addEventListener("click", async () => {
      const email = document.getElementById("login-email")?.value.trim();
      if (!email) {
        showAlert("Please enter your email address first.");
        return;
      }
      try {
        await resendRegistrationOtp(email);
        showAlert("A fresh 6-digit verification code has been dispatched to your email.", "info");
        startCooldownTimer(loginResendBtn, "Resend Code", 60);
        startOtpExpirationTimer(document.getElementById("login-otp-expiration"));
      } catch (err) {
        showAlert(err.message || "Could not resend verification code.");
      }
    });
  }

  loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("login-submit-btn");
    const totpGroup = document.getElementById("login-totp-group");
    const totpInput = document.getElementById("login-totp");
    const otpGroup = document.getElementById("login-otp-group");
    const otpInput = document.getElementById("login-email-otp");
    const captchaInput = document.getElementById("login-captcha-input");

    btn.disabled = true;
    const initialText = btn.textContent;
    btn.textContent = "Signing In...";
    alertEl?.classList.add("hidden");
    try {
      const email = document.getElementById("login-email").value.trim();
      const password = document.getElementById("login-password").value;
      const totpVal = totpInput?.value.trim();
      const otpVal = otpInput?.value.trim();
      const captchaVal = captchaInput?.value.trim();

      const res = await login({
        email,
        password,
        ...(totpVal ? { totp_code: totpVal } : {}),
        ...(otpVal ? { otp: otpVal } : {}),
        captcha_id: loginCaptchaId,
        captcha_code: captchaVal,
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
      loadLoginCaptcha();
      const errMsg = err.message || "Invalid email or password.";
      if (
        errMsg.toLowerCase().includes("email verification required") ||
        errMsg.toLowerCase().includes("verification code")
      ) {
        if (otpGroup) {
          otpGroup.classList.remove("hidden");
          otpInput?.focus();
          btn.textContent = "Verify & Sign In →";
          startOtpExpirationTimer(document.getElementById("login-otp-expiration"));
          if (loginResendBtn) {
            startCooldownTimer(loginResendBtn, "Resend Code", 60);
          }
        }
        showAlert(errMsg, "info");
      } else if (
        (errMsg.toLowerCase().includes("mfa") || errMsg.toLowerCase().includes("totp")) &&
        totpGroup
      ) {
        totpGroup.classList.remove("hidden");
        totpInput?.focus();
        btn.textContent = "Verify & Sign In →";
        showAlert("This account requires Two-Factor Authentication. Please enter your 6-digit Authenticator code above.", "warning");
      } else {
        btn.textContent = initialText || "Sign In →";
        showAlert(errMsg);
      }
      btn.disabled = false;
    }
  });
}

// Register page
const registerForm = document.getElementById("register-form");
let registerCaptchaId = "";

async function loadRegisterCaptcha() {
  const wrap = document.getElementById("reg-captcha-image-wrap");
  const input = document.getElementById("reg-captcha-input");
  if (!wrap) return;
  wrap.innerHTML = '<span class="text-muted" style="font-size:0.75rem;">Loading CAPTCHA...</span>';
  if (input) input.value = "";
  try {
    const res = await getCaptcha();
    registerCaptchaId = res.captcha_id;
    wrap.innerHTML = res.captcha_svg;
  } catch (err) {
    wrap.innerHTML = '<span style="color:var(--color-danger); font-size:0.75rem;">Failed to load. Click 🔄</span>';
  }
}

if (registerForm) {
  redirectIfAuthenticated();
  loadRegisterCaptcha();

  const otpPanel = document.getElementById("reg-otp-panel");
  const otpForm = document.getElementById("reg-otp-form");
  const resendBtn = document.getElementById("reg-resend-otp-btn");
  let registrationEmail = "";

  const regCaptchaRefresh = document.getElementById("reg-captcha-refresh-btn");
  regCaptchaRefresh?.addEventListener("click", () => {
    loadRegisterCaptcha();
  });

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

      const email = document.getElementById("reg-email").value.trim();
      const dob = dobWidget?.getValue() || null;
      const captchaVal = document.getElementById("reg-captcha-input")?.value.trim();

      const payload = {
        display_name: document.getElementById("reg-name").value.trim(),
        email,
        password: document.getElementById("reg-password").value,
        agree_terms: true,
        ...(dob ? { date_of_birth: dob } : {}),
        captcha_id: registerCaptchaId,
        captcha_code: captchaVal,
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

      const res = await register(payload);
      registrationEmail = res.email || email.toLowerCase();
      document.getElementById("reg-otp-email").textContent = registrationEmail;
      registerForm.classList.add("hidden");
      otpPanel?.classList.remove("hidden");
      document.getElementById("reg-otp")?.focus();
      showAlert(res.message || "Enter the verification code sent to your email.", "success");
      startOtpExpirationTimer(document.getElementById("reg-otp-expiration"));
      startCooldownTimer(resendBtn, "Resend Code", 60);
    } catch (err) {
      loadRegisterCaptcha();
      showAlert(err.message || "Could not create account.");
      btn.disabled = false;
    }
  });

  otpForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("reg-verify-btn");
    btn.disabled = true;
    btn.textContent = "Verifying...";
    try {
      const result = await verifyRegistration({
        email: registrationEmail,
        otp: document.getElementById("reg-otp").value.trim(),
      });
      showToast("Email verified. Your account is ready.");
      const target = result?.user?.role === "admin" ? "pages/admin.html" : "pages/dashboard.html";
      window.location.href = resolveFrontendUrl(target);
    } catch (err) {
      showAlert(err.message || "Invalid or expired verification code.");
      btn.disabled = false;
      btn.textContent = "Verify Email";
    }
  });

  resendBtn?.addEventListener("click", async () => {
    resendBtn.disabled = true;
    try {
      await resendRegistrationOtp(registrationEmail);
      showAlert("A new verification code has been sent.", "info");
      startCooldownTimer(resendBtn, "Resend Code", 60);
      startOtpExpirationTimer(document.getElementById("reg-otp-expiration"));
    } catch (err) {
      showAlert(err.message || "Could not resend verification code.");
      resendBtn.disabled = false;
    }
  });
}

// Forgot & Reset Password page
const forgotForm = document.getElementById("forgot-form");
const resetVerifyForm = document.getElementById("reset-verify-form");
const resetForm = document.getElementById("reset-form");
if (forgotForm || resetForm) {
  let resetEmail = "";
  let resetGrant = "";
  const resetResendBtn = document.getElementById("reset-resend-otp-btn");

  forgotForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("forgot-submit-btn");
    btn.disabled = true;
    btn.textContent = "Sending...";
    try {
      resetEmail = document.getElementById("forgot-email").value.trim().toLowerCase();
      const res = await forgotPassword(resetEmail);
      resetVerifyForm?.classList.remove("hidden");
      resetForm?.classList.add("hidden");
      resetGrant = "";
      showAlert(
        res?.message || "If an active account matches this email, secure recovery instructions have been sent. Please check your Inbox and Spam / Junk folder.",
        "success"
      );
      startOtpExpirationTimer(document.getElementById("reset-otp-expiration"));
      startCooldownTimer(resetResendBtn, "Resend Code", 60);
    } catch (err) {
      showAlert(err.message || "Unable to request a recovery code.");
    } finally {
      btn.disabled = false;
      btn.textContent = "Send Recovery Code";
    }
  });

  resetResendBtn?.addEventListener("click", async () => {
    resetResendBtn.disabled = true;
    try {
      await forgotPassword(resetEmail);
      showAlert("If an active account matches this email, a new recovery code has been sent.", "success");
      startOtpExpirationTimer(document.getElementById("reset-otp-expiration"));
      startCooldownTimer(resetResendBtn, "Resend Code", 60);
    } catch (err) {
      showAlert(err.message || "Could not resend recovery code.");
      resetResendBtn.disabled = false;
    }
  });

  resetVerifyForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("verify-reset-otp-btn");
    btn.disabled = true;
    btn.textContent = "Verifying...";
    try {
      const result = await verifyPasswordResetOtp({
        email: resetEmail,
        otp: document.getElementById("reset-otp").value.trim(),
      });
      resetGrant = result.reset_token;
      document.getElementById("reset-token").value = resetGrant;
      resetVerifyForm.classList.add("hidden");
      resetForm?.classList.remove("hidden");
      document.getElementById("reset-password")?.focus();
      showAlert(result.message || "Recovery code verified. Choose a new password.", "success");
    } catch (err) {
      showAlert(err.message || "Invalid or expired recovery code.");
      btn.disabled = false;
      btn.textContent = "Verify Code";
    }
  });

  resetForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("reset-submit-btn");
    btn.disabled = true;
    btn.textContent = "Updating...";
    try {
      const res = await resetPassword({
        token: resetGrant,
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
      btn.textContent = "Update Password";
    }
  });
}

