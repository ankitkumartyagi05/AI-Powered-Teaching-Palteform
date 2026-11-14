import { requireAuth } from "../auth/guards.js";
import { mountAppShell } from "../components/sidebar.js";
import { getDashboardAnalytics } from "../api/analytics.js";
import { escapeHtml } from "../utils/sanitizer.js";
import { formatDuration, formatPercent, formatDate } from "../utils/formatting.js";
import { resolveFrontendUrl } from "../utils/paths.js";

const CACHE_KEY = "pz_cached_dashboard";

function renderDashboard(data) {
  if (!data) return;
  const stats = data?.stats || {};
  const totalEl = document.getElementById("stat-total-videos");
  if (totalEl) totalEl.textContent = String(stats.total_videos ?? 0);
  const procEl = document.getElementById("stat-processing");
  if (procEl) procEl.textContent = String(stats.processing_videos ?? 0);
  const compEl = document.getElementById("stat-completed");
  if (compEl) compEl.textContent = String(stats.completed_sessions ?? 0);
  const avgEl = document.getElementById("stat-quiz-avg");
  if (avgEl) {
    avgEl.textContent =
      stats.overall_quiz_average !== null && stats.overall_quiz_average !== undefined
        ? formatPercent(stats.overall_quiz_average)
        : "—";
  }

  const continueList = data?.continue_learning || data?.recent_videos || [];
  const continueEl = document.getElementById("continue-learning-list");
  if (continueEl) {
    if (!continueList.length) {
      continueEl.innerHTML = `
        <div style="text-align:center; padding:1.5rem 0;">
          <img src="${resolveFrontendUrl("assets/empty-state.svg")}" alt="No lectures" style="height:120px; margin:0 auto 1rem;" />
          <p class="text-secondary">You haven't added any lectures yet.</p>
          <a class="btn btn-primary btn-sm" href="${resolveFrontendUrl("pages/add-video.html")}">+ Add First Lecture</a>
        </div>`;
    } else {
      continueEl.innerHTML = continueList
        .map(
          (v) => `
        <div class="topic-item" style="display:flex; justify-content:space-between; align-items:center; gap:1rem; flex-wrap:wrap;">
          <div style="flex:1; min-width:220px;">
            <div style="font-weight:700;">${escapeHtml(v.title)}</div>
            <div class="text-muted" style="font-size:0.8rem; margin-bottom:0.4rem;">
              ${escapeHtml(v.processing_status)} • ${formatDuration(v.duration_seconds)}
            </div>
            ${v.total_topics ? `
              <div style="display:flex; align-items:center; gap:0.6rem; font-size:0.8rem;">
                <div class="progress-track" style="flex:1; height:6px; margin:0;">
                  <div class="progress-fill" style="width:${Math.round(v.progress_percent || 0)}%;"></div>
                </div>
                <span class="text-secondary" style="white-space:nowrap; font-weight:600;">
                  ${v.completed_topics}/${v.total_topics} topics (${Math.round(v.progress_percent || 0)}%)
                </span>
              </div>
            ` : ""}
          </div>
          <a class="btn btn-primary btn-sm" href="${resolveFrontendUrl(`pages/workspace.html?video_id=${encodeURIComponent(v.id)}`)}">Open Workspace</a>
        </div>`
        )
        .join("");
    }
  }

  const weakTopics = data?.weak_topics || [];
  const weakEl = document.getElementById("weak-topics-list");
  if (weakEl) {
    if (!weakTopics.length) {
      weakEl.innerHTML = `<p class="text-muted">Complete topics and quizzes to see weak-topic recommendations.</p>`;
    } else {
      weakEl.innerHTML = weakTopics
        .map(
          (t) => `
        <div class="topic-item">
          <div style="font-weight:600;">${escapeHtml(t.title || t.topic_title)}</div>
          <div class="text-muted" style="font-size:0.8rem;">Mastery: ${formatPercent(t.completion_percent ?? t.accuracy_percent ?? 0)}</div>
        </div>`
        )
        .join("");
    }
  }

  const activity = data?.recent_activity || [];
  const actEl = document.getElementById("recent-activity-list");
  if (actEl && activity.length) {
    actEl.innerHTML = activity
      .map(
        (a) => `
      <div style="padding:0.5rem 0; border-bottom:1px solid var(--border-color); display:flex; justify-content:space-between; gap:1rem;">
        <span>${escapeHtml(a.title || a.description || a.event)}</span>
        <span class="text-muted" style="font-size:0.8rem;">${formatDate(a.timestamp || a.created_at)}</span>
      </div>`
      )
      .join("");
  }
}

async function init() {
  const user = await requireAuth();
  if (!user) return;
  mountAppShell({ activeNav: "dashboard", pageTitle: `Welcome, ${user.display_name || "Learner"}` });

  // Instant render from cache if available (0ms stall)
  try {
    const cached = window.sessionStorage.getItem(CACHE_KEY);
    if (cached) {
      renderDashboard(JSON.parse(cached));
    }
  } catch {}

  try {
    const data = await getDashboardAnalytics();
    try {
      window.sessionStorage.setItem(CACHE_KEY, JSON.stringify(data));
    } catch {}
    renderDashboard(data);
  } catch (err) {
    const cached = window.sessionStorage.getItem(CACHE_KEY);
    if (!cached) {
      document.getElementById("continue-learning-list").innerHTML =
        `<div class="alert alert-danger">${escapeHtml(err.message || "Failed to load dashboard.")}</div>`;
    }
  }
}

init();

