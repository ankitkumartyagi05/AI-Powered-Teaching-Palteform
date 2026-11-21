import { apiGet, apiPost, apiPut, apiDelete } from "./client.js";
import { getRefreshToken, setSession, clearSession, setUserProfile } from "../auth/session.js";

export async function getCaptcha() {
  return await apiGet("/auth/captcha");
}

export async function register(payload) {
  const data = await apiPost("/auth/register", payload);
  // If the account starts already verified (e.g. dev mode), establish session
  if (data?.user?.is_verified && data?.access_token) {
    setSession(data);
  }
  return data;
}

export async function verifyRegistration(payload) {
  const data = await apiPost("/auth/register/verify-otp", payload);
  if (data?.access_token) {
    setSession(data);
  }
  return data;
}

export async function resendRegistrationOtp(email) {
  return await apiPost("/auth/register/resend-otp", { email });
}

export async function login(payload) {
  const data = await apiPost("/auth/login", payload);
  setSession(data);
  return data;
}

export async function forgotPassword(email) {
  return apiPost("/auth/forgot-password", { email });
}

export async function verifyPasswordResetOtp(payload) {
  return apiPost("/auth/forgot-password/verify-otp", payload);
}

export async function resetPassword(payload) {
  return apiPost("/auth/reset-password", payload);
}

export async function logout() {
  const refreshToken = getRefreshToken();
  try {
    if (refreshToken) {
      await apiPost("/auth/logout", { refresh_token: refreshToken });
    }
  } finally {
    clearSession();
  }
}

export async function getMe() {
  const user = await apiGet("/auth/me");
  setUserProfile(user);
  return user;
}

export async function updateProfile(payload) {
  const user = await apiPut("/auth/profile", payload);
  setUserProfile(user);
  return user;
}

export async function updatePassword(payload) {
  return apiPut("/auth/password", payload);
}

export async function uploadProfilePhoto(file) {
  const form = new FormData();
  form.append("file", file);
  const user = await apiPost("/auth/profile/photo", form);
  setUserProfile(user);
  return user;
}

export async function deleteProfilePhoto() {
  const user = await apiDelete("/auth/profile/photo");
  setUserProfile(user);
  return user;
}

export async function clearMyData(includeProfile = false) {
  const res = await apiDelete(`/auth/data?include_profile=${Boolean(includeProfile)}`);
  if (res?.user) setUserProfile(res.user);
  return res;
}

export async function deleteMyAccount(password) {
  const res = await apiDelete("/auth/account", { password });
  clearSession();
  return res;
}

