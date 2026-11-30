import { requireAuth } from "../auth/guards.js";
import { mountAppShell, setFocusLockNav } from "../components/sidebar.js";
import { LecturePlayer } from "../components/player.js";
import {
  getVideo,
  processVideo,
  getTopics,
  getTranscript,
  getSegments,
  getTopicSelection,
  saveTopicSelection,
  lockSegmentHour,
  updateVideoPosition,
} from "../api/videos.js";
import {
  updateTopicProgress,
  generateTopicExplanation,
  generateTopicDiagram,
  getTopicScratchpad,
  saveTopicScratchpad,
} from "../api/topics.js";
import { generateTopicNotes, getTopicAssets } from "../api/study.js";
import { generateExam } from "../api/exams.js";
import { escapeHtml, renderSafeMarkdown } from "../utils/sanitizer.js";
import { formatTimestamp } from "../utils/formatting.js";
import { renderMermaidDiagram } from "../utils/mermaid-renderer.js";
import { resolveFrontendUrl } from "../utils/paths.js";
import { showToast } from "../components/toast.js";

const params = new URLSearchParams(window.location.search);
const videoId = params.get("video_id");

const SLOT_TARGET_SECONDS = 1800; // 30 minutes of content

let player = null;
let currentVideo = null;
let topics = [];
let selectedTopicId = null;
let selectedTopicIds = [];
let topicSearchTerm = "";
let segmentsData = null;
let lockedHour = null;
let lastSavedPos = 0;
let currentUserId = null;
let transcriptSegments = [];
let selectionVersion = 0;
let lastObservedTime = null;
let processingPollTimer = null;
let processingPollInFlight = false;
const progressSyncRemainders = new Map();
const scratchpadContent = new Map();
const scratchpadTimers = new Map();
const scratchpadSaves = new Map();

function setButtonLoading(button, isLoading, label) {
  if (!button) return;
  button.disabled = isLoading;
  button.classList.toggle("is-loading", isLoading);
  button.setAttribute("aria-busy", String(isLoading));
  if (label) button.textContent = label;
}

// 30-Minute Study Slot tracking state
let activeSlot = {
  hour: 1,
  startSeconds: 0,
  targetDuration: SLOT_TARGET_SECONDS,
  isCustom: false,
  isCompleted: false,
  watchedSeconds: 0,
};

