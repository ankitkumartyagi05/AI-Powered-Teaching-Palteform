import { requireAuth } from "../auth/guards.js";
import { mountAppShell } from "../components/sidebar.js";
import {
  addYoutubeVideo,
  addYoutubePlaylist,
  initiateUpload,
  uploadDirectFile,
  completeUpload,
} from "../api/videos.js";
import { getJob } from "../api/jobs.js";
import { resolveFrontendUrl } from "../utils/paths.js";
import { showToast } from "../components/toast.js";

function showAlert(msg, type = "info") {
  const el = document.getElementById("add-video-alert");
  el.className = `alert alert-${type}`;
  el.textContent = msg;
  el.classList.remove("hidden");
}

async function pollJob(jobId, videoId) {
  const box = document.getElementById("job-progress-box");
  const stageEl = document.getElementById("job-stage-label");
  const pctEl = document.getElementById("job-percent-label");
  const fillEl = document.getElementById("job-progress-fill");
  box.classList.remove("hidden");

  for (let i = 0; i < 60; i += 1) {
    try {
      const job = await getJob(jobId);
      const pct = job.progress_percent ?? 0;
      stageEl.textContent = `${job.stage || job.status}...`;
      pctEl.textContent = `${pct}%`;
      fillEl.style.width = `${pct}%`;

      if (job.status === "completed" || job.status === "ready") {
        showToast("Lecture is ready!");
        window.location.href = resolveFrontendUrl(`pages/workspace.html?video_id=${encodeURIComponent(videoId)}`);
        return;
      }
      if (job.status === "failed") {
        showAlert(`Processing failed: ${job.error_code || "unknown error"}`, "danger");
        return;
      }
    } catch {
      // Keep polling briefly
    }
    await new Promise((r) => setTimeout(r, 1500));
  }
  showAlert("Processing is taking longer than expected. Check My Lectures shortly.", "warning");
}

async function init() {
  const user = await requireAuth();
  if (!user) return;
  mountAppShell({ activeNav: "add-video", pageTitle: "Add Lecture" });

  document.getElementById("yt-single-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("yt-single-btn");
    btn.disabled = true;
    try {
      const res = await addYoutubeVideo(document.getElementById("yt-url").value.trim());
      showAlert(res.message || "YouTube lecture queued.", "success");
      if (res.job_id && res.video?.id) {
        await pollJob(res.job_id, res.video.id);
      } else if (res.video?.id) {
        window.location.href = resolveFrontendUrl(`pages/workspace.html?video_id=${encodeURIComponent(res.video.id)}`);
      }
    } catch (err) {
      showAlert(err.message || "Failed to import YouTube video.", "danger");
      btn.disabled = false;
    }
  });

  document.getElementById("yt-playlist-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("yt-pl-btn");
    btn.disabled = true;
    try {
      const maxRaw = document.getElementById("yt-pl-max").value.trim();
      const res = await addYoutubePlaylist({
        url: document.getElementById("yt-pl-url").value.trim(),
        max_videos: maxRaw ? Number(maxRaw) : null,
        course_prefix: document.getElementById("yt-pl-prefix").value.trim() || null,
      });
      showAlert(res.message || `Imported ${res.imported_count} playlist videos.`, "success");
      showToast(`Imported ${res.imported_count} videos.`);
    } catch (err) {
      showAlert(err.message || "Failed to import playlist.", "danger");
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById("upload-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = document.getElementById("upload-file").files?.[0];
    if (!file) return;
    const btn = document.getElementById("upload-btn");
    btn.disabled = true;
    try {
      const initRes = await initiateUpload({
        filename: file.name,
        content_type: file.type || "video/mp4",
        size_bytes: file.size,
        temporary_storage_consent: document.getElementById("upload-consent").checked,
      });
      await uploadDirectFile(initRes.object_key, file);
      const job = await completeUpload(initRes.video_id, initRes.object_key);
      showAlert("Upload complete! Processing started.", "success");
      await pollJob(job.id, initRes.video_id);
    } catch (err) {
      showAlert(err.message || "Upload failed.", "danger");
      btn.disabled = false;
    }
  });
}

init();

