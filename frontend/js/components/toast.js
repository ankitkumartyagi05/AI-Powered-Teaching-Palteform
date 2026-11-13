let container = null;

function ensureContainer() {
  if (container && document.body.contains(container)) return container;
  container = document.createElement("div");
  container.id = "pz-toast-container";
  container.className = "toast-container";
  document.body.appendChild(container);
  return container;
}

export function showToast(message, type = "info", durationMs = 4000) {
  const root = ensureContainer();
  const item = document.createElement("div");
  item.className = `toast ${type}`;
  item.textContent = String(message || "");
  root.appendChild(item);

  window.setTimeout(() => {
    item.remove();
  }, durationMs);
}

