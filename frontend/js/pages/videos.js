import { requireAuth } from "../auth/guards.js";
import { mountAppShell } from "../components/sidebar.js";
import { listVideos, deleteVideo } from "../api/videos.js";
import { escapeHtml } from "../utils/sanitizer.js";
import { formatDuration, formatDate } from "../utils/formatting.js";
import { resolveFrontendUrl } from "../utils/paths.js";
import { showToast } from "../components/toast.js";
import { confirmDialog } from "../components/confirm-dialog.js";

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
      <p class="text-muted" style="font-size:0.8rem; margin-bottom:0.5rem;">Added ${formatDate(v.created_at)} • ${escapeHtml(v.source_type)}</p>
      ${v.total_topics ? `
        <div style="margin:0.5rem 0 0.85rem 0;">
          <div style="display:flex; justify-content:space-between; font-size:0.75rem; margin-bottom:0.25rem;">
            <span class="text-secondary">Topics Progress</span>
            <span style="font-weight:600;">${v.completed_topics}/${v.total_topics} (${Math.round(v.progress_percent || 0)}%)</span>
          </div>
          <div class="progress-track" style="height:6px;">
            <div class="progress-fill" style="width:${Math.round(v.progress_percent || 0)}%;"></div>
          </div>
        </div>
      ` : ""}
      <div style="display:flex; gap:0.5rem; margin-top:0.5rem;">
        <a class="btn btn-primary btn-sm" style="flex:1;" href="${resolveFrontendUrl(`pages/workspace.html?video_id=${encodeURIComponent(v.id)}`)}">Study</a>
        <button type="button" class="btn btn-danger btn-sm" data-delete-video="${escapeHtml(v.id)}">Delete</button>
      </div>
    </article>`
    )
    .join("");

  grid.querySelectorAll("[data-delete-video]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.getAttribute("data-delete-video");
      const confirmed = await confirmDialog({
        title: "Delete this lecture?",
        message: "The lecture and its generated study assets will be permanently deleted.",
        confirmLabel: "Delete lecture",
        danger: true,
      });
      if (!confirmed) return;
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

const CACHE_KEY = "pz_cached_videos";

async function init() {
  const user = await requireAuth();
  if (!user) return;
  mountAppShell({ activeNav: "videos", pageTitle: "My Lectures" });

  // Instant render from session cache if available (0ms stall)
  try {
    const cached = window.sessionStorage.getItem(CACHE_KEY);
    if (cached) {
      allVideos = JSON.parse(cached);
      renderVideos();
    }
  } catch {}

  try {
    const res = await listVideos(100, 0);
    allVideos = res?.items || [];
    try {
      window.sessionStorage.setItem(CACHE_KEY, JSON.stringify(allVideos));
    } catch {}
    renderVideos(document.getElementById("video-search")?.value || "");
  } catch (err) {
    if (!allVideos.length) {
      document.getElementById("videos-grid").innerHTML =
        `<div class="alert alert-danger">${escapeHtml(err.message || "Failed to load lectures.")}</div>`;
    }
  }

  document.getElementById("video-search")?.addEventListener("input", (e) => {
    renderVideos(e.target.value);
  });
}

init();

