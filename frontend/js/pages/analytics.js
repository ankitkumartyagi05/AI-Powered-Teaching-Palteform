import { requireAuth } from "../auth/guards.js";
import { mountAppShell } from "../components/sidebar.js";
import { getDashboardAnalytics } from "../api/analytics.js";
import { escapeHtml } from "../utils/sanitizer.js";
import { formatPercent, formatDate } from "../utils/formatting.js";

async function init() {
  const user = await requireAuth();
  if (!user) return;
  mountAppShell({ activeNav: "analytics", pageTitle: "Learning Analytics" });

  try {
    const data = await getDashboardAnalytics();
    const s = data?.stats || {};
    document.getElementById("an-videos").textContent = String(s.total_videos ?? 0);
    document.getElementById("an-topics").textContent = String(s.total_topics_studied ?? 0);
    document.getElementById("an-sessions").textContent = String(s.completed_sessions ?? 0);
    document.getElementById("an-quiz").textContent =
      s.overall_quiz_average !== null && s.overall_quiz_average !== undefined
        ? formatPercent(s.overall_quiz_average)
        : "—";

    const mastery = data?.video_mastery || [];
    const masteryEl = document.getElementById("an-mastery-list");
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

    const trend = data?.score_trend || [];
    const trendEl = document.getElementById("an-score-trend");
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
  } catch (err) {
    document.getElementById("an-mastery-list").innerHTML =
      `<div class="alert alert-danger">${escapeHtml(err.message || "Failed to load analytics.")}</div>`;
  }
}

init();

