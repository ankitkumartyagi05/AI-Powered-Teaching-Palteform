import { resolveFrontendUrl } from "../utils/paths.js";
import { escapeHtml } from "../utils/sanitizer.js";

const CONSENT_KEY = "pz_cookie_consent_v2026_1";

export function getStoredConsent() {
  try {
    const raw = localStorage.getItem(CONSENT_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function saveConsent(preferences) {
  const record = {
    necessary: true,
    analytics: Boolean(preferences.analytics),
    policy_version: "2026.1",
    timestamp: new Date().toISOString(),
  };
  try {
    localStorage.setItem(CONSENT_KEY, JSON.stringify(record));
  } catch {}

  // Sync to backend privacy consent API if network allows
  fetch("/api/v1/privacy/consent", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      consent_type: "analytics_cookies",
      policy_version: "2026.1",
      is_given: record.analytics,
    }),
  }).catch(() => {});

  return record;
}

export function initCookieBanner() {
  if (document.getElementById("pz-cookie-banner")) return;
  const current = getStoredConsent();
  if (current) return; // Already answered

  const banner = document.createElement("div");
  banner.id = "pz-cookie-banner";
  banner.style.cssText = `
    position: fixed;
    bottom: 20px;
    left: 20px;
    right: 20px;
    max-width: 580px;
    margin: 0 auto;
    background: #1e293b;
    border: 1px solid #38bdf8;
    border-radius: 12px;
    box-shadow: 0 10px 30px rgba(0,0,0,0.6);
    padding: 20px;
    z-index: 99999;
    color: #f8fafc;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 14px;
    line-height: 1.5;
  `;

  banner.innerHTML = `
    <div style="display:flex; justify-content:space-between; align-items:flex-start; margin-bottom:10px;">
      <strong style="color:#38bdf8; font-size:15px;">Privacy &amp; Cookie Preferences (DPDP Act, 2023)</strong>
    </div>
    <p style="margin:0 0 14px; color:#cbd5e1; font-size:13px;">
      PathZeo Learning uses strictly necessary cookies to ensure secure login and session integrity. With your permission, we also use non-essential performance cookies to improve lecture study tools. We never sell your personal data or track minors for advertising.
    </p>
    <div style="display:flex; gap:10px; justify-content:flex-end; flex-wrap:wrap;">
      <a href="${resolveFrontendUrl("pages/privacy.html")}" style="color:#94a3b8; font-size:12px; text-decoration:underline; align-self:center; margin-right:auto;">Privacy Policy</a>
      <button id="pz-cookie-reject" style="background:#334155; color:#f8fafc; border:none; padding:8px 16px; border-radius:6px; cursor:pointer; font-weight:600; font-size:13px;">Necessary Only</button>
      <button id="pz-cookie-accept" style="background:#0284c7; color:#ffffff; border:none; padding:8px 18px; border-radius:6px; cursor:pointer; font-weight:600; font-size:13px;">Accept All</button>
    </div>
  `;

  document.body.appendChild(banner);

  document.getElementById("pz-cookie-reject")?.addEventListener("click", () => {
    saveConsent({ analytics: false });
    banner.remove();
  });

  document.getElementById("pz-cookie-accept")?.addEventListener("click", () => {
    saveConsent({ analytics: true });
    banner.remove();
  });
}