function formatMMSS(seconds) {
  const total = Math.max(0, Math.floor(seconds || 0));
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function rootStudyTopics() {
  return topics.filter((topic) => !topic.parent_topic_id);
}

function updateLectureProgressBar() {
  const progressTopics = rootStudyTopics();
  const total = progressTopics.length;
  const fill = document.getElementById("lecture-progress-fill");
  const label = document.getElementById("lecture-progress-label");
  if (!total) {
    if (fill) fill.style.width = "0%";
    if (label) label.textContent = "0 of 0 topics completed (0%)";
    return;
  }
  const completed = progressTopics.filter((t) => Number(t.completion_percent || 0) >= 99.9).length;
  const pct = Math.round((completed / total) * 100);
  if (fill) fill.style.width = `${pct}%`;
  if (label) {
    label.textContent = `${completed} of ${total} topics completed (${pct}%)`;
  }
}

function updateSlotUI(currentVideoTime = 0) {
  const timerDisplay = document.getElementById("slot-timer-display");
  const pctDisplay = document.getElementById("slot-percent-display");
  const fill = document.getElementById("slot-progress-fill");
  const badge = document.getElementById("slot-status-badge");
  const speedEstimate = document.getElementById("slot-speed-estimate");
  const topicsStatus = document.getElementById("slot-topics-status");
  const targetLabel = document.getElementById("slot-target-label");
  const subtext = document.getElementById("slot-subtext");

  const startS = activeSlot.startSeconds || 0;
  const target = activeSlot.targetDuration || SLOT_TARGET_SECONDS;
  const contentWatched = Math.max(0, Math.min(target, activeSlot.watchedSeconds || 0));
  const pct = Math.min(100, Math.round((contentWatched / target) * 100));

  if (timerDisplay) {
    timerDisplay.innerHTML = `${formatMMSS(contentWatched)} <span style="font-size:1rem; font-weight:500; color:var(--text-muted);">/ ${formatMMSS(target)}</span>`;
  }
  if (targetLabel) targetLabel.textContent = formatMMSS(target);
  if (subtext) subtext.textContent = "Study session progress comes from actual playback; complete every topic to unlock the next session.";
  if (pctDisplay) {
    pctDisplay.textContent = `${pct}% Watched`;
  }
  if (fill) {
    fill.style.width = `${pct}%`;
  }

  const speed = player?.getPlaybackRate() || 1.0;
  if (speedEstimate) {
    const remSecs = Math.max(0, target - contentWatched);
    const remRealMins = Math.ceil((remSecs / speed) / 60);
    speedEstimate.textContent = `${speed}x Speed (~${remRealMins}m real time)`;
  }

  // Count topics inside this 30-min slot
  const slotEnd = startS + target;
  const slotTopics = rootStudyTopics().filter(
    (top) => Number(top.start_seconds || 0) < slotEnd && Number(top.end_seconds || 0) > startS
  );
  const doneTopics = slotTopics.filter((top) => Number(top.completion_percent || 0) >= 99.9);
  if (topicsStatus) {
    topicsStatus.textContent = `${doneTopics.length} of ${slotTopics.length} topics completed`;
  }

  if (activeSlot.isCompleted || (activeSlot.isCustom && pct >= 100)) {
    if (badge) {
      badge.className = "badge badge-success";
      badge.textContent = "✓ Completed";
    }
  } else {
    if (badge) {
      badge.className = "badge badge-warning";
      badge.textContent = "In Progress";
    }
  }
}

function syncActiveSlotToSession(hour, seg) {
  activeSlot.hour = hour || 1;
  activeSlot.startSeconds = seg ? Number(seg.start_seconds || 0) : ((hour - 1) * SLOT_TARGET_SECONDS);
  const sessionEnd = seg ? Number(seg.end_seconds || 0) : activeSlot.startSeconds + SLOT_TARGET_SECONDS;
  activeSlot.targetDuration = Math.min(SLOT_TARGET_SECONDS, Math.max(1, sessionEnd - activeSlot.startSeconds));
  activeSlot.isCustom = false;
  activeSlot.isCompleted = Boolean(seg?.is_completed);
  const slotEnd = activeSlot.startSeconds + SLOT_TARGET_SECONDS;
  const slotTopics = rootStudyTopics().filter(
    (topic) => Number(topic.start_seconds || 0) < slotEnd && Number(topic.end_seconds || 0) > activeSlot.startSeconds
  );
  activeSlot.watchedSeconds = Math.min(
    activeSlot.targetDuration,
    slotTopics.reduce((total, topic) => total + Math.max(0, Number(topic.watched_seconds || 0)), 0)
  );

  const nameEl = document.getElementById("slot-name-label");
  if (nameEl) nameEl.textContent = `Study Session ${hour || 1}`;
  const compAlert = document.getElementById("slot-completed-alert");
  if (compAlert) {
    if (seg?.is_completed) compAlert.classList.remove("hidden");
    else compAlert.classList.add("hidden");
  }

  updateSlotUI(player?.getCurrentTime() || activeSlot.startSeconds);
}

function applyStrictFocusLock(hourNum, seg) {
  lockedHour = hourNum;
  const isLocked = Boolean(hourNum);
  setFocusLockNav(isLocked);

  const banner = document.getElementById("focus-lock-banner");
  if (isLocked && seg) {
    banner.classList.remove("hidden");
    const numEl = document.getElementById("locked-hour-num");
    if (numEl) numEl.textContent = String(hourNum);
    const total = seg.topic_count || 0;
    const completed = seg.completed_topic_count ?? (Math.round((seg.completion_percent || 0) * total / 100));
    const pct = Math.round(seg.completion_percent || 0);
    const progEl = document.getElementById("locked-hour-progress");
    if (progEl) {
      progEl.textContent = total > 0 ? `${completed}/${total} topics (${pct}%)` : `${pct}% complete`;
    }
  } else {
    banner.classList.add("hidden");
  }
  applyTopicPlaybackBounds(selectedTopic());
}

function applyTopicPlaybackBounds(topic) {
  if (!player) return;
  if (topic && Number(topic.completion_percent || 0) >= 99.9) {
    player.setBounds(Number(topic.start_seconds || 0), Number(topic.end_seconds));
    return;
  }
  if (lockedHour) {
    const lockedSegment = (segmentsData?.segments || []).find((segment) => segment.hour === lockedHour);
    if (lockedSegment) {
      player.setBounds(lockedSegment.start_seconds, lockedSegment.end_seconds);
      return;
    }
  }
  player.setBounds(0, null);
}

async function recordTopicWatch(topic, seconds, position) {
  if (!topic || seconds <= 0 || Number(topic.completion_percent || 0) >= 99.9) return;
  const duration = Math.max(1, Number(topic.end_seconds || 0) - Number(topic.start_seconds || 0));
  topic.watched_seconds = Math.min(duration, Number(topic.watched_seconds || 0) + seconds);
  const completionPercent = Math.min(99.9, (topic.watched_seconds / duration) * 100);
  topic.completion_percent = Math.max(Number(topic.completion_percent || 0), completionPercent);
  const remainder = (progressSyncRemainders.get(topic.id) || 0) + seconds;
  if (remainder < 8 && topic.watched_seconds < duration) {
    progressSyncRemainders.set(topic.id, remainder);
    renderTopics();
    return;
  }
  progressSyncRemainders.set(topic.id, 0);
  if (topic.watched_seconds >= duration - 1) topic.completion_percent = 100;
  renderTopics();
  try {
    const saved = await updateTopicProgress(topic.id, {
      watched_seconds: Math.floor(topic.watched_seconds),
      completion_percent: topic.completion_percent,
      completed_manually: false,
      last_position_seconds: Math.floor(position),
    });
    topic.completion_percent = Math.max(topic.completion_percent, Number(saved.completion_percent || 0));
    if (topic.completion_percent >= 99.9) {
      topic.completion_percent = 100;
      topic.completed_manually = false;
      await refreshSegments();
    }
    renderTopics();
  } catch (err) {
    progressSyncRemainders.set(topic.id, 8);
    showToast(err.message || "Could not save topic watch progress.", "error");
  }
}

window.addEventListener("beforeunload", (e) => {
  if (lockedHour) {
    e.preventDefault();
    e.returnValue = "";
  }
});

window.history.pushState(null, "", window.location.href);
window.addEventListener("popstate", () => {
  if (lockedHour) {
    window.history.pushState(null, "", window.location.href);
    showToast(`Session ${lockedHour} (30 Mins) Focus Lock is active. Complete its topics first.`, "warning");
  }
});

function renderSegments() {
  const strip = document.getElementById("segment-strip");
  const segments = segmentsData?.segments || [];
  document.getElementById("study-slot-card")?.classList.toggle("hidden", !segments.length);
  if (!segments.length) {
    const processing = ["queued", "uploading", "processing"].includes(currentVideo?.processing_status);
    strip.innerHTML = processing
      ? `<span class="text-muted">Study sessions will be available when lecture processing creates topics.</span>`
      : `<span class="text-muted">No study sessions are available because this lecture has no processed topics.</span>`;
    return;
  }

  strip.innerHTML = segments
    .map((s) => {
      const isLocked = lockedHour === s.hour;
      const isDone = Boolean(s.is_completed);
      const total = s.topic_count || 0;
      const completed = s.completed_topic_count ?? (isDone ? total : Math.round((s.completion_percent || 0) * total / 100));
      return `
        <button type="button" class="segment-pill ${isLocked ? "locked active" : isDone ? "completed" : ""}" data-hour="${s.hour}">
          ${isLocked ? "🔒 " : isDone ? "✓ " : ""}Session ${s.hour} (${formatTimestamp(s.start_seconds)} – ${formatTimestamp(s.end_seconds)}) • ${completed}/${total} topics
        </button>`;
    })
    .join("");

  strip.querySelectorAll("[data-hour]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const hour = Number(btn.getAttribute("data-hour"));
      if (lockedHour && lockedHour !== hour) {
        showToast(`Complete locked Session ${lockedHour} topics before switching sessions.`, "warning");
        return;
      }
      try {
        const res = await lockSegmentHour(videoId, hour);
        segmentsData = res;
        const activeSeg = (res.segments || []).find((x) => x.hour === res.locked_hour);
        applyStrictFocusLock(res.locked_hour || null, activeSeg);
        syncActiveSlotToSession(hour, activeSeg);
        if (activeSeg) player?.seekTo(activeSeg.start_seconds);
        renderSegments();
        showToast(`Locked to 30-min Session ${hour} focus session.`);
      } catch (err) {
        showToast(err.message || "Could not lock session.", "error");
      }
    });
  });
}

