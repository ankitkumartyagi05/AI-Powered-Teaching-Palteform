import { requireAuth } from "../auth/guards.js";
import { mountAppShell, setFocusLockNav } from "../components/sidebar.js";
import { LecturePlayer } from "../components/player.js";
import {
  getVideo,
  processVideo,
  getTopics,
  getTranscript,
  getSegments,
  lockSegmentHour,
  completeSegment,
  updateVideoPosition,
  getScratchpad,
  saveScratchpad,
} from "../api/videos.js";
import { updateTopicProgress, generateTopicExplanation, generateTopicDiagram } from "../api/topics.js";
import { generateNotes } from "../api/study.js";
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
let segmentsData = null;
let lockedHour = null;
let lastSavedPos = 0;

// 30-Minute Study Slot tracking state
let activeSlot = {
  hour: 1,
  startSeconds: 0,
  targetDuration: SLOT_TARGET_SECONDS,
  isCustom: false,
  isCompleted: false,
  autoCompleteTriggered: false,
};

function formatMMSS(seconds) {
  const total = Math.max(0, Math.floor(seconds || 0));
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function updateLectureProgressBar() {
  const total = topics.length;
  const fill = document.getElementById("lecture-progress-fill");
  const label = document.getElementById("lecture-progress-label");
  if (!total) {
    if (fill) fill.style.width = "0%";
    if (label) label.textContent = "0 of 0 topics completed (0%)";
    return;
  }
  const completed = topics.filter((t) => Number(t.completion_percent || 0) >= 99.9).length;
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

  const startS = activeSlot.startSeconds || 0;
  const target = activeSlot.targetDuration || SLOT_TARGET_SECONDS;
  const contentWatched = Math.max(0, Math.min(target, currentVideoTime - startS));
  const pct = Math.min(100, Math.round((contentWatched / target) * 100));

  if (timerDisplay) {
    timerDisplay.innerHTML = `${formatMMSS(contentWatched)} <span style="font-size:1rem; font-weight:500; color:var(--text-muted);">/ ${formatMMSS(target)}</span>`;
  }
  if (pctDisplay) {
    pctDisplay.textContent = `${pct}% Completed`;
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
  const slotTopics = topics.filter(
    (top) => Number(top.start_seconds || 0) < slotEnd && Number(top.end_seconds || 0) > startS
  );
  const doneTopics = slotTopics.filter((top) => Number(top.completion_percent || 0) >= 99.9);
  if (topicsStatus) {
    topicsStatus.textContent = `${doneTopics.length} of ${slotTopics.length} topics completed`;
  }

  if (activeSlot.isCompleted || pct >= 100) {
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

async function triggerAutoSlotCompletion(hour) {
  if (activeSlot.autoCompleteTriggered) return;
  activeSlot.autoCompleteTriggered = true;
  activeSlot.isCompleted = true;

  const startS = activeSlot.startSeconds || 0;
  const target = activeSlot.targetDuration || SLOT_TARGET_SECONDS;
  const endS = startS + target;

  // 1. Immediately mark all topics in this slot as 100% complete in-memory
  topics.forEach((t) => {
    if (Number(t.start_seconds || 0) < endS && Number(t.end_seconds || 0) > startS) {
      t.completion_percent = 100;
      t.completed_manually = false;
    }
  });
  renderTopics();

  // 2. Show celebration completion banner
  const compAlert = document.getElementById("slot-completed-alert");
  if (compAlert) compAlert.classList.remove("hidden");
  showToast("🎉 30-Minute Study Session Completed! Automatically marked as done.", "success");

  // 3. Notify backend atomic segment completion
  try {
    if (hour) {
      const updated = await completeSegment(videoId, hour);
      segmentsData = updated;
      const activeSeg = (updated.segments || []).find((x) => x.hour === updated.locked_hour);
      applyStrictFocusLock(updated.locked_hour || null, activeSeg);
      renderSegments();
    }
  } catch (err) {
    console.error("Auto completion sync:", err);
  }

  // 4. Update UI to 100%
  updateSlotUI(endS);
}

function syncActiveSlotToSession(hour, seg) {
  activeSlot.hour = hour || 1;
  activeSlot.startSeconds = seg ? Number(seg.start_seconds || 0) : ((hour - 1) * SLOT_TARGET_SECONDS);
  activeSlot.targetDuration = SLOT_TARGET_SECONDS;
  activeSlot.isCustom = false;
  activeSlot.isCompleted = Boolean(seg?.is_completed);
  activeSlot.autoCompleteTriggered = Boolean(seg?.is_completed);

  const nameEl = document.getElementById("slot-name-label");
  if (nameEl) nameEl.textContent = `30-Minute Study Slot (Session ${hour || 1})`;
  const compAlert = document.getElementById("slot-completed-alert");
  if (compAlert) {
    if (seg?.is_completed) compAlert.classList.remove("hidden");
    else compAlert.classList.add("hidden");
  }

  const curT = player?.getCurrentTime() || activeSlot.startSeconds;
  updateSlotUI(curT);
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
    player?.setBounds(seg.start_seconds ?? 0, seg.end_seconds ?? null);
  } else {
    banner.classList.add("hidden");
    player?.setBounds(0, null);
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
  if (!segments.length) {
    strip.innerHTML = `<span class="text-muted">Study sessions appear once processing finishes.</span>`;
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
  if (!topics.length) {
    host.innerHTML = `<p class="text-muted">No topics extracted yet.</p>`;
    updateLectureProgressBar();
    return;
  }
  if (!selectedTopicId) selectedTopicId = topics[0].id;

  host.innerHTML = topics
    .map((t) => {
      const pct = Math.round(t.completion_percent || 0);
      const isSelected = t.id === selectedTopicId;
      return `
        <div class="topic-item ${isSelected ? "active" : ""}" data-topic-id="${escapeHtml(t.id)}">
          <div style="display:flex; justify-content:space-between; gap:0.5rem; align-items:flex-start;">
            <div>
              <strong style="cursor:pointer;" data-jump-topic="${t.start_seconds}">${escapeHtml(t.title)}</strong>
              <div class="text-muted" style="font-size:0.78rem;">${formatTimestamp(t.start_seconds)} – ${formatTimestamp(t.end_seconds)}</div>
            </div>
            <button type="button" class="btn btn-sm ${pct >= 100 ? "btn-success" : "btn-secondary"}" data-complete-topic="${escapeHtml(t.id)}">
              ${pct >= 100 ? "✓ Done" : "Mark Done"}
            </button>
          </div>
          ${t.summary ? `<p class="text-secondary mt-1" style="font-size:0.85rem; margin-bottom:0.4rem;">${escapeHtml(t.summary)}</p>` : ""}
          <div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>
        </div>`;
    })
    .join("");

  updateLectureProgressBar();

  host.querySelectorAll("[data-topic-id]").forEach((card) => {
    card.addEventListener("click", (e) => {
      if (e.target.closest("button")) return;
      selectedTopicId = card.getAttribute("data-topic-id");
      const topic = topics.find((x) => x.id === selectedTopicId);
      if (topic) player?.seekTo(topic.start_seconds);
      renderTopics();
    });
  });

  host.querySelectorAll("[data-complete-topic]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const tid = btn.getAttribute("data-complete-topic");
      const topic = topics.find((x) => x.id === tid);
      if (!topic) return;
      try {
        await updateTopicProgress(tid, {
          watched_seconds: Math.max(0, Math.floor((topic.end_seconds || 0) - (topic.start_seconds || 0))),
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

async function refreshSegments() {
  try {
    segmentsData = await getSegments(videoId, true);
    const activeSeg = (segmentsData.segments || []).find((x) => x.hour === segmentsData.locked_hour);
    applyStrictFocusLock(segmentsData.locked_hour || null, activeSeg);
    syncActiveSlotToSession(segmentsData.locked_hour || 1, activeSeg);
    renderSegments();
    updateLectureProgressBar();
  } catch {
    // Non-fatal if video still processing
  }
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
}

async function init() {
  const user = await requireAuth();
  if (!user) return;
  mountAppShell({ activeNav: "videos", pageTitle: "Study Workspace" });

  if (!videoId) {
    window.location.replace(resolveFrontendUrl("pages/videos.html"));
    return;
  }

  setupTabs();

  try {
    // Fire all initial workspace requests in parallel for maximum loading speed
    const [videoRes, topicsRes, transcriptRes, scratchRes, segsRes] = await Promise.all([
      getVideo(videoId),
      getTopics(videoId).catch(() => []),
      getTranscript(videoId).catch(() => ({ segments: [] })),
      getScratchpad(videoId).catch(() => ({ content: "" })),
      getSegments(videoId).catch(() => ({ segments: [] })),
    ]);

    currentVideo = videoRes;
    document.getElementById("ws-video-title").textContent = currentVideo.title || "Lecture";

    if (currentVideo.processing_status === "queued" || currentVideo.processing_status === "processing" || currentVideo.processing_status === "uploading") {
      processVideo(videoId).catch(() => {});
    }

    topics = Array.isArray(topicsRes) ? topicsRes : topicsRes?.items || [];
    renderTopics();

    segmentsData = segsRes;
    lockedHour = segsRes?.locked_hour || currentVideo.locked_hour || 1;
    activeSlot.hour = lockedHour;
    activeSlot.startSeconds = (lockedHour - 1) * 1800;
    activeSlot.targetDuration = 1800;
    renderSegments();

    const tSegs = transcriptRes?.segments || [];
    document.getElementById("transcript-list").innerHTML = tSegs.length
      ? tSegs
          .map(
            (s) => `
          <div style="padding:0.45rem 0; border-bottom:1px solid var(--border-color); cursor:pointer;" data-seek="${s.start_seconds}">
            <span class="badge badge-muted">${formatTimestamp(s.start_seconds)}</span>
            <span style="margin-left:0.5rem;">${escapeHtml(s.text)}</span>
          </div>`
          )
          .join("")
      : `<p class="text-muted">Transcript not available yet.</p>`;

    document.querySelectorAll("#transcript-list [data-seek]").forEach((el) => {
      el.addEventListener("click", () => player?.seekTo(Number(el.getAttribute("data-seek"))));
    });

    const scratchInput = document.getElementById("scratchpad-input");
    if (scratchInput && scratchRes?.content) {
      scratchInput.value = scratchRes.content;
    }

    player = new LecturePlayer({
      viewportEl: document.getElementById("player-viewport"),
      video: currentVideo,
      startSeconds: currentVideo.last_position_seconds || 0,
      playbackRate: 1.0,
      onTimeUpdate: async (t) => {
        document.getElementById("ws-video-time").textContent = formatTimestamp(t);

        // Update 30-minute slot timer & content progress
        updateSlotUI(t);

        // Smart Content Completion: Check if 30 minutes of content was watched
        const slotEnd = activeSlot.startSeconds + activeSlot.targetDuration;
        const slotElapsed = Math.max(0, t - activeSlot.startSeconds);
        if (
          !activeSlot.autoCompleteTriggered &&
          (slotElapsed >= (activeSlot.targetDuration - 2) || t >= (slotEnd - 2))
        ) {
          await triggerAutoSlotCompletion(activeSlot.hour);
        }

        // Auto-mark individual topic as completed when video plays through it
        const matched = topics.find((x) => t >= (x.start_seconds || 0) && t <= (x.end_seconds || 0));
        if (matched && t >= ((matched.end_seconds || 0) - 3) && Number(matched.completion_percent || 0) < 100) {
          matched.completion_percent = 100;
          renderTopics();
          try {
            await updateTopicProgress(matched.id, {
              watched_seconds: Math.floor((matched.end_seconds || 0) - (matched.start_seconds || 0)),
              completion_percent: 100,
              completed_manually: false,
              last_position_seconds: Math.floor(t),
            });
            await refreshSegments();
          } catch {}
        }

        if (Math.abs(t - lastSavedPos) >= 10) {
          lastSavedPos = t;
          try {
            await updateVideoPosition(videoId, t);
          } catch {}
        }
      },
      onBoundClamped: (msg) => showToast(msg, "warning"),
    });
    await player.mount();

    document.getElementById("scratchpad-text").value = scratchRes?.content || "";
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
    activeSlot.hour = null;
    activeSlot.startSeconds = curT;
    activeSlot.targetDuration = SLOT_TARGET_SECONDS;
    activeSlot.isCustom = true;
    activeSlot.isCompleted = false;
    activeSlot.autoCompleteTriggered = false;

    const nameEl = document.getElementById("slot-name-label");
    if (nameEl) nameEl.textContent = `Custom 30-Min Slot (from ${formatTimestamp(curT)})`;
    const compAlert = document.getElementById("slot-completed-alert");
    if (compAlert) compAlert.classList.add("hidden");

    updateSlotUI(curT);
    showToast(`New 30-minute study slot started from ${formatTimestamp(curT)}! Timer starts from 00:00.`);
  });

  document.getElementById("btn-fullscreen")?.addEventListener("click", () => player?.requestFullscreen());

  document.getElementById("btn-gen-notes")?.addEventListener("click", async () => {
    const out = document.getElementById("notes-output");
    out.textContent = "Generating grounded notes...";
    try {
      const res = await generateNotes(videoId, document.getElementById("notes-format").value);
      out.innerHTML = renderSafeMarkdown(res.content || "");
    } catch (err) {
      out.innerHTML = `<div class="alert alert-danger">${escapeHtml(err.message || "Unable to generate study notes. Please check connection and try again.")}</div>`;
    }
  });

  document.getElementById("btn-gen-diagram")?.addEventListener("click", async () => {
    const out = document.getElementById("diagram-output");
    if (!selectedTopicId) {
      out.textContent = "Select a topic first.";
      return;
    }
    out.textContent = "Generating diagram...";
    try {
      const res = await generateTopicDiagram(selectedTopicId, {
        diagram_type: document.getElementById("diagram-type").value,
      });
      await renderMermaidDiagram(out, res.content || "");
    } catch (err) {
      out.innerHTML = `<div class="alert alert-danger">${escapeHtml(err.message || "Unable to generate diagram. Please check connection and try again.")}</div>`;
    }
  });

  document.getElementById("btn-gen-explain")?.addEventListener("click", async () => {
    const out = document.getElementById("explain-output");
    if (!selectedTopicId) {
      out.textContent = "Select a topic first.";
      return;
    }
    out.textContent = "Generating explanation...";
    try {
      const res = await generateTopicExplanation(selectedTopicId, {
        reading_level: document.getElementById("explain-level").value,
        include_examples: true,
        custom_question: document.getElementById("explain-question").value.trim() || null,
      });
      out.innerHTML = renderSafeMarkdown(res.content || "");
    } catch (err) {
      out.innerHTML = `<div class="alert alert-danger">${escapeHtml(err.message || "Unable to generate explanation. Please check connection and try again.")}</div>`;
    }
  });

  document.getElementById("btn-save-scratchpad")?.addEventListener("click", async () => {
    const statusEl = document.getElementById("scratchpad-status");
    try {
      await saveScratchpad(videoId, document.getElementById("scratchpad-text").value);
      statusEl.textContent = "Saved!";
      showToast("Scratchpad saved.");
    } catch (err) {
      statusEl.textContent = err.message || "Save failed.";
    }
  });

  document.getElementById("btn-start-quiz")?.addEventListener("click", async () => {
    if (lockedHour) {
      showToast(`Complete locked Session ${lockedHour} before starting the full quiz.`, "warning");
      return;
    }
    try {
      const attempt = await generateExam(videoId, 5);
      window.location.href = resolveFrontendUrl(`pages/quiz.html?attempt_id=${encodeURIComponent(attempt.id)}`);
    } catch (err) {
      showToast(err.message || "Could not generate quiz.", "error");
    }
  });
}

init();
