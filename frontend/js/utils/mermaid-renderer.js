import { escapeHtml } from "./sanitizer.js";

let mermaidPromise = null;

async function loadMermaid() {
  if (window.mermaid) return window.mermaid;
  if (!mermaidPromise) {
    mermaidPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js";
      script.async = true;
      script.onload = () => {
        if (window.mermaid) {
          window.mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: "neutral" });
          resolve(window.mermaid);
        } else {
          reject(new Error("Mermaid unavailable"));
        }
      };
      script.onerror = () => reject(new Error("Failed to load Mermaid"));
      document.head.appendChild(script);
    });
  }
  return mermaidPromise;
}

export async function renderMermaidDiagram(container, code) {
  if (!container) return;
  const source = String(code || "").trim();
  if (!source) {
    container.innerHTML = `<p class="text-muted">No diagram source available.</p>`;
    return;
  }
  try {
    const mermaid = await loadMermaid();
    const id = `pz-mmd-${Date.now()}-${Math.floor(Math.random() * 10000)}`;
    const { svg } = await mermaid.render(id, source);
    container.innerHTML = `<div class="mermaid-box">${svg}</div>`;
  } catch {
    container.innerHTML = `<div class="mermaid-box"><pre>${escapeHtml(source)}</pre></div>`;
  }
}

