export function initPasswordToggles(root = document) {
  const buttons = root.querySelectorAll("[data-password-toggle]");
  buttons.forEach((btn) => {
    if (btn.dataset.bound === "true") return;
    btn.dataset.bound = "true";
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-password-toggle");
      const input = targetId
        ? document.getElementById(targetId)
        : btn.closest(".password-field")?.querySelector("input");
      if (!input) return;

      const isHidden = input.type === "password";
      input.type = isHidden ? "text" : "password";
      btn.setAttribute("aria-pressed", String(isHidden));
      btn.setAttribute("aria-label", isHidden ? "Hide password" : "Show password");
      btn.innerHTML = isHidden ? "🙈 Hide" : "👁 Show";
    });
  });
}

