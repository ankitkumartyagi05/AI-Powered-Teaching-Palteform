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
  if (!el) return;
  el.className = `alert alert-${type}`;
  el.textContent = msg;
  el.classList.remove("hidden");
}

function setButtonLoading(button, isLoading, label) {
  if (!button) return;
  button.disabled = isLoading;
  button.classList.toggle("is-loading", isLoading);
  button.setAttribute("aria-busy", String(isLoading));
  if (label) button.textContent = label;
}

function showSuccessCard({ title, videoId, count, isPlaylist = false }) {
  const card = document.getElementById("import-success-card");
  if (!card) return;
  const titleEl = document.getElementById("success-card-title");
  const descEl = document.getElementById("success-card-desc");
  const wsBtn = document.getElementById("btn-success-workspace");
  const dashBtn = document.getElementById("btn-success-dashboard");
  const lecBtn = document.getElementById("btn-success-lectures");

  if (dashBtn) dashBtn.href = resolveFrontendUrl("pages/dashboard.html");
  if (lecBtn) lecBtn.href = resolveFrontendUrl("pages/videos.html");

  if (isPlaylist) {
    if (titleEl) titleEl.textContent = `🎉 Playlist Imported: ${title || "Course Playlist"}`;
    if (descEl) {
      descEl.textContent = `${count || "All"} lectures have been imported and processing has started. Topics and focus sessions will appear as each lecture finishes.`;
    }
  } else {
    if (titleEl) titleEl.textContent = `🎉 Lecture Ready: ${title || "Lecture"}`;
    if (descEl) {
      descEl.textContent = `All AI topics, transcripts, 30-minute focus sessions, diagrams, and notes are generated and ready for your session.`;
    }
  }

  if (wsBtn) {
    if (videoId) {
      wsBtn.href = resolveFrontendUrl(`pages/workspace.html?video_id=${encodeURIComponent(videoId)}`);
      wsBtn.classList.remove("hidden");
    } else {
      wsBtn.classList.add("hidden");
    }
  }

  card.classList.remove("hidden");
  card.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

async function pollJob(jobId, videoId, videoTitle) {
  const box = document.getElementById("job-progress-box");
  const stageEl = document.getElementById("job-stage-label");
  const pctEl = document.getElementById("job-percent-label");
  const fillEl = document.getElementById("job-progress-fill");
  if (box) box.classList.remove("hidden");

  for (let i = 0; i < 60; i += 1) {
    try {
      const job = await getJob(jobId);
      const pct = job.progress_percent ?? 0;
      if (stageEl) stageEl.textContent = `${job.stage || job.status}...`;
      if (pctEl) pctEl.textContent = `${pct}%`;
      if (fillEl) fillEl.style.width = `${pct}%`;

      if (job.status === "succeeded" || job.status === "completed" || job.status === "ready") {
        if (fillEl) fillEl.style.width = "100%";
        if (pctEl) pctEl.textContent = "100%";
        if (stageEl) stageEl.textContent = "Ready!";
        showToast("Lecture ready! Click Go to Dashboard or Start Learning.");
        showSuccessCard({ title: videoTitle, videoId, isPlaylist: false });
        return;
      }
      if (job.status === "failed") {
        showAlert(`Processing failed: ${job.error_code || "unknown error"}`, "danger");
        return;
      }
    } catch (err) {
      if (err.status === 404) {
        showAlert("The source is unavailable, so its lecture and study data were deleted.", "warning");
        return;
      }
    }
    await new Promise((r) => setTimeout(r, 1200));
  }
  showAlert("Processing is taking longer than expected. Check My Lectures or Dashboard shortly.", "warning");
}

async function init() {
  const user = await requireAuth();
  if (!user) return;
  mountAppShell({ activeNav: "add-video", pageTitle: "Add Lecture" });

  document.getElementById("yt-single-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("yt-single-btn");
    setButtonLoading(btn, true, "Importing...");
    try {
      const urlInput = document.getElementById("yt-url");
      const url = urlInput.value.trim();
      const res = await addYoutubeVideo(url);
      showAlert(res.message || "YouTube lecture queued.", "success");
      const vId = res.video?.id;
      const vTitle = res.video?.title || "YouTube Lecture";
      if (res.job_id && vId) {
        await pollJob(res.job_id, vId, vTitle);
      } else if (vId) {
        showSuccessCard({ title: vTitle, videoId: vId, isPlaylist: false });
        showToast("Lecture imported successfully!");
      }
    } catch (err) {
      showAlert(err.message || "Failed to import YouTube video.", "danger");
    } finally {
      setButtonLoading(btn, false, "Import & Process");
    }
  });

  document.getElementById("yt-playlist-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("yt-pl-btn");
    setButtonLoading(btn, true, "Importing Playlist...");
    try {
      const maxRaw = document.getElementById("yt-pl-max").value.trim();
      const res = await addYoutubePlaylist({
        url: document.getElementById("yt-pl-url").value.trim(),
        max_videos: maxRaw ? Number(maxRaw) : null,
        course_prefix: document.getElementById("yt-pl-prefix").value.trim() || null,
      });
      showAlert(res.message || `Imported ${res.imported_count} playlist videos.`, "success");
      showToast(`Imported ${res.imported_count} videos.`);
      const firstId = res.items?.[0]?.id;
      showSuccessCard({
        title: res.playlist_title || "YouTube Course Playlist",
        videoId: firstId,
        count: res.imported_count,
        isPlaylist: true,
      });
    } catch (err) {
      showAlert(err.message || "Failed to import playlist.", "danger");
    } finally {
      setButtonLoading(btn, false, "Import Playlist");
    }
  });

  document.getElementById("upload-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = document.getElementById("upload-file").files?.[0];
    if (!file) return;
    const btn = document.getElementById("upload-btn");
    setButtonLoading(btn, true, "Uploading...");
    try {
      const initRes = await initiateUpload({
        filename: file.name,
        content_type: file.type || "video/mp4",
        size_bytes: file.size,
        temporary_storage_consent: document.getElementById("upload-consent").checked,
      });
      setButtonLoading(btn, true, "Processing...");
      await uploadDirectFile(initRes.object_key, file);
      const job = await completeUpload(initRes.video_id, initRes.object_key);
      showAlert("Upload complete! Processing started.", "success");
      await pollJob(job.id, initRes.video_id, file.name);
    } catch (err) {
      showAlert(err.message || "Upload failed.", "danger");
    } finally {
      setButtonLoading(btn, false, "Upload & Process");
    }
  });
}

init();
