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
  buttonEl.disabled = true;
  let remaining = seconds;
  buttonEl.textContent = `Resend in ${remaining}s`;
  const interval = setInterval(() => {
    remaining -= 1;
    if (remaining <= 0) {
      clearInterval(interval);
      buttonEl.disabled = false;
      buttonEl.textContent = label;
    } else {
      buttonEl.textContent = `Resend in ${remaining}s`;
    }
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
const registerOtpSection = document.getElementById("register-otp-section");
const registerOtpForm = document.getElementById("register-otp-form");
let pendingRegistrationEmail = "";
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
      pendingRegistrationEmail = email;

      // If account is already verified (e.g. dev environment), redirect immediately
      if (res?.user?.is_verified) {
        showToast("Welcome to PathZeo Learning!");
        window.location.href = resolveFrontendUrl("pages/dashboard.html");
        return;
      }

      // Step 3-5: Display OTP verification screen
      registerForm.classList.add("hidden");
      if (registerOtpSection) {
        registerOtpSection.classList.remove("hidden");
        const emailLabel = document.getElementById("reg-otp-email-label");
        if (emailLabel) emailLabel.textContent = email;
        const otpInput = document.getElementById("reg-otp-input");
        otpInput?.focus();
        const resendBtn = document.getElementById("reg-otp-resend-btn");
        startCooldownTimer(resendBtn, "Resend Code", 60);
      }
      showAlert("A 6-digit verification code has been dispatched to your email. Enter it below to activate your account.", "info");
    } catch (err) {
      loadRegisterCaptcha();
      showAlert(err.message || "Could not create account.");
      btn.disabled = false;
    }
  });

  // OTP Verification Form Submission
  if (registerOtpForm) {
    registerOtpForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = document.getElementById("reg-otp-submit-btn");
      const otpInput = document.getElementById("reg-otp-input");
      const otp = otpInput?.value.trim();

      if (!otp || otp.length < 6) {
        showAlert("Please enter the full 6-digit verification code.");
        return;
      }

      btn.disabled = true;
      alertEl?.classList.add("hidden");
      try {
        await verifyRegistration({ email: pendingRegistrationEmail, otp });
        showToast("Account activated successfully! Welcome to PathZeo Learning.");
        window.location.href = resolveFrontendUrl("pages/dashboard.html");
      } catch (err) {
        showAlert(err.message || "Invalid or expired verification code.");
        btn.disabled = false;
      }
    });

    const resendBtn = document.getElementById("reg-otp-resend-btn");
    resendBtn?.addEventListener("click", async () => {
      if (!pendingRegistrationEmail) return;
      try {
        await resendRegistrationOtp(pendingRegistrationEmail);
        showAlert("A fresh 6-digit verification code has been sent to your email.", "info");
        startCooldownTimer(resendBtn, "Resend Code", 60);
      } catch (err) {
        showAlert(err.message || "Could not resend verification code.");
      }
    });

    const backBtn = document.getElementById("reg-otp-back-btn");
    backBtn?.addEventListener("click", () => {
      registerOtpSection?.classList.add("hidden");
      registerForm?.classList.remove("hidden");
      loadRegisterCaptcha();
      document.getElementById("reg-submit-btn").disabled = false;
      alertEl?.classList.add("hidden");
    });
  }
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