function renderTopics() {
  const host = document.getElementById("topics-list");
  renderTopicSelector();
  const bindProcessingRetry = () => {
    host.querySelector("#btn-retry-processing")?.addEventListener("click", async (event) => {
      const button = event.currentTarget;
      setButtonLoading(button, true, "Retrying…");
      try {
        const result = await processVideo(videoId);
        currentVideo.processing_status = result.status || "processing";
        renderTopics();
        renderSegments();
        startProcessingPolling();
        showToast("Lecture processing restarted.", "success");
      } catch (err) {
        setButtonLoading(button, false, "Retry processing");
        showToast(err.message || "Could not restart lecture processing.", "error");
      }
    });
  };
  if (!topics.length) {
    const processing = ["queued", "uploading", "processing"].includes(currentVideo?.processing_status);
    if (processing) {
      const stage = escapeHtml(String(currentVideo.processing_stage || "analyzing content").replaceAll("_", " "));
      const progress = Math.max(0, Math.min(100, Number(currentVideo.processing_progress_percent) || 0));
      host.innerHTML = `<div class="alert alert-info">
        <span class="status-pulse-dot"></span> ${stage}…
        <div class="progress-track mt-2"><div class="progress-fill" style="width:${progress}%"></div></div>
        <small>${progress}% complete. YouTube topics are analyzed from available chapters and optional captions; no full transcript is required.</small>
      </div>`;
    } else if (currentVideo?.processing_status === "failed") {
      const error = escapeHtml(
        currentVideo.processing_error || "Lecture processing failed. Please retry.",
      );
      host.innerHTML = `<div class="alert alert-danger">${error}<div class="mt-2"><button type="button" class="btn btn-primary btn-sm" id="btn-retry-processing">Retry processing</button></div></div>`;
      bindProcessingRetry();
    } else {
      host.innerHTML = `<p class="text-muted">${currentVideo?.processing_status === "unavailable" ? "The source link is unavailable; its lecture and study data were deleted." : "No topics were generated for this lecture."}</p>`;
    }
    updateLectureProgressBar();
    return;
  }
  const rootTopics = topics.filter((topic) => !topic.parent_topic_id);
  if (!selectedTopicId) selectedTopicId = rootTopics[0]?.id || topics[0].id;
  if (!selectedTopicIds.length) selectedTopicIds = [selectedTopicId];
  const childTopics = new Map();
  for (const topic of topics.filter((item) => item.parent_topic_id)) {
    const children = childTopics.get(topic.parent_topic_id) || [];
    children.push(topic);
    childTopics.set(topic.parent_topic_id, children);
  }
  const query = topicSearchTerm.trim().toLocaleLowerCase();
  const visibleRoots = rootTopics.filter((topic) => {
    const children = childTopics.get(topic.id) || [];
    return !query
      || `${topic.title} ${topic.summary || ""}`.toLocaleLowerCase().includes(query)
      || children.some((child) => `${child.title} ${child.summary || ""}`.toLocaleLowerCase().includes(query));
  });

  host.innerHTML = visibleRoots
    .map((t) => {
      const pct = Math.round(t.completion_percent || 0);
      const isSelected = t.id === selectedTopicId;
      const duration = Math.max(0, Math.round(Number(t.end_seconds || 0) - Number(t.start_seconds || 0)));
      const status = pct >= 99.9 ? "Completed" : pct > 0 ? `${pct}% complete` : "Not started";
      const currentSegment = (segmentsData?.segments || []).find(
        (segment) =>
          Number(t.start_seconds) < Number(segment.end_seconds) &&
          Number(t.end_seconds) > Number(segment.start_seconds),
      );
      const canComplete = Boolean(lockedHour && currentSegment?.hour === lockedHour);
      const visibleChildren = (childTopics.get(t.id) || []).filter((child) =>
        !query || `${child.title} ${child.summary || ""}`.toLocaleLowerCase().includes(query),
      );
      return `
        <div class="topic-item ${isSelected ? "active" : ""}" data-topic-id="${escapeHtml(t.id)}">
          <div style="display:flex; justify-content:space-between; gap:0.5rem; align-items:flex-start;">
            <div>
              <label class="topic-select-label">
                <input type="checkbox" data-topic-select="${escapeHtml(t.id)}" ${selectedTopicIds.includes(t.id) ? "checked" : ""} aria-label="Select ${escapeHtml(t.title)}" />
                <strong>${escapeHtml(t.title)}</strong>
              </label>
              <div class="text-muted" style="font-size:0.78rem;">
                <button type="button" class="btn btn-ghost btn-sm" data-seek-topic="${Number(t.start_seconds)}">${formatTimestamp(t.start_seconds)} – ${formatTimestamp(t.end_seconds)}</button>
                · ${formatMMSS(duration)}
              </div>
            </div>
            <button type="button" class="btn btn-sm ${pct >= 100 ? "btn-success" : "btn-secondary"}" data-complete-topic="${escapeHtml(t.id)}" ${pct >= 99.9 || !canComplete ? "disabled" : ""}>
              ${pct >= 100 ? "✓ Done" : "Mark Done"}
            </button>
          </div>
          <div class="text-muted" style="font-size:0.78rem; margin-top:0.3rem;">${status}</div>
          ${t.summary ? `<p class="text-secondary mt-1" style="font-size:0.85rem; margin-bottom:0.4rem;">${escapeHtml(t.summary)}</p>` : ""}
          <div class="progress-track" aria-label="Topic progress ${pct}%"><div class="progress-fill" style="width:${pct}%"></div></div>
          ${visibleChildren.length ? `<div class="topic-children">${visibleChildren.map((child) => `
            <div class="topic-child" data-topic-id="${escapeHtml(child.id)}">
              <label class="topic-select-label">
                <input type="checkbox" data-topic-select="${escapeHtml(child.id)}" ${selectedTopicIds.includes(child.id) ? "checked" : ""} aria-label="Select ${escapeHtml(child.title)}" />
                <span><strong>${escapeHtml(child.title)}</strong>
                  <span class="text-muted" style="font-size:0.78rem; display:block;">
                    <button type="button" class="btn btn-ghost btn-sm" data-seek-topic="${Number(child.start_seconds)}">${formatTimestamp(child.start_seconds)} – ${formatTimestamp(child.end_seconds)}</button>
                  </span>
                  ${child.summary ? `<span class="text-secondary" style="font-size:0.82rem;">${escapeHtml(child.summary)}</span>` : ""}
                </span>
              </label>
            </div>`).join("")}</div>` : ""}
        </div>`;
    })
    .join("") || `<p class="text-muted">No topics match your search.</p>`;
  if (currentVideo?.processing_status === "failed") {
    host.insertAdjacentHTML(
      "afterbegin",
      `<div class="alert alert-danger">Some lecture processing failed. Existing topics remain available; retry to complete processing.<div class="mt-2"><button type="button" class="btn btn-primary btn-sm" id="btn-retry-processing">Retry processing</button></div></div>`,
    );
    bindProcessingRetry();
  }

  updateLectureProgressBar();

  host.querySelectorAll("[data-topic-id]").forEach((card) => {
    const chooseTopic = (e) => {
      if (e.target.closest("button, label, input")) return;
      if (e.target.closest("[data-topic-id]") !== card) return;
      selectTopic(card.getAttribute("data-topic-id"));
    };
    card.addEventListener("click", chooseTopic);
  });
  host.querySelectorAll("[data-topic-select]").forEach((checkbox) => {
    checkbox.addEventListener("change", () => {
      const topicId = checkbox.getAttribute("data-topic-select");
      if (checkbox.checked && !selectedTopicIds.includes(topicId)) selectedTopicIds.push(topicId);
      if (!checkbox.checked) selectedTopicIds = selectedTopicIds.filter((id) => id !== topicId);
      updateSelectedTopicCount();
      if (!selectedTopicIds.includes(selectedTopicId)) selectedTopicId = selectedTopicIds[0] || null;
      persistTopicSelection();
    });
  });
  host.querySelectorAll("[data-seek-topic]").forEach((button) => {
    button.addEventListener("click", () => player?.seekTo(Number(button.getAttribute("data-seek-topic"))));
  });
  updateSelectedTopicCount();

  host.querySelectorAll("[data-complete-topic]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const tid = btn.getAttribute("data-complete-topic");
      const topic = topics.find((x) => x.id === tid);
      if (!topic) return;
      try {
        await updateTopicProgress(tid, {
          watched_seconds: Math.max(0, Math.floor(topic.watched_seconds || 0)),
          completion_percent: 100,
          completed_manually: true,
          last_position_seconds: Math.floor(topic.end_seconds || 0),
        });
        topic.completion_percent = 100;
        topic.completed_manually = true;
        renderTopics();
        await refreshSegments();
        showToast("Topic marked complete! Lecture progress updated.");
      } catch (err) {
        showToast(err.message || "Failed to update topic progress.", "error");
      }
    });
  });
}

