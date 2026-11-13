import { resolveFrontendUrl } from "./paths.js";

const THEME_KEY = "vidyora_theme";

export function getTheme() {
  const saved = window.localStorage.getItem(THEME_KEY);
  if (saved === "dark" || saved === "light") return saved;
  return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
    ? "dark"
    : "light";
}

export function applyTheme(theme) {
  const next = theme === "dark" ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", next);
  window.localStorage.setItem(THEME_KEY, next);

  document.querySelectorAll("[data-brand-logo]").forEach((img) => {
    img.src = resolveFrontendUrl(next === "dark" ? "assets/logo-dark.svg" : "assets/logo.svg");
  });

  document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
    btn.textContent = next === "dark" ? "☀️" : "🌙";
    btn.setAttribute("aria-label", next === "dark" ? "Switch to light mode" : "Switch to dark mode");
    btn.title = next === "dark" ? "Light mode" : "Dark mode";
  });

  window.dispatchEvent(new CustomEvent("vidyora:themechange", { detail: { theme: next } }));
  return next;
}

export function toggleTheme() {
  return applyTheme(getTheme() === "dark" ? "light" : "dark");
}

export function initTheme() {
  return applyTheme(getTheme());
}

