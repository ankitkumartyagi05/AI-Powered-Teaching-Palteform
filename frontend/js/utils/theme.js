import { resolveFrontendUrl } from "./paths.js";

const THEME_KEY = "vidyora_theme";

export function getTheme() {
  return "light";
}

export function applyTheme() {
  document.documentElement.setAttribute("data-theme", "light");
  try {
    window.localStorage.setItem(THEME_KEY, "light");
  } catch {}

  document.querySelectorAll("[data-brand-logo]").forEach((img) => {
    img.src = resolveFrontendUrl("assets/logo.svg");
  });

  // Remove any legacy theme toggle buttons
  document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
    btn.remove();
  });

  window.dispatchEvent(new CustomEvent("vidyora:themechange", { detail: { theme: "light" } }));
  return "light";
}

export function toggleTheme() {
  return applyTheme();
}

export function initTheme() {
  return applyTheme();
}
