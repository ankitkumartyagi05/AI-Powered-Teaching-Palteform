import { requireAuth } from "../auth/guards.js";
import { mountAppShell } from "../components/sidebar.js";
import {
  addYoutubeVideo,
  addYoutubePlaylist,
  initiateUpload,
  uploadDirectFile,
  completeUpload,
} from "../api/videos.js";
import { resolveFrontendUrl } from "../utils/paths.js";
import { youtubeIdFromUrl, youtubePlaylistIdFromUrl } from "../utils/formatting.js";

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

function openLectureWorkspace(videoId) {
  if (!videoId) throw new Error("The server did not return a saved lecture.");
  window.location.assign(
    resolveFrontendUrl(`pages/workspace.html?video_id=${encodeURIComponent(videoId)}&imported=1`),
  );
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
      if (!youtubeIdFromUrl(url)) {
        throw new Error("Please enter a valid YouTube single-video URL.");
      }
      const res = await addYoutubeVideo(url);
      const vId = res.video?.id;
      openLectureWorkspace(vId);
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
      const playlistUrl = document.getElementById("yt-pl-url").value.trim();
      if (!youtubePlaylistIdFromUrl(playlistUrl)) {
        throw new Error("Please enter a valid YouTube playlist URL.");
      }
      const res = await addYoutubePlaylist({
        url: playlistUrl,
        max_videos: maxRaw ? Number(maxRaw) : null,
        course_prefix: document.getElementById("yt-pl-prefix").value.trim() || null,
      });
      const firstId = res.items?.[0]?.id;
      openLectureWorkspace(firstId);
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
    const allowedMimeTypes = new Set(["video/mp4", "video/webm", "video/quicktime", "video/x-matroska"]);
    const allowedExtension = /\.(mp4|webm|mov|mkv)$/i.test(file.name);
    if (!allowedExtension || (file.type && !allowedMimeTypes.has(file.type))) {
      showAlert("Please select a valid MP4, WebM, MOV, or MKV video.", "danger");
      return;
    }
    if (file.size <= 0) {
      showAlert("The selected file is empty.", "danger");
      return;
    }
    if (file.size > 524288000) {
      showAlert("File exceeds the 500 MB upload limit.", "danger");
      return;
    }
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
      await uploadDirectFile(initRes.object_key, file, (progress) => {
        const pctEl = document.getElementById("job-percent-label");
        const fillEl = document.getElementById("job-progress-fill");
        const stageEl = document.getElementById("job-stage-label");
        if (pctEl) pctEl.textContent = `${progress}%`;
        if (fillEl) fillEl.style.width = `${progress}%`;
        if (stageEl) stageEl.textContent = "Uploading...";
      });
      const job = await completeUpload(initRes.video_id, initRes.object_key);
      if (!job?.video_id || job.video_id !== initRes.video_id) {
        throw new Error("The upload was not saved for processing.");
      }
      openLectureWorkspace(initRes.video_id);
    } catch (err) {
      showAlert(err.message || "Upload failed.", "danger");
    } finally {
      setButtonLoading(btn, false, "Upload & Process");
    }
  });
}

init();