function updateSelectedTopicCount() {
  const count = document.getElementById("selected-topics-count");
  if (count) count.textContent = `${selectedTopicIds.length} selected`;
}

async function persistTopicSelection() {
  try {
    await saveTopicSelection(videoId, selectedTopicIds);
    return true;
  } catch (err) {
    showToast(err.message || "Could not save your selected topics.", "error");
    return false;
  }
}

function setupTopicSelectionControls() {
  document.getElementById("topic-search")?.addEventListener("input", (event) => {
    topicSearchTerm = event.currentTarget.value || "";
    renderTopics();
  });
  document.getElementById("btn-select-all-topics")?.addEventListener("click", async () => {
    selectedTopicIds = topics.map((topic) => topic.id);
    renderTopics();
    await persistTopicSelection();
  });
  document.getElementById("btn-deselect-all-topics")?.addEventListener("click", async () => {
    selectedTopicIds = [];
    renderTopics();
    await persistTopicSelection();
  });
  document.getElementById("btn-start-selected-learning")?.addEventListener("click", async () => {
    if (!selectedTopicIds.length) {
      showToast("Select one or more topics to start learning.", "warning");
      return;
    }
    if (!(await persistTopicSelection())) return;
    const activeSegmentTopics = topics.filter((topic) =>
      selectedTopicIds.includes(topic.id)
      && (!lockedHour || (segmentsData?.segments || []).some((segment) =>
        segment.hour === lockedHour
        && Number(topic.start_seconds) < Number(segment.end_seconds)
        && Number(topic.end_seconds) > Number(segment.start_seconds))),
    );
    const nextTopic = activeSegmentTopics[0] || topics.find((topic) => selectedTopicIds.includes(topic.id));
    if (nextTopic) await selectTopic(nextTopic.id);
    showToast(`Learning context set to ${selectedTopicIds.length} selected topic${selectedTopicIds.length === 1 ? "" : "s"}.`, "success");
  });
}

function renderVideoMetadata(video) {
  const host = document.getElementById("ws-video-metadata");
  if (!host) return;
  const description = String(video.description || "").trim();
  const info = [
    video.channel_name ? `<span>${escapeHtml(video.channel_name)}</span>` : "",
    video.duration_seconds ? `<span>${formatTimestamp(video.duration_seconds)}</span>` : "",
    video.analysis_source ? `<span>Topic source: ${escapeHtml(video.analysis_source)}</span>` : "",
  ].filter(Boolean).join(" · ");
  const thumbnail = String(video.thumbnail_url || "");
  const image = /^https:\/\//i.test(thumbnail)
    ? `<img src="${escapeHtml(thumbnail)}" alt="" loading="lazy" />`
    : "";
  host.innerHTML = `
    <div class="video-meta-summary">
      ${image}
      <div>
        <div><strong>${escapeHtml(video.title || "Lecture")}</strong></div>
        ${info ? `<div class="text-muted" style="font-size:0.8rem; margin-top:0.2rem;">${info}</div>` : ""}
        ${description ? `<p class="text-secondary" style="font-size:0.84rem; margin:0.45rem 0 0;">${escapeHtml(description.slice(0, 360))}${description.length > 360 ? "…" : ""}</p>` : ""}
      </div>
    </div>`;
}

function renderTopicSelector() {
  const selector = document.getElementById("player-topic-select");
  if (!selector) return;
  selector.replaceChildren();
  if (!topics.length) {
    const option = document.createElement("option");
    option.value = "";
    option.textContent = ["queued", "uploading", "processing"].includes(currentVideo?.processing_status)
      ? "AI topics are loading…"
      : "No topics available";
    selector.append(option);
    selector.disabled = true;
    return;
  }
  for (const topic of topics) {
    const option = document.createElement("option");
    option.value = topic.id;
    option.textContent = `${topic.title} (${formatTimestamp(topic.start_seconds)})`;
    const topicSegment = (segmentsData?.segments || []).find(
      (segment) =>
        Number(topic.start_seconds) < Number(segment.end_seconds) &&
        Number(topic.end_seconds) > Number(segment.start_seconds),
    );
    option.disabled = Boolean(lockedHour && topicSegment?.hour !== lockedHour);
    selector.append(option);
  }
  if (!topics.some((topic) => topic.id === selectedTopicId)) {
    selectedTopicId = topics[0].id;
  }
  selector.value = selectedTopicId;
  selector.disabled = false;
}

