import { requireAuth } from "../auth/guards.js";
import { mountAppShell } from "../components/sidebar.js";
import { getDashboardAnalytics } from "../api/analytics.js";
import { escapeHtml } from "../utils/sanitizer.js";
import { formatPercent, formatDate } from "../utils/formatting.js";

const CACHE_KEY = "pz_cached_dashboard";

function renderAnalytics(data) {
  if (!data) return;
  const s = data?.stats || {};
  const vEl = document.getElementById("an-videos");
  if (vEl) vEl.textContent = String(s.total_videos ?? 0);
  const tEl = document.getElementById("an-topics");
  if (tEl) tEl.textContent = String(s.total_topics_studied ?? 0);
  const sEl = document.getElementById("an-sessions");
  if (sEl) sEl.textContent = String(s.completed_sessions ?? 0);
  const qEl = document.getElementById("an-quiz");
  if (qEl) {
    qEl.textContent =
      s.overall_quiz_average !== null && s.overall_quiz_average !== undefined
        ? formatPercent(s.overall_quiz_average)
        : "—";
  }

  const mastery = data?.video_mastery || [];
  const masteryEl = document.getElementById("an-mastery-list");
  if (masteryEl) {
    masteryEl.innerHTML = mastery.length
      ? mastery
          .map(
            (m) => `
          <div class="mb-3">
            <div style="display:flex; justify-content:space-between; font-size:0.875rem; margin-bottom:0.3rem;">
              <strong>${escapeHtml(m.title)}</strong>
              <span>${formatPercent(m.mastery_percent ?? m.completion_percent ?? 0)}</span>
            </div>
            <div class="progress-track">
              <div class="progress-fill" style="width:${Math.min(100, Number(m.mastery_percent ?? m.completion_percent ?? 0))}%"></div>
            </div>
          </div>`
          )
          .join("")
      : `<p class="text-muted">No mastery data yet.</p>`;
  }

  const trend = data?.score_trend || [];
  const trendEl = document.getElementById("an-score-trend");
  if (trendEl) {
    trendEl.innerHTML = trend.length
      ? trend
          .map(
            (t) => `
          <div style="display:flex; justify-content:space-between; padding:0.5rem 0; border-bottom:1px solid var(--border-color);">
            <span>${escapeHtml(t.label || formatDate(t.submitted_at || t.date))}</span>
            <strong>${formatPercent(t.score_percent ?? t.score ?? 0)}</strong>
          </div>`
          )
          .join("")
      : `<p class="text-muted">Take a practice quiz to see your score trend.</p>`;
  }
}

async function init() {
  const user = await requireAuth();
  if (!user) return;
  mountAppShell({ activeNav: "analytics", pageTitle: "Learning Analytics" });

  try {
    const cached = window.sessionStorage.getItem(CACHE_KEY);
    if (cached) renderAnalytics(JSON.parse(cached));
  } catch {}

  try {
    const data = await getDashboardAnalytics();
    try {
      window.sessionStorage.setItem(CACHE_KEY, JSON.stringify(data));
    } catch {}
    renderAnalytics(data);
  } catch (err) {
    const cached = window.sessionStorage.getItem(CACHE_KEY);
    if (!cached) {
      document.getElementById("an-mastery-list").innerHTML =
        `<div class="alert alert-danger">${escapeHtml(err.message || "Failed to load analytics.")}</div>`;
    }
  }
}

init();

