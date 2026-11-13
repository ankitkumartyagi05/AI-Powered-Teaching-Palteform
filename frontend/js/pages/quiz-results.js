import { requireAuth } from "../auth/guards.js";
import { mountAppShell } from "../components/sidebar.js";
import { getExamAttempt } from "../api/exams.js";
import { escapeHtml } from "../utils/sanitizer.js";
import { formatPercent } from "../utils/formatting.js";
import { resolveFrontendUrl } from "../utils/paths.js";

const attemptId = new URLSearchParams(window.location.search).get("attempt_id");

async function init() {
  const user = await requireAuth();
  if (!user) return;
  mountAppShell({ activeNav: "videos", pageTitle: "Quiz Results" });

  if (!attemptId) {
    window.location.replace(resolveFrontendUrl("pages/videos.html"));
    return;
  }

  try {
    const res = await getExamAttempt(attemptId);
    document.getElementById("res-score").textContent = formatPercent(res.score_percent ?? 0);
    document.getElementById("res-summary").textContent =
      `${res.correct_count ?? 0} of ${res.total_questions ?? 0} questions answered correctly.`;
    if (res.video_id) {
      document.getElementById("res-back-btn").href = resolveFrontendUrl(
        `pages/workspace.html?video_id=${encodeURIComponent(res.video_id)}`
      );
    }

    const items = res.questions || res.results || [];
    document.getElementById("res-breakdown").innerHTML = items
      .map(
        (q, idx) => `
      <div class="topic-item">
        <div style="display:flex; justify-content:space-between; gap:0.5rem;">
          <strong>${idx + 1}. ${escapeHtml(q.question_text)}</strong>
          <span class="badge ${q.is_correct ? "badge-success" : "badge-danger"}">
            ${q.is_correct ? "Correct" : "Incorrect"}
          </span>
        </div>
        ${q.explanation ? `<p class="text-secondary mt-2" style="font-size:0.875rem; margin-bottom:0;">${escapeHtml(q.explanation)}</p>` : ""}
      </div>`
      )
      .join("");
  } catch (err) {
    document.getElementById("res-breakdown").innerHTML =
      `<div class="alert alert-danger">${escapeHtml(err.message || "Failed to load results.")}</div>`;
  }
}

init();

