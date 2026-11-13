import { requireAuth } from "../auth/guards.js";
import { mountAppShell } from "../components/sidebar.js";
import { getExamAttempt, submitExamAttempt } from "../api/exams.js";
import { escapeHtml } from "../utils/sanitizer.js";
import { resolveFrontendUrl } from "../utils/paths.js";
import { showToast } from "../components/toast.js";

const attemptId = new URLSearchParams(window.location.search).get("attempt_id");

async function init() {
  const user = await requireAuth();
  if (!user) return;
  mountAppShell({ activeNav: "videos", pageTitle: "Practice Quiz" });

  if (!attemptId) {
    window.location.replace(resolveFrontendUrl("pages/videos.html"));
    return;
  }

  const listEl = document.getElementById("quiz-questions-list");
  let questions = [];

  try {
    const attempt = await getExamAttempt(attemptId);
    if (attempt.status === "submitted") {
      window.location.replace(resolveFrontendUrl(`pages/quiz-results.html?attempt_id=${encodeURIComponent(attemptId)}`));
      return;
    }
    questions = attempt.questions || [];
    listEl.innerHTML = questions
      .map(
        (q, idx) => `
      <div class="topic-item mb-3">
        <div style="font-weight:700; margin-bottom:0.5rem;">${idx + 1}. ${escapeHtml(q.question_text)}</div>
        ${(q.options || [])
          .map(
            (opt) => `
          <label style="display:flex; align-items:center; gap:0.55rem; padding:0.4rem 0; cursor:pointer;">
            <input type="radio" name="q_${escapeHtml(q.id)}" value="${escapeHtml(opt.id)}" required />
            <span>${escapeHtml(opt.option_text)}</span>
          </label>`
          )
          .join("")}
      </div>`
      )
      .join("");
  } catch (err) {
    listEl.innerHTML = `<div class="alert alert-danger">${escapeHtml(err.message || "Failed to load quiz.")}</div>`;
  }

  document.getElementById("quiz-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("quiz-submit-btn");
    btn.disabled = true;
    try {
      const answers = questions.map((q) => {
        const checked = document.querySelector(`input[name="q_${q.id}"]:checked`);
        return {
          question_id: q.id,
          selected_option_id: checked ? checked.value : null,
        };
      });
      await submitExamAttempt(attemptId, answers);
      window.location.href = resolveFrontendUrl(`pages/quiz-results.html?attempt_id=${encodeURIComponent(attemptId)}`);
    } catch (err) {
      showToast(err.message || "Failed to submit quiz.", "error");
      btn.disabled = false;
    }
  });
}

init();

