import { requireAuth } from "../auth/guards.js";
import { mountAppShell } from "../components/sidebar.js";
import { listVideos, deleteVideo } from "../api/videos.js";
import { escapeHtml } from "../utils/sanitizer.js";
import { formatDuration, formatDate } from "../utils/formatting.js";
import { resolveFrontendUrl } from "../utils/paths.js";
import { showToast } from "../components/toast.js";

let allVideos = [];

function renderVideos(filter = "") {
  const grid = document.getElementById("videos-grid");
  const q = filter.trim().toLowerCase();
  const items = q
    ? allVideos.filter((v) => String(v.title || "").toLowerCase().includes(q))
    : allVideos;

  if (!items.length) {
    grid.innerHTML = `
      <div class="card" style="grid-column:1/-1; text-align:center; padding:2rem;">
        <p class="text-secondary">No lectures match your search.</p>
        <a class="btn btn-primary btn-sm" href="${resolveFrontendUrl("pages/add-video.html")}">Add a Lecture</a>
      </div>`;
    return;
  }

  grid.innerHTML = items
    .map(
      (v) => `
    <article class="card">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.5rem;">
        <span class="badge ${v.processing_status === "ready" ? "badge-success" : v.processing_status === "failed" ? "badge-danger" : "badge-warning"}">
          ${escapeHtml(v.processing_status)}
        </span>
        <span class="text-muted" style="font-size:0.78rem;">${formatDuration(v.duration_seconds)}</span>
      </div>
      <h3 style="font-size:1.05rem;">${escapeHtml(v.title)}</h3>
      <p class="text-muted" style="font-size:0.8rem;">Added ${formatDate(v.created_at)} • ${escapeHtml(v.source_type)}</p>
      <div style="display:flex; gap:0.5rem; margin-top:0.85rem;">
        <a class="btn btn-primary btn-sm" style="flex:1;" href="${resolveFrontendUrl(`pages/workspace.html?video_id=${encodeURIComponent(v.id)}`)}">Study</a>
        <button type="button" class="btn btn-danger btn-sm" data-delete-video="${escapeHtml(v.id)}">Delete</button>
      </div>
    </article>`
    )
    .join("");

  grid.querySelectorAll("[data-delete-video]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.getAttribute("data-delete-video");
      if (!window.confirm("Delete this lecture and its generated study assets?")) return;
      try {
        await deleteVideo(id);
        allVideos = allVideos.filter((x) => x.id !== id);
        renderVideos(document.getElementById("video-search").value);
        showToast("Lecture deleted.");
      } catch (err) {
        showToast(err.message || "Failed to delete lecture.", "error");
      }
    });
  });
}

async function init() {
  const user = await requireAuth();
  if (!user) return;
  mountAppShell({ activeNav: "videos", pageTitle: "My Lectures" });

  try {
    const res = await listVideos(100, 0);
    allVideos = res?.items || [];
    renderVideos();
  } catch (err) {
    document.getElementById("videos-grid").innerHTML =
      `<div class="alert alert-danger">${escapeHtml(err.message || "Failed to load lectures.")}</div>`;
  }

  document.getElementById("video-search")?.addEventListener("input", (e) => {
    renderVideos(e.target.value);
  });
}

init();