function selectedTopic() {
  return topics.find((topic) => topic.id === selectedTopicId) || null;
}

function aiTopicIds() {
  return selectedTopicIds.length
    ? [...selectedTopicIds]
    : selectedTopicId
      ? [selectedTopicId]
      : [];
}

function selectedTopicStorageKey() {
  return `workspace-topic:${currentUserId}:${videoId}`;
}

function scratchpadStorageKey(topicId) {
  return `workspace-scratchpad:${currentUserId}:${videoId}:${topicId}`;
}

function renderTranscript(topic) {
  const host = document.getElementById("transcript-list");
  if (!topic) {
    host.innerHTML = `<p class="text-muted">Select a topic to view its transcript.</p>`;
    return;
  }
  const relevant = transcriptSegments.filter(
    (segment) =>
      Number(segment.end_seconds) > Number(topic.start_seconds) &&
      Number(segment.start_seconds) < Number(topic.end_seconds)
  );
  host.innerHTML = relevant.length
    ? relevant
        .map(
          (segment) => `
          <button type="button" class="transcript-line" data-seek="${Number(segment.start_seconds)}">
            <span class="badge badge-muted">${formatTimestamp(segment.start_seconds)}</span>
            <span>${escapeHtml(segment.text)}</span>
          </button>`
        )
        .join("")
    : `<p class="text-muted">No transcript is available for this topic yet.</p>`;
  host.querySelectorAll("[data-seek]").forEach((line) => {
    line.addEventListener("click", () => player?.seekTo(Number(line.getAttribute("data-seek"))));
  });
}

async function renderSelectedDiagram(container, content, isCurrent) {
  const staging = document.createElement("div");
  await renderMermaidDiagram(staging, content);
  if (isCurrent()) container.replaceChildren(...staging.childNodes);
}

function showTopicDefaults(topic) {
  const label = document.getElementById("selected-topic-label");
  if (label) {
    label.textContent = topic
      ? `${selectedTopicIds.length > 1 ? `${selectedTopicIds.length} learning topics selected · ` : ""}${topic.title}`
      : "Select a topic to load its learning workspace.";
  }
  document.getElementById("notes-output").textContent = topic ? "Loading saved notes…" : "Select a topic first.";
  document.getElementById("diagram-output").textContent = topic ? "Loading saved diagram…" : "Select a topic first.";
  document.getElementById("explain-output").textContent = topic ? "Ask a question about this topic." : "Select a topic first.";
}

async function loadSelectedTopic(topic, version) {
  const [assetsResult, scratchResult] = await Promise.allSettled([
    getTopicAssets(topic.id),
    getTopicScratchpad(topic.id),
  ]);
  if (version !== selectionVersion || topic.id !== selectedTopicId) return;

  if (assetsResult.status === "rejected") {
    const message = escapeHtml(assetsResult.reason?.message || "Could not load saved topic materials.");
    document.getElementById("notes-output").innerHTML = `<div class="alert alert-danger">${message}</div>`;
    document.getElementById("diagram-output").innerHTML = `<div class="alert alert-danger">${message}</div>`;
    document.getElementById("explain-output").innerHTML = `<div class="alert alert-danger">${message}</div>`;
  } else {
    const byType = new Map();
    for (const asset of assetsResult.value || []) {
      if (!byType.has(asset.asset_type)) byType.set(asset.asset_type, asset);
    }
    const notes = byType.get("notes");
    const diagram = byType.get("diagram");
    const explanation = byType.get("explanation");
    document.getElementById("notes-output").innerHTML = notes
      ? renderSafeMarkdown(notes.content || "")
      : "No notes saved for this topic yet. Generate notes to get started.";
    document.getElementById("diagram-output").textContent = diagram
      ? "Rendering saved topic diagram…"
      : "No diagram saved for this topic yet. Generate one to get started.";
    if (diagram) {
      await renderSelectedDiagram(
        document.getElementById("diagram-output"),
        diagram.content || "",
        () => version === selectionVersion && topic.id === selectedTopicId
      );
    }
    if (version !== selectionVersion || topic.id !== selectedTopicId) return;
    document.getElementById("explain-output").innerHTML = explanation
      ? renderSafeMarkdown(explanation.content || "")
      : "Ask a question about this topic to get a source-grounded explanation.";
  }

  if (scratchResult.status === "fulfilled") {
    const serverContent = scratchResult.value?.content || "";
    if (!scratchpadContent.has(topic.id)) {
      scratchpadContent.set(topic.id, serverContent);
    }
    document.getElementById("scratchpad-text").value = scratchpadContent.get(topic.id);
    document.getElementById("scratchpad-status").textContent = "Changes save automatically.";
    if (
      localStorage.getItem(scratchpadStorageKey(topic.id)) !== null &&
      scratchpadContent.get(topic.id) !== serverContent
    ) {
      saveScratchpadNow(topic.id);
    }
  } else {
    document.getElementById("scratchpad-status").textContent =
      scratchResult.reason?.message || "Could not load this topic's scratchpad.";
  }
}

async function selectTopic(topicId, { seek = true } = {}) {
  const topic = topics.find((item) => item.id === topicId);
  if (!topic) return;
  const activeSegment = (segmentsData?.segments || []).find(
    (segment) =>
      Number(topic.start_seconds) < Number(segment.end_seconds) &&
      Number(topic.end_seconds) > Number(segment.start_seconds),
  );
  if (lockedHour && activeSegment?.hour !== lockedHour) {
    showToast(`Complete Study Session ${lockedHour} before selecting a later topic.`, "warning");
    renderTopicSelector();
    return;
  }
  const previousId = selectedTopicId;
  if (previousId && previousId !== topic.id) saveScratchpadNow(previousId);

  selectedTopicId = topic.id;
  if (!scratchpadContent.has(topic.id)) {
    const localDraft = localStorage.getItem(scratchpadStorageKey(topic.id));
    if (localDraft !== null) scratchpadContent.set(topic.id, localDraft);
  }
  localStorage.setItem(selectedTopicStorageKey(), topic.id);
  renderTopics();
  renderTranscript(topic);
  showTopicDefaults(topic);
  document.getElementById("scratchpad-text").value = scratchpadContent.get(topic.id) || "";
  document.getElementById("scratchpad-status").textContent = "Loading this topic's scratchpad…";
  lastObservedTime = null;
  applyTopicPlaybackBounds(topic);
  if (seek) player?.seekTo(topic.start_seconds);

  const version = ++selectionVersion;
  await loadSelectedTopic(topic, version);
}

function queueScratchpadSave() {
  const topic = selectedTopic();
  if (!topic) return;
  scratchpadContent.set(topic.id, document.getElementById("scratchpad-text").value);
  localStorage.setItem(scratchpadStorageKey(topic.id), scratchpadContent.get(topic.id));
  document.getElementById("scratchpad-status").textContent = "Saving…";
  const pending = scratchpadTimers.get(topic.id);
  if (pending) window.clearTimeout(pending);
  scratchpadTimers.set(
    topic.id,
    window.setTimeout(() => {
      scratchpadTimers.delete(topic.id);
      saveScratchpadNow(topic.id);
    }, 700)
  );
}

async function saveScratchpadNow(topicId) {
  const pending = scratchpadTimers.get(topicId);
  if (pending) {
    window.clearTimeout(pending);
    scratchpadTimers.delete(topicId);
  }
  if (!scratchpadContent.has(topicId)) return false;
  if (scratchpadSaves.has(topicId)) await scratchpadSaves.get(topicId);

  const content = scratchpadContent.get(topicId);
  const save = saveTopicScratchpad(topicId, content)
    .then(() => {
      if (selectedTopicId === topicId && scratchpadContent.get(topicId) === content) {
        document.getElementById("scratchpad-status").textContent = "Saved automatically.";
      }
      if (localStorage.getItem(scratchpadStorageKey(topicId)) === content) {
        localStorage.removeItem(scratchpadStorageKey(topicId));
      }
      return true;
    })
    .catch((err) => {
      if (selectedTopicId === topicId) {
        document.getElementById("scratchpad-status").textContent = err.message || "Autosave failed. Your draft is still here.";
      }
      showToast(err.message || "Could not save this topic's scratchpad.", "error");
      return false;
    })
    .finally(() => scratchpadSaves.delete(topicId));
  scratchpadSaves.set(topicId, save);
  const saved = await save;
  if (scratchpadContent.get(topicId) !== content) return saveScratchpadNow(topicId);
  return saved;
}

async function refreshSegments() {
  try {
    const previousLockedHour = lockedHour;
    segmentsData = await getSegments(videoId, true);
    const activeSeg = getCurrentSessionSegment(segmentsData);
    applyStrictFocusLock(segmentsData.locked_hour || null, activeSeg);
    syncActiveSlotToSession(activeSeg?.hour || 1, activeSeg);
    renderSegments();
    updateLectureProgressBar();
    if (previousLockedHour && lockedHour && previousLockedHour !== lockedHour) {
      const nextTopic = topics
        .filter(
          (topic) =>
            Number(topic.start_seconds || 0) < Number(activeSeg?.end_seconds || 0) &&
            Number(topic.end_seconds || 0) > Number(activeSeg?.start_seconds || 0),
        )
        .sort((a, b) => Number(a.start_seconds) - Number(b.start_seconds))[0];
      if (nextTopic) await selectTopic(nextTopic.id);
      else if (activeSeg) player?.seekTo(activeSeg.start_seconds);
    }
  } catch (err) {
    showToast(err.message || "Could not refresh study session progress.", "error");
  }
}

function startProcessingPolling() {
  if (processingPollTimer) return;
  processingPollTimer = window.setInterval(async () => {
    if (processingPollInFlight) return;
    processingPollInFlight = true;
    try {
      const latestVideo = await getVideo(videoId);
      currentVideo = latestVideo;
      if (latestVideo.processing_status === "failed") {
        window.clearInterval(processingPollTimer);
        processingPollTimer = null;
        renderTopics();
        renderSegments();
        showToast(latestVideo.processing_error || "Lecture processing failed. Please retry.", "error");
        return;
      }
      if (latestVideo.processing_status !== "ready") {
        renderTopics();
        return;
      }

      const [topicsRes, transcriptRes, updatedSegments, selectionRes] = await Promise.all([
        getTopics(videoId),
        getTranscript(videoId),
        getSegments(videoId),
        getTopicSelection(videoId).catch(() => ({ topic_ids: [] })),
      ]);
      topics = Array.isArray(topicsRes) ? topicsRes : topicsRes?.items || [];
      selectedTopicIds = (selectionRes.topic_ids || []).filter((id) =>
        topics.some((topic) => topic.id === id),
      );
      transcriptSegments = transcriptRes?.segments || [];
      segmentsData = updatedSegments;
      lockedHour = updatedSegments?.locked_hour ?? null;
      const activeSeg = getCurrentSessionSegment(updatedSegments);
      applyStrictFocusLock(lockedHour, activeSeg);
      syncActiveSlotToSession(activeSeg?.hour || 1, activeSeg);
      renderTopics();
      renderSegments();
      window.clearInterval(processingPollTimer);
      processingPollTimer = null;
      if (!topics.length) {
        showToast("Lecture is processed, but no source-supported topics were found.", "warning");
        return;
      }
      if (!selectedTopicIds.length) selectedTopicIds = [topics.find((topic) => !topic.parent_topic_id)?.id || topics[0].id];
      if (!topics.some((topic) => topic.id === selectedTopicId)) {
        const savedTopicId = localStorage.getItem(selectedTopicStorageKey());
        selectedTopicId = topics.some((topic) => topic.id === savedTopicId) ? savedTopicId : topics[0].id;
      }
      await selectTopic(selectedTopicId);
      showToast("Lecture topics and transcript are ready.", "success");
    } catch (err) {
      if (err.status === 404) {
        window.clearInterval(processingPollTimer);
        processingPollTimer = null;
        hostUnavailable();
        showToast("The source link is unavailable; its lecture and study data were deleted.", "warning");
        return;
      }
      showToast(err.message || "Could not refresh lecture processing status.", "error");
    } finally {
      processingPollInFlight = false;
    }
  }, 4000);
}

function hostUnavailable() {
  currentVideo = { processing_status: "unavailable" };
  topics = [];
  renderTopics();
  renderSegments();
}

function getCurrentSessionSegment(data = segmentsData) {
  const all = data?.segments || [];
  return all.find((segment) => segment.hour === data?.locked_hour) ||
    all.find((segment) => !segment.is_completed) ||
    all[all.length - 1] ||
    null;
}

function setupTabs() {
  const btns = document.querySelectorAll("#ws-tabs [data-tab]");
  const panels = ["topics", "notes", "diagram", "explain", "transcript", "scratchpad"];
  btns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.getAttribute("data-tab");
      btns.forEach((b) => b.classList.toggle("active", b === btn));
      panels.forEach((p) => {
        document.getElementById(`tab-${p}`)?.classList.toggle("hidden", p !== target);
      });
    });
  });
  document.getElementById("player-topic-select")?.addEventListener("change", (event) => {
    const topicId = event.currentTarget.value;
    if (topicId) selectTopic(topicId);
  });
}

async function init() {
  const user = await requireAuth();
  if (!user) return;
  currentUserId = String(user.id || user.user_id || "current");
  mountAppShell({ activeNav: "videos", pageTitle: "Study Workspace" });

  if (!videoId) {
    window.location.replace(resolveFrontendUrl("pages/videos.html"));
    return;
  }

  setupTabs();
  setupTopicSelectionControls();

  try {
    // Fire all initial workspace requests in parallel for maximum loading speed
    const [videoRes, topicsRes, transcriptRes, segsRes, selectionRes] = await Promise.all([
      getVideo(videoId),
      getTopics(videoId).catch(() => []),
      getTranscript(videoId).catch(() => ({ segments: [] })),
      getSegments(videoId).catch(() => ({ segments: [] })),
      getTopicSelection(videoId).catch(() => ({ topic_ids: [] })),
    ]);

    currentVideo = videoRes;
    document.getElementById("ws-video-title").textContent = currentVideo.title || "Lecture";
    renderVideoMetadata(currentVideo);

    if (currentVideo.processing_status === "queued" || currentVideo.processing_status === "uploading") {
      processVideo(videoId).catch((err) => showToast(err.message || "Could not start lecture processing.", "error"));
    }

    topics = Array.isArray(topicsRes) ? topicsRes : topicsRes?.items || [];
    transcriptSegments = transcriptRes?.segments || [];
    selectedTopicIds = (selectionRes.topic_ids || []).filter((id) =>
      topics.some((topic) => topic.id === id),
    );
    const savedTopicId = localStorage.getItem(selectedTopicStorageKey());
    if (topics.some((topic) => topic.id === savedTopicId)) selectedTopicId = savedTopicId;
    if (!selectedTopicIds.length && topics.length) {
      selectedTopicIds = [selectedTopicId || topics.find((topic) => !topic.parent_topic_id)?.id || topics[0].id];
    }
    if (!selectedTopicId && selectedTopicIds.length) selectedTopicId = selectedTopicIds[0];
    renderTopics();

    segmentsData = segsRes;
    lockedHour =
      segsRes && Object.prototype.hasOwnProperty.call(segsRes, "locked_hour")
        ? segsRes.locked_hour
        : currentVideo.locked_hour ?? null;
    const activeSeg = getCurrentSessionSegment(segmentsData);
    applyStrictFocusLock(lockedHour, activeSeg);
    syncActiveSlotToSession(activeSeg?.hour || 1, activeSeg);
    renderSegments();

    player = new LecturePlayer({
      viewportEl: document.getElementById("player-viewport"),
      video: currentVideo,
      startSeconds: currentVideo.last_position_seconds || 0,
      playbackRate: 1.0,
      onDurationChange: (duration) => {
        currentVideo.duration_seconds = Math.ceil(duration);
        const timeEl = document.getElementById("ws-video-time");
        const currentTime = player?.getCurrentTime() || 0;
        if (timeEl) timeEl.textContent = `${formatTimestamp(currentTime)} / ${formatTimestamp(duration)}`;
      },
      onPlaybackStateChange: (isPlaying) => {
        if (!isPlaying) lastObservedTime = null;
      },
      onSeek: () => {
        lastObservedTime = null;
      },
      onTimeUpdate: async (t, playback = {}) => {
        const duration = player?.getDuration() || currentVideo.duration_seconds;
        document.getElementById("ws-video-time").textContent = duration
          ? `${formatTimestamp(t)} / ${formatTimestamp(duration)}`
          : formatTimestamp(t);

        const isPlaying = playback.isPlaying === true && document.visibilityState === "visible";
        const previousTime = isPlaying ? lastObservedTime : null;
        lastObservedTime = isPlaying ? t : null;
        const delta = previousTime !== null && t > previousTime && t - previousTime <= 2.5 ? t - previousTime : 0;
        const slotStart = activeSlot.startSeconds;
        const slotEnd = slotStart + activeSlot.targetDuration;
        if (delta > 0) {
          const watchedInSlot = Math.max(0, Math.min(t, slotEnd) - Math.max(previousTime, slotStart));
          if (watchedInSlot > 0) activeSlot.watchedSeconds = Math.min(activeSlot.targetDuration, activeSlot.watchedSeconds + watchedInSlot);
          const watchedTopic = topics.find(
            (topic) => t > Number(topic.start_seconds || 0) && t <= Number(topic.end_seconds || 0)
          );
          if (watchedTopic) {
            if (watchedTopic.id !== selectedTopicId) {
              selectTopic(watchedTopic.id, { seek: false }).catch((err) => {
                showToast(err.message || "Could not follow the current lecture topic.", "error");
              });
            }
            const watchedInTopic = Math.max(
              0,
              Math.min(t, Number(watchedTopic.end_seconds || 0)) -
                Math.max(previousTime, Number(watchedTopic.start_seconds || 0))
            );
            if (watchedInTopic > 0) await recordTopicWatch(watchedTopic, watchedInTopic, t);
          }
        }
        updateSlotUI(t);

        if (Math.abs(t - lastSavedPos) >= 10) {
          lastSavedPos = t;
          try {
            await updateVideoPosition(videoId, t);
          } catch (err) {
            showToast(err.message || "Could not save your video position.", "error");
          }
        }
      },
      onBoundClamped: (msg) => showToast(msg, "warning"),
      onError: (msg) => showToast(msg, "error"),
    });
    await player.mount();
    if (params.get("imported") === "1") {
      showToast(
        currentVideo.processing_status === "ready"
          ? "Lecture imported. The player and study workspace are ready."
          : `Lecture imported. ${currentVideo.processing_stage ? `Processing: ${currentVideo.processing_stage.replaceAll("_", " ")}.` : "Topic analysis is in progress."}`,
        currentVideo.processing_status === "ready" ? "success" : "info",
      );
    }
    if (selectedTopicId) await selectTopic(selectedTopicId);
    if (currentVideo.processing_status === "processing" || currentVideo.processing_status === "queued" || currentVideo.processing_status === "uploading") {
      startProcessingPolling();
    } else if (currentVideo.processing_status === "failed") {
      showToast(currentVideo.processing_error || "Lecture processing failed. Please retry.", "error");
    }
  } catch (err) {
    showToast(err.message || "Failed to load workspace.", "error");
  }

  // Playback Speed Selector listener (0.75x, 1x, 1.25x, 1.5x, 1.75x, 2x)
  document.getElementById("player-speed-select")?.addEventListener("change", (e) => {
    const rate = Number(e.target.value);
    player?.setPlaybackRate(rate);
    const curT = player?.getCurrentTime() || 0;
    updateSlotUI(curT);
    showToast(`Playback speed set to ${rate}x`);
  });

  // Custom 30-Min Slot Creator (always starts timer from 00:00)
  document.getElementById("btn-new-slot")?.addEventListener("click", () => {
    const curT = Math.floor(player?.getCurrentTime() || 0);
    const videoDuration = Number(currentVideo?.duration_seconds) || player?.getDuration() || 0;
    if (videoDuration && curT >= videoDuration) {
      showToast("The lecture has ended. Rewind to start a new study session.", "warning");
      return;
    }
    activeSlot.hour = null;
    activeSlot.startSeconds = curT;
    activeSlot.targetDuration = videoDuration
      ? Math.min(SLOT_TARGET_SECONDS, videoDuration - curT)
      : SLOT_TARGET_SECONDS;
    activeSlot.isCustom = true;
    activeSlot.isCompleted = false;
    activeSlot.watchedSeconds = 0;

    const nameEl = document.getElementById("slot-name-label");
    if (nameEl) nameEl.textContent = `Custom Study Slot (from ${formatTimestamp(curT)})`;
    const compAlert = document.getElementById("slot-completed-alert");
    if (compAlert) compAlert.classList.add("hidden");

    updateSlotUI(curT);
    showToast(`New study slot started from ${formatTimestamp(curT)} for ${formatMMSS(activeSlot.targetDuration)} of lecture content.`);
  });

  document.getElementById("btn-fullscreen")?.addEventListener("click", () => player?.requestFullscreen());

  document.getElementById("btn-gen-notes")?.addEventListener("click", async () => {
    const out = document.getElementById("notes-output");
    const btn = document.getElementById("btn-gen-notes");
    const topicIds = aiTopicIds();
    const topicId = topicIds[0];
    if (!topicId) {
      out.textContent = "Select one or more topics first.";
      return;
    }
    out.textContent = "Generating grounded notes...";
    setButtonLoading(btn, true, "Generating Notes...");
    try {
      const res = await generateTopicNotes(topicId, document.getElementById("notes-format").value, topicIds);
      if (topicId !== selectedTopicId) return;
      out.innerHTML = renderSafeMarkdown(res.content || "");
    } catch (err) {
      if (topicId === selectedTopicId) {
        out.innerHTML = `<div class="alert alert-danger">${escapeHtml(err.message || "Unable to generate study notes. Please check connection and try again.")}</div>`;
      }
    } finally {
      setButtonLoading(btn, false, "Generate Notes");
    }
  });

  document.getElementById("btn-gen-diagram")?.addEventListener("click", async () => {
    const out = document.getElementById("diagram-output");
    const btn = document.getElementById("btn-gen-diagram");
    const topicIds = aiTopicIds();
    const topicId = topicIds[0];
    if (!topicId) {
      out.textContent = "Select one or more topics first.";
      return;
    }
    out.textContent = "Generating diagram...";
    setButtonLoading(btn, true, "Generating Diagram...");
    try {
      const res = await generateTopicDiagram(topicId, {
        diagram_type: document.getElementById("diagram-type").value,
      }, topicIds);
      if (topicId !== selectedTopicId) return;
      await renderSelectedDiagram(out, res.content || "", () => topicId === selectedTopicId);
    } catch (err) {
      if (topicId === selectedTopicId) {
        out.innerHTML = `<div class="alert alert-danger">${escapeHtml(err.message || "Unable to generate diagram. Please check connection and try again.")}</div>`;
      }
    } finally {
      setButtonLoading(btn, false, "Generate Diagram");
    }
  });

  document.getElementById("btn-gen-explain")?.addEventListener("click", async () => {
    const out = document.getElementById("explain-output");
    const btn = document.getElementById("btn-gen-explain");
    const topicIds = aiTopicIds();
    const topicId = topicIds[0];
    if (!topicId) {
      out.textContent = "Select one or more topics first.";
      return;
    }
    out.textContent = "Generating explanation...";
    setButtonLoading(btn, true, "Generating Explanation...");
    try {
      const res = await generateTopicExplanation(topicId, {
        reading_level: document.getElementById("explain-level").value,
        include_examples: true,
        custom_question: document.getElementById("explain-question").value.trim() || null,
      }, topicIds);
      if (topicId !== selectedTopicId) return;
      out.innerHTML = renderSafeMarkdown(res.content || "");
    } catch (err) {
      if (topicId === selectedTopicId) {
        out.innerHTML = `<div class="alert alert-danger">${escapeHtml(err.message || "Unable to generate explanation. Please check connection and try again.")}</div>`;
      }
    } finally {
      setButtonLoading(btn, false, "Explain Selected Topic");
    }
  });

  document.getElementById("scratchpad-text")?.addEventListener("input", queueScratchpadSave);
  document.getElementById("btn-save-scratchpad")?.addEventListener("click", async () => {
    const btn = document.getElementById("btn-save-scratchpad");
    setButtonLoading(btn, true, "Saving Notes...");
    try {
      if (await saveScratchpadNow(selectedTopicId)) {
        showToast("Topic scratchpad saved.", "success");
      }
    } finally {
      setButtonLoading(btn, false, "Save Notes");
    }
  });

  document.getElementById("btn-start-quiz")?.addEventListener("click", async () => {
    if (lockedHour) {
      showToast(`Complete locked Session ${lockedHour} before starting the full quiz.`, "warning");
      return;
    }
    const btn = document.getElementById("btn-start-quiz");
    setButtonLoading(btn, true, "Preparing Quiz...");
    try {
      const topicIds = aiTopicIds();
      if (!topicIds.length) {
        showToast("Select one or more topics before starting a quiz.", "warning");
        return;
      }
      const attempt = await generateExam(videoId, 5, topicIds[0], topicIds);
      window.location.href = resolveFrontendUrl(`pages/quiz.html?attempt_id=${encodeURIComponent(attempt.id)}`);
    } catch (err) {
      showToast(err.message || "Could not generate quiz.", "error");
    } finally {
      setButtonLoading(btn, false, "📝 Take Quiz");
    }
  });
}

init();
